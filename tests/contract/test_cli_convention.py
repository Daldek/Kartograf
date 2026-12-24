"""The old names of commands and options in their time (ADR-072, AGI-3.20).

An old name does what the new one does and warns with ``deprecated``: in the envelope,
in ``--help`` and on stderr of a failed run; lists and schemas show the new names only.
The file goes with ``kartograf.renames``.
"""

import json
import re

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
from kartograf.exceptions import ValidationError
from kartograf.renames import (
    OLD_COMMANDS,
    REMOVED_IN,
    old_names_of,
    renamed_line,
    renamed_options,
)

BOX = "565000,242000,569000,246000"
NMT = "elevation download --product nmt --sheet N-34-130-D-d-2-4"
FIND = f"sheet find --bbox {BOX} --scale 1:10000 --sheet-system 1992"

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
    assert shorts == {"-o", "-q"}
    assert read_command_line(f"{FIND} --bbox-crs EPSG:2180").line.endswith(
        "--sheet-system 1992"
    )
    written = write_command_line(
        "elevation download", options={"product": "nmt", "update": "force"}
    )
    assert written.run == {"force": True}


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
