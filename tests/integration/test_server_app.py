"""``kartograf server`` over HTTP (ADR-063 decisions 2, 4, 7 and 8; AGI-6).

A ``TestClient`` of ``create_app`` with its files in ``tmp_path``: what the server
refuses (a run, a path, a local command), its problem documents in the language of
``Accept-Language``, the options of a query and of a body, the detached plan of a data
command (``check_command`` replaced by a fake that returns a real plan), the limits
per client and the daily totals, the uptime path ``/health`` (Nogat AGI-6.11), the
kit's API page at ``/api/v1/docs/`` (Nogat AGI-6.12), ``script generate``, a failure
of the server and the access log. No request leaves the machine.
"""

import asyncio
import contextlib
import dataclasses
import hashlib
import io
import json
import re
from collections.abc import Callable, Iterator
from importlib import resources
from pathlib import Path
from typing import Any, cast
from unittest.mock import Mock
from urllib.parse import urljoin

import pytest
import requests
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.testclient import TestClient
from tuga import Client

import kartograf
from kartograf._version import build_version
from kartograf.bounds import count_request
from kartograf.download.plan import Fetch, PlanItem, UpdatePlan
from kartograf.envelope import CommandResult, wrap
from kartograf.messages import message
from kartograf.server import app as server_app
from kartograf.server.app import BODY_MAX_BYTES, create_app
from kartograf.server.calls import ServerState
from kartograf.server.nogat_logging import ServerLog
from kartograf.server.routes import local_commands
from kartograf.server.settings import ServerSettings

REGISTRY = Path(__file__).resolve().parents[2] / "schemas/nogat/error_registry.json"
REGISTRY_PAGE = "https://github.com/Daldek/Nogat/blob/main/standards/ERROR_REGISTRY.md"
PROBLEM = "application/problem+json"
PROXY = "127.0.0.1"
JSON = {"Content-Type": "application/json"}
VISITOR = "198.51.100.23"
DOWNLOAD = "/api/v1/elevation/download"
PACKAGED = resources.files("kartograf.server").joinpath("nogat")
# SHA-256 of the API page's files in Nogat's design/kit/nogat-kit.json, kit 1.6.0
API_PAGE_KIT = {
    "nogat-api-docs.html": (
        "fe84984972658377323e05506081d3f30555bf9e57d3e20cc94930ae85e15c21"
    ),
    "nogat-api-docs.js": (
        "2997cc3b81eb13c6d32a8fa8900e25b3bc5a505f6c9b1ad172b378fb1dfbe236"
    ),
    "nogat-api-docs.css": (
        "7591bfb94d0e336a727fbfc3c4227f49846323290891aa5497d3e8fee2dc5500"
    ),
}
API_PAGE = (
    ("/api/v1/docs/", "nogat-api-docs.html", "text/html; charset=utf-8"),
    (
        "/api/v1/docs/nogat-api-docs.js",
        "nogat-api-docs.js",
        "text/javascript; charset=utf-8",
    ),
    (
        "/api/v1/docs/nogat-api-docs.css",
        "nogat-api-docs.css",
        "text/css; charset=utf-8",
    ),
)
CHECK = f"{DOWNLOAD}?check=true"
SCRIPT = "/api/v1/script/generate"
SHEET = "N-34-130-D-d-2-4"
OPTIONS = {
    "product": "nmt",
    "sheet": SHEET,
    "resolution": "1m",
    "vertical_crs": "EVRF2007",
}
LINE = (
    f"elevation download --product nmt --sheet {SHEET} --resolution 1m"
    " --vertical-crs EVRF2007 -o ./dem"
)
GEOMETRY_LINE = (
    "elevation download --product nmt --geometry zlewnia.gpkg --resolution 1m"
    " --vertical-crs EVRF2007 -o ./dem"
)
BBOX_QUERY = {
    "bbox": "565000,242000,566000,243000",
    "crs": "EPSG:2180",
    "scale": "1:10000",
    "sheet_system": "1992",
}


class Clock:
    """The monotonic clock of the limits, which the test moves."""

    def __init__(self) -> None:
        self.now = 5000.0

    def __call__(self) -> float:
        return self.now


class FakeCheck:
    """``check_command`` without network: the detached plan of ``units``."""

    def __init__(self, units: tuple[str, ...] = (SHEET,)) -> None:
        self.units = units
        self.calls: list[tuple[str, dict[str, object], bool, object]] = []

    def __call__(
        self,
        command: str,
        options: dict[str, object],
        *,
        detached: bool = False,
        cache: object = True,
        on_notice: object = None,
    ) -> CommandResult[UpdatePlan]:
        self.calls.append((command, dict(options), detached, cache))
        return wrap(command, _plan(self.units), check=True)


def _item(unit: str) -> PlanItem:
    return PlanItem(
        track="pl_sheet",
        segment="",
        hierarchy="",
        name=f"{unit}.asc",
        unit=unit,
        local_label=None,
        local_sha256=None,
        available_label="2024-05-01",
        available_signal=None,
        status="missing",
        action="write",
        path=Path(f"{unit}.asc"),
        source="pl.gugik.nmt_1m",
        fetch=Fetch(f"https://example.test/nmt/{unit}.asc", 1024),
    )


def _plan(units: tuple[str, ...]) -> UpdatePlan:
    return UpdatePlan(
        root=None,
        checked_at="2026-11-25T09:00:00+00:00",
        kartograf_version=kartograf.__version__,
        items=tuple(_item(unit) for unit in units),
        output_dir=".",
    )


def _registry() -> dict[str, dict[str, Any]]:
    entries = json.loads(REGISTRY.read_text(encoding="utf-8"))["errors"]
    return {entry["code"]: entry for entry in entries}


