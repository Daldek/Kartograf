"""The ``--json`` mode of the CLI: the envelope of stdout and the exit code of a
result (spec 7.1, AGI-3.2).

The data commands print the envelope ``kartograf-result/1`` of the document of the
library call, byte for byte (``run_both`` runs the CLI and the call with two stores;
the stores aside, the two documents are the same text), and nothing else: no
progress bar, no status line, no notice line - the notices are in the document.
Every other command of the CLI prints the envelope of the document of its library
function, too (the last part). An error writes nothing to stdout.
"""

import contextlib
import io
import json
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import uvicorn

from kartograf import (
    calculate_hsg,
    check_availability,
    check_data,
    clear_cache,
    command_schema,
    describe_sheet,
    download_collection,
    download_data,
    download_landcover,
    download_soil,
    get_cache_info,
    get_cache_path,
    get_config,
    list_layers,
    list_sources,
)
from kartograf._errors import OUTCOMES
from kartograf.cache.defaults import default_cache_path
from kartograf.cache.metadata import MetadataCache
from kartograf.catalog.commands import declared
from kartograf.cli import main
from kartograf.cli._json import emit_error, emit_result
from kartograf.core.bbox import BBox
from kartograf.download.data import DataReport, UnitFailure
from kartograf.download.plan import PlanItem, UpdatePlan, new_plan
from kartograf.envelope import wrap
from kartograf.error_report import error_report
from kartograf.exceptions import DownloadError, ValidationError
from kartograf.interrupt import Terminated
from kartograf.providers.pl.gugik_laz import SupersededLazTile
from kartograf.providers.soilgrids import SoilGridsProvider
from kartograf.serialization import SCHEMAS
from kartograf.source_info import SOURCE_GROUPS
from kartograf.testing import PL_SEGMENT, build_fixture_store
from tests.conftest import FakeSoilGrids, RecordedIndex
from tests.contract.test_parity import (
    PL_SHEET_ARGS,
    PL_SHEET_KW,
    AnySheetProvider,
    G,
    _bbox_arg,
    _inner,
    _pl_store,
)
from tests.contract.test_parity_collections import _serve
from tests.contract.test_parity_landcover import (
    BBOX,
    BBOX_ARG,
    CLAY,
    CLAY_ARGS,
    _bdot,
    _providers,
)
from tests.integration.test_cli_update_modes import LAZ_SHEET, LazCliProvider
from tests.integration.test_cuzk_laz import CIESZYN, CuzkSession
from tests.integration.test_hsg import RasterSoilGrids
from tests.integration.test_landcover_output_params import FakePackages
from tests.integration.test_laz_download import _selection, _tile
from tests.integration.test_manager_campaigns import C14, FakeCampaignProvider
from tests.support.errors import json_line
from tests.support.fake_packages import package_route
from tests.support.parity import run_both

SHEET = "N-34-130-D-d-2-4"
STORE = "<store>"
ELEVATION = [
    "elevation",
    "download",
    "--product",
    "nmt",
    "--sheet",
    G,
    *PL_SHEET_ARGS,
]
# the keyword arguments of ``download_data``/``check_data`` for the sheet of ELEVATION
PL_KW: dict[str, Any] = dict(PL_SHEET_KW)
NMT_SHEET: dict[str, Any] = {"product": "nmt", "sheet": G, **PL_KW}


def _position(status: str) -> PlanItem:
    return PlanItem(
        "pl_sheet",
        "nmt",
        "1992",
        SHEET,
        SHEET,
        None,
        None,
        None,
        None,
        status,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    ("statuses", "code"),
    [
        (["current"], 0),
        (["missing"], 0),
        (["current", "missing"], 0),
        (["check_failed"], 11),
        (["current", "check_failed"], 10),
    ],
)
def test_emit_result_prints_the_envelope_and_returns_the_code_of_its_status(
    capsys, tmp_path, statuses, code
):
    plan = new_plan(tmp_path, [_position(status) for status in statuses])
    envelope = wrap("elevation download", plan, check=True)

    assert emit_result("elevation download", plan, check=True) == code
    assert capsys.readouterr().out == json_line(envelope)
    assert json.loads(envelope.to_json())["result"] == plan.to_dict()


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ValidationError("zle dane"), 2),
        (DownloadError("siec"), 5),
        (KeyboardInterrupt(), 130),
        (Terminated(), 143),
    ],
)
def test_emit_error_writes_the_document_as_the_last_line_of_stderr(capsys, error, code):
    report = error_report(error)

    assert emit_error(report) == code == report.exit_code
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == report.to_json(indent=None) + "\n"


