"""Z5: help, messages and input errors in Polish, with its letters (AGI-3.17)."""

import argparse
import contextlib
import logging

import pytest

from kartograf import download_soil
from kartograf.cli._parser import create_parser
from kartograf.cli.commands import main
from kartograf.core.bbox import BBox
from kartograf.core.sheet_parser import SheetParser
from kartograf.download.data import download_data
from kartograf.exceptions import KartografError
from kartograf.messages import message


def _all_parsers(parser: argparse.ArgumentParser):
    yield parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for sub in action.choices.values():
                yield from _all_parsers(sub)


def test_the_help_of_every_level_has_one_language_and_ends_with_examples():
    """No English of argparse in the Polish help and no Polish in the English one."""
    for parser in _all_parsers(create_parser(lang="pl")):
        text = parser.format_help()
        assert text.startswith("użycie: kartograf"), parser.prog
        assert "show this" not in text and "options:" not in text, parser.prog
        assert text.rstrip().splitlines()[-1].startswith("  kartograf "), parser.prog
    for parser in _all_parsers(create_parser(lang="en")):
        text = parser.format_help()
        assert text.startswith("usage: kartograf") and text.isascii(), parser.prog


# (argv, expected Polish word) - representative input errors of the CLI
_CLI_ERRORS = [
    (["elevation", "download", "--sheet", "X"], "wymagane"),
    (
        [
            "elevation",
            "download",
            "--product",
            "nmt",
            "--bbox",
            "1,2,3",
            "--crs",
            "EPSG:2180",
            "--root",
            "o",
        ],
        "Nieprawidłowy",
    ),
    (["elevation", "download", "--product", "nmt", "--root", "o"], "Podaj"),
    (["landcover", "download", "--root", "o", "--teryt", "1465"], "wymagane"),
    (["landcover", "list-layers"], "wymagane"),
    (["imagery", "download", "--sheet", "X", "--root", "o"], "wymagane"),
    (["soil", "download", "--sheet", "N-34-130-D"], "wymagane"),
    (["soil", "hsg", "--root", "o"], "Podaj"),
    (["sheet", "parse", "--sheet", "Q-99"], "Nieprawidłowe"),
]


@pytest.mark.parametrize(("argv", "word"), _CLI_ERRORS)
def test_cli_error_paths_are_polish(argv, word, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert err.startswith("Error: ") and word in err
    assert err.splitlines()[-1].isascii()  # the document is English


def _library_errors():
    yield lambda: download_data(product="nmt", root="o", sheet="X")
    yield lambda: download_data(product=None, root="o", sheet="N-34-130-D")
    yield lambda: download_soil(
        root="o",
        bbox=BBox(0, 0, 1, 1, "EPSG:2180"),
        property="x",
        depth="0-5cm",
        stat="mean",
        cache=False,
    )
    yield lambda: SheetParser("Q-99")
    yield lambda: SheetParser("N-34-130-D").get_all_descendants("1:3")


@pytest.mark.parametrize("call", list(_library_errors()))
def test_library_error_paths_are_english_ascii_and_polish_on_request(
    call, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(KartografError) as exc:
        call()
    text = exc.value.localized("pl")
    assert str(exc.value).isascii(), text
    assert any(
        word in text.lower()
        for word in ("wymagane", "nieprawidłow", "nie ", "dostępne", "podaj")
    ), text


# Lines of the text mode whose output holds Polish texts of the catalog, with a word
# of them: the help, a description of a sheet, a table with its note, an error of the
# library (with a value outside ASCII that stays) and a usage error of the parser.
_TERMINAL_LINES = [
    (["elevation", "download", "--help"], "Przykłady"),
    (["sheet", "parse", "--sheet", "N-34-130-D", "--hierarchy"], "Godło"),
    (["elevation", "list-sources"], "Źródła"),
    (["elevation", "download", "--product", "nmt", "--root", "o"], "Podaj wybór"),
    (["sheet", "parse", "--sheet", "Q-99ł"], "Nieprawidłowe godło: 'Q-99ł'"),
    (["elevation", "download", "--bogus"], "nieznana opcja"),
]


def _terminal(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    """What a person reads of ``argv`` in Polish, with a warning of the library."""
    with contextlib.suppress(SystemExit):  # --help ends the process, as in argparse
        main([*argv, "--lang", "pl"])
    logging.getLogger("kartograf.test").warning(message("errors.interrupted"))
    out, err = capsys.readouterr()
    return out + err


def test_the_terminal_reads_polish_with_its_letters(tmp_path, monkeypatch, capsys):
    """The help, the texts of a result, the log lines and the errors of the library and
    of the parser print the Polish of the catalog as it is written (AGI-3.17)."""
    monkeypatch.chdir(tmp_path)
    for argv, word in _TERMINAL_LINES:
        text = _terminal(argv, capsys)
        assert word in text and "Warning: przerwano (Ctrl-C)" in text, argv