def _state(client: TestClient) -> ServerState:
    return cast(ServerState, cast(Starlette, client.app).state.server)


@pytest.fixture
def settings(tmp_path) -> ServerSettings:
    return ServerSettings(
        index_max_age=3600,
        plan_limit=100,
        plan_window=600,
        plan_max_units=10,
        plan_max_requests=2000,
        search_max_sheets=25_000,
        request_limit=1000,
        request_window=60,
        client_calls=2,
        trusted_proxies=(PROXY,),
        hosts=("testserver",),
        cache_path=tmp_path / "cache" / "metadata.db",
        log_dir=tmp_path / "logs",
        stats_path=tmp_path / "data" / "stats.jsonl",
    )


@pytest.fixture
def released(monkeypatch):
    """A released Kartograf, whose tag a Kartograf script pins."""
    monkeypatch.setattr(kartograf, "__version__", "0.9.0")


@pytest.fixture
def fake_check(monkeypatch) -> FakeCheck:
    """The plan of a data command and of a direct script of a line, offline."""
    fake = FakeCheck()
    monkeypatch.setattr("kartograf.server.calls.check_command", fake)
    monkeypatch.setattr("kartograf.script.check_command", fake)
    return fake


@pytest.fixture
def open_server(settings) -> Iterator[Callable[..., TestClient]]:
    """Open a ``TestClient`` of ``create_app``; it is closed after the test."""
    with contextlib.ExitStack() as stack:

        def open_(
            changed: dict[str, Any] | None = None,
            *,
            peer: str = PROXY,
            clock: Callable[[], float] | None = None,
            log: ServerLog | None = None,
            raise_server_exceptions: bool = True,
        ) -> TestClient:
            app = create_app(
                dataclasses.replace(settings, **(changed or {})),
                log=log,
                clock=clock or Clock(),
            )
            client = TestClient(
                app,
                client=(peer, 50000),
                raise_server_exceptions=raise_server_exceptions,
            )
            return stack.enter_context(client)

        yield open_


@pytest.fixture
def client(open_server) -> TestClient:
    return open_server()


# --- what the server refuses -----------------------------------------------------


@pytest.mark.parametrize(
    ("url", "body"),
    [
        pytest.param(DOWNLOAD, OPTIONS, id="no_check"),
        pytest.param(f"{DOWNLOAD}?check=false", OPTIONS, id="check_false"),
        pytest.param(DOWNLOAD, {**OPTIONS, "check": False}, id="body_check_false"),
    ],
)
def test_data_command_without_check_is_forbidden_writes_disabled(
    client, fake_check, url, body
):
    response = client.post(url, json=body)

    assert response.status_code == 403
    problem = response.json()
    assert (problem["code"], problem["details"]["reason"]) == (
        "forbidden",
        "writes_disabled",
    )
    assert problem["details"]["option"] == "check"
    assert fake_check.calls == []


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("upgrade", True),
        ("force", True),
        ("workers", 4),
        ("plan", {"schema": "kartograf-plan/1"}),
    ],
)
def test_data_command_with_a_run_option_is_forbidden_writes_disabled(
    client, fake_check, name, value
):
    response = client.post(CHECK, json={**OPTIONS, name: value})

    assert response.status_code == 403
    details = response.json()["details"]
    assert (details["reason"], details["option"]) == ("writes_disabled", name)
    assert fake_check.calls == []


def test_soil_hsg_summary_is_forbidden_writes_disabled(client, fake_check):
    response = client.post(
        "/api/v1/soil/hsg?check=true",
        json={"depth": "0-30cm", "sheet": SHEET, "summary": True},
    )

    assert response.status_code == 403
    assert response.json()["details"]["option"] == "summary"


@pytest.mark.parametrize(
    ("url", "body", "name"),
    [
        pytest.param(CHECK, {**OPTIONS, "root": "/srv/data"}, "root", id="root"),
        pytest.param(DOWNLOAD, {**OPTIONS, "root": "/srv"}, "root", id="root_no_check"),
        pytest.param(CHECK, {**OPTIONS, "output_dir": "dem"}, "output_dir", id="out"),
        pytest.param(
            CHECK,
            {"product": "nmt", "geometry": "area.gpkg", "resolution": "1m"},
            "geometry",
            id="geometry",
        ),
    ],
)
def test_data_command_path_option_is_forbidden_path_option(
    client, fake_check, url, body, name
):
    response = client.post(url, json=body)

    assert response.status_code == 403
    details = response.json()["details"]
    assert (details["reason"], details["option"]) == ("path_option", name)
    assert fake_check.calls == []


def test_sheet_find_geometry_is_forbidden_path_option(client):
    response = client.get(
        "/api/v1/sheet/find",
        params={"geometry": "/etc/passwd", "scale": "1:10000", "sheet_system": "1992"},
    )

    assert response.status_code == 403
    details = response.json()["details"]
    assert (details["reason"], details["option"]) == ("path_option", "geometry")


def test_direct_script_of_a_geometry_line_is_forbidden_path_option(client, fake_check):
    body = {"shell": "bash", "command": GEOMETRY_LINE, "direct": True}

    response = client.post(SCRIPT, json=body)

    assert response.status_code == 403
    details = response.json()["details"]
    assert (details["reason"], details["option"]) == ("path_option", "command")
    assert fake_check.calls == []


def test_kartograf_script_of_a_geometry_line_is_served(client, released):
    response = client.post(SCRIPT, json={"shell": "bash", "command": GEOMETRY_LINE})

    assert response.status_code == 200
    assert response.json()["result"]["kind"] == "kartograf"


