"""``sea download`` (``download_sea``/``check_sea``, ADR-067): EMODnet's DTM of the
European seas and its coastline into the store or a plain directory.

EMODnet is ``tests.support.sea.EmodnetServer`` with its answers recorded on 2026-12-10
(``tests/fixtures/sea``): the NetCDF of a cutout of 4 x 3 cells off Drogden from
ERDDAP, the ``HEAD`` of the tiles D5 (LAT, NetCDF) and D6 (MSL, ESRI ASCII) with a
small ZIP of their recorded member, and the ZIP of the coastline 2022: its recorded
directory at the end of a file of its real length, or a small stand-in with the members
of that directory, the release re-pinned to it for one test.
"""

import hashlib
import json
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from kartograf import (
    command_for_file,
    format_command,
    iter_store,
    parse_command,
    read_sidecar,
    run_command,
    validate_command,
)
from kartograf.core.bbox import BBox
from kartograf.download.plan import Fetch, item_lines
from kartograf.download.sea import check_sea, download_sea, validate_sea_request
from kartograf.exceptions import (
    BrokenVersionError,
    DownloadError,
    ReleaseLayoutError,
    ValidationError,
)
from kartograf.messages import message
from kartograf.notices import CUTOUT_SIZE, DOWNLOAD_SIZE, size_text
from kartograf.sources.sea import COASTLINE_RELEASES, DTM_RELEASES, read_releases
from kartograf.transport.http import RANGE_UNSUPPORTED
from kartograf.transport.zip_range import TAIL_BYTES, read_directory
from tests.support.camels import Asked, member_ranges
from tests.support.fake_packages import zip_bytes
from tests.support.sea import (
    COASTLINE_TAIL,
    COASTLINE_URL,
    CUTOUT_BBOX,
    CUTOUT_EDGES,
    CUTOUT_NAME,
    CUTOUT_NC,
    CUTOUT_URL,
    MSL_MEMBER,
    TILE_D5,
    TILE_D6,
    EmodnetServer,
    coastline_server,
    coastline_zip,
    crc_of,
    cutout_files,
    level_archive,
    pinned_to,
    recorded_coastline,
    serve,
    tile_server,
    use_coastline,
    use_releases,
    with_crc,
)

CUTOUT: dict[str, Any] = {
    "product": "bathymetry",
    "bbox": CUTOUT_BBOX,
    "vertical_crs": "LAT",
}
CUTOUT_UNIT = CUTOUT_NAME.removesuffix(".nc")
LAT_TILE: dict[str, Any] = {
    "product": "bathymetry",
    "tile": "D5",
    "vertical_crs": "LAT",
    "format": "NETCDF",
}
MSL_TILE: dict[str, Any] = {
    "product": "bathymetry",
    "tile": "D6",
    "vertical_crs": "MSL",
}
COAST: dict[str, Any] = {
    "product": "coastline",
    "region": "europe",
    "vertical_crs": "MSL",
}
D5_URL: str = TILE_D5["url"]
D6_URL: str = TILE_D6["url"]
D5_SIZE = int(TILE_D5["Content-Length"])
# The lines of each release: the citation EMODnet asks for ("How to cite EMODnet
# Bathymetry products") and its acknowledgement of a data product (its terms of use).
DTM_2024 = (
    "EMODnet Digital Bathymetry (DTM 2024). EMODnet Bathymetry Consortium "
    "https://doi.org/10.12770/cf51df64-56f9-4a99-b1aa-36b8d7b743a1"
)
COASTLINE_2022 = (
    "EMODnet Bathymetry - World Coastline version 2022. Deltares (2023): EMODnet "
    "Bathymetry consortium https://doi.org/10.12770/36821cff-56db-4e96-8426-ddfe68240c4b"
)
PRODUCT = (
    "This data product was created by EMODnet (https://emodnet.ec.europa.eu/en/), and "
    "is owned by the EU and licensed under the Creative Commons Attribution 4.0 "
    "International (CC BY 4.0) license."
)
LICENSE_URL = (
    "https://emodnet.ec.europa.eu/en/"
    "terms-use-emodnet-online-services-data-and-data-products"
)
RELEASE_DTM = {
    "version": "2024",
    "record": "cf51df64-56f9-4a99-b1aa-36b8d7b743a1",
    "doi": "10.12770/cf51df64-56f9-4a99-b1aa-36b8d7b743a1",
    "published": "2024-12-31",
}
RELEASE_COAST = {
    "version": "2022",
    "record": "36821cff-56db-4e96-8426-ddfe68240c4b",
    "doi": "10.12770/36821cff-56db-4e96-8426-ddfe68240c4b",
    "published": "2023-03-15",
}
LAYERS = [
    "elevation",
    "value_count",
    "cdi_index",
    "interpolation_flag",
    "elevation_max",
    "elevation_min",
    "stdev",
]
# A DTM 2026 that is not published yet: the release the registry would add.
CITATION_2026 = "EMODnet Digital Bathymetry (DTM 2026). EMODnet Bathymetry Consortium"
DTM_2026 = replace(
    DTM_RELEASES[0],
    version="2026",
    published="2026-06-30",
    record="00000000-0000-4000-8000-000000002026",
    doi="10.12770/00000000-0000-4000-8000-000000002026",
    erddap="bathymetry_dtm_2026",
    lines=(CITATION_2026, PRODUCT),
)
TAIL = Asked("GET", COASTLINE_URL, f"bytes=-{TAIL_BYTES}")


