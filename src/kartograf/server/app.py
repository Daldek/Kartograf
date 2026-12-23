"""
The Starlette application of ``kartograf server`` (ADR-063 decisions 2, 7 and 8).

``create_app`` serves ``GET /health`` for an uptime monitor (Nogat AGI-6.11, standard
1.11), ``GET /api/v1/server`` (``nogat-server/1``), ``GET /api/v1/openapi.json`` and
the route of every command whose catalog entry has a ``rest``
(``kartograf.server.routes``): a ``GET`` reads its options from the query, a ``POST``
from a JSON object (``application/json``, at most ``BODY_MAX_BYTES``, received in
``BODY_SECONDS``), and a data command takes
``?check=true``. The answer is the envelope ``kartograf-result/1`` as ``--json``
prints it, ``Content-Language: en`` (AGI-9.2); an error is
``application/problem+json`` in the language of ``Accept-Language``
(``kartograf.server.problems``): ``404 not_found`` for a path that is no route,
``405 method_not_allowed`` with ``Allow`` for another method, ``403 forbidden``
(``not_served``) for a command of the user's own store, cache or settings, ``500
internal_error`` with a fixed text for a failure of the server, whose cause goes to
the application log.

``/health`` answers ``200`` with ``{"status": "ok", "app": "kartograf", "version":
...}`` and ``Cache-Control: no-store``, without authentication; it reads neither the
metadata cache nor anything else of the server, asks no provider, and is neither
limited nor counted (it is not under ``/api/`` nor a page); the access log records it
as any request. It is not an ``/api/v1`` route, so the OpenAPI document leaves it out.

``/api/v1/docs/`` is the kit's API page, which draws ``/api/v1/openapi.json`` (Nogat
AGI-6.12, standard 1.11): its three files, the kit's copies in ``server/nogat/``, read
once and answered from memory with their own Content-Security-Policy, ``/api/v1/docs``
a ``308`` to it. Like ``/health``, the OpenAPI document leaves them out.

Every request under ``/api/`` is a request of its client (the address of the
connection, or of ``X-Forwarded-For`` from a trusted proxy, AGI-6.9): it counts its
visitor in the daily totals and the request limit (``429 rate_limited`` with
``Retry-After``). A plan, a script that plans and a query that asks a source also
count by the plan limit; a plan answered and a script generated count as
``analyses_run``. The library calls run in worker threads, at most ``NETWORK_CALLS`` of
them with the network and ``SEARCH_CALLS`` searches of sheets at once, and of one client
``CLIENT_CALLS`` of both, its further ones waiting (``kartograf.server.calls``).

A request for a name that is not the server's, and a ``POST`` that a page of another
site sends, are ``403 forbidden`` (``_Guard``: ``invalid_host``, ``cross_site``) before
they are counted.
With a ``ServerLog`` the outermost middleware is Nogat's ``AccessLog`` (DEV-12.8).
The daily totals are written every ``FLUSH_S`` and at shutdown, when the metadata
cache is closed too.

With a ``Page`` (``kartograf gui serve``, ADR-063 decision 9) the application also
serves a GUI: its routes after the API's, its headers on every answer that does not
carry its own (the API page keeps its Content-Security-Policy), its HTML pages
counted like the requests of the API and, when served, as page views (DEV-15.9,
DEV-15.11; a page over the limit gets the page's own ``429``), and its address and
regulamin in ``nogat-server/1``.
"""

import contextlib
import functools
import hashlib
import ipaddress
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib import resources
from typing import Any, Final

