"""CLI = API parity (ADR-037) for ``boundaries``, ``cadastre``, ``models3d``
and ``hydro download``: the same request through ``kartograf.cli.main`` and
through ``download_collection``/``check_collection`` gives the same store
(bytes of files and sidecars), statuses, plan, data notices and errors -
frozen clock.

Scenarios: PRG objects of an area (``--level``), PRG national file (size
notice), RUIAN objects of an area (CZ), HY-NET national file (HEAD and GET),
the GeoPackage of a PGW area (``--layers``) with the archive it is read from,
the files of a CAMELS-PL release (``--version``, range requests),
EGiB export of a powiat, 3D models of a powiat, 3D models of an area with a
powiat without a package, ``--check --plan`` + ``--upgrade --plan``,
input errors. BDOT10k ``--year`` and ZABAGED:
``tests/contract/test_parity_landcover.py``.
"""

import json
from pathlib import Path

import pytest

from kartograf.cli.download_cmd import read_plan_file
from kartograf.core.bbox import BBox
from kartograf.download import collections as col
from kartograf.download.collections import check_collection, download_collection
from kartograf.envelope import exit_code_of
from kartograf.exceptions import ValidationError
from kartograf.messages import localize
from kartograf.notices import (
    AREA_OMITTED,
    DOWNLOAD_SIZE,
    UNIT_LIST,
    WHOLE_COUNTRY_SIZE,
)
from kartograf.testing import PGW_AREA, build_pgw_archive
from tests.integration.test_collections_cz import NATIONAL, FakeCuzk, _page_size
from tests.integration.test_collections_products import (
    TWO_POWIATS,
    _prg_route,
    serve_prg_obreby,
)
from tests.support.camels import fixture_params, use_params, zenodo
from tests.support.errors import error_line
from tests.support.fake_packages import (
    FakePackageSession,
    package_route,
    recorded_head,
    zip_bytes,
)
from tests.support.parity import assert_notices_printed, assert_same_store, run_both
from tests.unit.test_feature_bbox import PRG_BBOX

pytestmark = pytest.mark.usefixtures("frozen_clock")

LOD2 = "https://opendata.geoportal.gov.pl/InneDane/Budynki3D/LOD2/{teryt}_gml.zip"


def _serve(monkeypatch, *routes) -> FakePackageSession:
    session = FakePackageSession(dict(routes))
    monkeypatch.setattr(col, "_session", lambda: session)
    return session


def _same(run, *, statuses: list[str]) -> None:
    report = run.api_result
    assert_same_store(run.cli_store, run.api_store)
    assert run.cli_code == exit_code_of(report)
    assert_notices_printed(run.cli_stderr, report.notices)
    assert [item.file.status for item in report.files] == statuses


def test_prg_area_level(tmp_path, monkeypatch):
    serve_prg_obreby(monkeypatch)
    run = run_both(
        [
            "boundaries",
            "download",
            "--product",
            "admin",
            "--country",
            "pl",
            "--level",
            "obreb",
            "--bbox",
            "566000,244000,566400,244400",
            "--crs",
            "EPSG:2180",
        ],
        lambda out: download_collection(
            product="admin", root=out, country="pl", level="obreb", bbox=PRG_BBOX
        ),
        tmp_path,
    )
    _same(run, statuses=["new"])


def test_prg_whole_country_reports_size(tmp_path, monkeypatch):
    url, response = package_route("prg_country")
    session = _serve(monkeypatch, (url, response))
    session.heads[url] = recorded_head("prg_country")[1]
    run = run_both(
        [
            "boundaries",
            "download",
            "--product",
            "admin",
            "--country",
            "pl",
            "--whole-country",
        ],
        lambda out: download_collection(
            product="admin", root=out, country="pl", whole_country=True
        ),
        tmp_path,
    )
    _same(run, statuses=["new"])
    assert [n.code for n in run.api_result.notices] == [WHOLE_COUNTRY_SIZE]


def test_ruian_area_level(tmp_path, monkeypatch):
    """RUIAN obce of a CZ area (recorded layer 12, pages of 2)."""
    _page_size(monkeypatch, "cz.cuzk.ruian", 2)
    monkeypatch.setattr(col, "_session", lambda: FakeCuzk())
    run = run_both(
        [
            "boundaries",
            "download",
            "--product",
            "admin",
            "--country",
            "cz",
            "--level",
            "obec",
            "--bbox=-455000,-1115000,-450000,-1110000",
            "--crs",
            "EPSG:5514",
        ],
        lambda out: download_collection(
            product="admin",
            root=out,
            country="cz",
            level="obec",
            bbox=BBox(-455000, -1115000, -450000, -1110000, "EPSG:5514"),
        ),
        tmp_path,
    )
    _same(run, statuses=["new"])