def _meta(path: Path) -> dict[str, Any]:
    found: dict[str, Any] = json.loads(
        path.with_name(path.name + ".meta.json").read_text("utf-8")
    )
    return found


def _coastline(monkeypatch: pytest.MonkeyPatch, **options: Any) -> EmodnetServer:
    """Serve the stand-in ZIP of the coastline 2022 with the release pinned to it."""
    served = coastline_zip()
    use_coastline(monkeypatch, pinned_to(served))
    return serve(monkeypatch, coastline_server(served, **options))


# --- a cutout of an area -----------------------------------------------------------


def test_cutout_is_stored_as_the_netcdf_erddap_answers(tmp_path, monkeypatch):
    """One request, the URL ERDDAP answered when recorded (every layer of the grid
    of the release over the cells of the area); its size announced before it; the
    file labelled by the day DTM 2024 was published and linked from its path."""
    server = serve(monkeypatch, EmodnetServer(cutout_files()))
    seen: list[tuple[str, int]] = []

    report = download_sea(
        **CUTOUT,
        root=tmp_path,
        on_notice=lambda n: seen.append((n.code, len(server.asked))),
    )

    assert report.ok and report.failed == () and report.stale == ()
    (item,) = report.files
    file = item.file
    assert (item.unit, item.country, file.status, file.label) == (
        CUTOUT_UNIT,
        "EU",
        "new",
        "2024-12-31",
    )
    segment = tmp_path / "sea" / "eu_bathymetry_lat_netcdf"
    assert file.path == segment / "bbox" / CUTOUT_NAME
    assert file.version_path == (
        segment / "versions" / "bbox" / f"2024-12-31_{file.sha256[:8]}" / CUTOUT_NAME
    )
    assert file.path.samefile(file.version_path)
    assert file.path.read_bytes() == CUTOUT_NC
    assert server.asked == [Asked("GET", CUTOUT_URL, None)]
    assert seen == [(CUTOUT_SIZE, 0)]
    assert [notice.level for notice in report.notices] == ["info"]


def test_cutout_sidecar_names_its_cells_release_and_vertical_reference(
    tmp_path, monkeypatch
):
    """The request is the edges of the cells (it selects them again), the parent
    request the area asked; LAT is EPSG:5861 with its note; the release with its DOI
    and both of its lines."""
    serve(monkeypatch, EmodnetServer(cutout_files()))

    report = download_sea(**CUTOUT, root=tmp_path)

    meta = _meta(report.files[0].file.version_path)
    assert (meta["dataset"], meta["country"], meta["product"], meta["provider"]) == (
        "eu.emodnet.bathymetry",
        "EU",
        "bathymetry",
        "EMODnet",
    )
    assert (meta["horizontal_crs"], meta["vertical_crs"]) == ("EPSG:4326", "EPSG:5861")
    assert meta["request"] == {
        "bbox": CUTOUT_EDGES,
        "bbox_crs": "EPSG:4326",
        "vertical_crs": "LAT",
        "format": "NETCDF",
        "version": "2024",
    }
    assert meta["license"] == {
        "id": "CC-BY-4.0",
        "attribution": f"{DTM_2024}\n{PRODUCT}",
        "url": LICENSE_URL,
    }
    assert meta["extra"] == {
        "source": {
            "url": CUTOUT_URL,
            "erddap": "bathymetry_dtm_2024",
            "layers": LAYERS,
            "columns": 4,
            "rows": 3,
        },
        "release": RELEASE_DTM,
        "vertical_reference": {
            "name": "LAT",
            "note": message("sea.reference_bathymetry_lat"),
        },
        "attribution": [DTM_2024, PRODUCT],
        "terms_notice": [],
        "parent_request": {
            "bbox": [12.7001, 55.5501, 12.7039, 55.5529],
            "bbox_crs": "EPSG:4326",
            "countries": ["EU"],
        },
        "version": {"label": "2024-12-31", "label_source": "edition"},
    }
    assert (meta["sha256"], meta["size_bytes"]) == (
        hashlib.sha256(CUTOUT_NC).hexdigest(),
        len(CUTOUT_NC),
    )