# -- the data commands: the document of the library call ---------------------


def _without_store(text: str, store: Path) -> str:
    """``text`` with the store directory (as given and resolved) replaced."""
    for form in {store.as_posix(), store.resolve().as_posix()}:
        text = text.replace(form, STORE)
    return text


def _same_document(run, schema: str, command: str, *, check: bool = False) -> dict:
    """The CLI wrote the envelope of the API call - the stores aside, the same
    text -, nothing on stderr, and the exit code of its status. The result is the
    domain document of the envelope."""
    envelope = wrap(command, run.api_result, check=check)
    cli = _without_store(run.cli_stdout, run.cli_store)
    api = _without_store(json_line(envelope), run.api_store)

    assert run.cli_stderr == ""
    assert cli == api
    assert run.cli_code == envelope.exit_code
    document = json.loads(run.cli_stdout)
    assert document["schema"] == "kartograf-result/1"
    assert (document["command"], document["check"]) == (command, check)
    assert document["result"]["schema"] == schema
    return document["result"]


@pytest.mark.usefixtures("frozen_clock")
def test_json_pl_sheet(tmp_path):
    with _pl_store(FakeCampaignProvider(C14)):
        run = run_both(
            [*ELEVATION, "--json"],
            lambda out: download_data(root=out, **NMT_SHEET),
            tmp_path,
        )

    document = _same_document(run, "kartograf-download/1", "elevation download")
    assert [f["unit"] for f in document["files"]] == [G]
    assert document["ok"] is True


@pytest.mark.usefixtures("frozen_clock")
def test_json_pl_area(tmp_path):
    bbox = _inner(G)
    with _pl_store(AnySheetProvider(C14)):
        run = run_both(
            [
                "elevation",
                "download",
                "--product",
                "nmt",
                _bbox_arg(bbox),
                "--crs",
                "EPSG:2180",
                "--country",
                "pl",
                "--sheet-system",
                "1992",
                *PL_SHEET_ARGS,
                "--json",
            ],
            lambda out: download_data(
                product="nmt",
                root=out,
                bbox=bbox,
                country="pl",
                sheet_system="1992",
                **PL_KW,
            ),
            tmp_path,
        )

    document = _same_document(run, "kartograf-download/1", "elevation download")
    assert [f["unit"] for f in document["files"]] == [G]
    # the header of the sheet list is a notice of the document, not a line of stdout
    assert "sheet_list" in {notice["code"] for notice in document["notices"]}


@pytest.mark.usefixtures("frozen_clock")
def test_json_collection(tmp_path, monkeypatch):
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
            "--json",
        ],
        lambda out: download_collection(
            product="buildings", root=out, teryt="1261", lod=1, year=2024
        ),
        tmp_path,
    )

    document = _same_document(run, "kartograf-download/1", "models3d download")
    assert len(document["files"]) == 1


@pytest.mark.usefixtures("frozen_clock")
def test_json_landcover(tmp_path):
    download, teryts = _bdot(["1465"], FakePackages())
    with download, teryts:
        run = run_both(
            [
                "landcover",
                "download",
                "--product",
                "bdot10k",
                "--teryt",
                "1465",
                "--json",
            ],
            lambda out: download_landcover(product="bdot10k", root=out, teryt="1465"),
            tmp_path,
        )

    document = _same_document(run, "kartograf-download/1", "landcover download")
    assert len(document["files"]) == 1