@pytest.mark.parametrize(
    "path", [local.path for local in local_commands()], ids=lambda path: path
)
def test_local_command_route_is_forbidden_not_served(client, path):
    responses = [client.request(method, path) for method in ("GET", "POST", "DELETE")]

    assert [r.status_code for r in responses] == [403, 403, 403]
    assert {r.json()["details"]["reason"] for r in responses} == {"not_served"}


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/nothing",
        "/api/v2/server",
        "/api/v1/elevation/download/x",
        "/api/v1/docs/other",
        "/api/v1/docs/index.html",
        "/docs",
        "/redoc",
    ],
)
def test_unknown_route_is_not_found_unknown_route(client, path):
    response = client.get(path)

    assert response.status_code == 404
    problem = response.json()
    assert (problem["code"], problem["details"]) == (
        "not_found",
        {"reason": "unknown_route", "route": path},
    )


@pytest.mark.parametrize(
    ("method", "path", "allowed"),
    [
        ("GET", DOWNLOAD, ["POST"]),
        ("POST", "/api/v1/sheet/parse", ["GET", "HEAD"]),
        ("DELETE", "/api/v1/server", ["GET", "HEAD"]),
    ],
)
def test_wrong_method_is_method_not_allowed_with_allow(client, method, path, allowed):
    response = client.request(method, path)

    assert response.status_code == 405
    allow = [part.strip() for part in response.headers["allow"].split(",")]
    assert sorted(allow) == allowed
    problem = response.json()
    assert problem["code"] == "method_not_allowed"
    assert (problem["details"]["method"], sorted(problem["details"]["allowed"])) == (
        method,
        allowed,
    )


# --- the problem documents -----------------------------------------------------


@pytest.mark.parametrize(
    ("method", "url", "body", "code"),
    [
        pytest.param("GET", "/api/v1/sheet/parse", None, "validation_error", id="400"),
        pytest.param("POST", DOWNLOAD, OPTIONS, "forbidden", id="403"),
        pytest.param("GET", "/api/v1/nothing", None, "not_found", id="404"),
        pytest.param("GET", DOWNLOAD, None, "method_not_allowed", id="405"),
    ],
)
def test_problem_status_and_title_follow_the_registry(client, method, url, body, code):
    entry = _registry()[code]

    response = client.request(method, url, json=body)

    path = url.split("?")[0]
    assert response.status_code == entry["http_status"]
    assert response.headers["content-type"] == PROBLEM
    problem = response.json()
    assert {key: problem[key] for key in ("type", "title", "status", "instance")} == {
        "type": f"{REGISTRY_PAGE}#{code}",
        "title": entry["title_en"],
        "status": entry["http_status"],
        "instance": path,
    }
    assert problem["code"] == code
    assert isinstance(problem["detail"], str) and problem["detail"]


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        pytest.param("GET", "/api/v1/sheet/parse", None, id="validation"),
        pytest.param("POST", DOWNLOAD, OPTIONS, id="forbidden"),
        pytest.param("GET", "/api/v1/nothing", None, id="not_found"),
    ],
)
def test_problem_texts_follow_accept_language(client, method, url, body):
    english = client.request(method, url, json=body)
    polish = client.request(
        method, url, json=body, headers={"Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5"}
    )

    assert (
        english.headers["content-language"],
        polish.headers["content-language"],
    ) == (
        "en",
        "pl",
    )
    assert english.headers["vary"] == polish.headers["vary"] == "Accept-Language"
    en, pl = english.json(), polish.json()
    assert (en["title"], pl["title"]) == (
        _registry()[en["code"]]["title_en"],
        _registry()[en["code"]]["title_pl"],
    )
    assert en["detail"] != pl["detail"]
    texts = {"title", "detail", "hint", "errors"}
    assert {k: v for k, v in en.items() if k not in texts} == {
        k: v for k, v in pl.items() if k not in texts
    }
    assert [(e["pointer"], e["type"]) for e in en.get("errors", [])] == [
        (e["pointer"], e["type"]) for e in pl.get("errors", [])
    ]


@pytest.mark.parametrize(
    ("header", "lang"),
    [
        ("en;q=0.5, pl;q=0.9", "pl"),
        ("pl;q=0.4, de;q=0.8", "en"),
        ("pl;q=0, en", "en"),
        ("PL", "pl"),
        ("pl;q=nonsense, en;q=0.1", "en"),
    ],
)
def test_problem_language_is_the_preferred_of_accept_language(client, header, lang):
    response = client.get("/api/v1/nothing", headers={"Accept-Language": header})

    assert response.headers["content-language"] == lang