def test_hynet_whole_country_reports_size(tmp_path, monkeypatch):
    """The national HY-NET file: its size from ``HEAD`` (recorded headers,
    tests/fixtures/cz/unit_package) before the ``GET`` of a small ZIP with
    the real member names."""
    entry = NATIONAL["hynet_country"]
    url, head = entry["url"], entry["headers"]
    body = zip_bytes(entry["members"])
    session = _serve(
        monkeypatch, (url, (200, {**head, "Content-Length": str(len(body))}, body))
    )
    session.heads[url] = head
    run = run_both(
        [
            "hydro",
            "download",
            "--product",
            "network",
            "--country",
            "cz",
            "--whole-country",
        ],
        lambda out: download_collection(
            product="network", root=out, country="cz", whole_country=True
        ),
        tmp_path,
    )
    _same(run, statuses=["new"])
    assert [n.code for n in run.api_result.notices] == [WHOLE_COUNTRY_SIZE]
    assert "194208037 B" in run.api_result.notices[0].message
    assert session.calls == [("HEAD", url), ("GET", url)] * 2


def test_pgw_area_layers_with_its_archive(tmp_path, monkeypatch):
    """The GeoPackage of a PGW area with ``--layers``, after the national archive
    it is read from is downloaded into the store (the recorded ``HEAD``, the
    fixture archive as the body); the CLI prints both files."""
    recorded = json.loads(
        (Path(__file__).parents[1] / "fixtures/pl/pgw/archive.json").read_text("utf-8")
    )
    url, head = recorded["url"], recorded["head"]["headers"]
    body = build_pgw_archive(tmp_path / "source" / "pl.zip").read_bytes()
    session = _serve(
        monkeypatch, (url, (200, {**head, "Content-Length": str(len(body))}, body))
    )
    session.heads[url] = head
    run = run_both(
        [
            "hydro",
            "download",
            "--product",
            "pgw",
            "--country",
            "pl",
            "--bbox",
            "380000,540000,390000,550000",
            "--crs",
            "EPSG:2180",
            "--layers",
            "PGW_WP",
        ],
        lambda out: download_collection(
            product="pgw", root=out, country="pl", bbox=PGW_AREA, layers=["PGW_WP"]
        ),
        tmp_path,
    )
    _same(run, statuses=["new"])
    assert [n.code for n in run.api_result.notices] == [AREA_OMITTED, DOWNLOAD_SIZE]
    assert "hydro/pl_pgw_gdb/country/pl.zip: nowa wersja 2023-09-15_" in (
        run.cli_stdout
    )
    assert (
        "hydro/pl_pgw_pgw-wp/bbox/380000_540000_390000_550000.gpkg: nowa wersja "
        "2023-09-15_" in run.cli_stdout
    )
    assert session.calls == [("HEAD", url), ("GET", url)] * 2


def test_camels_release_files(tmp_path, monkeypatch):
    """The two GeoPackages of CAMELS-PL 2.0.0 (``--release``) read by range requests
    out of the fixture ZIP, the registry re-pinned to its bytes; the concept DOI
    answers as recorded (tests/fixtures/pl/camels)."""
    params = fixture_params()
    use_params(monkeypatch, params)
    session = zenodo(params).session()
    monkeypatch.setattr(col, "_session", lambda: session)
    run = run_both(
        [
            "hydro",
            "download",
            "--product",
            "camels",
            "--country",
            "pl",
            "--whole-country",
            "--release",
            "2.0.0",
        ],
        lambda out: download_collection(
            product="camels",
            root=out,
            country="pl",
            whole_country=True,
            release="2.0.0",
        ),
        tmp_path,
    )
    _same(run, statuses=["new", "new"])
    assert [n.code for n in run.api_result.notices] == [WHOLE_COUNTRY_SIZE]
    assert "hydro/pl_camels/country/pl_catchments.gpkg: nowa wersja 2026-10-07_" in (
        run.cli_stdout
    )


def test_egib_teryt_export(tmp_path, monkeypatch):
    _serve(monkeypatch, package_route("egib_1261", content=b"SQLite format 3\x00"))
    run = run_both(
        ["cadastre", "download", "--product", "map", "--teryt", "1261"],
        lambda out: download_collection(product="map", root=out, teryt="1261"),
        tmp_path,
    )
    _same(run, statuses=["new"])