@pytest.mark.usefixtures("frozen_clock")
def test_json_soil(tmp_path):
    with _providers(soilgrids=lambda: SoilGridsProvider(session=FakeSoilGrids())):
        run = run_both(
            [
                "soil",
                "download",
                "--bbox",
                BBOX_ARG,
                "--crs",
                "EPSG:2180",
                *CLAY_ARGS,
                "--json",
            ],
            lambda out: download_soil(root=out, bbox=BBOX, **CLAY),
            tmp_path,
        )

    document = _same_document(run, "kartograf-download/1", "soil download")
    assert len(document["files"]) == 1


@pytest.mark.usefixtures("frozen_clock")
def test_json_hsg_with_summary(tmp_path):
    """``--summary`` puts the statistics of the HSG raster into the document
    (``calculate_hsg(summary=True)``): the text of the CLI has them too, from
    the same report."""
    with _providers(soilgrids=RasterSoilGrids):
        run = run_both(
            [
                "soil",
                "hsg",
                "--depth",
                "0-5cm",
                "--bbox",
                BBOX_ARG,
                "--crs",
                "EPSG:2180",
                "--summary",
                "--json",
            ],
            lambda out: calculate_hsg(root=out, depth="0-5cm", bbox=BBOX, summary=True),
            tmp_path,
        )

    document = _same_document(run, "kartograf-download/1", "soil hsg")
    assert set(document["summary"]) >= {"A", "B", "nodata"}
    assert document["summary"] == run.api_result.summary
    assert len(document["files"]) == 1
    assert len(document["inputs"]) == 3  # clay, sand, silt


@pytest.mark.usefixtures("frozen_clock")
def test_json_check_plan(tmp_path):
    """``--check`` is the plan document."""
    with _pl_store(FakeCampaignProvider(C14)):
        run = run_both(
            [*ELEVATION, "--check", "--json"],
            lambda out: check_data(root=out, **NMT_SHEET),
            tmp_path,
        )

    document = _same_document(run, "kartograf-plan/1", "elevation download", check=True)
    assert document["items"] and document["ok"] is True
    assert isinstance(run.api_result, UpdatePlan)


def test_a_check_with_a_plan_file_still_writes_it_and_warns(tmp_path, capsys):
    """The old form, for the time of the old names: a check writes nothing now."""
    plan_file = tmp_path / "plan.json"
    with _pl_store(FakeCampaignProvider(C14)):
        argv = [*ELEVATION, "--root", str(tmp_path / "s"), "--check", "--json"]
        assert main([*argv, "--plan", str(plan_file)]) == 0

    envelope = json.loads(capsys.readouterr().out)
    assert json.loads(plan_file.read_text(encoding="utf-8")) == envelope["result"]
    (notice,) = envelope["notices"]
    assert notice["code"] == "deprecated" and "--check --json" in notice["message"]


@pytest.mark.usefixtures("frozen_clock")
def test_json_plan_file_feeds_the_upgrade(tmp_path):
    """What ``--check --json`` printed is the plan of ``--upgrade --plan``, which
    prints the document of ``download_data(upgrade=True)`` (AGI-3.7)."""
    plan_file = tmp_path / "plan.json"
    with _pl_store(FakeCampaignProvider(C14)):
        checked = run_both(
            [*ELEVATION, "--check", "--json"],
            lambda out: check_data(root=out, **NMT_SHEET),
            tmp_path,
        )
        plan_file.write_text(checked.cli_stdout, encoding="utf-8")
        upgraded = run_both(
            [*ELEVATION, "--upgrade", "--plan", str(plan_file), "--json"],
            lambda out: download_data(
                root=out,
                upgrade=True,
                plan=checked.api_result,  # type: ignore[arg-type]
                **NMT_SHEET,
            ),
            tmp_path,
        )

    document = _same_document(upgraded, "kartograf-download/1", "elevation download")
    assert [f["status"] for f in document["files"]] == ["new"]