def test_document_answer_is_the_english_envelope(client):
    response = client.get(
        "/api/v1/sheet/parse",
        params={"sheet": SHEET},
        headers={"Accept-Language": "pl"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.headers["content-language"] == "en"
    envelope = response.json()
    assert (envelope["schema"], envelope["command"], envelope["check"]) == (
        "kartograf-result/1",
        "sheet parse",
        False,
    )


def test_validation_error_points_into_the_query(client):
    response = client.get("/api/v1/sheet/parse")

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [(e["pointer"], e["type"]) for e in errors] == [
        ("/query/sheet", "missing_option")
    ]


def test_validation_error_points_into_the_body(client, fake_check):
    response = client.post(CHECK, json={"product": "nmt", "resolution": "1m"})

    assert response.status_code == 400
    problem = response.json()
    pointers = [error["pointer"] for error in problem["errors"]]
    assert pointers == ["/body/sheet", "/body/bbox", "/body/geometry"]
    assert {error["message"] for error in problem["errors"]} == {problem["detail"]}
    assert fake_check.calls == []


# --- the options of a query and of a body --------------------------------------


def test_query_bbox_joined_by_commas_is_four_numbers(client):
    response = client.get("/api/v1/sheet/find", params=BBOX_QUERY)

    assert response.status_code == 200
    result = response.json()["result"]
    assert result["request"]["bbox"] == [565000.0, 242000.0, 566000.0, 243000.0]
    assert result["count"] > 0


def test_an_old_option_of_a_query_works_and_warns(client):
    query = {**BBOX_QUERY, "bbox_crs": BBOX_QUERY["crs"]}
    del query["crs"]

    new = client.get("/api/v1/sheet/find", params=BBOX_QUERY).json()
    old = client.get("/api/v1/sheet/find", params=query).json()

    (notice,) = old["notices"]
    assert notice["code"] == "deprecated" and new["notices"] == []
    assert "bbox_crs is now crs;" in notice["message"]
    assert old["result"] == new["result"]


def test_a_line_that_asks_for_the_version_is_a_validation_error(client):
    """It was a bare 500: the parser ended the process, as in a terminal."""
    line = {"line": "elevation download --version"}
    response = client.get("/api/v1/commands/parse", params=line)

    assert response.status_code == 400
    assert response.json()["code"] == "validation_error"


def test_query_name_given_twice_is_validation_error(client):
    response = client.get(f"/api/v1/sheet/parse?sheet={SHEET}&sheet=N-34-130-D")

    assert response.status_code == 400
    problem = response.json()
    assert problem["code"] == "validation_error"
    assert [error["pointer"] for error in problem["errors"]] == ["/query/sheet"]


@pytest.mark.parametrize(
    ("url", "name"),
    [
        pytest.param("/api/v1/commands/format?command=x", "command", id="option"),
        pytest.param("/api/v1/commands/format?check=true", "check", id="check_no_plan"),
        pytest.param(f"{CHECK}&product=nmt", "product", id="data_command"),
        pytest.param(f"{DOWNLOAD}?check=maybe", "check", id="check_no_switch"),
    ],
)
def test_post_query_other_than_check_is_validation_error(client, fake_check, url, name):
    response = client.post(url, json=OPTIONS)

    assert response.status_code == 400
    problem = response.json()
    assert (problem["code"], problem["details"]["option"]) == (
        "validation_error",
        name,
    )
    assert [error["pointer"] for error in problem["errors"]] == [f"/query/{name}"]
    assert fake_check.calls == []


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"{", id="not_json"),
        pytest.param(b"[1, 2]", id="array"),
        pytest.param(b'"text"', id="string"),
    ],
)
def test_post_body_not_a_json_object_is_validation_error(client, content):
    response = client.post(
        "/api/v1/commands/format",
        content=content,
        headers=JSON,
    )

    assert response.status_code == 400
    assert response.json()["code"] == "validation_error"


def test_post_body_over_the_limit_is_body_too_large(client):
    body = b" " * (BODY_MAX_BYTES + 1)

    declared = client.post(SCRIPT, content=body, headers=JSON)
    streamed = client.post(
        SCRIPT, content=iter([body[:1024], body[1024:]]), headers=JSON
    )

    assert [declared.status_code, streamed.status_code] == [400, 400]
    assert {r.json()["details"]["reason"] for r in (declared, streamed)} == {
        "body_too_large"
    }


def test_post_body_at_the_limit_is_read(client):
    text = json.dumps({"command": "sheet parse", "options": {"sheet": SHEET}})
    body = text.encode("ascii").ljust(BODY_MAX_BYTES)

    response = client.post("/api/v1/commands/format", content=body, headers=JSON)

    assert response.status_code == 200
    assert response.json()["command"] == "commands format"


# --- the plan of a data command ------------------------------------------------


@pytest.mark.parametrize(
    ("url", "body"),
    [
        pytest.param(CHECK, OPTIONS, id="query"),
        pytest.param(DOWNLOAD, {**OPTIONS, "check": True}, id="body"),
    ],
)
def test_data_command_check_answers_the_detached_plan(client, fake_check, url, body):
    response = client.post(url, json=body)

    assert response.status_code == 200
    envelope = response.json()
    assert (envelope["command"], envelope["check"]) == ("elevation download", True)
    assert envelope["result"]["schema"] == "kartograf-plan/1"
    assert fake_check.calls == [
        ("elevation download", OPTIONS, True, _state(client).cache)
    ]


@pytest.mark.parametrize(
    ("units", "status"),
    [
        pytest.param(("A", "B"), 200, id="at_the_bound"),
        pytest.param(("A", "B", "A", "B"), 200, id="distinct_units"),
        pytest.param(("A", "B", "C"), 400, id="over_the_bound"),
    ],
)
def test_plan_units_are_bounded_by_plan_max_units(
    open_server, fake_check, units, status
):
    client = open_server({"plan_max_units": 2})
    fake_check.units = units

    response = client.post(CHECK, json=OPTIONS)

    assert response.status_code == status
    if status == 400:
        problem = response.json()
        assert (problem["code"], problem["details"]["reason"]) == (
            "validation_error",
            "too_many_units",
        )
        assert problem["details"]["allowed"] == ["2"]


def test_direct_script_of_a_line_is_bounded_by_plan_max_units(open_server, fake_check):
    client = open_server({"plan_max_units": 1})
    fake_check.units = ("A", "B")

    response = client.post(
        SCRIPT, json={"shell": "bash", "command": LINE, "direct": True}
    )

    assert response.status_code == 400
    assert response.json()["details"]["reason"] == "too_many_units"


# --- the limits ------------------------------------------------------------------


def test_plan_limit_refuses_the_next_plan_until_the_window_ends(
    open_server, fake_check
):
    clock = Clock()
    client = open_server({"plan_limit": 2, "plan_window": 600}, clock=clock)
    client.post(CHECK, json=OPTIONS)
    clock.now += 100
    client.post(CHECK, json=OPTIONS)

    refused = client.post(CHECK, json=OPTIONS)
    clock.now += 500
    again = client.post(CHECK, json=OPTIONS)

    assert refused.status_code == 429
    assert refused.headers["retry-after"] == "500"
    problem = refused.json()
    assert (problem["code"], problem["details"]["reason"]) == (
        "rate_limited",
        "plan_limit",
    )
    assert again.status_code == 200
    assert len(fake_check.calls) == 3


