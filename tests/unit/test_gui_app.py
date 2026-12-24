"""``kartograf gui serve``: the page beside the API (ADR-063 decision 9).

``create_gui_app`` over Starlette's ``TestClient`` with its files in ``tmp_path``: the
page and its Content-Security-Policy from the base maps offered (DEV-15.15), the
settings of the page, the regulamin of a public GUI only (DEV-15.7), the start page's
Open Graph tags with or without Kartograf's address in ``[nogat] gui`` (DEV-15.18), the
GUI in ``nogat-server/1``, the request limit and the page views of its HTML pages
(DEV-15.9, DEV-15.11), the API page before the page's files under its own CSP (Nogat
AGI-6.12), the types of scripts and styles on a system that maps them otherwise;
``GuiSite.from_config`` refusing a base map setting; and ``serve_gui`` serving the real
application under uvicorn until a signal stops it.
"""

import mimetypes
import signal
import struct
import threading
import urllib.request
from html.parser import HTMLParser
from importlib import resources
from pathlib import Path

import pytest
from starlette.testclient import TestClient

import kartograf.gui
from kartograf.exceptions import ConfigError
from kartograf.gui import serve_gui
from kartograf.gui.app import WEB_DIR, create_gui_app
from kartograf.gui.basemaps import catalogue
from kartograf.gui.site import PREVIEW_TAGLINE, GuiSite
from kartograf.server.settings import ServerSettings

OPERATOR = """
[nogat.gui]
kartograf = "https://kartograf.example/"
obserwator = "https://obserwator.example/"

[nogat.operator]
name = "Operator <Test>"
email = "operator@example.org"
terms_effective = 2026-11-20
processor = "Cloudflare, Inc."
processor_transfer = ""
processor_cookie = ""
mail_provider = "Poczta"
mail_transfer = ""
"""


def _settings(tmp_path: Path, *, request_limit: int = 300) -> ServerSettings:
    return ServerSettings(
        index_max_age=86400,
        plan_limit=20,
        plan_window=600,
        plan_max_units=500,
        plan_max_requests=2000,
        search_max_sheets=25_000,
        request_limit=request_limit,
        request_window=60,
        client_calls=2,
        trusted_proxies=("127.0.0.1",),
        hosts=("testserver",),
        cache_path=tmp_path / "metadata.db",
        log_dir=tmp_path / "logs",
        stats_path=tmp_path / "stats.jsonl",
    )


def _site(*ids: str) -> GuiSite:
    entries = tuple(entry for entry in catalogue() if entry["id"] in ids)
    return GuiSite(basemaps=entries, apps={}, terms=None)


@pytest.fixture
def nogat_toml(tmp_path, monkeypatch):
    """Write ``nogat.toml`` (``NOGAT_CONFIG``) with the given text."""

    def write(text: str) -> None:
        path = tmp_path / "nogat.toml"
        path.write_text(text, encoding="utf-8")
        monkeypatch.setenv("NOGAT_CONFIG", str(path))

    for name in ("KARTOGRAF_BASEMAPS", "NOGAT_BASEMAPS"):
        monkeypatch.delenv(name, raising=False)
    return write


def test_gui_app_csp_names_only_the_origins_of_the_basemaps_offered(tmp_path):
    app = create_gui_app(_settings(tmp_path), _site("openfreemap"))

    with TestClient(app) as client:
        page = client.get("/")

    csp = page.headers["content-security-policy"]
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert page.headers["cache-control"] == "no-cache"
    assert "img-src 'self' data: blob: https://tiles.openfreemap.org;" in csp
    assert "connect-src 'self' https://tiles.openfreemap.org;" in csp
    assert "geoportal" not in csp
    assert "script-src 'self';" in csp and "worker-src 'self';" in csp
    assert "cross-origin-opener-policy" not in page.headers  # the app menu reuses tabs


def test_gui_app_without_operator_serves_no_regulamin(tmp_path):
    app = create_gui_app(_settings(tmp_path), _site("openfreemap", "gugik-ortho"))

    with TestClient(app) as client:
        settings = client.get("/site.json").json()
        terms = client.get("/terms.html")
        service = client.get("/api/v1/server").json()["services"][0]

    assert [entry["id"] for entry in settings["basemaps"]] == [
        "openfreemap",
        "gugik-ortho",
    ]
    assert (settings["apps"], settings["terms"]) == ({}, None)
    assert terms.status_code == 404
    assert service["gui"] == "../../"
    assert "terms" not in service


