"""The command line keeps the convention of the ecosystem (AGI-3, ADR-073).

The first test runs the program itself through Nogat's module; the next ones are the
behaviour the module does not see. The old names ended with 0.17: an old one is refused
like any unknown name.
"""

import json
import logging
import re
import sys
from pathlib import Path

import pytest

import kartograf
from kartograf.cli.commands import main
from kartograf.commands import (
    parse_command,
)
from kartograf.exceptions import UsageError, ValidationError
from scripts.nogat_cli import CHECKS, Program, problems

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
    box=_FIND,
    waits={"old_names": "no old name has its time now"},
)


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
        (f"{FIND} --bbox-crs EPSG:2180", "unknown_option", "--bbox-crs"),
        ("elevation downlod --product nmt", "unknown_command", None),
        ("store entries --segment nmt/x --limit 1", "unknown_command", None),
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


def test_a_bare_version_flag_asks_for_the_program(capsys):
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