def test_plan_limit_a_refused_or_invalid_request_costs_no_plan(open_server, fake_check):
    client = open_server({"plan_limit": 1})
    statuses = [
        client.post(CHECK, json={"product": "nmt"}).status_code,
        client.post(DOWNLOAD, json=OPTIONS).status_code,
        client.post(CHECK, json={**OPTIONS, "workers": 2}).status_code,
        client.post(CHECK, json={**OPTIONS, "root": "/srv"}).status_code,
        client.post(f"{CHECK}&x=1", json=OPTIONS).status_code,
    ]

    first = client.post(CHECK, json=OPTIONS)
    second = client.post(CHECK, json=OPTIONS)

    assert statuses == [400, 403, 403, 403, 400]
    assert (first.status_code, second.status_code) == (200, 429)


def test_plan_limit_counts_a_direct_script_of_a_line(open_server, fake_check):
    client = open_server({"plan_limit": 1})
    client.post(CHECK, json=OPTIONS)

    response = client.post(
        SCRIPT, json={"shell": "bash", "command": LINE, "direct": True}
    )

    assert response.status_code == 429
    assert response.json()["details"]["reason"] == "plan_limit"


def test_plan_limit_does_not_count_a_script_that_plans_nothing(
    open_server, fake_check, released
):
    client = open_server({"plan_limit": 1})
    plan = json.loads(_plan((SHEET,)).to_json())
    scripts = [
        client.post(SCRIPT, json={"shell": "bash", "plan": plan, "direct": True}),
        client.post(SCRIPT, json={"shell": "bash", "command": LINE}),
    ]

    response = client.post(CHECK, json=OPTIONS)

    assert [r.status_code for r in scripts] == [200, 200]
    assert response.status_code == 200


def test_request_limit_refuses_a_client_over_it(open_server):
    client = open_server({"request_limit": 2, "request_window": 60})
    first = {"X-Forwarded-For": VISITOR}
    other = {"X-Forwarded-For": "198.51.100.99"}
    client.get("/api/v1/server", headers=first)
    client.get("/api/v1/nothing", headers=first)

    refused = client.get("/api/v1/server", headers=first)
    served = client.get("/api/v1/server", headers=other)

    assert refused.status_code == 429
    assert refused.headers["retry-after"] == "60"
    problem = refused.json()
    assert (problem["code"], problem["details"]["reason"]) == (
        "rate_limited",
        "request_limit",
    )
    assert served.status_code == 200


def test_request_limit_ignores_forwarded_for_of_an_untrusted_peer(open_server):
    client = open_server({"request_limit": 2}, peer="203.0.113.50")

    statuses = [
        client.get("/api/v1/server", headers={"X-Forwarded-For": f"198.51.100.{n}"})
        for n in range(3)
    ]

    assert [r.status_code for r in statuses] == [200, 200, 429]


# --- the uptime path (Nogat AGI-6.11) ----------------------------------------------


@pytest.mark.parametrize("prefix", ["", "/kartograf"])
def test_health_answers_get_and_head_ok_never_stored(settings, prefix):
    app = create_app(settings)
    host = Starlette(routes=[Mount(prefix, app=app)]) if prefix else app

    with TestClient(host, client=(VISITOR, 50000)) as client:
        got = client.get(f"{prefix}/health")
        head = client.head(f"{prefix}/health?probe=1")

    for answer in (got, head):
        assert answer.status_code == 200
        assert answer.headers["cache-control"] == "no-store"
        assert answer.headers["content-type"] == "application/json"
    assert got.json() == {
        "status": "ok",
        "app": "kartograf",
        "version": build_version(),
    }
    assert head.content == b""


def test_health_is_neither_limited_nor_counted(open_server):
    client = open_server({"request_limit": 1})

    answers = [client.get("/health") for _ in range(50)]
    answers += [client.head("/health") for _ in range(50)]
    totals = _state(client).stats.snapshot()  # type: ignore[union-attr]
    admitted = client.get("/api/v1/server")

    assert {answer.status_code for answer in answers} == {200}
    assert totals["visitors"] == 0
    assert admitted.status_code == 200


def test_health_reads_no_metadata_cache(open_server, tmp_path):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("", encoding="utf-8")
    client = open_server({"cache_path": blocker / "metadata.db"})

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


# --- the API page (Nogat AGI-6.12) -------------------------------------------------


def _api_page_csp_is_self_only(csp: str) -> bool:
    """Whether a CSP names no other origin, scheme or inline code."""
    return "default-src 'self'" in csp and not re.search(r"[:*]|unsafe-", csp)


@pytest.mark.parametrize("prefix", ["", "/kartograf"])
def test_api_page_serves_the_kits_three_files_as_they_are(settings, prefix):
    app = create_app(settings)
    host = Starlette(routes=[Mount(prefix, app=app)]) if prefix else app
    packaged = {path.name for path in PACKAGED.iterdir() if path.is_file()}

    with TestClient(host, client=(VISITOR, 50000)) as client:
        answers = [
            (client.get(f"{prefix}{path}"), client.head(f"{prefix}{path}"), name, type_)
            for path, name, type_ in API_PAGE
        ]
        document = client.get(urljoin(f"{prefix}/api/v1/docs/", "../openapi.json"))

    assert packaged == set(API_PAGE_KIT)
    for got, head, name, type_ in answers:
        assert (got.status_code, head.status_code) == (200, 200)
        assert got.content == PACKAGED.joinpath(name).read_bytes()
        assert hashlib.sha256(got.content).hexdigest() == API_PAGE_KIT[name]
        assert head.content == b""
        for answer in (got, head):
            assert answer.headers["content-type"] == type_
            assert answer.headers["cache-control"] == "no-cache"
            assert answer.headers["etag"] == got.headers["etag"]
            assert _api_page_csp_is_self_only(answer.headers["content-security-policy"])
    assert document.status_code == 200
    assert not [path for path in document.json()["paths"] if "/docs" in path]