import anyio
import anyio.to_thread
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import BaseRoute, Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from kartograf._version import PRODUCER, build_version
from kartograf.catalog.spec import CHECK_OPTION
from kartograf.config import host_name
from kartograf.exceptions import (
    ForbiddenError,
    KartografError,
    MethodNotAllowedError,
    NotFoundError,
    RateLimitedError,
    ValidationError,
)
from kartograf.messages import message, reason
from kartograf.server.calls import (
    NETWORK_CALLS,
    SEARCH_CALLS,
    ServerState,
    prepare,
)
from kartograf.server.nogat_logging import AccessLog, ServerLog
from kartograf.server.openapi import (
    OPENAPI_PATH,
    SERVER_PATH,
    openapi_document,
    server_document,
)
from kartograf.server.problems import (
    PROBLEM_MEDIA_TYPE,
    Location,
    language_of,
    problem,
)
from kartograf.server.routes import (
    API_BASE,
    LocalCommand,
    ServedCommand,
    local_commands,
    query_options,
    served_commands,
)
from kartograf.server.settings import ServerSettings
from kartograf.server.stats import FLUSH_S, DailyStats

__all__ = ["BODY_MAX_BYTES", "Page", "create_app"]

BODY_MAX_BYTES: Final = 4 * 1024 * 1024
"""The largest body of a request (a saved plan of ``script generate`` among them)."""
BODY_SECONDS: Final = 60.0
"""The longest the body of a request may take to arrive [s]."""
_UNSAFE: Final = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_OTHER_SITES: Final = frozenset({"cross-site", "same-site"})
"""``Sec-Fetch-Site`` of a request that a page of another origin sends."""
_COUNTED_PREFIX: Final = "/api/"
_HEALTH_PATH: Final = "/health"
_JSON: Final = "application/json"
_ALL_METHODS: Final = ("GET", "POST", "PUT", "PATCH", "DELETE")
_TRUE: Final = frozenset({"true", "1"})
_FALSE: Final = frozenset({"false", "0"})
_PAGE_VIEWS: Final = "page_views"
_OK: Final = 200
_NOT_MODIFIED: Final = 304
_API_DOCS_PATH: Final = f"{API_BASE}/docs/"
_API_DOCS_CSP: Final = (
    "default-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)
_API_DOCS_FILES: Final = (
    ("", "nogat-api-docs.html", "text/html; charset=utf-8"),
    ("nogat-api-docs.js", "nogat-api-docs.js", "text/javascript; charset=utf-8"),
    ("nogat-api-docs.css", "nogat-api-docs.css", "text/css; charset=utf-8"),
)

Endpoint = Callable[[Request], Awaitable[Response]]


@dataclass(frozen=True)
class Page:
    """A GUI the application serves beside the API (``kartograf gui serve``).

    Attributes
    ----------
    routes : sequence of BaseRoute
        Its routes, after those of the API: its settings, its regulamin, its files
        (a mount of ``/``, last).
    paths : frozenset of str
        The paths of its HTML pages: a request of one counts like a request of the
        API (the visitors and the request limit) and, answered ``200``, as a page view
        (DEV-15.9, DEV-15.11). Its other files are not counted.
    refusal : callable
        ``(request, error) -> Response``: the answer of a page over the request
        limit, ``429`` with ``Retry-After`` (DEV-15.9).
    headers : Mapping of str to str
        Headers of every answer: the Content-Security-Policy and the other security
        headers of the GUI.
    gui : str
        Its address, ``gui`` of the entry of ``nogat-server/1``.
    terms : Mapping of str to str, optional
        ``{url, version}`` of its regulamin, ``terms`` of that entry; ``None``: none.
    """

    routes: Sequence[BaseRoute]
    paths: frozenset[str]
    refusal: Callable[[Request, RateLimitedError], Response]
    headers: Mapping[str, str]
    gui: str
    terms: Mapping[str, str] | None = None


def _client(request: Request, state: ServerState) -> str:
    """Return the address of the client of a request (AGI-6.9)."""
    peer = request.client.host if request.client is not None else None
    forwarded = ", ".join(request.headers.getlist("x-forwarded-for")) or None
    return state.client(peer, forwarded)


def _problem_response(
    error: BaseException,
    request: Request,
    *,
    command: str | None = None,
    given: Mapping[str, object] | None = None,
    location: Location = "body",
    headers: Mapping[str, str] | None = None,
) -> Response:
    """Return the ``application/problem+json`` answer of an error.

    Its texts follow ``Accept-Language``; ``Content-Language`` and ``Vary`` say so
    (AGI-6.4). ``rate_limited`` carries ``Retry-After``.
    """
    lang = language_of(request.headers.get("accept-language"))
    body = problem(
        error,
        instance=request.url.path,
        lang=lang,
        command=command,
        given=given,
        location=location,
    )
    sent = {"Content-Language": lang, "Vary": "Accept-Language", **(headers or {})}
    if isinstance(error, RateLimitedError):
        sent["Retry-After"] = str(error.retry_after_s)
    status = body["status"]
    assert isinstance(status, int)  # problem() writes the registry's status
    return JSONResponse(
        body, status_code=status, media_type=PROBLEM_MEDIA_TYPE, headers=sent
    )


def _document_response(body: bytes) -> Response:
    """Return the answer of a JSON document whose texts are English (AGI-9.2)."""
    return Response(body, media_type=_JSON, headers={"Content-Language": "en"})


def _check_of(request: Request, served: ServedCommand) -> bool:
    """Return ``check`` of the query of a ``POST``, its only parameter.

    Raises
    ------
    ValidationError
        Another parameter (the options of a ``POST`` are its body), ``check`` of a
        command that plans nothing, or a ``check`` that is no switch.
    """
    check = False
    for name, value in request.query_params.multi_items():
        if name != CHECK_OPTION or not served.plans:
            raise ValidationError(
                message("server.query_in_post", name=name, route=request.url.path),
                option=name,
            )
        word = value.strip().lower()
        if word not in _TRUE | _FALSE:
            raise ValidationError(
                message("server.check_not_switch", value=value), option=CHECK_OPTION
            )
        check = word in _TRUE
    return check


async def _body(request: Request, served: ServedCommand) -> dict[str, object]:
    """Return the options of a ``POST``: its body, a JSON object (empty: none).

    Raises
    ------
    ValidationError
        A body larger than ``BODY_MAX_BYTES`` (``body_too_large``) or not received in
        ``BODY_SECONDS`` (``body_timeout``), another ``Content-Type`` than
        ``application/json`` (``content_type``), no JSON, or JSON that is no object.
    """
    declared = request.headers.get("content-length", "")
    too_large = ValidationError(
        message("server.body_too_large", limit=BODY_MAX_BYTES), reason="body_too_large"
    )
    if declared.isdigit() and int(declared) > BODY_MAX_BYTES:
        raise too_large
    data = bytearray()
    try:
        with anyio.fail_after(BODY_SECONDS):
            async for chunk in request.stream():
                data += chunk
                if len(data) > BODY_MAX_BYTES:
                    raise too_large
    except TimeoutError as error:
        raise ValidationError(
            message("server.body_timeout", seconds=round(BODY_SECONDS)),
            reason="body_timeout",
        ) from error
    if not data.strip():
        return {}
    given = request.headers.get("content-type", "").partition(";")[0].strip()
    if given.lower() != _JSON:
        raise ValidationError(
            message(
                "server.body_not_json_type",
                route=request.url.path,
                given=given or "-",
            ),
            reason="content_type",
        )
    try:
        value = json.loads(bytes(data))
    except ValueError as error:
        raise ValidationError(
            message("server.body_not_json", error=reason(error))
        ) from error
    if not isinstance(value, dict):
        raise ValidationError(
            message(
                "server.body_not_object",
                route=request.url.path,
                command=served.command.id,
            )
        )
    return value


def _command_endpoint(
    served: ServedCommand,
    state: ServerState,
    network: anyio.CapacityLimiter,
    searches: anyio.CapacityLimiter,
) -> Endpoint:
    """Return the endpoint of the route of a served command."""
    location: Location = "query" if served.rest.method == "GET" else "body"

    async def endpoint(request: Request) -> Response:
        options: dict[str, object] = {}
        # the query of a POST is read before its body: a mistake in it is the query's
        where: Location = "query"
        try:
            if location == "query":
                check = False
                options = query_options(served, request.query_params.multi_items())
            else:
                check = _check_of(request, served)
                where = location
                options = await _body(request, served)
            call = await anyio.to_thread.run_sync(
                functools.partial(prepare, served, options, check=check, state=state)
            )
            address = _client(request, state)
            if call.limited:
                state.hit_plan(address)

            def answer() -> bytes:
                return call.run().to_json(indent=None).encode("utf-8")

            limiter = network if call.network else searches if call.searches else None
            turn = state.turn(address) if limiter else contextlib.nullcontext()
            async with turn:
                body = await anyio.to_thread.run_sync(answer, limiter=limiter)
        except (KartografError, RecursionError) as failure:
            if isinstance(failure, KartografError):
                error = failure
            else:
                error, options = ValidationError(message("server.body_too_deep")), {}
            return _problem_response(
                error,
                request,
                command=served.command.id,
                given=options,
                location=where,
            )
        if call.counted:
            state.count_analysis()
        return _document_response(body)

    return endpoint


def _not_served_endpoint(local: LocalCommand) -> Endpoint:
    """Return the endpoint of a command the server does not serve (``forbidden``)."""
    command = local.command.id

    async def endpoint(request: Request) -> Response:
        error = ForbiddenError(
            message("server.not_served", command=command),
            hint=message("server.not_served_hint", command=command),
            reason="not_served",
        )
        return _problem_response(error, request, command=command)

    return endpoint


async def _http_error(request: Request, error: Exception) -> Response:
    """Answer an error of the routing: no route (404) or another method (405)."""
    assert isinstance(error, HTTPException)  # the handler of HTTPException
    path = request.url.path
    if error.status_code == 405:
        allow = (error.headers or {}).get("Allow", "")
        allowed = [method.strip() for method in allow.split(",") if method.strip()]
        refused = MethodNotAllowedError(
            message(
                "server.method_not_allowed",
                route=path,
                allowed=", ".join(allowed),
                method=request.method,
            ),
            method=request.method,
            allowed=allowed,
        )
        return _problem_response(refused, request, headers={"Allow": allow})
    if error.status_code == 404:
        missing = NotFoundError(
            message("server.unknown_route", route=path),
            reason="unknown_route",
            route=path,
            hint=message("server.unknown_route_hint"),
        )
        return _problem_response(missing, request)
    return _problem_response(error, request)


async def _defect(request: Request, error: Exception) -> Response:
    """Answer a failure of the server: ``internal_error``, the cause in the log."""
    return _problem_response(error, request)


class _Guard:
    """ASGI middleware: the names the server answers to and the pages that may write.

    A request for another ``Host`` than ``localhost``, an IP address or one of
    ``ServerSettings.hosts`` is ``forbidden`` (``invalid_host``), but for ``/health``:
    a page of another site whose name leads here cannot read the server's answers. A
    ``POST``, ``PUT``, ``PATCH`` or ``DELETE`` that a page of another origin sends
    (``Sec-Fetch-Site``) is ``forbidden`` (``cross_site``).
    """

    def __init__(self, app: ASGIApp, hosts: frozenset[str]) -> None:
        self.app = app
        self.hosts = hosts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Refuse a request of another name or another site; pass on the rest."""
        error = self._refusal(Request(scope)) if scope["type"] == "http" else None
        if error is None:
            await self.app(scope, receive, send)
            return
        await _problem_response(error, Request(scope))(scope, receive, send)

    def _refusal(self, request: Request) -> ForbiddenError | None:
        host = request.headers.get("host", "")
        if request.url.path != _HEALTH_PATH and not self._answers(host_name(host)):
            return ForbiddenError(
                message("server.other_host", host=host or "-"),
                hint=message("server.other_host_hint"),
                reason="invalid_host",
            )
        site = request.headers.get("sec-fetch-site", "").strip().lower()
        if request.method in _UNSAFE and site in _OTHER_SITES:
            return ForbiddenError(message("server.cross_site"), reason="cross_site")
        return None

    def _answers(self, name: str) -> bool:
        if name in self.hosts:
            return True
        try:
            ipaddress.ip_address(name)
        except ValueError:
            return False
        return True


class _RequestLimit:
    """ASGI middleware: the request limit and the visitors (DEV-15.9, DEV-15.11).

    Every HTTP request under ``/api/``, and of an HTML page of a ``Page``, counts:
    its visitor in the daily totals and its client's request limit, over which it is
    answered ``429`` with ``Retry-After`` (the problem of ``rate_limited``, or the
    page's refusal) and goes no further. A page answered ``200`` is a page view.
    """

    def __init__(self, app: ASGIApp, state: ServerState, page: Page | None) -> None:
        self.app = app
        self.state = state
        self.page = page

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Count a request of the API or of a page; refuse it over the limit."""
        path = str(scope.get("path", "")) if scope["type"] == "http" else ""
        page = self.page if self.page is not None and path in self.page.paths else None
        if not path.startswith(_COUNTED_PREFIX) and page is None:
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        address = _client(request, self.state)
        stats = self.state.stats
        if stats is not None:
            stats.visit(address, request.headers.get("user-agent", ""))
        try:
            self.state.hit_request(address)
        except RateLimitedError as error:
            if page is not None:
                response = page.refusal(request, error)
            else:
                response = _problem_response(error, request)
            await response(scope, receive, send)
            return
        if page is None or stats is None:
            await self.app(scope, receive, send)
            return

        async def counted(message: Message) -> None:
            if message["type"] == "http.response.start" and message["status"] == _OK:
                stats.count(_PAGE_VIEWS)
            await send(message)

        await self.app(scope, receive, counted)


class _Headers:
    """ASGI middleware: the headers of a ``Page`` on every answer (CSP and others).

    An answer that carries one of them itself keeps its own: the API page's
    Content-Security-Policy names no origin of the base maps (Nogat AGI-6.12).
    """

    def __init__(self, app: ASGIApp, headers: Mapping[str, str]) -> None:
        self.app = app
        self.headers = [
            (name.lower().encode("latin-1"), value.encode("latin-1"))
            for name, value in headers.items()
        ]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Add the headers the answer does not carry to the start of every answer."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def headed(message: Message) -> None:
            if message["type"] == "http.response.start":
                own = list(message.get("headers", []))
                carried = {name.lower() for name, _ in own}
                message["headers"] = [
                    *own,
                    *((n, v) for n, v in self.headers if n not in carried),
                ]
            await send(message)

        await self.app(scope, receive, headed)


async def _flush_every(stats: DailyStats) -> None:
    """Write the daily totals every ``FLUSH_S`` (DEV-15.11)."""
    while True:
        await anyio.sleep(FLUSH_S)
        await anyio.to_thread.run_sync(stats.flush)


def _encoded(document: Mapping[str, Any]) -> bytes:
    """Return a document as compact UTF-8 JSON, the form of every answer."""
    return json.dumps(
        document, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _matches(request: Request, etag: str) -> bool:
    """Return whether ``If-None-Match`` names ``etag`` (weakly) or ``*``."""
    header = request.headers.get("if-none-match")
    if header is None:
        return False
    tags = {tag.strip().removeprefix("W/") for tag in header.split(",")}
    return etag in tags or "*" in tags


def _api_docs_file(name: str, media_type: str) -> Endpoint:
    """Return the endpoint of a file of the API page, read once (Nogat AGI-6.12).

    Nogat's kit 1.6.0 file, copied byte for byte into ``server/nogat/``, answered
    from memory with ``Cache-Control: no-cache``, an ``ETag`` (``304`` to a matching
    ``If-None-Match``) and a Content-Security-Policy that names no other origin.
    """
    body = resources.files("kartograf.server").joinpath("nogat", name).read_bytes()
    etag = f'"{hashlib.sha256(body).hexdigest()}"'
    headers = {
        "Cache-Control": "no-cache",
        "ETag": etag,
        "Content-Security-Policy": _API_DOCS_CSP,
    }

    async def endpoint(request: Request) -> Response:
        if _matches(request, etag):
            return Response(status_code=_NOT_MODIFIED, headers=headers)
        return Response(body, headers={**headers, "Content-Type": media_type})

    return endpoint


async def _to_api_docs(request: Request) -> Response:
    """Answer ``/api/v1/docs``: ``308`` to the page, relative so a prefix stays."""
    return RedirectResponse("docs/", status_code=308)


def create_app(
    settings: ServerSettings | None = None,
    *,
    log: ServerLog | None = None,
    clock: Callable[[], float] = time.monotonic,
    page: Page | None = None,
) -> Starlette:
    """Return the application of ``kartograf server``.

    Parameters
    ----------
    settings : ServerSettings, optional
        The limits and the files (default: the settings in force).
    log : ServerLog, optional
        Nogat's logs; with it the access log is the outermost middleware. ``serve``
        starts and stops it.
    clock : callable, optional
        The monotonic clock of the limits [s]; tests pass their own.
    page : Page, optional
        A GUI to serve beside the API (``kartograf gui serve``).

    Returns
    -------
    Starlette
        The application; ``app.state.server`` is its ``ServerState``.
    """
    settings = ServerSettings.from_config() if settings is None else settings
    state = ServerState(settings, stats=DailyStats(settings.stats_path), clock=clock)
    network = anyio.CapacityLimiter(NETWORK_CALLS)
    searches = anyio.CapacityLimiter(SEARCH_CALLS)
    version = build_version()
    openapi = _encoded(openapi_document(version))
    server = _encoded(
        server_document(version)
        if page is None
        else server_document(version, gui=page.gui, terms=page.terms)
    )
    health = _encoded({"status": "ok", "app": PRODUCER, "version": version})

    async def answer_health(request: Request) -> Response:
        return Response(health, media_type=_JSON, headers={"Cache-Control": "no-store"})

    async def describe_server(request: Request) -> Response:
        return _document_response(server)

    async def describe_api(request: Request) -> Response:
        return _document_response(openapi)

    routes: list[BaseRoute] = [
        Route(_HEALTH_PATH, answer_health, methods=["GET"]),
        Route(SERVER_PATH, describe_server, methods=["GET"]),
        Route(OPENAPI_PATH, describe_api, methods=["GET"]),
        Route(_API_DOCS_PATH.removesuffix("/"), _to_api_docs, methods=["GET"]),
        *(
            Route(
                f"{_API_DOCS_PATH}{path}", _api_docs_file(name, type_), methods=["GET"]
            )
            for path, name, type_ in _API_DOCS_FILES
        ),
        *(
            Route(
                served.rest.path,
                _command_endpoint(served, state, network, searches),
                methods=[served.rest.method],
            )
            for served in served_commands()
        ),
        *(
            Route(local.path, _not_served_endpoint(local), methods=list(_ALL_METHODS))
            for local in local_commands()
        ),
        *(page.routes if page is not None else ()),
    ]

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        try:
            async with anyio.create_task_group() as group:
                if state.stats is not None:
                    group.start_soon(_flush_every, state.stats)
                yield
                group.cancel_scope.cancel()
        finally:
            await anyio.to_thread.run_sync(state.close)

    handlers: dict[Any, Callable[[Request, Exception], Awaitable[Response]]] = {
        HTTPException: _http_error,
        Exception: _defect,
    }
    middleware = [
        Middleware(_Guard, hosts=settings.hosts),
        Middleware(_RequestLimit, state=state, page=page),
    ]
    if page is not None:
        middleware.insert(0, Middleware(_Headers, headers=page.headers))
    app = Starlette(
        routes=routes,
        middleware=middleware,
        exception_handlers=handlers,
        lifespan=lifespan,
    )
    if log is not None:
        app.add_middleware(AccessLog, log=log)
    app.state.server = state
    return app
