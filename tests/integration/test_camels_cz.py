"""``hydro download --product camels --country cz``: a shapefile kept whole (ADR-076).

The requests are answered from memory by ``tests.support.camels.ZenodoServer`` with the
archive of ``kartograf.testing.build_camels_cz_archive`` and the recorded record of
CAMELS-CZ, which has no version.
"""

import io
import json
import zipfile
from dataclasses import replace
from pathlib import Path

import pyogrio
import pytest

from kartograf import (
    check_collection,
    command_for_file,
    current_version,
    download_collection,
    file_footprint,
    iter_store,
    list_store_entries,
    read_sidecar,
)
from kartograf.download import collections as col
from kartograf.download.releases import release_params
from kartograf.exceptions import (
    BrokenVersionError,
    ConflictError,
    ReleaseLayoutError,
    ValidationError,
)
from kartograf.notices import NEWER_RELEASE, WHOLE_ARCHIVE, WHOLE_COUNTRY_SIZE
from kartograf.sources import registry
from kartograf.sources.descriptor import ReleaseFilesParams
from kartograf.testing import (
    CAMELS_CZ_DATASET,
    CAMELS_CZ_SEGMENT,
    _camels_cz_archive_bytes,
    _camels_cz_release,
    _camels_cz_shapefile,
)
from tests.support.camels import ZIP_HEADERS, ZenodoServer

CHOICE = {"product": "camels", "country": "cz", "whole_country": True}
RELEASE = "17769325"
RECORD = json.loads(
    (Path(__file__).parents[1] / "fixtures/cz/camels/record_17769325.json").read_text(
        encoding="utf-8"
    )
)
NAMES = [f"cz_catchments{e}" for e in (".shp", ".shx", ".dbf", ".prj", ".cpg")]
C = (
    "Źródło danych: Český hydrometeorologický ústav (ČHMÚ), https://opendata.chmi.cz, "
    "licencja CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
)
CP = "Dane ČHMÚ zostały przetworzone"
LC = (
    "Źródło danych: Krejči, J. & Nearing, G. (2025). CAMELS-CZ: A catchment attributes "
    "and meteorology dataset for large-sample studies in Czechia [Dataset]. Zenodo. "
    "https://doi.org/10.5281/zenodo.17769325, licencja CC BY-NC 4.0 "
    "(https://creativecommons.org/licenses/by-nc/4.0/)"
)


@pytest.fixture
def params(monkeypatch: pytest.MonkeyPatch) -> ReleaseFilesParams:
    """The registry entry of CAMELS-CZ re-pinned to the fixture archive."""
    descriptor = registry.get_source(CAMELS_CZ_DATASET)
    (channel,) = descriptor.channels
    known = release_params(channel)
    pinned = replace(
        known, releases=tuple(_camels_cz_release(r) for r in known.releases)
    )
    monkeypatch.setitem(
        registry._SOURCES,
        CAMELS_CZ_DATASET,
        replace(descriptor, channels=(replace(channel, params=pinned),)),
    )
    return pinned


def _serve(
    monkeypatch: pytest.MonkeyPatch,
    params: ReleaseFilesParams,
    *,
    archive: bytes | None = None,
    record: dict = RECORD,
    ranges: bool = True,
) -> ZenodoServer:
    body = _camels_cz_archive_bytes(RELEASE) if archive is None else archive
    server = ZenodoServer(
        {params.releases[-1].url: (body, ZIP_HEADERS)},
        ranges=ranges,
        answers={params.concept: (200, {}, json.dumps(record).encode("utf-8"))},
    )
    session = server.session()
    monkeypatch.setattr(col, "_session", lambda: session)
    return server


def _published(name: str) -> bytes:
    return _camels_cz_shapefile()[Path(name).suffix]


@pytest.mark.parametrize(
    ("ranges", "notice"), [(True, WHOLE_COUNTRY_SIZE), (False, WHOLE_ARCHIVE)]
)
def test_the_five_files_of_the_shapefile_are_one_version(
    tmp_path, monkeypatch, params, ranges, notice
):
    _serve(monkeypatch, params, ranges=ranges)

    report = download_collection(**CHOICE, root=tmp_path)

    ((unit, file),) = [(item.unit, item.file) for item in report.files]
    assert (unit, file.status, file.label) == ("cz_catchments", "new", "2025-11-30")
    assert [n.code for n in report.notices] == [notice]
    version = (
        tmp_path / CAMELS_CZ_SEGMENT / f"versions/country/2025-11-30_{file.sha256[:8]}"
    )
    assert file.version_path == version / "cz_catchments.shp"
    for name in NAMES:
        assert (version / name).read_bytes() == _published(name)
        assert (version / name).samefile(file.path.with_name(name))
    # GDAL reads the shapefile at either path
    for path in (file.path, file.version_path):
        info = pyogrio.read_info(path)
        assert (info["features"], info["crs"]) == (5, "EPSG:4326")
    assert (report.attribution, report.terms_notice) == ((C, CP, LC), ())


