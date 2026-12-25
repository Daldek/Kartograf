"""The command line keeps the convention of the ecosystem (AGI-3, ADR-072, ADR-073).

The first test runs the program itself through Nogat's module; the next ones are the
behaviour the module does not see. The rest is the old names in their time (AGI-3.20):
an old name does what the new one does and warns with ``deprecated``, in the envelope,
in ``--help`` and on stderr of a failed run; lists and schemas show the new names only.
That part goes with ``kartograf.renames``.
"""

import json
import logging
import re
import sys
from pathlib import Path

import pytest

import kartograf
from kartograf.catalog.commands import declared_commands
from kartograf.cli.commands import main
from kartograf.commands import (
    parse_command,
    read_command_line,
    run_command,
    write_command_line,
)
from kartograf.exceptions import UsageError, ValidationError
from kartograf.renames import (
    OLD_COMMANDS,
    REMOVED_IN,
    old_names_of,
    renamed_line,
    renamed_options,
)
from scripts import nogat_cli
from scripts.nogat_cli import CHECKS, OldName, Program, problems

_native_placeless = nogat_cli._placeless
ROOT = Path(__file__).resolve().parents[2]
BOX = "565000,242000,569000,246000"
NMT = "elevation download --product nmt --sheet N-34-130-D-d-2-4"
FIND = f"sheet find --bbox {BOX} --scale 1:10000 --sheet-system 1992"

_FIND = tuple(FIND.split())
_MARKER = {
    "schema": "kartograf-store/1",
    "tool": "kartograf",
    "created_at": "2026-01-01T00:00:00+00:00",
    "producer_version": "0.1.0",
}
PROGRAM = Program(
    tool="kartograf",
    argv=(sys.executable, "-m", "kartograf"),
    call=(*_FIND, "--crs", "EPSG:2180"),
    single=("--scale", "1:10000"),
    missing_file=(
        "sheet",
        "find",
        "--geometry",
        "none.gpkg",
        "--scale",
        "1:10000",
        "--sheet-system",
        "1992",
    ),
    write=("store", "init", "--root", "new"),
    files={"kartograf-store.json": json.dumps(_MARKER)},
    old_names=(
        OldName((*_FIND, "--bbox-crs", "EPSG:2180"), "--bbox-crs", "--crs"),
        OldName(
            (
                "store",
                "entries",
                "--root=.",
                "--segment=nmt/x",
                "--limit=1",
            ),
            "store entries",
            "store list",
        ),
    ),
    waits={"box": f"--bbox without --crs warns and is EPSG:2180 until {REMOVED_IN}"},
)


def _placeless(text: str, scratch: Path) -> str:
    """Take the run's own directory out of a text, also as the documents write it.

    Nogat's module knows a path in the form of the system only; a document has it with
    ``/``, so on Windows the results of two runs differed by their directories.
    """
    for path in {scratch, scratch.resolve()}:
        text = text.replace(path.as_posix(), "<scratch>")
    return _native_placeless(text, scratch)


@pytest.fixture(autouse=True)
def _results_without_a_place(monkeypatch):
    monkeypatch.setattr(nogat_cli, "_placeless", _placeless)


@pytest.mark.parametrize("check", CHECKS)
def test_the_program_keeps_the_convention(check):
    if check in PROGRAM.waits:
        pytest.skip(PROGRAM.waits[check])
    assert problems(PROGRAM, check) == []


@pytest.mark.parametrize(
    "line",
    [
        "--json {}",
        "--lang en --json {}",
        "{} --json",
        "sheet --json find --bbox {box} --crs EPSG:2180 --scale 1:10000 "
        "--sheet-system 1992",
    ],
)
def test_a_general_flag_stands_before_and_after_the_command(line, capsys):
    argv = line.format(f"{FIND} --crs EPSG:2180", box=BOX).split()

    assert main(argv) == 0
    assert json.loads(capsys.readouterr().out)["result"]["count"] == 6