def test_repeated_cutout_is_the_stored_version_without_a_request(tmp_path, monkeypatch):
    """Again: the version read from DTM 2024, no request; ``update="force"`` asks
    ERDDAP again and finds the same bytes."""
    server = serve(monkeypatch, EmodnetServer(cutout_files()))
    first = download_sea(**CUTOUT, root=tmp_path)
    server.asked.clear()

    again = download_sea(**CUTOUT, root=tmp_path)
    asked = list(server.asked)
    forced = download_sea(**CUTOUT, root=tmp_path, update="force")

    stored = first.files[0].file.version_path
    assert [(i.file.status, i.file.version_path) for i in again.files] == [
        ("local", stored)
    ]
    assert asked == []
    assert [(i.file.status, i.file.version_path) for i in forced.files] == [
        ("unchanged", stored)
    ]
    assert server.asked == [Asked("GET", CUTOUT_URL, None)]


def test_a_damaged_cutout_is_an_error_until_it_is_forced(tmp_path, monkeypatch):
    server = serve(monkeypatch, EmodnetServer(cutout_files()))
    stored = download_sea(**CUTOUT, root=tmp_path).files[0].file.version_path
    good = stored.read_bytes()
    stored.write_bytes(good[:-1])
    server.asked.clear()

    with pytest.raises(BrokenVersionError):
        download_sea(**CUTOUT, root=tmp_path)
    assert server.asked == []
    (again,) = download_sea(**CUTOUT, root=tmp_path, update="force").files

    assert (again.file.status, again.file.version_path) == ("new", stored)
    assert stored.read_bytes() == good == again.file.path.read_bytes()


_FIVE_COLUMNS = BBox(12.7001, 55.5501, 12.7049, 55.5529, "EPSG:4326")


def _wrong_answer(case: str) -> tuple[dict[str, Any], EmodnetServer, str]:
    """The choice, the server and the error text of a cutout answered wrongly."""
    if case == "other-cells":  # the recorded 4 x 3 cells for a request of 5 x 3
        url = validate_sea_request(**{**CUTOUT, "bbox": _FIVE_COLUMNS}).url
        text = message(
            "sea.cutout_grid",
            url=url,
            columns=4,
            rows=3,
            expected_columns=5,
            expected_rows=3,
        )
        server = EmodnetServer(
            {url: (CUTOUT_NC, {"Content-Type": "application/x-netcdf"})}
        )
        return {**CUTOUT, "bbox": _FIVE_COLUMNS}, server, text
    if case == "html-page":  # a page instead of the data, with 200
        page = b"<html><body>ERDDAP is restarting</body></html>"
        text = message(
            "sea.erddap_not_netcdf",
            url=CUTOUT_URL,
            content_type="text/html",
            text=page.decode(),
        )
        return CUTOUT, EmodnetServer(cutout_files(page, "text/html")), text
    # NetCDF-4 (HDF5) where NetCDF-3 is asked for
    hdf5 = b"\x89HDF\r\n\x1a\n" + bytes(64)
    text = message("sea.not_netcdf", url=CUTOUT_URL)
    return CUTOUT, EmodnetServer(cutout_files(hdf5)), text