def test_buildings_teryt(tmp_path, monkeypatch):
    _serve(monkeypatch, package_route("buildings_lod1_2024_1261"))
    run = run_both(
        [
            "models3d",
            "download",
            "--product",
            "buildings",
            "--teryt",
            "1261",
            "--lod",
            "1",
            "--year",
            "2024",
        ],
        lambda out: download_collection(
            product="buildings", root=out, teryt="1261", lod=1, year=2024
        ),
        tmp_path,
    )
    _same(run, statuses=["new"])


def test_buildings_area_with_missing_powiat(tmp_path, monkeypatch):
    _, built = package_route("buildings_lod2_2017_1261")
    _, missing = package_route("buildings_lod2_2017_3262_missing")
    _serve(
        monkeypatch,
        _prg_route(),
        (LOD2.format(teryt="0208"), built),
        (LOD2.format(teryt="0224"), missing),
    )
    run = run_both(
        [
            "models3d",
            "download",
            "--product",
            "buildings",
            "--lod",
            "2",
            "--country",
            "pl",
            "--bbox",
            "340000,290000,350000,300000",
            "--crs",
            "EPSG:2180",
        ],
        lambda out: download_collection(
            product="buildings", root=out, lod=2, country="pl", bbox=TWO_POWIATS
        ),
        tmp_path,
    )
    _same(run, statuses=["new"])
    assert [n.code for n in run.api_result.notices] == [UNIT_LIST]
    assert [f.unit for f in run.api_result.failed] == ["0224"]
    polish = localize(run.api_result.failed[0].error, "pl")
    assert f"Error: 0224: {polish}\n" in run.cli_stderr


def test_check_plan_upgrade(tmp_path, monkeypatch):
    _serve(monkeypatch, package_route("buildings_lod1_2024_1261"))
    choice = {"product": "buildings", "teryt": "1261", "lod": 1, "year": 2024}
    argv = [
        "models3d",
        "download",
        "--product",
        "buildings",
        "--teryt",
        "1261",
        "--lod",
        "1",
        "--year",
        "2024",
    ]
    plan_file = tmp_path / "plan.json"
    checked = run_both(
        [*argv, "--check", "--json"],
        lambda out: check_collection(root=out, **choice),
        tmp_path,
    )
    assert checked.cli_code == 0
    plan_file.write_text(checked.cli_stdout, encoding="utf-8")
    cli_plan = read_plan_file(str(plan_file))
    api_plan = checked.api_result
    assert cli_plan.items == api_plan.items
    upgraded = run_both(
        [*argv, "--upgrade", "--plan", str(plan_file)],
        lambda out: download_collection(
            root=out, **choice, upgrade=True, plan=api_plan
        ),
        tmp_path,
    )
    _same(upgraded, statuses=["new"])


@pytest.mark.parametrize(
    ("argv", "kwargs"),
    [
        (  # PRG publishes voivodeship packages, not powiat ones
            ["boundaries", "download", "--product", "admin", "--teryt", "1261"],
            {"product": "admin", "teryt": "1261"},
        ),
        (  # LoD1 has several releases: --year required
            [
                "models3d",
                "download",
                "--product",
                "buildings",
                "--teryt",
                "1261",
                "--lod",
                "1",
            ],
            {"product": "buildings", "teryt": "1261", "lod": 1},
        ),
        (  # an area needs --country
            [
                "cadastre",
                "download",
                "--product",
                "map",
                "--bbox",
                "1,2,3,4",
                "--crs",
                "EPSG:2180",
            ],
            {"product": "map", "bbox": BBox(1, 2, 3, 4, "EPSG:2180")},
        ),
        (  # a level of an area is required for PRG
            [
                "boundaries",
                "download",
                "--product",
                "admin",
                "--country",
                "pl",
                "--bbox",
                "566000,244000,566400,244400",
                "--crs",
                "EPSG:2180",
            ],
            {"product": "admin", "country": "pl", "bbox": PRG_BBOX},
        ),
    ],
)
def test_input_errors_same_type_and_text(tmp_path, monkeypatch, argv, kwargs):
    session = _serve(monkeypatch)
    run = run_both(argv, lambda out: download_collection(root=out, **kwargs), tmp_path)
    assert isinstance(run.api_error, ValidationError)
    assert run.cli_code == 2
    assert run.cli_text == f"{error_line(run.api_error)}\n"
    assert session.calls == []
    assert not run.cli_store.exists() and not run.api_store.exists()