def test_the_help_stands_before_a_flag_the_program_does_not_have(capsys):
    """The value of that flag is no command: ``--root data`` asks for no ``data``."""
    with pytest.raises(SystemExit) as stop:
        main(["--help", "--root", "data"])

    assert stop.value.code == 0 and "kartograf" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("line", "reason", "flag"),
    [
        (f"{FIND} --scale 1:5000", "repeated_option", "--scale"),
        (f"{FIND} --min-year 2018", "unknown_option", "--min-year"),
        ("elevation downlod --product nmt", "unknown_command", None),
        ("elevation download --product nmt --workers two", "wrong_type", "--workers"),
        ("elevation download --product nmt --workers 0", "out_of_range", "--workers"),
        ("elevation download --product dem", "not_allowed", "--product"),
        (f"{NMT} --check --force --upgrade", "exclusive_options", "--upgrade"),
        (f"{FIND} --verbose --quiet", "exclusive_options", "--verbose"),
        (f"{FIND} --years 2018 --years 2019", "unknown_option", "--years"),
        ("elevation list-sources --years 2018", "unknown_option", "--years"),
        ("store sidecar", "missing_option", None),
        ("sheet parse", "missing_option", None),
    ],
)
def test_a_wrong_line_names_its_reason_and_the_flag_as_typed(
    line, reason, flag, capsys
):
    assert main([*line.split(), "--json"]) == 2
    out, err = capsys.readouterr()

    details = json.loads(err.splitlines()[-1])["details"]
    assert (details["reason"], details.get("flag")) == (reason, flag)
    assert out == ""


def test_a_flag_has_its_opposite_and_the_last_one_counts():
    command = "elevation download --product nmt --sheet N-34-130-D-d-2-4"

    assert parse_command(f"{command} --cutout").options["cutout"] is True
    assert not parse_command(f"{command} --cutout --no-cutout").options.get("cutout")


def test_a_log_level_lets_the_records_of_the_library_through(monkeypatch, capsys):
    def run(*flags):
        main([*f"{FIND} --crs EPSG:2180 --json".split(), *flags])
        logging.getLogger("kartograf.probe").info("a record")
        return capsys.readouterr().err

    assert run() == ""
    assert run("--verbose").endswith("Info: a record\n")
    monkeypatch.setenv("NOGAT_LOG_LEVEL", "INFO")
    assert run() == "Info: a record\n"
    assert run("--quiet") == ""