@pytest.mark.parametrize("case", ["other-cells", "html-page", "netcdf-4"])
def test_cutout_answer_other_than_the_cells_asked_for_writes_nothing(
    tmp_path, monkeypatch, case
):
    choice, server, text = _wrong_answer(case)
    serve(monkeypatch, server)
    root = tmp_path / "store"

    with pytest.raises(DownloadError) as raised:
        download_sea(**choice, root=root)

    assert str(raised.value) == text
    assert len(server.asked) == 1
    assert list(root.rglob("*")) == []


def test_newer_release_is_a_version_beside_the_older_one(tmp_path, monkeypatch):
    """The registry adds DTM 2026: the same area is read from its grid on ERDDAP into
    the same slot, a version labelled by its publication; asked by ``version``, the
    cutout of 2024 is the older version, without a request."""
    serve(monkeypatch, EmodnetServer(cutout_files()))
    first = download_sea(**CUTOUT, root=tmp_path)
    use_releases(monkeypatch, dtm=(*DTM_RELEASES, DTM_2026))
    url = validate_sea_request(**CUTOUT).url
    newer_nc = CUTOUT_NC[:-1] + bytes([CUTOUT_NC[-1] ^ 1])
    server = serve(
        monkeypatch,
        EmodnetServer({url: (newer_nc, {"Content-Type": "application/x-netcdf"})}),
    )

    newest = download_sea(**CUTOUT, root=tmp_path)
    older = download_sea(**CUTOUT, root=tmp_path, version="2024")

    (new,) = [item.file for item in newest.files]
    (old,) = [item.file for item in older.files]
    assert "/griddap/bathymetry_dtm_2026.nc?" in url
    assert server.asked == [Asked("GET", url, None)]
    assert (new.status, new.label, new.path) == (
        "new",
        "2026-06-30",
        first.files[0].file.path,
    )
    assert _meta(new.version_path)["extra"]["release"]["version"] == "2026"
    assert (old.status, old.label, old.version_path) == (
        "local",
        "2024-12-31",
        first.files[0].file.version_path,
    )


# --- a published tile --------------------------------------------------------------


def test_tile_is_stored_as_published_after_the_notice_of_its_size(
    tmp_path, monkeypatch
):
    """D5 in NetCDF: its ``HEAD`` gives the recorded size, over the size of a large
    file, so a warning names it before the ``GET``; the ZIP is stored as it came."""
    server = serve(monkeypatch, tile_server())
    seen: list[tuple[str, int]] = []

    report = download_sea(
        **LAT_TILE,
        root=tmp_path,
        on_notice=lambda n: seen.append((n.code, len(server.asked))),
    )

    (item,) = report.files
    file = item.file
    assert (item.unit, file.status, file.label) == ("D5", "new", "2024-12-31")
    assert (
        file.path == tmp_path / "sea" / "eu_bathymetry_lat_netcdf" / "tile" / "D5.zip"
    )
    assert zipfile.ZipFile(file.path).namelist() == ["D5_2024.nc"]
    assert server.asked == [Asked("HEAD", D5_URL, None), Asked("GET", D5_URL, None)]
    assert seen == [(DOWNLOAD_SIZE, 1)]
    assert [(n.level, n.message) for n in report.notices] == [
        (
            "warning",
            message(
                "sea.tile_size",
                version="2024",
                tile="D5",
                format="NETCDF",
                vertical_crs="LAT",
                size_text=size_text(D5_SIZE),
                url=D5_URL,
            ),
        )
    ]
    meta = _meta(file.version_path)
    assert (meta["vertical_crs"], meta["request"]) == (
        "EPSG:5861",
        {"tile": "D5", "vertical_crs": "LAT", "format": "NETCDF", "version": "2024"},
    )
    assert meta["extra"]["source"] == {"url": D5_URL}


def test_tile_in_msl_is_its_one_format_without_a_size_notice(tmp_path, monkeypatch):
    """D6 in MSL: ESRI ASCII without ``format`` (the only one published), 80 MB under
    the size of a large file: no notice; MSL is EPSG:5714 with its note."""
    server = serve(monkeypatch, tile_server())

    report = download_sea(**MSL_TILE, root=tmp_path)

    (item,) = report.files
    assert (
        item.file.path == tmp_path / "sea" / "eu_bathymetry_msl_asc" / "tile" / "D6.zip"
    )
    assert report.notices == ()
    assert server.asked == [Asked("HEAD", D6_URL, None), Asked("GET", D6_URL, None)]
    meta = _meta(item.file.version_path)
    assert (meta["vertical_crs"], meta["request"]["format"]) == ("EPSG:5714", "ASC")
    assert meta["extra"]["vertical_reference"] == {
        "name": "MSL",
        "note": message("sea.reference_bathymetry_msl"),
    }


