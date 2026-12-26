"""The CLMS credentials come from a key file, never from a variable (DEV-13.1).

First ``keys/kartograf-clms-credentials.key`` of nogat's configuration directory, then
the file ``CLMS_CREDENTIALS_FILE`` names. Only the Auth Proxy reads it; it is a server
with Nogat's logs, which hold no address and no key (DEV-12.4, DEV-12.5).
"""

import json
import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest
import requests

from kartograf import ConfigError, get_config
from kartograf.auth.client import PROXY_STARTUP_TIMEOUT, AuthProxyClient
from kartograf.auth.proxy import CLMSCredentials
from kartograf.bounds import CallBounds, call_bounds
from kartograf.cli import main
from kartograf.config import credential_file
from kartograf.providers.corine import CorineProvider

NAME = "CLMS_CREDENTIALS"
FILES = ("keys/kartograf-clms-credentials.key", "CLMS_CREDENTIALS_FILE")
SECRET = "invented-private-key"


def _account(client_id: str) -> str:
    # as the portal gives it: several lines, with spaces
    return json.dumps({"client_id": client_id, "private_key": SECRET}, indent=2)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o600)
    return path


@pytest.fixture
def fixed_file(user_environment) -> Path:
    """The path of the fixed key file, not written yet."""
    return user_environment / "config" / "keys" / "kartograf-clms-credentials.key"


@pytest.fixture(autouse=True)
def _no_keychain(monkeypatch):
    monkeypatch.setattr("kartograf.auth.proxy.platform.system", lambda: "Linux")


@pytest.mark.parametrize("places", [("fixed",), ("named",), ("fixed", "named")])
def test_the_credentials_come_from_the_fixed_file_first(
    fixed_file, tmp_path, monkeypatch, capsys, places
):
    if "fixed" in places:
        _write(fixed_file, _account("fixed"))
    if "named" in places:
        named = _write(tmp_path / "clms.json", _account("named"))
        monkeypatch.setenv(FILES[1], str(named))
    credentials = CLMSCredentials()

    available = credentials.is_available
    assert main(["config", "show", "--json"]) == 0
    out = capsys.readouterr().out

    assert available is True
    assert credentials._credentials is not None
    assert credentials._credentials["client_id"] == places[0]
    assert json.loads(out)["result"]["credentials"][1] == {
        "name": NAME,
        "state": "present",
        "files": list(FILES),
        "source": FILES[places == ("named",)],
        "hidden": len(places) == 2,
    }
    assert SECRET not in out


def test_the_file_an_error_names_is_the_one_that_is_read(fixed_file):
    assert credential_file(NAME) == fixed_file


def test_without_a_file_there_are_no_credentials():
    credentials = CLMSCredentials()

    assert credentials.is_available is False
    assert credentials.file_error is None
    assert {c.name: c for c in get_config().credentials}[NAME].state == "missing"


def test_a_value_in_the_environment_is_an_error_even_beside_a_file(
    fixed_file, monkeypatch, capsys
):
    _write(fixed_file, _account("fixed"))
    monkeypatch.setenv(NAME, _account("environment"))

    with pytest.raises(ConfigError) as caught:
        CorineProvider().require_credentials(2018)  # what a download and a plan ask
    with pytest.raises(ConfigError):
        CLMSCredentials().load_from_file()
    assert main(["config", "show"]) == 2
    captured = capsys.readouterr()

    assert caught.value.details() == {
        "reason": "credential_in_environment",
        "option": NAME,
    }
    shown = f"{caught.value}{captured.out}{captured.err}"
    assert "kartograf-clms-credentials.key" in shown and FILES[1] in shown
    assert SECRET not in shown


@pytest.mark.parametrize(
    ("text", "mode", "problem"),
    [
        (f"{SECRET}, not json", 0o600, "not valid JSON"),
        ('{"client_id": "x"}', 0o600, "client_id and private_key"),
        ("[]", 0o600, "client_id and private_key"),
        pytest.param(
            _account("x"),
            0o640 | 0o004,
            "0600",
            marks=pytest.mark.skipif("os.name == 'nt'", reason="POSIX modes"),
        ),
    ],
    ids=["no-json", "no-key", "no-object", "open"],
)
def test_a_file_that_cannot_be_used_says_why_without_its_text(
    fixed_file, text, mode, problem
):
    _write(fixed_file, text).chmod(mode)
    credentials = CLMSCredentials()

    assert credentials.is_available is False
    assert credentials.file_error is not None
    assert problem in credentials.file_error and FILES[0] in credentials.file_error
    assert SECRET not in credentials.file_error


