"""REST = API = CLI of ``kartograf server`` (ADR-063 step K7).

A route answers what the library answers for the same options in the JSON form:
every ``GET`` of the catalog without network the envelope of ``run_command``, the
``POST`` of ``script generate`` the envelope the CLI prints with ``--json`` (a
Kartograf script of a line and the direct script of a plan document), its refusal of
a plan with nothing to download the ``code`` and ``details`` of the library's error,
and the ``check=true`` of a data command the detached plan of ``check_command``
against the recorded answers of the source, without a byte of data fetched.
"""

import json
from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from starlette.testclient import TestClient

import kartograf
from kartograf import (
    UnsupportedError,
    check_command,
    generate_script,
    run_command,
)
from kartograf.cli import main
from kartograf.download.plan import DETACHED, UpdatePlan
from kartograf.envelope import wrap
from kartograf.error_report import error_report
from kartograf.providers.pl.gugik_laz import GugikLazProvider
from kartograf.server.app import create_app
from kartograf.server.routes import served_commands
from kartograf.server.settings import ServerSettings
from tests.integration.test_laz_download import W2_AREA, wfs_session
from tests.unit.test_script import CORINE, LINE, _item, _plan

API = "/api/v1"
SCRIPT = f"{API}/script/generate"
LAZ_PROVIDER = "kartograf.providers.pl.gugik_laz.GugikLazProvider"
LAZ_OPTIONS: dict[str, object] = {
    "product": "laz",
    "country": "pl",
    "bbox": [W2_AREA.min_x, W2_AREA.min_y, W2_AREA.max_x, W2_AREA.max_y],
    "crs": "EPSG:2180",
    "vertical_crs": "EVRF2007",
    "min_points_per_m2": 4,
}


@pytest.fixture
def client(tmp_path) -> Iterator[TestClient]:
    directory = tmp_path / "server"
    settings = ServerSettings(
        index_max_age=3600,
        plan_limit=1000,
        availability_limit=1000,
        plan_window=60,
        plan_max_units=10,
        plan_max_requests=2000,
        search_max_sheets=25_000,
        request_limit=100000,
        request_window=60,
        client_calls=2,
        trusted_proxies=("127.0.0.1",),
        hosts=("testserver",),
        cache_path=directory / "metadata.db",
        log_dir=directory / "logs",
    )
    with TestClient(create_app(settings), client=("127.0.0.1", 50000)) as opened:
        yield opened


@pytest.fixture
def released(monkeypatch):
    """A released Kartograf, whose tag a Kartograf script pins."""
    monkeypatch.setattr(kartograf, "__version__", "0.9.0")


def _query(options: dict[str, object]) -> dict[str, str]:
    """The query of a ``GET`` of options in the JSON form (an array joined by ``,``)."""
    query = {}
    for name, value in options.items():
        if isinstance(value, list):
            query[name] = ",".join(str(part) for part in value)
        elif isinstance(value, bool):
            query[name] = "true" if value else "false"
        else:
            query[name] = str(value)
    return query


def _served_get_examples() -> list[Any]:
    """The examples of the catalog of the ``GET`` routes without network or paths."""
    params = []
    for served in served_commands():
        if served.rest.method != "GET" or served.entry.effects.network:
            continue
        for number, example in enumerate(served.command.examples, start=1):
            if any(name in served.paths for name in example.options):
                continue
            params.append(
                pytest.param(
                    served.rest.path,
                    served.command.id,
                    dict(example.options),
                    id=f"{served.command.id}:{number}",
                )
            )
    return params


def _cli(argv: list[str], capsys) -> tuple[int, str, str]:
    code = main(["script", "generate", *argv])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _laz_patch(sessions: list[MagicMock]) -> Any:
    """Patch the LAZ provider to the real one over the recorded WFS window."""
    real = GugikLazProvider

    def provider(**kwargs: Any) -> GugikLazProvider:
        session = wfs_session()
        sessions.append(session)
        return real(session=session, vertical_crs=kwargs["vertical_crs"])

    return patch(LAZ_PROVIDER, side_effect=provider)


# --- GET routes without network ----------------------------------------------------


@pytest.mark.parametrize(("path", "command", "options"), _served_get_examples())
def test_served_get_answers_the_envelope_of_the_library(client, path, command, options):
    response = client.get(path, params=_query(options))

    assert response.status_code == 200, response.text
    assert response.json() == json.loads(run_command(command, options).to_json())


# --- POST script generate ----------------------------------------------------------


@pytest.mark.usefixtures("released")
@pytest.mark.parametrize("shell", ["bash", "powershell"])
@pytest.mark.parametrize("line", [LINE, CORINE], ids=["nmt", "corine"])
def test_script_generate_kartograf_script_is_the_envelope_of_cli_and_library(
    client, shell, line, capsys
):
    response = client.post(SCRIPT, json={"shell": shell, "command": line})

    code, out, err = _cli(["--shell", shell, "--command", line, "--json"], capsys)
    library = wrap("script generate", generate_script(shell=shell, command=line))
    assert (code, err) == (0, "")
    assert response.status_code == 200, response.text
    assert response.json() == json.loads(out) == json.loads(library.to_json())