@pytest.mark.parametrize(
    ("body", "text"),
    [
        (
            zip_bytes(["D5_2024.tif"]),
            message(
                "sea.tile_member",
                url=D5_URL,
                extension=".nc",
                members="D5_2024.tif",
            ),
        ),
        (b"<html>maintenance</html>", message("sea.not_zip", url=D5_URL)),
    ],
    ids=["zip-of-another-format", "not-a-zip"],
)
def test_tile_answer_without_its_file_writes_nothing(tmp_path, monkeypatch, body, text):
    serve(monkeypatch, tile_server(members={D5_URL: body}))
    root = tmp_path / "store"

    with pytest.raises(DownloadError) as raised:
        download_sea(**LAT_TILE, root=root)

    assert str(raised.value) == text
    assert list(root.rglob("*")) == []


def test_check_of_a_tile_reads_its_size_and_a_failed_head_is_check_failed(
    tmp_path, monkeypatch
):
    """The plan names the URL whose bytes the file is, with the size of its ``HEAD``;
    a tile whose ``HEAD`` fails (C5 is not served: 404) is ``check_failed``."""
    server = serve(monkeypatch, tile_server())

    plan = check_sea(**LAT_TILE, root=tmp_path)
    failed = check_sea(**{**LAT_TILE, "tile": "C5"}, root=tmp_path)

    c5_url = D5_URL.replace("D5", "C5")
    (item,) = plan.items
    assert (item.status, item.fetch, item.fetch_reason) == (
        "missing",
        Fetch(D5_URL, D5_SIZE),
        None,
    )
    (broken,) = failed.items
    assert broken.status == "check_failed"
    assert broken.error is not None and c5_url in broken.error
    assert server.asked == [Asked("HEAD", D5_URL, None), Asked("HEAD", c5_url, None)]


# --- the coastline of a region ------------------------------------------------------


def test_registry_pins_the_coastline_zip_as_emodnet_serves_it():
    """The recorded directory of the 2022 ZIP, read as ``download_sea`` reads it: the
    length the registry pins and each level it pins once, stored, with its size and
    CRC."""
    session = recorded_coastline().session()

    entries, length = read_directory(session, COASTLINE_URL, timeout=1)

    (release,) = read_releases(COASTLINE_RELEASES)
    assert length == release.size
    for member in release.members:
        assert [
            (e.method, e.size, e.compressed_size, f"{e.crc32:08x}")
            for e in entries
            if e.name == member.path
        ] == [(zipfile.ZIP_STORED, member.size, member.size, member.crc32)]


def test_coastline_level_is_read_out_of_the_release_zip_by_ranges(
    tmp_path, monkeypatch
):
    """The directory, then the local header and the bytes of the member of MSL; its
    size announced in between; the archive stored as the member is, labelled by the
    day the release was published."""
    server = _coastline(monkeypatch)
    served = server.files[COASTLINE_URL][0]
    seen: list[tuple[str, int]] = []

    report = download_sea(
        **COAST,
        root=tmp_path,
        on_notice=lambda n: seen.append((n.code, len(server.asked))),
    )

    (item,) = report.files
    file = item.file
    archive = level_archive(MSL_MEMBER)
    assert (item.unit, file.status, file.label) == ("europe", "new", "2023-03-15")
    assert file.path == tmp_path / "sea" / "eu_coastline_msl" / "region" / "europe.zip"
    assert file.path.read_bytes() == archive
    assert server.asked == [
        TAIL,
        *(
            Asked("GET", COASTLINE_URL, span)
            for span in member_ranges(served, MSL_MEMBER)
        ),
    ]
    assert seen == [(DOWNLOAD_SIZE, 1)]
    assert [(n.level, n.message) for n in report.notices] == [
        (
            "warning",
            message(
                "sea.member_size",
                version="2022",
                vertical_crs="MSL",
                member=MSL_MEMBER,
                size_text=size_text(len(archive)),
                transfer=size_text(len(archive)),
                zip_size=size_text(len(served)),
                url=COASTLINE_URL,
            ),
        )
    ]
    meta = _meta(file.version_path)
    assert (meta["dataset"], meta["vertical_crs"], meta["request"]) == (
        "eu.emodnet.coastline",
        "EPSG:5714",
        {"region": "europe", "vertical_crs": "MSL", "version": "2022"},
    )
    assert meta["license"]["attribution"] == f"{COASTLINE_2022}\n{PRODUCT}"
    assert {
        k: meta["extra"][k] for k in ("source", "release", "vertical_reference")
    } == {
        "source": {
            "url": COASTLINE_URL,
            "member": MSL_MEMBER,
            "crc32": crc_of(archive),
            "read": "range",
        },
        "release": RELEASE_COAST,
        "vertical_reference": {
            "name": "MSL",
            "note": message("sea.reference_coastline_msl"),
        },
    }