@pytest.mark.usefixtures("frozen_clock")
def test_json_laz_superseded_tile_without_geometry(tmp_path):
    """A tile the WFS gave no geometry for has an extent of NaN in memory; the
    document has ``null`` there (NaN is no JSON value) and parses strictly."""

    class Provider(LazCliProvider):
        def select_tiles(self, bbox, **kwargs):
            nan = float("nan")
            selected = _tile(LAZ_SHEET, crs="PL-1992")
            unknown = replace(
                selected,
                sheet="N-34-130-D-d-2-3",
                min_x=nan,
                min_y=nan,
                max_x=nan,
                max_y=nan,
                footprint=None,
            )
            older = replace(selected, year=2019)
            return _selection(
                selected, superseded=[SupersededLazTile(older, (selected, unknown))]
            )

    with patch(
        "kartograf.providers.pl.gugik_laz.GugikLazProvider",
        side_effect=lambda **_kw: Provider(),
    ):
        run = run_both(
            [
                "elevation",
                "download",
                "--product",
                "laz",
                "--sheet",
                LAZ_SHEET,
                "--vertical-crs",
                "EVRF2007",
                "--json",
            ],
            lambda out: download_data(
                product="laz",
                root=out,
                sheet=LAZ_SHEET,
                vertical_crs="EVRF2007",
            ),
            tmp_path,
        )

    def refuse(constant: str):
        raise AssertionError(f"{constant} is no JSON")

    envelope = json.loads(run.cli_stdout, parse_constant=refuse)
    _same_document(run, "kartograf-download/1", "elevation download")
    (entry,) = envelope["result"]["superseded"]
    unknown = entry["covered_by"][1]
    assert [unknown[key] for key in ("min_x", "min_y", "max_x", "max_y")] == [None] * 4
    assert unknown["footprint"] is None


@pytest.mark.usefixtures("frozen_clock")
def test_json_mode_has_no_progress_and_no_notice_lines(tmp_path):
    """A request that makes notices and a bar: stdout is the document alone
    (``json.loads`` of all of it), stderr is empty, the notices - the header of
    the sheet list included - are in the document."""
    parent = G.rsplit("-", 1)[0]  # 1:25000 -> 4 sheets, data only for G
    with _pl_store(FakeCampaignProvider(C14)):
        run = run_both(
            [
                "elevation",
                "download",
                "--product",
                "nmt",
                "--sheet",
                parent,
                *PL_SHEET_ARGS,
                "--json",
            ],
            lambda out: download_data(product="nmt", root=out, sheet=parent, **PL_KW),
            tmp_path,
        )

    document = _same_document(run, "kartograf-download/1", "elevation download")
    assert "no_coverage_some" in {notice["code"] for notice in document["notices"]}


FAILED = DataReport(
    files=(),
    failed=(UnitFailure(G, "PL", "brak odpowiedzi źródła", "download"),),
    stale=(),
    superseded=(),
    notices=(),
    ok=False,
)


def _with_report(report: DataReport, capsys, tmp_path, *flags: str):
    with patch("kartograf.cli.download_cmd.download_data", return_value=report):
        code = main([*ELEVATION, "--root", str(tmp_path), *flags])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_json_ok_false_is_a_result_with_the_exit_code_of_its_status(capsys, tmp_path):
    """A failure of every unit is a result, not an error: the envelope with the
    status ``failed`` - the failed unit in it, no ``Error:`` line, no error
    document - and code 11."""
    code, out, err = _with_report(FAILED, capsys, tmp_path, "--json")

    assert code == 11
    assert out == json_line(wrap("elevation download", FAILED))
    assert err == ""
    envelope = json.loads(out)
    assert envelope["status"] == "failed"
    assert envelope["result"]["failed"][0]["error"] == "brak odpowiedzi źródła"
    assert envelope["items"] == [
        {
            "id": G,
            "status": "failed",
            "code": "source_unavailable",
            "message": "brak odpowiedzi źródła",
        }
    ]


def test_quiet_with_json_is_allowed_and_has_no_effect(capsys, tmp_path):
    plain = _with_report(FAILED, capsys, tmp_path, "--json")
    quiet = _with_report(FAILED, capsys, tmp_path, "--json", "-q")

    assert quiet == plain


# -- elevation availability --------------------------------------------------