@pytest.mark.usefixtures("released")
@pytest.mark.parametrize("shell", ["bash", "powershell"])
def test_script_generate_direct_script_of_a_plan_is_the_envelope_of_cli_and_library(
    client, shell, tmp_path, capsys
):
    plan = _plan(
        _item("a.asc", url="https://opendata.geoportal.gov.pl/a.asc", size=24),
        _item("c.tif", fetch=False, fetch_reason="built"),
    )
    path = tmp_path / "plan.json"
    path.write_text(plan.to_json(), encoding="utf-8")
    body = {
        "shell": shell,
        "plan": json.loads(plan.to_json()),
        "direct": True,
        "target": "~/out",
    }
    argv = ["--shell", shell, "--plan", str(path), "--direct", "--target", "~/out"]

    response = client.post(SCRIPT, json=body)

    code, out, err = _cli([*argv, "--json"], capsys)
    saved = UpdatePlan.from_json(path.read_text(encoding="utf-8"))
    script = generate_script(shell=shell, plan=saved, direct=True, target="~/out")
    assert (code, err) == (0, "")
    assert response.status_code == 200, response.text
    assert (
        response.json()
        == json.loads(out)
        == json.loads(wrap("script generate", script).to_json())
    )


def test_a_plan_outside_the_rules_of_a_direct_script_is_refused_over_rest(client):
    good = "https://opendata.geoportal.gov.pl/a.asc"
    for name, url, target, option in (
        (".a.asc", good, "~/dem", "plan"),
        ("a.asc", "https://example.test/a.asc", "~/dem", "plan"),
        ("a.asc", "http://opendata.geoportal.gov.pl/a.asc", "~/dem", "plan"),
        ("a.asc", good, "~", "target"),
    ):
        plan = json.loads(_plan(_item(name, url=url, size=24)).to_json())
        body = {"shell": "bash", "direct": True, "plan": plan, "target": target}

        answer = client.post(SCRIPT, json=body)

        assert answer.status_code == 400, (name, url, target)
        problem = answer.json()
        assert problem["code"] == "validation_error"
        assert problem["details"]["option"] == option
        assert "text" not in problem


def test_script_generate_plan_with_nothing_to_download_is_the_error_of_cli_and_library(
    client, tmp_path, capsys
):
    plan = _plan(_item("c.tif", fetch=False, fetch_reason="built"))
    path = tmp_path / "plan.json"
    path.write_text(plan.to_json(), encoding="utf-8")
    body = {"shell": "bash", "plan": json.loads(plan.to_json()), "direct": True}

    response = client.post(SCRIPT, json=body)

    _, _, err = _cli(["--shell", "bash", "--plan", str(path), "--direct"], capsys)
    with pytest.raises(UnsupportedError) as caught:
        generate_script(shell="bash", plan=plan, direct=True)
    expected = error_report(caught.value).to_dict()
    printed = json.loads(err.splitlines()[-1])
    problem = response.json()
    assert response.status_code == 422  # ``unsupported`` in error_registry.json
    assert response.headers["content-type"].startswith("application/problem+json")
    assert (problem["code"], problem.get("details")) == (
        expected["code"],
        expected.get("details"),
    )
    assert (printed["code"], printed.get("details")) == (
        expected["code"],
        expected.get("details"),
    )


# --- the detached plan of a data command -------------------------------------------


def test_elevation_download_check_is_the_detached_plan_of_the_library(client):
    served: list[MagicMock] = []  # the WFS sessions of the server's plan
    planned: list[MagicMock] = []  # those of the library's

    with _laz_patch(served):
        response = client.post(
            f"{API}/elevation/download", params={"check": "true"}, json=LAZ_OPTIONS
        )
    with _laz_patch(planned):
        library = check_command(
            "elevation download", LAZ_OPTIONS, detached=True, cache=False
        )

    assert response.status_code == 200, response.text
    envelope = response.json()
    expected = json.loads(library.to_json())
    result = envelope["result"]
    assert (result["output_dir"], result["root"]) == (DETACHED, None)
    assert all(item["action"] == "write" for item in result["items"])
    assert all(not item["path"].startswith("/") for item in result["items"])
    tiles = [item for item in result["items"] if item["name"].endswith(".laz")]
    assert tiles and all(item["source"] == "pl.gugik.laz" for item in tiles)
    assert all(item["fetch"]["url"].endswith(".laz") for item in tiles)
    # ``checked_at`` is the clock of each plan, the one field two plans may differ in
    del result["checked_at"], expected["result"]["checked_at"]
    assert envelope == expected
    urls = [c.args[0] for s in served for c in s.get.call_args_list]
    assert served and not [url for url in urls if url.endswith(".laz")]