def _layout(case: str) -> tuple[EmodnetServer, Any, str, str | None]:
    """The server, the release pinned (None: as registered), the error text and its
    member of a ZIP whose layout differs from the release Kartograf knows.

    The stand-in cases pin the length of the served ZIP (but for ``zip-length``), so
    the check of the case is the one that fails.
    """
    standard = coastline_zip()
    common: dict[str, Any] = {"version": "2022", "member": MSL_MEMBER}
    if case == "recorded-crc":  # EMODnet's directory with another CRC of MSL
        text = message(
            "sea.member_differs",
            **common,
            size=189202822,
            crc32="00000000",
            expected_size=189202822,
            expected_crc32="18d89959",
        )
        return (
            recorded_coastline(with_crc(COASTLINE_TAIL, MSL_MEMBER, 0)),
            None,
            text,
            MSL_MEMBER,
        )
    if case == "zip-length":
        served = coastline_zip(extra=("README.txt", b"EMODnet"))
        text = message(
            "sea.zip_length",
            version="2022",
            url=COASTLINE_URL,
            length=len(served),
            expected=len(standard),
        )
        return coastline_server(served), pinned_to(standard), text, None
    if case == "member-missing":  # renamed, same length
        renamed = MSL_MEMBER.replace("_MSL", "_MSX")
        served = coastline_zip(names={MSL_MEMBER: renamed})
        text = message("sea.member_missing", **common, count=0)
    elif case == "size-crc":
        other = b"another archive of the coastline"
        served = coastline_zip({MSL_MEMBER: other})
        archive = level_archive(MSL_MEMBER)
        text = message(
            "sea.member_differs",
            **common,
            size=len(other),
            crc32=crc_of(other),
            expected_size=len(archive),
            expected_crc32=crc_of(archive),
        )
    else:  # method: packed by bzip2
        served = coastline_zip(methods={MSL_MEMBER: zipfile.ZIP_BZIP2})
        text = message("sea.member_method", **common, method=zipfile.ZIP_BZIP2)
    return (
        coastline_server(served),
        pinned_to(standard, size=len(served)),
        text,
        MSL_MEMBER,
    )


@pytest.mark.parametrize(
    "case", ["recorded-crc", "zip-length", "member-missing", "size-crc", "method"]
)
def test_coastline_zip_of_another_layout_is_refused_and_nothing_is_written(
    tmp_path, monkeypatch, case
):
    """Any difference from the pins of the release: ``ReleaseLayoutError`` naming the
    release and the member, the DOI in its hint, after the directory alone."""
    server, release, text, member = _layout(case)
    if release is not None:
        use_coastline(monkeypatch, release)
    serve(monkeypatch, server)
    root = tmp_path / "store"

    with pytest.raises(ReleaseLayoutError) as raised:
        download_sea(**COAST, root=root)

    error = raised.value
    assert str(error) == text
    assert (error.version, error.record, error.url, error.member) == (
        "2022",
        RELEASE_COAST["record"],
        COASTLINE_URL,
        member,
    )
    assert (error.code, error.reason, error.exit_code) == (
        "data_error",
        "release_layout",
        7,
    )
    assert error.hint is not None
    assert "https://doi.org/10.12770/36821cff-56db-4e96-8426-ddfe68240c4b" in error.hint
    assert server.asked == [TAIL]
    assert list(root.rglob("*")) == []