def test_the_cache_is_deleted_only_when_the_person_agrees(monkeypatch, capsys):
    kinds = []
    monkeypatch.setattr(
        "kartograf.cli.cache_cmd.clear_cache",
        lambda: kinds.append("cleared") or kartograf.get_cache_info(),
    )

    assert main(["cache", "clear", "--json"]) == 2
    details = json.loads(capsys.readouterr().err)["details"]
    assert (details["option"], details["reason"]) == ("yes", "missing_option")
    assert main(["cache", "clear", "--check", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["check"] is True
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    assert main(["cache", "clear"]) == 0
    assert kinds == []

    def end_of_input(prompt):
        raise EOFError

    monkeypatch.setattr("builtins.input", end_of_input)
    assert main(["cache", "clear"]) == 0
    assert kinds == []
    monkeypatch.setattr("builtins.input", lambda prompt: "t")
    assert main(["cache", "clear"]) == 0
    assert main(["cache", "clear", "--yes"]) == 0
    assert kinds == ["cleared", "cleared"]


def test_the_sheet_code_without_its_flag_works_for_the_time_of_the_old_names(capsys):
    assert main(["sheet", "parse", "--children", "N-34-130-D", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)

    assert result["result"]["sheet"] == "N-34-130-D"
    assert [n["code"] for n in result["notices"]] == ["deprecated"]
    assert "--sheet" in result["notices"][0]["message"]


def test_a_bare_version_flag_asks_for_the_program(capsys):
    """``--version`` with a value is the old name of ``--release`` in its time."""
    for line in ("hydro download --version", "hydro download --version --json"):
        with pytest.raises(SystemExit) as stop:
            main(line.split())
        assert stop.value.code == 0
        assert re.fullmatch(r"kartograf \S+\n", capsys.readouterr().out)


@pytest.mark.parametrize(
    ("line", "hint"),
    [
        ("landcover download --product corine --version 2018", "takes no value"),
        ("--json elevation download -V 5 --product nmt", "takes no value"),
        ("sea download -V 2024", "--release"),
    ],
)
def test_a_version_with_a_value_runs_nothing_and_says_so(line, hint, capsys):
    """It printed the program's version and ended with 0, as if the command had run."""
    assert main([*line.split(), "--json"]) == 2
    out, err = capsys.readouterr()
    error = json.loads(err.splitlines()[-1])

    assert out == ""
    assert error["details"]["reason"] == "unknown_option"
    assert error["details"]["flag"] in ("--version", "-V")
    assert hint in error["message"]


@pytest.mark.parametrize("flag", ["--version", "-V", "-qV", "--help", "-qh"])
@pytest.mark.parametrize("command", ["", "sheet", "elevation download"])
def test_a_line_read_as_a_call_never_prints_and_never_exits(command, flag, capsys):
    """A server and the library read the lines of others with this parser."""
    with pytest.raises(UsageError, match="not part of a command"):
        parse_command(f"{command} {flag}")

    assert capsys.readouterr() == ("", "")


LINES = [
    ("store entries --segment nmt --limit 5", "store list --segment nmt --limit 5"),
    (f"{FIND} --bbox-crs EPSG:2180", f"{FIND} --crs EPSG:2180"),
    (f"{FIND} --bbox-crs=EPSG:2180", f"{FIND} --crs EPSG:2180"),
    (FIND, f"{FIND} --crs EPSG:2180"),
    (f"{NMT} -r 1m -w 2", f"{NMT} --resolution 1m --workers 2"),
    (f"{NMT} -r1m -w=2", f"{NMT} --resolution 1m --workers 2"),
    (f"{NMT} --min-year 2018", f"{NMT} --years 2018-"),
    (f"{NMT} --max-year 2022", f"{NMT} --years=-2022"),
    (
        f"{NMT} --max-year=2022 --cutout --min-year 2018",
        f"{NMT} --cutout --years 2018-2022",
    ),
    (f"{NMT} --min-year 2020 --max-year 2020", f"{NMT} --years 2020"),
    (
        "elevation download --product laz --min-density 12",
        "elevation download --product laz --min-points-per-m2 12",
    ),
    ("hydro download --version 2.0.0", "hydro download --release 2.0.0"),
    ("sea download --version 2024", "sea download --release 2024"),
    ("store sidecar --path a.asc", "store sidecar --data-file a.asc"),
    (
        "soil download -p clay -d 0-5cm --stat mean",
        "soil download --property clay --depth 0-5cm --stat mean",
    ),
    (
        "landcover download --product bdot10k -f SHP --teryt 1465",
        "landcover download --product bdot10k --format SHP --teryt 1465",
    ),
]


@pytest.mark.parametrize(("old", "new"), LINES, ids=[old for old, _ in LINES])
def test_an_old_line_is_the_call_of_the_new_one(old, new):
    _, notices = renamed_line(old.split(), declared_commands())
    _, none = renamed_line(new.split(), declared_commands())

    assert parse_command(old) == parse_command(new)
    assert notices and all(n.code == "deprecated" for n in notices)
    assert all(REMOVED_IN in n.message for n in notices)
    assert none == ()


@pytest.mark.parametrize(
    ("command", "old", "new"),
    [
        ("sheet find", {"bbox_crs": "EPSG:4326"}, {"crs": "EPSG:4326"}),
        ("elevation download", {"min_year": 2018}, {"years": "2018-"}),
        (
            "elevation availability",
            {"min_year": 2018, "max_year": 2020},
            {"years": "2018-2020"},
        ),
        ("elevation download", {"min_density": 4}, {"min_points_per_m2": 4}),
        ("elevation download", {"update": "force"}, {"force": True}),
        ("soil hsg", {"update": "upgrade"}, {"upgrade": True}),
        ("hydro download", {"version": "2.0.0"}, {"release": "2.0.0"}),
        ("store sidecar", {"path": "/a"}, {"data_file": "/a"}),
    ],
)
def test_an_old_option_is_the_new_one(command, old, new):
    declaration = declared_commands()[command]

    options, notices = renamed_options(declaration, old)

    assert options == new
    assert [n.code for n in notices] == ["deprecated"] * len(old)
    for name in old:
        assert any(f"{name} is now " in n.message for n in notices)
    assert renamed_options(declaration, new) == (new, ())


def test_an_old_name_beside_a_new_one_that_is_not_given_keeps_its_value():
    """``null`` (and ``false`` of a switch) is "not given", in either order."""
    pairs = [
        ("hydro download", {"version": "9"}, {"release": None}, {"release": "9"}),
        ("sheet find", {"bbox_crs": "EPSG:5514"}, {"crs": None}, {"crs": "EPSG:5514"}),
        ("sheet find", {"bbox_crs": None}, {"crs": "EPSG:5514"}, {"crs": "EPSG:5514"}),
        ("elevation download", {"min_year": 2018}, {"years": None}, {"years": "2018-"}),
        ("soil hsg", {"update": "force"}, {"force": False}, {"force": True}),
        ("soil hsg", {"update": None}, {"upgrade": True}, {"upgrade": True}),
    ]
    for command, old, new, expected in pairs:
        for given in ({**old, **new}, {**new, **old}):
            options, notices = renamed_options(declared_commands()[command], given)
            assert options == expected, given
            assert [n.code for n in notices] == ["deprecated"]


@pytest.mark.parametrize(
    ("options", "names"),
    [
        ({"min_year": 2018, "years": "2020"}, ("min_year", "years")),
        ({"update": "force", "upgrade": True}, ("update", "upgrade")),
        ({"bbox_crs": "EPSG:2180", "crs": "EPSG:4326"}, ("bbox_crs", "crs")),
    ],
)
def test_an_old_name_beside_the_new_one_is_refused(options, names):
    with pytest.raises(ValidationError) as caught:
        renamed_options(declared_commands()["elevation download"], options)

    assert caught.value.options == names
    assert caught.value.reason == "exclusive_options"


def test_lists_schemas_and_written_lines_have_no_old_name():
    """No declared option or command has an old name, so nothing made of them has."""
    commands = declared_commands()

    assert not commands.keys() & OLD_COMMANDS.keys()
    assert set(OLD_COMMANDS.values()) <= commands.keys()
    for command in commands.values():
        old = {name for name, _ in old_names_of(command)}
        flags = {p.cli_flag for p in command.params} | {p.short for p in command.params}
        assert not old & flags, command.id
        assert {new for _, new in old_names_of(command)} <= flags | {command.id}
    shorts = {p.short for c in commands.values() for p in c.params if p.short}
    assert shorts == {"-o", "-q", "-v"}
    assert read_command_line(f"{FIND} --bbox-crs EPSG:2180").line.endswith(
        "--sheet-system 1992"
    )
    written = write_command_line(
        "elevation download", options={"product": "nmt", "update": "force"}
    )
    assert written.run == {"force": True}


def test_the_snapshot_marks_every_old_name_with_its_release():
    """Nogat's checker finds an overdue name there: no parser of a line has them."""
    snapshot = json.loads((ROOT / "interface" / "cli.json").read_text("utf-8"))
    (program,) = (p for p in snapshot["programs"] if p["name"] == "kartograf")
    marked = {
        (command["name"], entry["name"], entry["replaced_by"], entry["removed_in"])
        for command in program["commands"]
        for entry in (command, *command["options"])
        if entry.get("deprecated")
    }

    assert marked == {
        (old if old in OLD_COMMANDS else name, old, new, REMOVED_IN)
        for name, command in declared_commands().items()
        for old, new in old_names_of(command)
    }


def test_a_run_with_an_old_name_warns_in_the_envelope(tmp_path, capsys):
    argv = ["store", "overview", "--root", str(tmp_path)]
    find = f"{FIND} --bbox-crs EPSG:2180 --json".split()

    assert main([*argv, "--json"]) == 0
    clean = json.loads(capsys.readouterr().out)
    assert main(find) == 0
    out, err = capsys.readouterr()

    assert clean["notices"] == []
    (notice,) = json.loads(out)["notices"]
    assert (notice["level"], notice["code"]) == ("warning", "deprecated")
    assert "--bbox-crs" in notice["message"] and "--crs" in notice["message"]
    assert "--bbox-crs" in notice["i18n"]["pl"]
    assert err == ""


def test_a_run_in_text_and_a_failed_run_warn_on_stderr(capsys):
    line = f"{FIND} --bbox-crs EPSG:2180".split()

    assert main(line) == 0
    text = capsys.readouterr().err
    assert main([*line, "--nope", "--json"]) == 2
    failed = capsys.readouterr().err.splitlines()

    assert re.search(r"^Warning: deprecated: --bbox-crs .* --crs;", text)
    assert re.search(r"^Warning: deprecated: --bbox-crs .* --crs;", failed[0])
    assert json.loads(failed[-1])["code"] == "validation_error"


@pytest.mark.parametrize(
    ("line", "old", "new"),
    [
        ("store list", "store entries", "store list"),
        ("store entries", "store entries", "store list"),
        ("elevation download", "--min-year", "--years"),
        ("hydro download", "--version", "--release"),
        ("soil hsg", "-d", "--depth"),
    ],
)
def test_help_names_the_old_name_with_the_new_one(line, old, new, capsys):
    with pytest.raises(SystemExit) as stop:
        main([*line.split(), "--help", "--lang", "en"])

    assert stop.value.code == 0
    assert f"  {old}: use {new}\n" in capsys.readouterr().out


def test_a_call_by_an_old_name_warns_in_its_result(tmp_path):
    seen = []

    result = run_command(
        "store entries",
        {"segment": "nmt/pl_1992_1m_evrf2007", "limit": 1},
        root=tmp_path,
        on_notice=seen.append,
    )

    assert result.command == "store list"
    assert [n.code for n in result.notices] == ["deprecated"]
    assert tuple(seen) == result.notices


@pytest.mark.parametrize(
    ("function", "old", "option"),
    [
        (kartograf.download_data, {"min_density": "x"}, "min_points_per_m2"),
        (kartograf.check_availability, {"min_year": 1200}, "years"),
        (kartograf.download_landcover, {"update": "bogus"}, "update"),
    ],
)
def test_a_library_function_takes_an_old_keyword_and_warns(function, old, option):
    """The value reaches the new argument: its own check refuses it, by its name now."""
    request = {"product": "nmt", "sheet": "N-34-130-D-d-2-4"}

    if option == "update":
        with pytest.raises(ValidationError) as caught:
            function(**request, **old)
    else:
        with (
            pytest.warns(DeprecationWarning, match=f"{next(iter(old))} is now"),
            pytest.raises(ValidationError) as caught,
        ):
            function(**request, **old)

    assert caught.value.option == option


@pytest.mark.parametrize(
    ("years", "bounds"),
    [
        ("2020", (2020, 2020)),
        ("2018-2022", (2018, 2022)),
        ("2018-", (2018, None)),
        ("-2022", (None, 2022)),
        ("2022, 2018-2020,2021", (2018, 2022)),
        ("2020-,2018-2019", (2018, None)),
    ],
)
def test_years_are_one_range(years, bounds):
    from kartograf.download.campaigns import parse_years

    assert parse_years(years) == bounds


@pytest.mark.parametrize(
    "years", ["", "-", "20", "2022-2018", "1800", "2018,2020", "2018--2020", 2020]
)
def test_other_years_are_refused(years):
    from kartograf.download.campaigns import parse_years

    with pytest.raises(ValidationError) as caught:
        parse_years(years)

    assert caught.value.option == "years"
