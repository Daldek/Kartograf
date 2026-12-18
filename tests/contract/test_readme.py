"""``README.md``: the first document an agent or a search pipeline reads (DOC §2).

The file stays within its budget (DOC-1.7), its links to the repository's files are
absolute on ``main`` (DOC-1.4) and reach the files and headings they name in the working
tree, and its examples are executed (DOC-2.6): every ``kartograf`` line is read by the
real parser and runs as written, the ones that need the network against the fake index
of the download tests.
"""

import os
import re
import shlex
from pathlib import Path

import pytest

from kartograf.cli.commands import main
from tests.support.command_lines import check_command_line
from tests.support.data_fixtures import pl_sheets

ROOT = Path(__file__).resolve().parent.parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
FENCE = re.compile(r"^```(\w*)\n(.*?)^```$", re.DOTALL | re.MULTILINE)
README_LINES = 80  # DOC-1.7
REPOSITORY = "https://github.com/Daldek/Kartograf/"
FILES = f"{REPOSITORY}blob/main/"  # DOC-1.4


def cli_lines() -> list[str]:
    """Every ``kartograf <group> ...`` command line of the ``bash`` blocks.

    A line of options only (``kartograf --version``) is not a command.
    """
    return [
        line
        for match in FENCE.finditer(README)
        if match[1] == "bash"
        for line in match[2].splitlines()
        if line.startswith("kartograf ") and not line.split()[1].startswith("-")
    ]


def slug(heading: str) -> str:
    """The anchor GitHub gives a Markdown heading."""
    text = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return text.replace(" ", "-")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """The home directory the examples write below (``~/kartograf-data``)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_the_file_stays_within_its_budget():
    assert len(README.splitlines()) <= README_LINES


def test_links_to_the_repository_reach_their_files_and_headings():
    targets = re.findall(r"\]\(([^)\s]+)\)", README)
    relative = [t for t in targets if not re.match(r"[a-z]+:", t)]
    own = [t for t in targets if re.match(rf"{re.escape(REPOSITORY)}(blob|tree)/", t)]

    assert relative == []
    assert own
    for target in own:
        assert target.startswith(FILES), target
        path, _, anchor = target.removeprefix(FILES).partition("#")
        file = ROOT / path
        assert file.exists(), target
        if anchor:
            headings = re.findall(
                r"^#{1,6} (.+)$", file.read_text(encoding="utf-8"), re.MULTILINE
            )
            assert anchor in {slug(h) for h in headings}, target


def test_every_command_line_is_read_by_the_parser(home):
    lines = cli_lines()

    assert len(lines) >= 3
    for line in lines:
        check_command_line(line.replace("~/", f"{home.as_posix()}/"))


@pytest.mark.usefixtures("frozen_clock")
def test_the_command_lines_run_as_written(home, capsys):
    with pl_sheets():
        for line in cli_lines():
            words = [os.path.expanduser(word) for word in shlex.split(line)[1:]]
            assert main(words) == 0, line
            capsys.readouterr()
