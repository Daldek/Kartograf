"""``kartograf server`` behind Tuga's layer (Nogat AGI-6.8, AGI-6.9, AGI-6.13).

The keys of its clients from their files, the refusals of a server that has them, the
limits per client key and Tuga's conformance suite, with a key file and without one.
The key files, the store and the caches are those of the test.
"""

import contextlib
import dataclasses
import io
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from tuga.testing import CASES, Server, assert_conforms

from kartograf import ConfigError, get_config
from kartograf.cli import main
from kartograf.envelope import wrap
from kartograf.server import serving
from kartograf.server.app import create_app
from kartograf.server.nogat_logging import ServerLog
from kartograf.server.settings import ServerSettings
from tests.support.errors import error_document
from tests.unit.test_script import _item, _plan

FRONT, FRONT_NEW, OTHER = "1a" * 32, "2b" * 32, "3c" * 32
NAME = "KARTOGRAF_FRONT_KEY"
FILES = ("keys/kartograf-front.key", "KARTOGRAF_FRONT_KEY_FILE")
SERVER = "/api/v1/server"
DOWNLOAD = "/api/v1/elevation/download"
CHECK = f"{DOWNLOAD}?check=true"
OPTIONS = {
    "product": "nmt",
    "sheet": "N-34-130-D-d-2-4",
    "resolution": "1m",
    "vertical_crs": "EVRF2007",
}

MakeClient = Callable[..., TestClient]


@pytest.fixture
def front_file(user_environment) -> Path:
    """The fixed key file of the clients, not written yet."""
    path = user_environment / "config" / "keys" / "kartograf-front.key"
    path.parent.mkdir(parents=True)
    return path


@pytest.fixture
def make_client() -> Iterator[MakeClient]:
    """Open clients of the server with the settings and key files of the test."""
    with contextlib.ExitStack() as stack:

        def make(**changed: object) -> TestClient:
            settings = dataclasses.replace(ServerSettings.from_config(), **changed)  # type: ignore[arg-type]
            return stack.enter_context(
                TestClient(create_app(settings), base_url="http://localhost")
            )

        yield make


@pytest.fixture
def planned(monkeypatch) -> None:
    """Every plan is one file, without network."""
    monkeypatch.setattr(
        "kartograf.server.calls.check_command",
        lambda command, *args, **kwargs: wrap(
            command, _plan(_item("a.asc")), check=True
        ),
    )


def _write(path: Path, *lines: str) -> Path:
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    path.chmod(0o600)
    return path


def _bearer(key: str, **headers: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}", **headers}


# --- the key file --------------------------------------------------------------------


@pytest.mark.parametrize("places", [("fixed",), ("named",), ("fixed", "named")])
def test_the_clients_keys_come_from_the_fixed_file_first(
    front_file, tmp_path, monkeypatch, make_client, places
):
    if "fixed" in places:
        _write(front_file, f"latarnik {FRONT}")
    if "named" in places:
        named = _write(tmp_path / "front", f"latarnik {OTHER}")
        monkeypatch.setenv(FILES[1], str(named))
    client = make_client()

    statuses = {
        key: client.get(SERVER, headers=_bearer(key)).status_code
        for key in (FRONT, OTHER)
    }
    credential = get_config().credentials[0]

    known = FRONT if "fixed" in places else OTHER
    assert statuses == {key: 200 if key == known else 401 for key in (FRONT, OTHER)}
    assert (credential.name, credential.state) == (NAME, "present")
    assert credential.files == FILES
    assert credential.source == FILES[0 if "fixed" in places else 1]
    assert credential.hidden is (len(places) == 2)
    assert FRONT not in get_config().to_json()


def test_a_key_in_the_environment_stops_the_server_and_is_not_shown(
    front_file, monkeypatch, capsys
):
    _write(front_file, f"latarnik {FRONT}")
    monkeypatch.setenv(NAME, OTHER)

    assert main(["server"]) == 2
    server = capsys.readouterr().err
    assert main(["config", "show"]) == 2
    shown = capsys.readouterr()

    document = error_document(server)
    assert document["code"] == "validation_error"
    assert document["details"] == {
        "reason": "credential_in_environment",
        "option": NAME,
    }
    assert OTHER not in server + shown.out + shown.err


@pytest.mark.parametrize(
    ("text", "mode", "reason"),
    [
        ("latarnik short", 0o600, "key_file_malformed"),
        ("", 0o600, "key_file_malformed"),
        pytest.param(
            f"latarnik {FRONT}",
            0o644,
            "key_file_open",
            marks=pytest.mark.skipif("os.name == 'nt'", reason="POSIX modes"),
        ),
    ],
)
def test_a_key_file_that_cannot_be_used_stops_the_start(front_file, text, mode, reason):
    _write(front_file, text).chmod(mode)

    with pytest.raises(ConfigError) as caught:
        ServerSettings.from_config()

    assert caught.value.details() == {"reason": reason, "path": front_file.as_posix()}
    assert FRONT not in str(caught.value)