def test_gui_app_public_gui_serves_its_filled_regulamin(tmp_path, nogat_toml):
    nogat_toml(OPERATOR)
    site = GuiSite.from_config()
    app = create_gui_app(_settings(tmp_path), site)

    with TestClient(app) as client:
        settings = client.get("/site.json").json()
        page = client.get("/terms.html")
        former = client.get("/regulamin.html", follow_redirects=False)
        followed = client.get("/regulamin.html#operator")
        service = client.get("/api/v1/server").json()["services"][0]
        country = client.post(
            "/api/v1/landcover/download?check=true",
            json={"product": "bdot10k", "whole_country": True},
        )

    assert country.json()["details"]["reason"] == "whole_country_plan"
    assert settings["terms"] == "terms.html"
    assert former.status_code == 308
    assert former.headers["location"] == "terms.html"  # relative: a mount prefix stays
    assert followed.url.path == "/terms.html" and followed.text == page.text
    assert settings["apps"]["obserwator"] == "https://obserwator.example/"
    assert page.status_code == 200
    assert "Operator &lt;Test&gt;" in page.text
    assert "{{" not in page.text and "<!-- block:" not in page.text
    assert "geoportal.gov.pl" in page.text  # the block gugik: data and base maps
    assert service["gui"] == "https://kartograf.example/"
    assert service["terms"] == {
        "url": "https://kartograf.example/terms.html",
        "version": "1.1",
    }