def test_server_that_ignores_ranges_is_refused_without_reading_the_zip(
    tmp_path, monkeypatch
):
    """200 and the whole ZIP for the range of the directory: ``RANGE_UNSUPPORTED``
    at once, no byte of the answer read, nothing written."""
    server = _coastline(monkeypatch, ranges=False)
    root = tmp_path / "store"

    with pytest.raises(DownloadError) as raised:
        download_sea(**COAST, root=root)

    assert raised.value.reason == RANGE_UNSUPPORTED
    assert server.asked == [TAIL]
    assert server.bodies[0].taken == 0
    assert list(root.rglob("*")) == []


def test_check_of_a_coastline_asks_nothing(tmp_path, monkeypatch):
    """The member read out of the ZIP is built, not a URL; the release is the
    signal and its lines are those of the plan."""
    server = serve(monkeypatch, EmodnetServer())

    plan = check_sea(**COAST, root=tmp_path)

    (item,) = plan.items
    assert (item.status, item.available_label, item.available_signal) == (
        "missing",
        "2023-03-15",
        {"version": "2022", "doi": RELEASE_COAST["doi"]},
    )
    assert (item.fetch, item.fetch_reason) == (None, "built")
    assert item_lines(item) == (COASTLINE_2022, PRODUCT)
    assert server.asked == []


def test_refused_release_asks_nothing_and_writes_nothing(tmp_path, monkeypatch):
    server = serve(monkeypatch, EmodnetServer())
    root = tmp_path / "store"

    for call in (download_sea, check_sea):
        with pytest.raises(ValidationError) as raised:
            call(**COAST, root=root, version="2024")
        assert raised.value.option == "version"

    assert server.asked == []
    assert not root.exists()


# --- --check: the positions of the store ---------------------------------------------


def test_check_tells_missing_current_and_newer_without_a_request(tmp_path, monkeypatch):
    """``missing`` without a version, ``current`` with a version read from the
    requested release, ``newer`` when the registry adds DTM 2026 (the same slot);
    each position carries the lines of the release it names."""
    server = serve(monkeypatch, EmodnetServer(cutout_files()))
    before = check_sea(**CUTOUT, root=tmp_path)
    download_sea(**CUTOUT, root=tmp_path)
    server.asked.clear()

    after = check_sea(**CUTOUT, root=tmp_path)
    use_releases(monkeypatch, dtm=(*DTM_RELEASES, DTM_2026))
    newer = check_sea(**CUTOUT, root=tmp_path)
    pinned = check_sea(**CUTOUT, root=tmp_path, version="2024")

    plans = (before, after, newer, pinned)
    items = [plan.items[0] for plan in plans]
    assert [(i.status, i.local_label, i.available_label) for i in items] == [
        ("missing", None, "2024-12-31"),
        ("current", "2024-12-31", "2024-12-31"),
        ("newer", "2024-12-31", "2026-06-30"),
        ("current", "2024-12-31", "2024-12-31"),
    ]
    assert [i.available_signal for i in items[1:3]] == [
        {"version": "2024", "doi": RELEASE_DTM["doi"]},
        {"version": "2026", "doi": DTM_2026.doi},
    ]
    assert [item_lines(i) for i in items[1:3]] == [
        (DTM_2024, PRODUCT),
        (CITATION_2026, PRODUCT),
    ]
    assert {(i.segment, i.hierarchy, i.name) for i in items} == {
        ("sea/eu_bathymetry_lat_netcdf", "bbox", CUTOUT_NAME)
    }
    assert [[n.code for n in plan.notices] for plan in plans] == [[CUTOUT_SIZE]] * 4
    assert server.asked == []


# --- a plain write ------------------------------------------------------------------


def test_plain_write_writes_the_cutout_and_the_lines_of_its_release(
    tmp_path, monkeypatch
):
    serve(monkeypatch, EmodnetServer(cutout_files()))
    out = tmp_path / "out"

    plan = check_sea(**CUTOUT, output_dir=out)
    report = download_sea(**CUTOUT, output_dir=out)

    assert [(item.name, item.action) for item in plan.items] == [
        (CUTOUT_NAME, "write"),
        ("ATTRIBUTION.txt", "write"),
    ]
    assert report.ok
    assert [(item.unit, item.file.status) for item in report.files] == [
        (CUTOUT_UNIT, "written"),
        ("ATTRIBUTION.txt", "written"),
    ]
    assert sorted(path.name for path in out.iterdir()) == sorted(
        [CUTOUT_NAME, "ATTRIBUTION.txt"]
    )
    assert (out / CUTOUT_NAME).read_bytes() == CUTOUT_NC
    assert (out / "ATTRIBUTION.txt").read_text("utf-8") == f"{DTM_2024}\n{PRODUCT}\n"


