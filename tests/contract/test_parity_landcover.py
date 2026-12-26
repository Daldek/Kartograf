"""CLI = API parity (Z7, spec 6) for ``landcover download``, ``soil download``
and ``soil hsg``: same store bytes, statuses, plan and notices, frozen clock.

Scenarios: BDOT10k ``teryt``, BDOT10k area of several powiats (one failing),
BDOT10k archive ``--year``, CORINE CLMS and WMS preview, SoilGrids, ZABAGED
area (recorded CUZK REST answers), HSG ``bbox``, ``geometry`` and ``--depth-rule``,
``--check --plan`` + ``--upgrade --plan``.
"""

from unittest.mock import patch

import pytest

from kartograf import calculate_hsg, check_soil, download_landcover, download_soil
from kartograf.cli.download_cmd import read_plan_file
from kartograf.core.bbox import BBox
from kartograf.envelope import exit_code_of
from kartograf.exceptions import UnsupportedError, ValidationError
from kartograf.landcover.manager import LandCoverManager
from kartograf.notices import Notice
from kartograf.providers.corine import CorineProvider
from kartograf.providers.pl.bdot10k import Bdot10kProvider
from kartograf.providers.soilgrids import SoilGridsProvider
from tests.conftest import FakeCorine, FakeSoilGrids, tiny_geotiff, write_gpkg_layers
from tests.integration.test_collections_cz import AREA as ZABAGED_AREA
from tests.integration.test_collections_cz import serve_zabaged
from tests.integration.test_hsg import RasterSoilGrids
from tests.integration.test_landcover_output_params import FakePackages
from tests.support.errors import error_line
from tests.support.fake_packages import FakePackageSession, package_route
from tests.support.parity import assert_notices_printed, assert_same_store, run_both

BBOX = BBox(770000, 509000, 772000, 511000, "EPSG:2180")
BBOX_ARG = "770000,509000,772000,511000"
CLAY = {"property": "clay", "depth": "0-5cm", "stat": "mean"}
CLAY_ARGS = ["--property", "clay", "--depth", "0-5cm", "--stat", "mean"]
# ZABAGED of Cesky Tesin, 500 x 500 m (tests/fixtures/cz/feature_bbox/README.md):
# layers 93 (2 lines), 132 (no features) and 138 (3 polygons, pages of 2)
ZABAGED_ARGS = ["--bbox=-451000,-1112000,-450500,-1111500", "--crs", "EPSG:5514"]

pytestmark = pytest.mark.usefixtures("frozen_clock", "_no_package_sizes")


@pytest.fixture
def _no_package_sizes(monkeypatch):
    """The volume check of a BDOT10k area asks the size of every package (HEAD):
    not known here (the transfers are faked)."""
    monkeypatch.setattr(
        "kartograf.download.collections._head_length", lambda session, url: None
    )


def _same(run, notices: tuple[Notice, ...], ok: bool) -> None:
    assert_same_store(run.cli_store, run.api_store)
    assert run.cli_code == exit_code_of(run.api_result)
    assert ok == run.api_result.ok
    assert_notices_printed(run.cli_stderr, notices)


def _providers(**by_name):
    """``LandCoverManager`` by name -> a fresh no-network provider."""
    return patch.object(
        LandCoverManager,
        "_get_provider_by_name",
        staticmethod(lambda name, cache=None: by_name[name]()),
    )


def _bdot(teryts, packages):
    return (
        patch.object(Bdot10kProvider, "download_package", side_effect=packages),
        patch.object(Bdot10kProvider, "teryts_for_area", return_value=list(teryts)),
    )


# The CLI command of each landcover source (ADR-039: SoilGrids in ``soil``).
_COMMAND = {
    "bdot10k": ["landcover", "download", "--product", "bdot10k"],
    "corine": ["landcover", "download", "--product", "corine"],
    "zabaged": ["landcover", "download", "--product", "zabaged"],
    "soilgrids": ["soil", "download"],
}


def _landcover(tmp_path, source, cli_args, **api_kwargs):
    return run_both(
        [*_COMMAND[source], *cli_args],
        lambda out: (
            download_soil(root=out, **api_kwargs)
            if source == "soilgrids"
            else download_landcover(product=source, root=out, **api_kwargs)
        ),
        tmp_path,
    )


def test_bdot_teryt(tmp_path):
    download, teryts = _bdot(["1465"], FakePackages())
    with download, teryts:
        run = _landcover(tmp_path, "bdot10k", ["--teryt", "1465"], teryt="1465")
    _same(run, run.api_result.notices, run.api_result.ok)
    assert [r.file.status for r in run.api_result.files] == ["new"]


def test_bdot_area_of_powiats_one_failing(tmp_path):
    download, teryts = _bdot(["0208", "0224", "0261"], FakePackages(fail={"0224"}))
    with download, teryts:
        run = _landcover(
            tmp_path,
            "bdot10k",
            [
                "--bbox",
                BBOX_ARG,
                "--crs",
                "EPSG:2180",
                "--layers",
                "SWRS,PTWP",
                "--keep-raw",
            ],
            bbox=BBOX,
            layers=("SWRS", "PTWP"),
            keep_raw=True,
        )
    result = run.api_result
    _same(run, result.notices, result.ok)
    assert not result.ok and [f.unit for f in result.failed] == ["0224"]
    assert f"Error: 0224: {result.failed[0].error}" in run.cli_stderr