@pytest.mark.parametrize("prefix", ["", "/kartograf"])
def test_api_page_without_its_slash_is_a_relative_308(settings, prefix):
    app = create_app(settings)
    host = Starlette(routes=[Mount(prefix, app=app)]) if prefix else app

    with TestClient(host, client=(VISITOR, 50000), follow_redirects=False) as client:
        moved = [
            client.get(f"{prefix}/api/v1/docs"),
            client.head(f"{prefix}/api/v1/docs"),
        ]

    for answer in moved:
        assert answer.status_code == 308
        assert answer.headers["location"] == "docs/"
        target = urljoin(str(answer.url), answer.headers["location"])
        assert target == f"http://testserver{prefix}/api/v1/docs/"


def test_api_page_file_is_revalidated_by_its_etag(client):
    path = "/api/v1/docs/nogat-api-docs.js"
    first = client.get(path)

    kept = client.get(path, headers={"If-None-Match": first.headers["etag"]})
    changed = client.get(path, headers={"If-None-Match": '"an-older-release"'})

    assert (kept.status_code, kept.content) == (304, b"")
    assert kept.headers["etag"] == first.headers["etag"]
    assert kept.headers["cache-control"] == "no-cache"
    assert (changed.status_code, changed.content) == (200, first.content)


# --- the daily totals ------------------------------------------------------------


def test_stats_count_visitors_and_analyses(client, fake_check, released):
    client.get("/api/v1/openapi.json", headers={"User-Agent": "Firefox/130.0"})
    client.get("/api/v1/openapi.json", headers={"User-Agent": "Firefox/130.0"})
    client.get("/api/v1/openapi.json", headers={"User-Agent": "curl/8.5.0"})
    client.post(CHECK, json=OPTIONS)
    client.post(SCRIPT, json={"shell": "bash", "command": LINE})
    client.post(DOWNLOAD, json=OPTIONS)  # refused: no analysis
    client.get("/api/v1/sheet/parse", params={"sheet": SHEET})  # no analysis

    snapshot = _state(client).stats.snapshot()  # type: ignore[union-attr]

    assert (snapshot["visitors"], snapshot["analyses_run"]) == (3, 2)


def test_stats_are_written_at_shutdown(settings, fake_check):
    with TestClient(create_app(settings), client=(PROXY, 50000)) as client:
        client.post(CHECK, json=OPTIONS)

    line = json.loads(settings.stats_path.read_text(encoding="utf-8"))
    assert (line["visitors"], line["analyses_run"]) == (1, 1)


# --- script generate ---------------------------------------------------------------


def test_script_generate_kartograf_script_without_network(client, fake_check, released):
    response = client.post(SCRIPT, json={"shell": "bash", "command": LINE})

    assert response.status_code == 200
    result = response.json()["result"]
    assert (result["schema"], result["kind"]) == ("kartograf-script/1", "kartograf")
    assert result["text"].startswith("#!/usr/bin/env bash")
    assert fake_check.calls == []


def test_script_generate_direct_of_a_plan_document_without_network(client, fake_check):
    plan = json.loads(_plan((SHEET,)).to_json())

    response = client.post(SCRIPT, json={"shell": "bash", "plan": plan, "direct": True})

    assert response.status_code == 200
    result = response.json()["result"]
    assert result["kind"] == "direct"
    assert [file["url"] for file in result["files"]] == [
        f"https://example.test/nmt/{SHEET}.asc"
    ]
    assert fake_check.calls == []


def test_script_generate_direct_of_a_line_plans_detached_with_the_server_cache(
    client, fake_check
):
    response = client.post(
        SCRIPT, json={"shell": "bash", "command": LINE, "direct": True}
    )

    assert response.status_code == 200
    assert response.json()["result"]["kind"] == "direct"
    assert [(c[0], c[2], c[3]) for c in fake_check.calls] == [
        ("elevation download", True, _state(client).cache)
    ]


# --- a failure of the server -----------------------------------------------------


def test_unexpected_exception_is_internal_error_without_its_text(
    open_server, monkeypatch
):
    def broken(*args, **kwargs):
        raise RuntimeError("boom at /srv/secret/path")

    monkeypatch.setattr("kartograf.server.calls.check_command", broken)
    client = open_server(raise_server_exceptions=False)

    english = client.post(CHECK, json=OPTIONS)
    polish = client.post(CHECK, json=OPTIONS, headers={"Accept-Language": "pl"})

    assert (english.status_code, polish.status_code) == (500, 500)
    assert english.headers["content-type"] == PROBLEM
    assert [english.json()["detail"], polish.json()["detail"]] == [
        message("server.internal_error", "en"),
        message("server.internal_error", "pl"),
    ]
    assert english.json()["code"] == "internal_error"
    for response in (english, polish):
        assert "boom" not in response.text
        assert "secret" not in response.text
        assert "RuntimeError" not in response.text


# --- the access log --------------------------------------------------------------