def test_the_sidecar_names_the_licence_and_each_companion(
    tmp_path, monkeypatch, params
):
    _serve(monkeypatch, params)
    (item,) = download_collection(**CHOICE, root=tmp_path).files

    meta = read_sidecar(item.file.version_path)

    assert (meta.provider, meta.horizontal_crs) == ("CAMELSCHMU", "EPSG:4326")
    assert meta.license is not None and meta.license["id"] == "CC-BY-NC-4.0"
    (main,) = params.releases[-1].members
    assert meta.extra is not None
    assert meta.extra["companions"] == [
        {
            "name": name,
            "member": member.path,
            "size_bytes": len(_published(name)),
            "crc32": member.crc32,
            "sha256": member.sha256,
        }
        for name, member in zip(NAMES[1:], main.companions, strict=True)
    ]
    assert command_for_file(meta).options == {**CHOICE, "release": RELEASE}


def test_the_read_api_gives_one_entry_with_its_extent(tmp_path, monkeypatch, params):
    _serve(monkeypatch, params)
    (item,) = download_collection(**CHOICE, root=tmp_path).files

    entries = list(iter_store(tmp_path))

    assert [(e.kind, e.name) for e in entries] == [
        ("link", "cz_catchments.shp"),
        ("version", "cz_catchments.shp"),
    ]
    for entry in entries:
        footprint = file_footprint(entry)
        assert footprint is not None and footprint.source == "header"
        box = footprint.wgs84
        assert (box.min_x, box.min_y, box.max_x, box.max_y) == (13.4, 49.5, 15.7, 50.85)
    # a file that no sidecar names is still a problem
    stray = item.file.version_path.with_name("cz_catchments.sbn")
    stray.write_bytes(b"x")
    assert [(e.name, e.problem) for e in iter_store(tmp_path) if e.problem] == [
        ("cz_catchments.sbn", "missing_sidecar")
    ]


def test_companions_without_their_main_file_are_listed_as_problems(
    tmp_path, monkeypatch, params
):
    _serve(monkeypatch, params)
    (item,) = download_collection(**CHOICE, root=tmp_path).files
    item.file.path.unlink()
    item.file.version_path.unlink()

    listed = [(e.name, e.problem) for e in iter_store(tmp_path)]

    assert sorted(set(listed)) == sorted(
        (name, "missing_sidecar") for name in NAMES[1:]
    )


def test_a_second_run_asks_nothing_and_links_a_missing_companion_again(
    tmp_path, monkeypatch, params
):
    server = _serve(monkeypatch, params)
    (first,) = download_collection(**CHOICE, root=tmp_path).files
    server.asked.clear()
    lost = first.file.path.with_suffix(".dbf")
    lost.unlink()

    (again,) = download_collection(**CHOICE, root=tmp_path).files
    (planned,) = check_collection(**CHOICE, root=tmp_path).items

    assert again.file.status == "local"
    assert lost.samefile(first.file.version_path.with_suffix(".dbf"))
    assert planned.status == "current"
    assert [asked.url for asked in server.asked] == [params.concept]  # the check


@pytest.mark.parametrize("damage", ["missing", "short"])
def test_a_version_without_a_whole_companion_is_broken_until_forced(
    tmp_path, monkeypatch, params, damage
):
    server = _serve(monkeypatch, params)
    (first,) = download_collection(**CHOICE, root=tmp_path).files
    version = first.file.version_path
    table = version.with_suffix(".dbf")
    table.unlink()
    if damage == "short":
        table.write_bytes(b"dBase")
    server.asked.clear()

    with pytest.raises(BrokenVersionError):
        download_collection(**CHOICE, root=tmp_path)
    with pytest.raises(BrokenVersionError):
        current_version(
            tmp_path,
            segment=CAMELS_CZ_SEGMENT,
            hierarchy="country",
            name="cz_catchments.shp",
        )
    listed = [
        e.problem
        for e in list_store_entries(
            tmp_path, segment=CAMELS_CZ_SEGMENT, limit=9
        ).entries
    ]
    assert "size_mismatch" in listed
    assert server.asked == []

    (forced,) = download_collection(**CHOICE, root=tmp_path, force=True).files

    assert (forced.file.status, forced.file.version_path) == ("new", version)
    for name in NAMES:
        assert version.with_name(name).read_bytes() == _published(name)
        assert version.with_name(name).samefile(forced.file.path.with_name(name))