def test_bdot_whole_country_one_failing(tmp_path, monkeypatch):
    """Every county of PRG, its size announced; the failed one makes it partial."""
    monkeypatch.setattr(
        "kartograf.download.collections._head_length", lambda session, url: 1000
    )
    download, teryts = _bdot(["0208", "0224", "0261"], FakePackages(fail={"0224"}))
    with download, teryts:
        run = _landcover(tmp_path, "bdot10k", ["--whole-country"], whole_country=True)
    result = run.api_result
    _same(run, result.notices, result.ok)
    assert run.cli_code == 10 and [f.unit for f in result.failed] == ["0224"]
    assert "whole_country_size" in {n.code for n in result.notices}


@pytest.mark.parametrize(
    ("source", "options"),
    [("corine", {}), ("soilgrids", CLAY)],
)
def test_whole_country_refusal_matches_cli_and_api(tmp_path, source, options):
    flags = CLAY_ARGS if options else []
    run = _landcover(
        tmp_path, source, ["--whole-country", *flags], whole_country=True, **options
    )
    assert run.cli_code == 15 and isinstance(run.api_error, UnsupportedError)
    assert run.cli_text == f"{error_line(run.api_error)}\n"
    assert not run.cli_store.exists() and not run.api_store.exists()


def test_bdot_year_archive(tmp_path):
    """The archive package of the powiat 1:1, labelled by its year."""
    url, response = package_route("bdot10k_2024_shp_1261")
    session = FakePackageSession({url: response})
    with _providers(bdot10k=lambda: Bdot10kProvider(session=session)):
        run = _landcover(
            tmp_path,
            "bdot10k",
            ["--teryt", "1261", "--year", "2024", "--format", "SHP"],
            teryt="1261",
            year=2024,
            format="SHP",
        )
    _same(run, run.api_result.notices, run.api_result.ok)
    assert [(r.file.status, r.file.label) for r in run.api_result.files] == [
        ("new", "2024")
    ]


def _clms_tiff(bbox, out, year, timeout):
    target = out.with_suffix(".tif")
    target.write_bytes(tiny_geotiff(-128, 3))
    return target


@pytest.mark.parametrize("clms", [True, False], ids=["clms", "preview"])
def test_corine(tmp_path, clms):
    with (
        _providers(
            corine=lambda: CorineProvider(session=FakeCorine(), use_proxy=False)
        ),
        patch.object(CorineProvider, "has_clms_token", new=True),
        patch.object(CorineProvider, "_download_via_clms", side_effect=_clms_tiff),
    ):
        run = _landcover(
            tmp_path,
            "corine",
            ["--sheet", "M-33-036-A", "--year", "2018"]
            + ([] if clms else ["--format", "PNG"]),
            sheet="M-33-036-A",
            year=2018,
            **({} if clms else {"format": "PNG"}),
        )
    _same(run, run.api_result.notices, run.api_result.ok)
    assert bool(run.api_result.notices) is not clms


def test_soilgrids(tmp_path):
    with _providers(soilgrids=lambda: SoilGridsProvider(session=FakeSoilGrids())):
        run = _landcover(
            tmp_path,
            "soilgrids",
            ["--bbox", BBOX_ARG, "--crs", "EPSG:2180", *CLAY_ARGS],
            bbox=BBOX,
            **CLAY,
        )
    _same(run, run.api_result.notices, run.api_result.ok)


def test_soilgrids_local_version_asks_no_edition(tmp_path):
    """CLI = API: a local version is used without the edition lookup (ADR-036
    erratum 3) - an unavailable edition gives no warning in either."""
    edition = ["2.0"]
    with _providers(
        soilgrids=lambda: SoilGridsProvider(session=FakeSoilGrids(edition[0]))
    ):
        _landcover(
            tmp_path,
            "soilgrids",
            ["--bbox", BBOX_ARG, "--crs", "EPSG:2180", *CLAY_ARGS],
            bbox=BBOX,
            **CLAY,
        )
        edition[0] = 404
        run = _landcover(
            tmp_path,
            "soilgrids",
            ["--bbox", BBOX_ARG, "--crs", "EPSG:2180", *CLAY_ARGS],
            bbox=BBOX,
            **CLAY,
        )
    _same(run, run.api_result.notices, run.api_result.ok)
    assert run.api_result.notices == ()
    assert "Warning:" not in run.cli_stderr
    assert "(bez sprawdzania; --check)" in run.cli_stdout


def test_zabaged_area(tmp_path, monkeypatch):
    """One GeoPackage of the area, same bytes and sidecar via CLI and API."""
    serve_zabaged(monkeypatch)
    run = _landcover(tmp_path, "zabaged", ZABAGED_ARGS, bbox=ZABAGED_AREA)
    _same(run, run.api_result.notices, run.api_result.ok)
    assert [r.file.status for r in run.api_result.files] == ["new"]