def test_a_file_a_container_group_reads_is_taken(fixed_file):
    _write(fixed_file, _account("fixed")).chmod(0o640)

    assert CLMSCredentials().is_available is True


def test_a_call_of_the_server_reads_no_key_of_its_machine(fixed_file):
    _write(fixed_file, _account("fixed"))
    bounds = CallBounds(max_sheets=1, max_requests=1, seconds=1)

    with patch.object(AuthProxyClient, "is_available", return_value=True) as asked:
        with call_bounds(bounds):
            in_server = CorineProvider().has_clms_token
        alone = CorineProvider().has_clms_token

    assert (in_server, alone) == (False, True)
    asked.assert_called_once()


def test_the_running_proxy_reads_the_file_and_logs_no_address_and_no_key(
    tmp_path, monkeypatch
):
    named = _write(tmp_path / "clms.json", _account("named"))
    monkeypatch.setenv(FILES[1], str(named))
    # the proxy is a process of its own: it has the directories of its environment
    monkeypatch.setenv("KARTOGRAF_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    client = AuthProxyClient()
    try:
        available = client.is_available()
        key = AuthProxyClient._proxy_key
        refused = requests.post(f"{client.proxy_url}/proxy?token=x", timeout=5)
        unknown = requests.put(f"{client.proxy_url}/proxy", timeout=5)
        # a record is written after its answer: the proxy is stopped once it is there
        logs = tmp_path / "state" / "kartograf" / "logs"
        limit = time.monotonic() + 10
        while time.monotonic() < limit and not any(
            '"PUT"' in path.read_text(encoding="utf-8")
            for path in logs.glob("access-*.jsonl")
        ):
            time.sleep(0.05)
    finally:
        client.shutdown()

    assert available is True
    assert (refused.status_code, unknown.status_code) == (403, 501)
    written = {
        kind: [
            json.loads(line)
            for path in logs.glob(f"{kind}-*.jsonl")
            for line in path.read_text(encoding="utf-8").splitlines()
        ]
        for kind in ("access", "lifecycle", "app")
    }
    answered = [(r["method"], r["path"], r["status"]) for r in written["access"]]
    assert ("GET", "/health", 200) in answered
    assert answered[-2:] == [("POST", "/proxy", 403), ("PUT", "/proxy", 501)]
    assert written["access"][-2]["bytes"] == len(refused.content)
    events = [record["event"] for record in written["lifecycle"]]
    assert events == (["start"] if os.name == "nt" else ["start", "stop"])
    text = "".join(p.read_text(encoding="utf-8") for p in logs.iterdir())
    assert "127.0.0.1" not in text
    assert key is not None and key not in text and SECRET not in text


@pytest.fixture
def started_with(tmp_path, monkeypatch):
    """Run lines of Python in the proxy's process before its own code."""

    def start(code: str) -> None:
        (tmp_path / "sitecustomize.py").write_text(code, encoding="utf-8")
        monkeypatch.setenv("PYTHONPATH", str(tmp_path))
        named = _write(tmp_path / "clms.json", _account("named"))
        monkeypatch.setenv(FILES[1], str(named))
        monkeypatch.setenv("KARTOGRAF_STATE_DIR", str(tmp_path / "state"))
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    return start


def test_the_proxy_starts_without_the_name_of_the_machine(started_with):
    """A Mac took longer to look its name up than the parent waits."""
    started_with(
        "import socket, time\n"
        "socket.getfqdn = socket.gethostbyaddr = lambda *args: time.sleep(600)\n"
    )
    client = AuthProxyClient()
    try:
        assert client.is_available() is True
    finally:
        client.shutdown()


def test_a_proxy_that_stops_is_told_at_once_with_its_last_words(started_with):
    started_with(
        "import socket\n"
        "def refuse(*args):\n"
        "    raise OSError('no port for \u017c')\n"
        "socket.socket.bind = refuse\n"
    )
    client = AuthProxyClient()
    before = time.monotonic()

    problem = client.credentials_problem()

    assert problem is not None and problem.isascii()
    assert problem.startswith("the CLMS auth proxy stopped as it started (exit code 1)")
    assert "OSError: no port for" in problem
    assert time.monotonic() - before < PROXY_STARTUP_TIMEOUT
    assert AuthProxyClient._proxy_process is None