class _Tags(HTMLParser):
    """The ``<meta>`` tags of a page by their ``property`` or ``name``."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.found: dict[str, str] = {}
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        key = values.get("property") or values.get("name")
        if tag == "meta" and key and values.get("content") is not None:
            self.found[key] = str(values["content"])


FIXED_TAGS = {
    "description": PREVIEW_TAGLINE,
    "og:type": "website",
    "og:site_name": "Kartograf",
    "og:title": "Kartograf",
    "og:description": PREVIEW_TAGLINE,
    "twitter:card": "summary_large_image",
}


def test_gui_app_start_page_names_its_address_from_nogat_gui(tmp_path, nogat_toml):
    nogat_toml(OPERATOR)
    app = create_gui_app(_settings(tmp_path), GuiSite.from_config())

    with TestClient(app) as client:
        start = client.get("/?bbox=14.1,49.0,24.2,54.9&layer=dem")
        index = client.get("/index.html")
        image = client.get("/nogat/og-image.png")

    tags = _Tags(start.text).found
    assert start.status_code == 200 and "<!-- og:address -->" not in start.text
    assert (
        'content="https://kartograf.example/?bbox=14.1,49.0,24.2,54.9&amp;layer=dem"'
        in (start.text)
    )
    assert tags == {
        **FIXED_TAGS,
        "viewport": "width=device-width, initial-scale=1",
        "og:url": "https://kartograf.example/?bbox=14.1,49.0,24.2,54.9&layer=dem",
        "og:image": "https://kartograf.example/nogat/og-image.png",
        "og:image:type": "image/png",
        "og:image:width": "1200",
        "og:image:height": "630",
        "og:image:alt": f"Kartograf, Nogat ecosystem: {PREVIEW_TAGLINE}",
    }
    assert _Tags(index.text).found["og:url"] == "https://kartograf.example/index.html"
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", image.content[16:24]) == (1200, 630)


@pytest.mark.parametrize("apps", [{}, {"obserwator": "https://obserwator.example/"}])
def test_gui_app_start_page_without_its_address_names_none(tmp_path, apps):
    site = GuiSite(basemaps=(), apps=apps, terms=None)
    app = create_gui_app(_settings(tmp_path), site)

    with TestClient(app) as client:
        start = client.get("/?layer=dem")

    tags = _Tags(start.text).found
    assert start.status_code == 200 and "<!-- og:address -->" not in start.text
    assert {key: tags[key] for key in FIXED_TAGS} == FIXED_TAGS
    assert not [key for key in tags if key.startswith(("og:url", "og:image"))]


def test_gui_app_counts_its_pages_not_its_files_and_refuses_a_page_over_the_limit(
    tmp_path,
):
    app = create_gui_app(_settings(tmp_path, request_limit=2), _site("openfreemap"))

    with TestClient(app) as client:
        first, second = client.get("/"), client.get("/index.html")
        script = client.get("/src/main.js")
        refused = client.get("/", headers={"Accept-Language": "pl"})
        views = app.state.server.stats.snapshot()["page_views"]

    assert (first.status_code, second.status_code, script.status_code) == (200,) * 3
    assert refused.status_code == 429
    assert int(refused.headers["retry-after"]) > 0
    assert refused.headers["content-type"].startswith("text/html")
    assert "Zbyt wiele żądań" in refused.text
    assert "content-security-policy" in refused.headers
    assert views == 2


def test_gui_app_health_is_no_page_view_and_no_visitor(tmp_path):
    app = create_gui_app(_settings(tmp_path, request_limit=2), _site("openfreemap"))

    with TestClient(app) as client:
        answers = [client.get("/health") for _ in range(20)]
        answers += [client.head("/health") for _ in range(20)]
        totals = app.state.server.stats.snapshot()
        pages = [client.get("/").status_code for _ in range(3)]

    assert {answer.status_code for answer in answers} == {200}
    assert answers[0].json()["status"] == "ok"
    assert answers[0].headers["cache-control"] == "no-store"
    assert (totals["visitors"], totals["page_views"]) == (0, 0)
    assert pages == [200, 200, 429]


def test_gui_app_api_page_wins_over_the_files_under_its_own_csp(tmp_path):
    app = create_gui_app(_settings(tmp_path), _site("openfreemap"))
    packaged = resources.files("kartograf.server").joinpath("nogat")

    with TestClient(app, follow_redirects=False) as client:
        page = client.get("/api/v1/docs/")
        script = client.get("/api/v1/docs/nogat-api-docs.js")
        moved = client.get("/api/v1/docs")
        other = client.get("/api/v1/docs/other")
        raw = client.get("/nogat/nogat-api-docs.html")
        start = client.get("/")

    assert page.content == packaged.joinpath("nogat-api-docs.html").read_bytes()
    assert script.content == packaged.joinpath("nogat-api-docs.js").read_bytes()
    assert page.headers["content-type"] == "text/html; charset=utf-8"
    assert script.headers["content-type"] == "text/javascript; charset=utf-8"
    for answer in (page, script):
        csp = answer.headers["content-security-policy"]
        assert "default-src 'self'" in csp and "openfreemap" not in csp
        assert answer.headers["x-content-type-options"] == "nosniff"
    assert "openfreemap" in start.headers["content-security-policy"]
    assert (moved.status_code, moved.headers["location"]) == (308, "docs/")
    for missing in (other, raw):
        assert missing.status_code == 404
        assert missing.json()["details"]["reason"] == "unknown_route"


def test_gui_app_scripts_keep_their_type_where_the_registry_says_text_plain(
    tmp_path, monkeypatch
):
    # What `mimetypes` reads from the registry of some Windows installations.
    mimetypes.init()
    for suffix in (".js", ".mjs", ".css"):
        monkeypatch.setitem(mimetypes.types_map, suffix, "text/plain")
    app = create_gui_app(_settings(tmp_path), _site("openfreemap"))
    files = [
        f"/{path.relative_to(WEB_DIR).as_posix()}"
        for path in WEB_DIR.rglob("*")
        if path.suffix in {".js", ".mjs", ".css"}
    ]
    api_page = ["/api/v1/docs/nogat-api-docs.js", "/api/v1/docs/nogat-api-docs.css"]

    with TestClient(app) as client:
        types = {
            path: client.head(path).headers["content-type"]
            for path in (*files, *api_page)
        }

    assert "/vendor/maplibre-gl/maplibre-gl.mjs" in types
    assert types == {
        path: "text/css; charset=utf-8"
        if path.endswith(".css")
        else "text/javascript; charset=utf-8"
        for path in types
    }


def test_gui_site_refuses_a_basemap_the_catalogue_does_not_have(
    nogat_toml, monkeypatch
):
    nogat_toml("")
    monkeypatch.setenv("KARTOGRAF_BASEMAPS", "openfreemap,szkic")

    with pytest.raises(ConfigError) as raised:
        GuiSite.from_config()

    assert (raised.value.option, raised.value.value) == ("KARTOGRAF_BASEMAPS", "szkic")


def test_gui_site_refuses_basemaps_of_nogat_toml_that_are_no_list(nogat_toml):
    nogat_toml('[nogat]\nbasemaps = "openfreemap"\n')

    with pytest.raises(ConfigError) as raised:
        GuiSite.from_config()

    assert raised.value.option == "[nogat] basemaps"


def test_serve_gui_warns_of_a_key_file_no_browser_can_answer(
    nogat_toml, user_environment, monkeypatch, caplog
):
    nogat_toml("")
    monkeypatch.setattr(kartograf.gui, "run_app", lambda *_, **__: "http://localhost/")
    serve_gui(no_browser=True)
    without = list(caplog.messages)
    file = user_environment / "config" / "keys" / "kartograf-front.key"
    file.parent.mkdir(parents=True)
    file.write_text(f"latarnik {'1a' * 32}\n", encoding="utf-8")
    file.chmod(0o600)

    serve_gui(no_browser=True)

    assert without == []
    (warning,) = caplog.messages
    assert "keys/kartograf-front.key" in warning and "401" in warning


def test_serve_gui_serves_the_page_until_a_signal_stops_it(
    tmp_path, nogat_toml, monkeypatch
):
    nogat_toml("")
    for key in ("STATE_DIR", "DATA_DIR", "CACHE_DIR"):
        monkeypatch.setenv(f"KARTOGRAF_{key}", str(tmp_path / key.lower()))
    fetched: list[tuple[str, int, str]] = []

    def opened(url: str) -> None:
        try:
            with urllib.request.urlopen(url, timeout=10) as answer:
                csp = answer.headers["Content-Security-Policy"]
                fetched.append((url, answer.status, csp))
        finally:
            signal.raise_signal(signal.SIGINT)

    monkeypatch.setattr(kartograf.gui, "_open_page", opened)
    assert threading.current_thread() is threading.main_thread()

    served = serve_gui(host="127.0.0.1", port=0)

    assert len(fetched) == 1
    url, status, csp = fetched[0]
    assert (served.url, status) == (url, 200)
    assert "default-src 'self'" in csp
    assert served.stopped_at >= served.started_at