def _availability(argv: list[str], session, tmp_path, monkeypatch):
    """``elevation availability argv --json --force`` through the CLI; the
    session of the indexes stands in for the network."""
    monkeypatch.chdir(tmp_path)
    stdout, stderr = io.StringIO(), io.StringIO()
    with (
        patch("kartograf.transport.http.make_gugik_session", return_value=session),
        contextlib.redirect_stdout(stdout),
        contextlib.redirect_stderr(stderr),
    ):
        code = main(["elevation", "availability", *argv, "--json", "--force"])
    return code, stdout.getvalue(), stderr.getvalue()


@pytest.mark.usefixtures("frozen_clock")
def test_json_availability_bytes_equal_to_json(tmp_path, monkeypatch):
    """The report of Pomorze (the coast): the text of ``check_availability(...)
    .to_json(indent=None)``, and nothing on stderr."""
    areas = {
        f"nmt_{vcrs}": [f"area_nmt_{vcrs}_pomorze.xml.gz"]
        for vcrs in ("evrf2007", "kron86")
    }
    argv = [
        "--product",
        "nmt",
        "--country",
        "pl",
        "--bbox",
        "339000,744800,343000,747000",
        "--crs",
        "EPSG:2180",
    ]
    code, out, err = _availability(
        argv, RecordedIndex(areas, coast=True), tmp_path, monkeypatch
    )
    with patch(
        "kartograf.transport.http.make_gugik_session",
        return_value=RecordedIndex(areas, coast=True),
    ):
        report = check_availability(
            product="nmt",
            country="pl",
            bbox=BBox(339000, 744800, 343000, 747000, "EPSG:2180"),
            force=True,
        )

    assert code == 0 and err == ""
    assert out == json_line(wrap("elevation availability", report))


@pytest.mark.usefixtures("frozen_clock")
def test_json_availability_cz_has_its_notices_in_the_document(tmp_path, monkeypatch):
    """The recorded CUZK index and ``HEAD`` answers of the Cieszyn border area:
    the report has notices, they are in the document and not on stderr."""
    argv = [
        "--product",
        "nmpt",
        "--country",
        "cz",
        "--bbox=-447000,-1114000,-446000,-1113000",
        "--crs",
        "EPSG:5514",
    ]
    code, out, err = _availability(argv, CuzkSession(), tmp_path, monkeypatch)
    with patch(
        "kartograf.transport.http.make_gugik_session", return_value=CuzkSession()
    ):
        report = check_availability(
            product="nmpt", country="cz", bbox=CIESZYN, force=True
        )

    assert code == 0 and report.combinations and report.notices
    assert err == ""
    assert out == json_line(wrap("elevation availability", report))
    assert json.loads(out)["result"]["notices"] == json.loads(out)["notices"] != []


# -- the query and management commands: the document of the library function -


# A line of a data command, which the Kartograf script of ``script generate`` runs.
SCRIPTED_LINE = (
    "elevation download --product nmt --sheet N-34-130-D-d-2-4 --resolution 1m"
    " --vertical-crs EVRF2007 -o ./dem"
)