@pytest.mark.parametrize("where", ["version", "standard path"])
def test_force_repairs_a_companion_changed_without_a_change_of_size(
    tmp_path, monkeypatch, params, where
):
    _serve(monkeypatch, params)
    (first,) = download_collection(**CHOICE, root=tmp_path).files
    version, link = first.file.version_path, first.file.path
    table = (version if where == "version" else link).with_suffix(".dbf")
    body = table.read_bytes()
    if where == "standard path":
        table.unlink()  # another file in place of the hardlink
    table.write_bytes(bytes([body[0] ^ 1]) + body[1:])

    download_collection(**CHOICE, root=tmp_path, force=True)

    for name in NAMES:
        assert version.with_name(name).read_bytes() == _published(name)
        assert version.with_name(name).samefile(link.with_name(name))


@pytest.mark.parametrize("case", ["other-bytes", "absent"])
def test_a_companion_unlike_the_registry_stores_nothing(
    tmp_path, monkeypatch, params, case
):
    """The table of the shapefile differs, so its boundaries are not stored either."""
    source = zipfile.ZipFile(io.BytesIO(_camels_cz_archive_bytes(RELEASE)))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as edited:
        for info in source.infolist():
            if not info.filename.endswith(".dbf"):
                edited.writestr(info, source.read(info))
            elif case == "other-bytes":
                edited.writestr(info, source.read(info) + b"\x1a")
    release = replace(params.releases[-1], size=len(buffer.getvalue()))
    descriptor = registry.get_source(CAMELS_CZ_DATASET)
    (channel,) = descriptor.channels
    edited_params = replace(params, releases=(params.releases[0], release))
    monkeypatch.setitem(
        registry._SOURCES,
        CAMELS_CZ_DATASET,
        replace(descriptor, channels=(replace(channel, params=edited_params),)),
    )
    _serve(monkeypatch, edited_params, archive=buffer.getvalue())
    root = tmp_path / "store"

    with pytest.raises(ReleaseLayoutError) as raised:
        download_collection(**CHOICE, root=root)

    assert str(raised.value.member).endswith("camelscz_basin_shapes.dbf")
    assert sorted(root.rglob("*")) == []


def test_a_plain_write_lists_and_guards_every_file(tmp_path, monkeypatch, params):
    _serve(monkeypatch, params)
    out = tmp_path / "out"

    plan = check_collection(**CHOICE, output_dir=out)
    report = download_collection(**CHOICE, output_dir=out)

    names = [*NAMES, "ATTRIBUTION.txt"]
    assert [(item.name, item.action) for item in plan.items] == [
        (name, "write") for name in names
    ]
    assert [item.file.path.name for item in report.files] == names
    assert {item.file.status for item in report.files} == {"written"}
    assert sorted(path.name for path in out.iterdir()) == sorted(names)
    assert (out / "ATTRIBUTION.txt").read_text("utf-8") == f"{C}\n{CP}\n{LC}\n"
    # one of the five in the way stops them all
    for name in names:
        if name != "cz_catchments.prj":
            (out / name).unlink()
    with pytest.raises(ConflictError):
        download_collection(**CHOICE, output_dir=out)
    assert [path.name for path in out.iterdir()] == ["cz_catchments.prj"]


def test_record_1_1_is_refused_with_its_reason(tmp_path, monkeypatch, params):
    server = _serve(monkeypatch, params)

    with pytest.raises(ValidationError, match=r"\.tgz") as raised:
        download_collection(**CHOICE, root=tmp_path, release="17593968")

    assert (raised.value.option, raised.value.allowed) == ("release", (RELEASE,))
    assert server.asked == []


def test_a_newer_record_without_a_version_is_named_by_its_id(
    tmp_path, monkeypatch, params
):
    record = {**RECORD, "id": 19999999, "doi": "10.5281/zenodo.19999999"}
    _serve(monkeypatch, params, record=record)

    plan = check_collection(**CHOICE, root=tmp_path)

    (notice,) = plan.notices
    assert notice.code == NEWER_RELEASE
    assert notice.message.startswith("CAMELS-CZ 19999999 ")