def test_plain_write_of_the_coastline_beside_a_cutout_merges_its_citation(
    tmp_path, monkeypatch
):
    """``ATTRIBUTION.txt`` keeps the lines of the DTM, gains the citation of the
    coastline and holds EMODnet's acknowledgement once."""
    serve(monkeypatch, EmodnetServer(cutout_files()))
    out = tmp_path / "out"
    download_sea(**CUTOUT, output_dir=out)
    _coastline(monkeypatch)

    plan = check_sea(**COAST, output_dir=out)
    report = download_sea(**COAST, output_dir=out)

    assert [(item.name, item.action) for item in plan.items] == [
        ("europe.zip", "write"),
        ("ATTRIBUTION.txt", "replace"),
    ]
    assert [(item.unit, item.file.status) for item in report.files] == [
        ("europe", "written"),
        ("ATTRIBUTION.txt", "replaced"),
    ]
    assert (out / "europe.zip").read_bytes() == level_archive(MSL_MEMBER)
    assert (out / "ATTRIBUTION.txt").read_text("utf-8") == (
        f"{DTM_2024}\n{PRODUCT}\n{COASTLINE_2022}\n"
    )


# --- the stored file and its command ------------------------------------------------


def test_store_entries_name_the_unit_of_each_file(tmp_path, monkeypatch):
    """The cells of a cutout, the tile and the region (``request.region``)."""
    serve(monkeypatch, EmodnetServer(cutout_files()))
    download_sea(**CUTOUT, root=tmp_path)
    serve(monkeypatch, tile_server())
    download_sea(**MSL_TILE, root=tmp_path)
    _coastline(monkeypatch)
    download_sea(**COAST, root=tmp_path)

    units = {
        (entry.segment, entry.name): entry.sidecar.unit
        for entry in iter_store(tmp_path)
        if entry.kind == "version" and entry.sidecar is not None
    }

    assert units == {
        ("sea/eu_bathymetry_lat_netcdf", CUTOUT_NAME): CUTOUT_UNIT,
        ("sea/eu_bathymetry_msl_asc", "D6.zip"): "D6",
        ("sea/eu_coastline_msl", "europe.zip"): "europe",
    }


def _served(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> tuple[EmodnetServer, dict[str, Any]]:
    """The server and the choice of a cutout, a tile or a level of the coastline."""
    if kind == "cutout":
        return serve(monkeypatch, EmodnetServer(cutout_files())), CUTOUT
    if kind == "tile":
        return serve(monkeypatch, tile_server()), LAT_TILE
    return _coastline(monkeypatch), COAST


@pytest.mark.parametrize(
    ("kind", "line"),
    [
        (
            "cutout",
            (
                "kartograf sea download --product bathymetry "
                "--bbox 12.7,55.55,12.704166666666667,55.553125 --bbox-crs EPSG:4326 "
                "--vertical-crs LAT --format NETCDF --version 2024"
            ),
        ),
        (
            "tile",
            (
                "kartograf sea download --product bathymetry --tile D5 "
                "--vertical-crs LAT --format NETCDF --version 2024"
            ),
        ),
        (
            "coastline",
            (
                "kartograf sea download --product coastline --region europe "
                "--vertical-crs MSL --version 2022"
            ),
        ),
    ],
)
def test_command_for_a_stored_file_selects_it_again(tmp_path, monkeypatch, kind, line):
    """The command of the sidecar is its whole selection with the release; it parses
    back to the same call, passes the checks of the command and, run, is the stored
    version without a request (the edges of the cells select those cells)."""
    server, choice = _served(monkeypatch, kind)
    stored = download_sea(**choice, root=tmp_path).files[0].file
    server.asked.clear()

    call = command_for_file(read_sidecar(stored.path))
    validate_command(call.command, call.options, root=tmp_path)
    again = run_command(call.command, call.options, root=tmp_path)

    assert format_command(call.command, call.options) == line
    assert parse_command(line) == call
    assert [(i.file.status, i.file.version_path) for i in again.result.files] == [
        ("local", stored.version_path)
    ]
    assert server.asked == []