def test_access_log_has_a_record_per_request_without_the_client(open_server, tmp_path):
    directory = tmp_path / "logs"
    log = ServerLog("kartograf", "0.9.0", directory, stream=io.StringIO())
    log.start()
    try:
        client = open_server(log=log)
        forwarded = {"X-Forwarded-For": VISITOR}
        client.get("/api/v1/server", headers=forwarded)
        client.get("/api/v1/nothing", headers=forwarded)
        client.post(DOWNLOAD, json=OPTIONS, headers=forwarded)
    finally:
        log.stop()

    records = [
        json.loads(line)
        for path in sorted(directory.glob("access-*.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert [(r["method"], r["path"], r["status"]) for r in records] == [
        ("GET", "/api/v1/server", 200),
        ("GET", "/api/v1/nothing", 404),
        ("POST", DOWNLOAD, 403),
    ]
    written = "".join(p.read_text(encoding="utf-8") for p in directory.iterdir())
    assert VISITOR not in written
    assert PROXY not in written


# --- the bounds of one call --------------------------------------------------------

SEARCH = "/api/v1/sheet/find"


@pytest.mark.parametrize(
    ("scale", "system", "side"),
    [("1:10000", "1992", 200_000), ("1:500", "2000", 40_000)],
)
def test_sheet_search_ends_past_search_max_sheets(open_server, scale, system, side):
    client = open_server({"search_max_sheets": 60})
    area = {"crs": "EPSG:2180", "scale": scale, "sheet_system": system}

    large = client.get(
        SEARCH,
        params={**area, "bbox": f"500000,400000,{500000 + side},{400000 + side}"},
    )
    small = client.get(SEARCH, params={**area, "bbox": "500000,400000,501000,401000"})

    assert large.status_code == 400
    problem = large.json()
    assert problem["details"]["reason"] == "too_many_units"
    assert problem["details"]["allowed"] == ["60"]
    assert [error["pointer"] for error in problem["errors"]] == ["/query/bbox"]
    assert small.status_code == 200
    assert 0 < len(small.json()["result"]["sheets"]) <= 60


@pytest.mark.parametrize(
    ("sheet", "scale"), [("N-34-130", "1:5000"), ("6.179.12", "1:500")]
)
def test_descendants_of_a_sheet_end_past_search_max_sheets(open_server, sheet, scale):
    client = open_server({"search_max_sheets": 100})

    response = client.get(
        "/api/v1/sheet/parse", params={"sheet": sheet, "descendants": scale}
    )

    assert response.status_code == 400
    assert response.json()["details"]["reason"] == "too_many_units"
    assert response.json()["details"]["option"] == "descendants"


def test_the_whole_poland_at_1_25000_is_within_the_default_bound(client):
    response = client.get(
        SEARCH,
        params={
            "bbox": "171000,133000,862000,775000",
            "crs": "EPSG:2180",
            "scale": "1:25000",
            "sheet_system": "1992",
        },
    )

    assert response.status_code == 200
    assert len(response.json()["result"]["sheets"]) > 20_000


def test_a_plan_of_too_many_sheets_is_refused_before_a_request(
    open_server, monkeypatch
):
    session = Mock(spec=requests.Session)
    monkeypatch.setattr("kartograf.transport.http.make_gugik_session", lambda: session)
    client = open_server({"plan_max_units": 10})

    response = client.post(
        "/api/v1/imagery/download?check=true",
        json={
            "product": "orto",
            "country": "pl",
            "bbox": [600000, 460000, 640000, 500000],
            "crs": "EPSG:2180",
            "sheet_system": "1992",
        },
    )

    assert response.status_code == 400
    assert response.json()["details"]["reason"] == "too_many_units"
    assert session.mock_calls == []


def test_a_plan_ends_at_plan_max_requests(open_server, monkeypatch):
    made = []

    def endless(*args: object, **kwargs: object) -> None:
        while True:
            count_request()
            made.append(1)

    monkeypatch.setattr("kartograf.server.calls.check_command", endless)
    client = open_server({"plan_max_requests": 7})

    responses = [client.post(CHECK, json=OPTIONS) for _ in range(2)]

    assert [response.status_code for response in responses] == [400, 400]
    assert responses[0].json()["details"]["reason"] == "too_many_requests"
    assert len(made) == 14


@pytest.fixture
def asked(monkeypatch) -> list[dict[str, object]]:
    """The options of the queries run, each answered with a small document."""
    options: list[dict[str, object]] = []

    def run(command: str, given: dict[str, object], **_: object) -> CommandResult[Any]:
        options.append(dict(given))
        return wrap(command, _plan((SHEET,)))

    monkeypatch.setattr("kartograf.server.calls.run_command", run)
    return options


AVAILABILITY = "/api/v1/elevation/availability"


def test_availability_counts_by_the_plan_limit(open_server, asked):
    client = open_server({"plan_limit": 2})
    params = {"product": "nmt", "sheet": SHEET}

    codes = [client.get(AVAILABILITY, params=params).status_code for _ in range(3)]

    assert codes == [200, 200, 429]
    assert client.get("/api/v1/sheet/parse?sheet=N-34").status_code == 200


def test_availability_does_not_ask_the_source_again_for_a_client(client, asked):
    params = {"product": "nmt", "sheet": SHEET}

    forced = client.get(AVAILABILITY, params={**params, "force": "true"})
    plain = client.get(AVAILABILITY, params={**params, "force": "false"})

    assert (forced.status_code, plain.status_code) == (403, 200)
    details = forced.json()["details"]
    assert (details["reason"], details["option"]) == ("force_option", "force")
    assert len(asked) == 1


COUNTRY = {"product": "bdot10k", "whole_country": True}


@pytest.mark.parametrize(
    ("url", "body"),
    [
        pytest.param("/api/v1/landcover/download?check=true", COUNTRY, id="plan"),
        pytest.param(
            SCRIPT,
            {
                "shell": "bash",
                "command": "landcover download --product bdot10k --whole-country"
                " --format SHP -o ./out",
                "direct": True,
            },
            id="direct_script",
        ),
    ],
)
def test_only_a_public_server_refuses_the_plan_of_every_package_of_a_country(
    client, fake_check, url, body
):
    own = client.post(url, json=body)
    _state(client).public = True
    public = client.post(url, json=body)

    assert own.status_code == 200 and len(fake_check.calls) == 1
    problem = public.json()
    assert (public.status_code, problem["code"]) == (403, "forbidden")
    assert problem["details"]["reason"] == "whole_country_plan"
    assert "own machine" in problem["hint"]


def test_a_public_server_plans_an_area_and_a_national_file(client, fake_check):
    _state(client).public = True
    url = "/api/v1/landcover/download?check=true"
    area = {"product": "bdot10k", "teryt": "1465"}
    national = {
        "product": "zabaged",
        "whole_country": True,
        "horizontal_crs": "EPSG:5514",
    }

    assert client.post(url, json=area).status_code == 200
    assert client.post(url, json=national).status_code == 200


@pytest.mark.parametrize("turns", [2, 3])
def test_the_calls_of_one_client_wait_for_its_turns(settings, turns):
    async def scenario() -> None:
        state = ServerState(dataclasses.replace(settings, client_calls=turns))
        running: list[str] = []
        release = asyncio.Event()

        async def call(name: str) -> None:
            async with state.turn(Client(name)):
                running.append(name)
                await release.wait()

        tasks = [asyncio.create_task(call("latarnik")) for _ in range(turns + 2)]
        await asyncio.sleep(0.01)
        assert len(running) == turns
        tasks.append(asyncio.create_task(call(VISITOR)))
        await asyncio.sleep(0.01)
        assert running[-1] == VISITOR
        release.set()
        await asyncio.gather(*tasks)

        assert len(running) == turns + 3
        assert state._turns == {}
        state.close()

    asyncio.run(scenario())


# --- a query and a body that cannot be read ------------------------------------------


def test_a_number_of_thousands_of_digits_is_validation_error(client):
    response = client.get(
        AVAILABILITY, params={"product": "nmt", "sheet": SHEET, "year": "9" * 5000}
    )

    assert response.status_code == 400
    assert response.json()["details"]["option"] == "year"


@pytest.mark.parametrize("depth", [500, 200_000])
def test_a_deeply_nested_body_is_validation_error(client, depth):
    body = b'{"command": "sheet parse", "options": {"sheet": %s}}' % (
        b"[" * depth + b"]" * depth
    )

    response = client.post("/api/v1/commands/format", content=body, headers=JSON)

    assert response.status_code == 400
    assert response.json()["code"] == "validation_error"


@pytest.mark.parametrize("given", ["text/plain", "application/x-www-form-urlencoded"])
def test_a_body_of_another_type_is_validation_error(client, fake_check, given):
    response = client.post(
        CHECK, content=json.dumps(OPTIONS), headers={"Content-Type": given}
    )

    assert response.status_code == 400
    assert response.json()["details"]["reason"] == "content_type"
    assert fake_check.calls == []


def test_json_with_a_charset_is_read(client, fake_check):
    response = client.post(
        CHECK,
        content=json.dumps(OPTIONS),
        headers={"Content-Type": "application/json; charset=utf-8"},
    )

    assert response.status_code == 200


def test_a_body_that_does_not_arrive_is_given_up(settings, monkeypatch):
    async def scenario() -> None:
        monkeypatch.setattr(server_app, "BODY_SECONDS", 0.05)
        app = create_app(settings)
        sent = []

        async def receive() -> dict[str, object]:
            await asyncio.sleep(30)
            raise AssertionError

        async def send(event: dict[str, object]) -> None:
            sent.append(event)

        scope = {
            "type": "http",
            "method": "POST",
            "path": SCRIPT,
            "raw_path": SCRIPT.encode(),
            "root_path": "",
            "query_string": b"",
            "headers": [(b"host", b"localhost")],
            "client": (VISITOR, 1),
            "server": ("localhost", 80),
            "scheme": "http",
        }
        await asyncio.wait_for(app(scope, receive, send), 10)  # type: ignore[arg-type]

        assert sent[0]["status"] == 400
        assert b"body_timeout" in cast(bytes, sent[1]["body"])
        app.state.server.close()

    asyncio.run(scenario())


# --- the names of the server and the pages of other sites ---------------------------


@pytest.mark.parametrize(
    ("host", "status"),
    [
        ("localhost:8065", 200),
        ("127.0.0.1:8065", 200),
        ("[::1]:8065", 200),
        ("192.168.1.20:8065", 403),
        ("192.0.2.7:8065", 200),
        ("Kartograf.example:443", 200),
        ("other.example", 403),
        ("kartograf.example.other.example", 403),
        ("", 403),
        ("[", 403),
    ],
)
def test_the_server_answers_at_its_names_only(open_server, host, status):
    client = open_server(
        {"hosts": ("https://kartograf.example/", "http://192.0.2.7:8065/")}
    )

    response = client.get("/api/v1/server", headers={"Host": host})

    assert response.status_code == status
    assert client.get("/health", headers={"Host": host}).status_code == 200
    if status == 403:
        assert response.json()["details"]["reason"] == "invalid_host"


@pytest.mark.parametrize(
    ("site", "status"),
    [
        ("cross-site", 403),
        ("same-origin", 200),
        ("none", 200),
        (None, 200),
    ],
)
def test_a_post_of_another_sites_page_is_forbidden(client, fake_check, site, status):
    headers = {} if site is None else {"Sec-Fetch-Site": site}

    response = client.post(CHECK, json=OPTIONS, headers=headers)

    assert response.status_code == status
    assert client.get("/api/v1/server", headers=headers).status_code == 200
    assert len(fake_check.calls) == (status == 200)
    if status == 403:
        assert response.json()["details"]["reason"] == "cross_site"