def test_a_blank_variable_of_the_key_file_stops_the_start(monkeypatch):
    monkeypatch.setenv(FILES[1], " ")

    with pytest.raises(ConfigError) as caught:
        ServerSettings.from_config()

    assert caught.value.details()["reason"] == "key_file_unnamed"


# --- the clients of a key file --------------------------------------------------------


def test_with_a_key_file_only_health_answers_without_a_key(front_file, make_client):
    _write(front_file, f"latarnik {FRONT}")
    client = make_client()

    refused = [
        client.get(path) for path in ("/", SERVER, "/api/v1/docs/", "/api/v1/sheet/x")
    ]

    assert {answer.status_code for answer in refused} == {401}
    assert {a.json()["details"]["reason"] for a in refused} == {"front_key_missing"}
    assert client.get("/health").status_code == 200


def test_a_client_has_two_keys_until_the_old_one_is_removed(front_file, make_client):
    _write(front_file, f"latarnik {FRONT}", f"latarnik {FRONT_NEW}")
    during = make_client()
    _write(front_file, f"latarnik {FRONT_NEW}")
    after = make_client()

    def statuses(client: TestClient) -> list[int]:
        return [
            client.get(SERVER, headers=_bearer(key)).status_code
            for key in (FRONT, FRONT_NEW)
        ]

    assert statuses(during) == [200, 200]
    assert statuses(after) == [401, 200]


def test_a_client_with_a_key_plans_and_never_runs(front_file, make_client, planned):
    _write(front_file, f"latarnik {FRONT}")
    client = make_client()
    bodies = (OPTIONS, {}, {**OPTIONS, "root": "/srv"}, {**OPTIONS, "workers": 2})

    runs = [client.post(DOWNLOAD, json=b, headers=_bearer(FRONT)) for b in bodies]
    plan = client.post(CHECK, json=OPTIONS, headers=_bearer(FRONT))
    country = client.post(
        "/api/v1/landcover/download?check=true",
        json={"product": "bdot10k", "whole_country": True},
        headers=_bearer(FRONT),
    )

    for answer in runs:
        assert (answer.status_code, answer.json()["code"]) == (403, "forbidden")
        assert answer.json()["details"]["reason"] == "public_read_only"
    assert plan.status_code == 200
    assert country.json()["details"]["reason"] == "whole_country_plan"


def test_the_plans_of_each_client_key_are_limited_apart(
    front_file, make_client, planned
):
    _write(front_file, f"latarnik {FRONT}", f"hydrograf {OTHER}")
    client = make_client(plan_limit=2)

    def plan(key: str, visitor: int) -> int:
        forged = {"X-Forwarded-For": f"192.0.2.{visitor}"}
        answer = client.post(CHECK, json=OPTIONS, headers=_bearer(key, **forged))
        return answer.status_code

    assert [plan(FRONT, n) for n in range(3)] == [200, 200, 429]
    assert plan(OTHER, 0) == 200


# --- the settings ---------------------------------------------------------------------


def test_the_server_answers_to_the_address_it_listens_on(monkeypatch):
    built = []

    def build(settings: ServerSettings, *, log: ServerLog) -> None:
        built.append(settings.hosts)
        raise InterruptedError

    monkeypatch.setattr("kartograf.server.app.create_app", build)
    monkeypatch.setenv("KARTOGRAF_ALLOWED_HOSTS", "kartograf.lan")
    for host in ("127.0.0.1", "0.0.0.0"):
        with pytest.raises(InterruptedError):
            serving.serve(host=host, port=0)

    named, every = built
    assert named[0] == every[0] == "kartograf.lan"
    assert named[1].startswith("http://127.0.0.1:")
    assert len(every) == 1


def test_a_host_that_is_no_name_stops_the_start(monkeypatch):
    monkeypatch.setenv("KARTOGRAF_ALLOWED_HOSTS", "not a host")

    with pytest.raises(ConfigError) as caught:
        create_app()

    assert caught.value.details()["value"] == "not a host"


# --- Tuga's conformance suite ---------------------------------------------------------


def test_the_server_conforms_to_agi_6(front_file, tmp_path):
    local = create_app()
    _write(front_file, f"latarnik {FRONT}", f"latarnik {FRONT_NEW}")
    logs = tmp_path / "logs"
    log = ServerLog("kartograf", "0.0.0", logs, stream=io.StringIO())
    log.start()
    try:
        report = assert_conforms(
            Server(
                app=create_app(log=log),
                keys=(FRONT, FRONT_NEW),
                local=local,
                keyed_runs=[("POST", DOWNLOAD), ("POST", "/api/v1/soil/hsg")],
                logs=logs,
                skip={
                    "keyed_run_local": "no key opens a run: it is refused to everybody"
                },
            )
        )
    finally:
        log.stop()

    assert list(logs.glob("access-*.jsonl"))
    assert set(report.skipped) == {
        "health_failed",
        "keyed_run_local",
        "keyed_run_head",
        "keyed_job",
        "job_limit",
        "forwarded_host",
        "forwarded_prefix",
    }
    assert len(report.results) == len(CASES)