@pytest.mark.parametrize(
    ("source", "flags", "options"),
    [
        ("corine", [], {}),
        (
            "soilgrids",
            ["--depth", "0-5cm", "--stat", "mean"],
            {"depth": "0-5cm", "stat": "mean"},
        ),
        (
            "corine",
            ["--year", "2018", "--layers", "PTWP"],
            {"year": 2018, "layers": ("PTWP",)},
        ),
        (
            "corine",
            ["--year", "2018", "--format", "SHP"],
            {"year": 2018, "format": "SHP"},
        ),
        (
            "corine",
            ["--year", "2018", "--format", "GPKG"],
            {"year": 2018, "format": "GPKG"},
        ),
        ("bdot10k", ["--year", "2018"], {"year": 2018}),  # archive needs GML/SHP
        ("zabaged", ["--year", "2018"], {"year": 2018}),  # BDOT10k/CORINE option
        (  # an area of ZABAGED is always in the CRS of the service
            "zabaged",
            ["--horizontal-crs", "EPSG:3045"],
            {"horizontal_crs": "EPSG:3045"},
        ),
        (
            "bdot10k",
            ["--year", "2018", "--format", "GPKG"],
            {"year": 2018, "format": "GPKG"},
        ),
        ("bdot10k", ["--format", "GML"], {"format": "GML"}),  # GML only with --year
    ],
)
def test_invalid_landcover_options_match_cli_and_api(tmp_path, source, flags, options):
    run = _landcover(
        tmp_path,
        source,
        ["--bbox", BBOX_ARG, "--crs", "EPSG:2180", *flags],
        bbox=BBOX,
        **options,
    )
    assert run.cli_code == 2 and isinstance(run.api_error, ValidationError)
    assert run.cli_text == f"{error_line(run.api_error)}\n"
    assert not run.cli_store.exists() and not run.api_store.exists()


def _hsg(tmp_path, cli_args, **api_kwargs):
    with _providers(soilgrids=RasterSoilGrids):
        return run_both(
            ["soil", "hsg", "--depth", "0-5cm", "-q", *cli_args],
            lambda out: calculate_hsg(root=out, depth="0-5cm", **api_kwargs),
            tmp_path,
        )


def test_hsg_bbox(tmp_path):
    run = _hsg(tmp_path, ["--bbox", BBOX_ARG, "--crs", "EPSG:2180"], bbox=BBOX)
    _same(run, run.api_result.notices, run.api_result.ok)
    assert run.api_result.files[0].file.status == "new"


def test_hsg_geometry(tmp_path):
    gpkg = write_gpkg_layers(tmp_path / "area.gpkg", ["zlewnia", "inna"])
    with patch("kartograf.core.geometry.get_overall_bbox", return_value=BBOX):
        run = _hsg(tmp_path, ["--geometry", str(gpkg)], geometry=gpkg)
    _same(run, run.api_result.notices, run.api_result.ok)
    assert run.api_result.notices  # GEOMETRY_LAYER_DEFAULT on both sides


def test_hsg_depth_rule(tmp_path):
    with _providers(soilgrids=RasterSoilGrids):
        run = run_both(
            ["soil", "hsg", "--depth-rule", "least-permeable", "-q"]
            + ["--bbox", BBOX_ARG, "--crs", "EPSG:2180"],
            lambda out: calculate_hsg(
                root=out, depth_rule="least-permeable", bbox=BBOX
            ),
            tmp_path,
        )
    _same(run, run.api_result.notices, run.api_result.ok)
    assert run.api_result.files[0].file.path.parent.parent.name == (
        "global_soilgrids_0-100cm_least-permeable_mean"
    )


def test_check_plan_upgrade(tmp_path):
    """``--check --json`` = ``check``; ``--upgrade --plan`` =
    ``download(update="upgrade", plan=...)`` - same plan and store."""
    plan_file = tmp_path / "plan.json"
    soil = _providers(soilgrids=lambda: SoilGridsProvider(session=FakeSoilGrids()))
    args = ["--bbox", BBOX_ARG, "--crs", "EPSG:2180", *CLAY_ARGS]
    with soil:
        checked = run_both(
            ["soil", "download", *args, "--check", "--json"],
            lambda out: check_soil(root=out, bbox=BBOX, **CLAY),
            tmp_path,
        )
        api_plan = checked.api_result
        plan_file.write_text(checked.cli_stdout, encoding="utf-8")
        cli_plan = read_plan_file(str(plan_file))
        assert cli_plan.items == api_plan.items
        upgraded = run_both(
            ["soil", "download", *args, "--upgrade", "--plan", str(plan_file)],
            lambda out: download_soil(
                root=out, bbox=BBOX, upgrade=True, plan=api_plan, **CLAY
            ),
            tmp_path,
        )
    _same(upgraded, upgraded.api_result.notices, upgraded.api_result.ok)