def released(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run as a released version, whose tag the Kartograf script of ``script
    generate`` pins (a checkout has neither tag nor commit: ``development_version``)."""
    monkeypatch.setattr("kartograf.__version__", "0.9.0")


def _offline_lines(base: Path) -> dict[str, list[str]]:
    """The command line of every leaf command that runs offline, by command id
    (the store commands read ``base/store``; ``store init`` makes ``base/marked``;
    ``script generate`` needs a released version, `released`)."""
    store = base / "store"
    return {
        **{f"{group} list-sources": [group, "list-sources"] for group in SOURCE_GROUPS},
        "landcover list-layers": ["landcover", "list-layers", "--product", "corine"],
        "soil list-layers": ["soil", "list-layers"],
        "sheet parse": [
            "sheet",
            "parse",
            "--sheet",
            "N-34-130-D",
            "--hierarchy",
            "--children",
        ],
        "sheet find": [
            *(
                "sheet",
                "find",
                "--bbox",
                "565000,242000,566000,243000",
                "--crs",
                "EPSG:2180",
            ),
            *("--scale", "1:10000", "--sheet-system", "1992"),
        ],
        "store overview": ["store", "overview", "--root", str(store)],
        "store list": [
            *("store", "list", "--root", str(store)),
            *("--segment", PL_SEGMENT, "--limit", "3"),
        ],
        "store sidecar": [
            *("store", "sidecar", "--data-file"),
            str(next(store.rglob("*.asc"), store / "none.asc")),
        ],
        "store init": ["store", "init", "--root", str(base / "marked")],
        "commands list": ["commands", "list"],
        "commands schema": ["commands", "schema", "--command", "sheet parse"],
        "commands guide": ["commands", "guide", "--format", "llms"],
        "commands parse": ["commands", "parse", "--line", SCRIPTED_LINE],
        "commands format": [
            *("commands", "format", "--command", "sheet parse"),
            *("--options", '{"sheet": "N-34-130-D", "hierarchy": true}'),
        ],
        "cache stats": ["cache", "stats"],
        "cache path": ["cache", "path"],
        "cache clear": ["cache", "clear", "--yes"],
        "config show": ["config", "show"],
        "script generate": [
            *("script", "generate", "--shell", "bash", "--command", SCRIPTED_LINE)
        ],
    }


OFFLINE = sorted(_offline_lines(Path(".")))


@pytest.mark.parametrize("command", OFFLINE)
def test_query_and_management_commands_print_one_document(
    command, tmp_path, monkeypatch, capsys
):
    """``--json``: all of stdout is one envelope whose result has the schema of the
    command, stderr is empty, the exit code is that of its status."""
    monkeypatch.chdir(tmp_path)
    released(monkeypatch)
    build_fixture_store(tmp_path / "store")  # what the store commands read
    argv = _offline_lines(tmp_path)[command]
    declaration = next(c for c in declared().commands if c.id == command)
    code = main([*argv, "--json"])
    captured = capsys.readouterr()

    envelope = json.loads(captured.out)
    assert captured.err == ""
    assert envelope["schema"] == "kartograf-result/1"
    assert (envelope["command"], envelope["check"]) == (command, False)
    assert envelope["result"]["schema"] in SCHEMAS
    assert envelope["result"]["schema"] == declaration.result_schema
    assert code == OUTCOMES[envelope["status"]]
    assert (code == 0) == envelope["result"].get("ok", True)


# The commands that serve until Ctrl+C or SIGTERM: their test stops them at once.
SERVING = {"gui serve"}


def test_every_cli_command_has_a_json_test():
    """A command added to the catalog is a data command (the parity tests above),
    ``elevation availability``, one of ``OFFLINE`` or one of ``SERVING``."""
    leaves = {c.id for c in declared().commands}
    data = {c.id for c in declared().commands if c.kind == "data"}
    data.add("elevation availability")

    assert set(OFFLINE) | data | SERVING == leaves
    assert not set(OFFLINE) & data
    assert not (set(OFFLINE) | data) & SERVING


def test_gui_serve_prints_one_envelope_after_the_stop(capsys, monkeypatch):
    """``--json``: once the server stops (uvicorn's ``Server.run`` returns at once),
    all of stdout is one envelope of ``kartograf-gui/1`` with the address served;
    stderr carries the lifecycle records."""
    served = []

    def run(self, sockets=None):
        served.append(sockets[0].getsockname()[1])

    monkeypatch.setattr(uvicorn.Server, "run", run)

    code = main(["gui", "serve", "--port", "0", "--no-browser", "--json"])
    captured = capsys.readouterr()

    envelope = json.loads(captured.out)
    (port,) = served
    result = envelope["result"]
    assert code == 0
    assert (envelope["command"], envelope["status"]) == ("gui serve", "ok")
    assert (result["schema"], result["url"]) == (
        "kartograf-gui/1",
        f"http://127.0.0.1:{port}/",
    )
    assert result["started_at"] <= result["stopped_at"]
    assert [json.loads(line)["event"] for line in captured.err.splitlines()] == [
        "start",
        "stop",
    ]


@pytest.mark.parametrize(
    ("command", "argv", "document"),
    [
        (
            "sheet parse",
            [
                "sheet",
                "parse",
                "--sheet",
                "N-34-130-D",
                "--hierarchy",
                "--descendants",
                "1:25000",
            ],
            lambda: describe_sheet("N-34-130-D", hierarchy=True, descendants="1:25000"),
        ),
        (
            "sheet parse",
            ["sheet", "parse", "--sheet", "CTES96"],
            lambda: describe_sheet("CTES96"),
        ),
        (
            "elevation list-sources",
            ["elevation", "list-sources"],
            lambda: list_sources(group="elevation"),
        ),
        (
            "geodesy list-sources",
            ["geodesy", "list-sources"],
            lambda: list_sources(group="geodesy"),
        ),
        (
            "landcover list-layers",
            ["landcover", "list-layers", "--product", "bdoo"],
            lambda: list_layers(group="landcover", product="bdoo"),
        ),
        (
            "soil list-layers",
            ["soil", "list-layers"],
            lambda: list_layers(group="soil"),
        ),
        ("config show", ["config", "show"], get_config),
        (
            "commands schema",
            ["commands", "schema", "--command", "elevation download", "--form"],
            lambda: command_schema("elevation download", form=True),
        ),
    ],
    ids=[
        "parse-pl",
        "parse-cz",
        "elevation",
        "geodesy",
        "bdoo-layers",
        "soil-layers",
        "config",
        "schema-form",
    ],
)
def test_json_is_the_envelope_of_the_document_of_the_library_function(
    command, argv, document, capsys
):
    assert main([*argv, "--json"]) == 0

    assert capsys.readouterr().out == json_line(wrap(command, document()))


def test_parse_prints_no_text_before_an_error(capsys):
    """The code is described before anything is printed: a scale that does not
    exist is the error alone (stdout is what a script can use or nothing)."""
    assert main(["sheet", "parse", "--sheet", SHEET, "--descendants", "1:77"]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("Error: ")


def test_cache_documents(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    cache = MetadataCache(db_path=default_cache_path())
    cache.set_record("nmt", "1m", "EVRF2007", "A", {"source": {"url": "https://x/a"}})
    cache.close()

    assert main(["cache", "stats", "--json"]) == 0
    stats = capsys.readouterr().out
    assert main(["cache", "path", "--json"]) == 0
    path = capsys.readouterr().out
    info = get_cache_info()
    assert stats == json_line(wrap("cache stats", info))
    assert path == json_line(wrap("cache path", get_cache_path()))
    assert json.loads(stats)["result"]["entries"]["records"] == 1
    # the path says where the cache is and does not count what is in it
    assert json.loads(path)["result"]["action"] == "path"
    assert json.loads(path)["result"]["entries"] is None

    assert main(["cache", "clear", "--yes", "--json"]) == 0
    cleared = json.loads(capsys.readouterr().out)["result"]
    assert cleared["action"] == "clear" and cleared["cleared"] is True
    assert cleared["removed_unreadable"] is False
    assert get_cache_info().entries.records == 0  # type: ignore[union-attr]
    assert clear_cache().cleared is True


def test_cache_path_is_given_when_the_database_cannot_be_read(
    tmp_path, monkeypatch, capsys
):
    """``cache path`` does not open the database: the path of a cache that cannot
    be read is what is needed to repair it, in the text and in the document."""
    monkeypatch.chdir(tmp_path)
    db = default_cache_path()
    db.parent.mkdir(parents=True)
    db.write_bytes(b"to nie jest baza SQLite\n" * 200)

    assert main(["cache", "stats", "--json"]) == 8
    captured = capsys.readouterr()
    assert captured.out == ""
    document = json.loads(captured.err.splitlines()[-1])
    assert (document["code"], document["details"]["reason"]) == (
        "store_unavailable",
        "cache",
    )
    assert main(["cache", "path", "--json"]) == 0
    document = json.loads(capsys.readouterr().out)["result"]
    assert (document["path"], document["exists"]) == (db.as_posix(), True)
    assert document["size_bytes"] == db.stat().st_size
    assert main(["cache", "path"]) == 0
    assert capsys.readouterr().out == f"{db}\n"
