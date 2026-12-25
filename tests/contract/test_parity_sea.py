"""CLI = API parity (ADR-037) for ``sea download``: the same request through
``kartograf.cli.main`` and through ``download_sea``/``check_sea`` gives the same store
(bytes of files and sidecars), statuses, plan, data notices and errors - frozen clock.

EMODnet answers as recorded on 2026-12-10 (``tests/fixtures/sea``, served by
``tests.support.sea.EmodnetServer``). Scenarios: a cutout of an area (its size
notice), a published tile (the size of its ``HEAD``), a level of the coastline read by
ranges out of the stand-in ZIP of the release, ``--check --plan`` + ``--upgrade
--plan``, input errors.
"""

import pytest

from kartograf.cli.download_cmd import read_plan_file
from kartograf.download.sea import check_sea, download_sea
from kartograf.envelope import exit_code_of
from kartograf.exceptions import ValidationError
from kartograf.notices import CUTOUT_SIZE, DOWNLOAD_SIZE
from tests.support.errors import error_line
from tests.support.parity import assert_notices_printed, assert_same_store, run_both
from tests.support.sea import (
    CUTOUT_BBOX,
    EmodnetServer,
    coastline_server,
    coastline_zip,
    cutout_files,
    pinned_to,
    serve,
    tile_server,
    use_coastline,
)

pytestmark = pytest.mark.usefixtures("frozen_clock")

SEA = ["sea", "download"]
CUTOUT_ARGV = [
    *SEA,
    "--product",
    "bathymetry",
    "--bbox",
    "12.7001,55.5501,12.7039,55.5529",
    "--crs",
    "EPSG:4326",
    "--vertical-crs",
    "LAT",
]
CUTOUT = {"product": "bathymetry", "bbox": CUTOUT_BBOX, "vertical_crs": "LAT"}


def _same(run, *, statuses: list[str]) -> None:
    report = run.api_result
    assert_same_store(run.cli_store, run.api_store)
    assert run.cli_code == exit_code_of(report)
    assert_notices_printed(run.cli_stderr, report.notices)
    assert [item.file.status for item in report.files] == statuses


def test_cutout_of_an_area(tmp_path, monkeypatch):
    serve(monkeypatch, EmodnetServer(cutout_files()))

    run = run_both(CUTOUT_ARGV, lambda out: download_sea(root=out, **CUTOUT), tmp_path)

    _same(run, statuses=["new"])
    assert [n.code for n in run.api_result.notices] == [CUTOUT_SIZE]
    assert (
        "sea/eu_bathymetry_lat_netcdf/bbox/12.7_55.55_12.70416667_55.553125.nc: "
        "nowa wersja 2024-12-31_"
    ) in run.cli_stdout


def test_tile_reports_the_size_of_its_head(tmp_path, monkeypatch):
    serve(monkeypatch, tile_server())

    run = run_both(
        [
            *SEA,
            "--product",
            "bathymetry",
            "--tile",
            "D5",
            "--vertical-crs",
            "LAT",
            "--format",
            "NETCDF",
        ],
        lambda out: download_sea(
            root=out,
            product="bathymetry",
            tile="D5",
            vertical_crs="LAT",
            format="NETCDF",
        ),
        tmp_path,
    )

    _same(run, statuses=["new"])
    assert [n.code for n in run.api_result.notices] == [DOWNLOAD_SIZE]


def test_coastline_level_read_by_ranges(tmp_path, monkeypatch):
    served = coastline_zip()
    use_coastline(monkeypatch, pinned_to(served))
    serve(monkeypatch, coastline_server(served))

    run = run_both(
        [*SEA, "--product", "coastline", "--region", "europe", "--vertical-crs", "MSL"],
        lambda out: download_sea(
            root=out, product="coastline", region="europe", vertical_crs="MSL"
        ),
        tmp_path,
    )

    _same(run, statuses=["new"])
    assert [n.code for n in run.api_result.notices] == [DOWNLOAD_SIZE]
    assert "sea/eu_coastline_msl/region/europe.zip: nowa wersja 2023-03-15_" in (
        run.cli_stdout
    )


def test_check_plan_upgrade(tmp_path, monkeypatch):
    serve(monkeypatch, EmodnetServer(cutout_files()))
    plan_file = tmp_path / "plan.json"

    checked = run_both(
        [*CUTOUT_ARGV, "--check", "--json"],
        lambda out: check_sea(root=out, **CUTOUT),
        tmp_path,
    )
    plan_file.write_text(checked.cli_stdout, encoding="utf-8")
    cli_plan = read_plan_file(str(plan_file))
    api_plan = checked.api_result
    upgraded = run_both(
        [*CUTOUT_ARGV, "--upgrade", "--plan", str(plan_file)],
        lambda out: download_sea(root=out, **CUTOUT, upgrade=True, plan=api_plan),
        tmp_path,
    )

    assert checked.cli_code == 0
    assert cli_plan.items == api_plan.items
    _same(upgraded, statuses=["new"])


@pytest.mark.parametrize(
    ("argv", "kwargs"),
    [
        (  # a cutout of an area is LAT
            [*CUTOUT_ARGV[:-1], "MSL"],
            {**CUTOUT, "vertical_crs": "MSL"},
        ),
        (  # a tile in LAT is published in three formats: --format required
            [*SEA, "--product", "bathymetry", "--tile", "D5", "--vertical-crs", "LAT"],
            {"product": "bathymetry", "tile": "D5", "vertical_crs": "LAT"},
        ),
        (  # the coastline 2024 is refused with its reason
            [
                *SEA,
                "--product",
                "coastline",
                "--region",
                "europe",
                "--vertical-crs",
                "MSL",
                "--release",
                "2024",
            ],
            {
                "product": "coastline",
                "region": "europe",
                "vertical_crs": "MSL",
                "release": "2024",
            },
        ),
    ],
    ids=["cutout-in-msl", "lat-tile-without-format", "coastline-2024"],
)
def test_input_errors_same_type_and_text(tmp_path, monkeypatch, argv, kwargs):
    server = serve(monkeypatch, EmodnetServer())

    run = run_both(argv, lambda out: download_sea(root=out, **kwargs), tmp_path)

    assert isinstance(run.api_error, ValidationError)
    assert run.cli_code == 2
    assert run.cli_text == f"{error_line(run.api_error)}\n"
    assert server.asked == []
    assert not run.cli_store.exists() and not run.api_store.exists()
