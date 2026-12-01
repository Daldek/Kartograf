"""
The shared base maps on the page of ``kartograf gui serve`` (Nogat DEV-15.15; plan
2026-11-24-shared-base-maps step 5), each test at 1440 x 900 and 390 x 844 px.

``basemaps_url`` offers every entry of the kit's catalogue (``nogat-basemaps.json``),
``narrowed_url`` two of them, ``gui_url`` none. Playwright's routes answer OpenFreeMap's
TileJSON and its tiles (empty vector tiles) and GUGiK's tiles (a grey PNG); any other
request off the page's origin is refused and fails the test, so no request leaves the
machine. The right panel's switcher lists the entries in the catalogue's order and „bez
podkładu” last, in the page's language, and the map opens on ``openfreemap``; a choice
draws its entry from its own provider under the page's layers, keeps the view and is
kept in the browser (``nogat-basemap``), an id no longer allowed opening on the
default. Without base maps there is no switcher and no request leaves the origin. The
credit is the catalogue's, in MapLibre's attribution control in the map's corner, never
in ``<nogat-sources>``; on a phone it folds behind „i” at the first drag. A provider
that answers 503 is marked „Podkład nie odpowiada”, the map says so, and the other
entries stay selectable. Every test fails on a console error, a page error or a
violation of the server's Content-Security-Policy.
"""

import json
import re
import struct
import time
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect

from kartograf.gui.basemaps import catalogue
from tests.e2e.test_gui_flow import _draw_rectangle

ENTRIES = {entry["id"]: entry for entry in catalogue()}
IDS = list(ENTRIES)
WIDTHS = [1440, 390]
"""A desktop and a phone (Nogat ECO-080: a phone up to 860 px)."""
OPENFREEMAP = "https://tiles.openfreemap.org"
GEOPORTAL = "https://mapy.geoportal.gov.pl"
TILEJSON = {
    "tilejson": "3.0.0",
    "tiles": [f"{OPENFREEMAP}/planet/20261122_001001_pt/{{z}}/{{x}}/{{y}}.pbf"],
    "minzoom": 0,
    "maxzoom": 14,
}
"""OpenFreeMap's TileJSON as the routes answer it: its tiles on its own origin."""
LABELS = {
    "pl": [
        "OpenFreeMap szary",
        "OSM GUGiK szary (tylko Polska)",
        "Ortofotomapa GUGiK",
        "bez podkładu",
    ],
    "en": [
        "OpenFreeMap grey",
        "OSM GUGiK grey (Poland only)",
        "GUGiK orthophoto",
        "no base map",
    ],
}
"""The switcher's radios in the catalogue's order, in each language of the page."""
GROUP = {"pl": "Podkłady kartograficzne", "en": "Base maps"}
NAME = {"pl": "Podkład kartograficzny", "en": "Base map"}
FAILED = "Podkład nie odpowiada"
NOTICE = "Podkład mapy się nie wczytał. Wybierz inny podkład."
CREDIT_BUTTON = "Pokaż lub ukryj źródło podkładu"
WARSAW = "{center: [21.01, 52.205], zoom: 13}"
_CSP_LISTENER = """
document.addEventListener("securitypolicyviolation", (event) => {
  (window.__cspViolations = window.__cspViolations || []).push(
    `${event.violatedDirective} ${event.blockedURI}`);
});
"""
_READY = "Boolean(window.kartograf && window.kartograf.view)"
# The base map of these tiles drawn: its tiles asked and every tile of the view answered
_SETTLED_ON = """(tiles) => {
  const map = window.kartograf.view.map;
  const source = map.getStyle().sources['nogat-basemap'];
  return Boolean(source && JSON.stringify(source.tiles) === JSON.stringify(tiles)
    && map.isSourceLoaded('nogat-basemap') && map.areTilesLoaded() && map.loaded()
    && !map.isMoving());
}"""
# No base map on the map, and the map idle
_BARE = """() => {
  const map = window.kartograf.view.map;
  return !map.getSource('nogat-basemap')
    && !map.getStyle().layers.some((layer) => layer.id.startsWith('nogat-basemap-'))
    && map.loaded() && map.areTilesLoaded() && !map.isMoving();
}"""
_IDLE = """() => {
  const map = window.kartograf.view.map;
  return map.loaded() && map.areTilesLoaded() && !map.isMoving();
}"""
_STYLE = """() => {
  const style = window.kartograf.view.map.getStyle();
  const source = style.sources['nogat-basemap'];
  return {
    source: source ? { type: source.type, tiles: source.tiles } : null,
    layers: style.layers.map((layer) => layer.id),
  };
}"""
_VIEW = """() => {
  const map = window.kartograf.view.map;
  const centre = map.getCenter();
  const values = [centre.lng, centre.lat, map.getZoom()];
  return values.map((value) => Number(value.toFixed(6)));
}"""
_RENDERED = """(layer) =>
  window.kartograf.view.map.queryRenderedFeatures({ layers: [layer] }).length"""


def _png(size: int = 256, grey: int = 214) -> bytes:
    """A grey PNG tile, as GUGiK's services answer one."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0)
    rows = b"".join(b"\x00" + bytes([grey]) * size for _ in range(size))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


TILE = _png()


def kind_of(url: str) -> str | None:
    """
    Which provider's request an address is: ``tilejson`` and ``vector`` of OpenFreeMap,
    ``gugik-osm`` and ``gugik-ortho`` of GUGiK; None for any other address.
    """
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    if origin == OPENFREEMAP:
        return "tilejson" if parts.path == "/planet" else "vector"
    if origin == GEOPORTAL:
        if parts.path.startswith("/wss/ext/OSM/BaseMap/wmts/osm_3857/"):
            return "gugik-osm"
        if parse_qs(parts.query).get("LAYER") == ["ORTOFOTOMAPA"]:
            return "gugik-ortho"
    return None


KINDS = {
    "openfreemap": ("tilejson", "vector"),
    "gugik-osm": ("gugik-osm",),
    "gugik-ortho": ("gugik-ortho",),
}
"""The requests each entry makes of its provider."""
PROVIDED = tuple(kind for kinds in KINDS.values() for kind in kinds)
"""Every kind of request to a provider of a base map."""


@dataclass
class Tab:
    """A page of the GUI, every request it made, and which providers' requests fail."""

    page: Any
    origin: str
    policy: str = ""
    requests: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    failing: set[str] = field(default_factory=set)

    def off_origin(self, url: str) -> bool:
        """Whether a request leaves the page's origin (``data:``, ``blob:`` do not)."""
        return not url.startswith((f"{self.origin}/", "data:", "blob:"))

    def answer(self, route: Any) -> None:
        """Answer a provider's request, 503 for one failing; refuse any other."""
        url = route.request.url
        kind = kind_of(url)
        headers = {"Access-Control-Allow-Origin": "*"}
        if kind is None:
            self.problems.append(f"a request off the page's origin: {url}")
            route.abort()
        elif kind in self.failing:
            route.fulfill(status=503, body=b"", headers=headers)
        elif kind == "tilejson":
            route.fulfill(json=TILEJSON, headers=headers)
        elif kind == "vector":
            route.fulfill(
                body=b"", content_type="application/x-protobuf", headers=headers
            )
        else:
            route.fulfill(body=TILE, content_type="image/png", headers=headers)

    def asked(self, *kinds: str) -> int:
        """How many requests of these kinds the page made."""
        return sum(kind_of(url) in kinds for url in self.requests)


def _until(page: Any, expression: str, arg: Any = None, timeout: float = 20) -> Any:
    """Evaluate `expression` until it is true (no wait_for_function: the page's CSP)."""
    deadline = time.monotonic() + timeout
    while not (value := page.evaluate(expression, arg)):
        assert time.monotonic() < deadline, f"not true in {timeout} s: {expression}"
        page.wait_for_timeout(100)
    return value


def _ready(page: Any) -> None:
    page.locator("nogat-command-form .nogat-command-form").wait_for(timeout=15_000)
    _until(page, _READY)


@pytest.fixture
def tabs(browser) -> Iterator[Callable[..., Tab]]:
    """
    Open a GUI server's page in a fresh context, its providers answered by routes.

    ``tabs(base, *, width=1440, lang="pl", kept=None, failing=())``: ``kept`` is the
    base map the browser keeps before the first visit, ``failing`` the kinds of request
    answered 503. At the end the test fails on any console error but the browser's own
    line of a failed provider's request, on any page error, CSP violation or request off
    the page's origin to no base map.
    """
    opened: list[Tab] = []

    def open_tab(
        base: str,
        *,
        width: int = 1440,
        lang: str = "pl",
        kept: str | None = None,
        failing: tuple[str, ...] = (),
    ) -> Tab:
        context = browser.new_context(
            viewport={"width": width, "height": 900 if width > 860 else 844}
        )
        script = (
            "localStorage.setItem('nogat-theme', 'light');"
            f"localStorage.setItem('kartograf-lang', {json.dumps(lang)});"
        )
        if kept is not None:
            script += (
                "if (localStorage.getItem('nogat-basemap') === null) "
                f"localStorage.setItem('nogat-basemap', {json.dumps(kept)});"
            )
        context.add_init_script(script + _CSP_LISTENER)
        page = context.new_page()
        tab = Tab(page, base.rstrip("/"), failing=set(failing))
        context.route(tab.off_origin, tab.answer)

        def console(message: Any) -> None:
            failed_request = message.text.startswith("Failed to load resource") and (
                kind_of(str(message.location.get("url", ""))) is not None
            )
            if message.type == "error" and not failed_request:
                tab.problems.append(f"console error: {message.text}")

        context.on("request", lambda request: tab.requests.append(request.url))
        page.on("console", console)
        page.on("pageerror", lambda error: tab.problems.append(f"page error: {error}"))
        opened.append(tab)
        response = page.goto(base)
        assert response is not None
        tab.policy = response.headers["content-security-policy"]
        _ready(page)
        return tab

    yield open_tab
    found: list[str] = []
    for tab in opened:
        violations = tab.page.evaluate("window.__cspViolations || []")
        found += [f"CSP violation: {item}" for item in violations]
        found += tab.problems
        tab.page.context.close()
    assert found == []


def switcher(tab: Tab) -> Any:
    """The right panel's switcher."""
    found = tab.page.locator("#right section.basemaps nogat-basemaps")
    expect(found).to_be_visible()
    return found


def radio(tab: Tab, entry_id: str) -> Any:
    """An entry's radio in the switcher."""
    return switcher(tab).locator(f'input[value="{entry_id}"]')


def choose(tab: Tab, entry_id: str) -> None:
    """Choose an entry in the switcher as a person does: a click on its radio."""
    radio(tab, entry_id).check()


def entry_row(tab: Tab, entry_id: str) -> Any:
    """An entry's row of the switcher: its radio, its label and any mark."""
    entry = tab.page.locator(f'input[value="{entry_id}"]')
    return switcher(tab).locator("label").filter(has=entry)


def stored(tab: Tab) -> str | None:
    """The base map the browser keeps."""
    value: str | None = tab.page.evaluate("localStorage.getItem('nogat-basemap')")
    return value


def shown(tab: Tab, entry_id: str) -> None:
    """
    Wait until the entry is drawn and every tile asked has answered; then it is the
    kit's source of the entry's kind and address, between the map's background and the
    page's lowest layer, asked of its provider.
    """
    entry = ENTRIES[entry_id]
    tiles = TILEJSON["tiles"] if entry["kind"] == "vector" else [entry["url"]]
    _until(tab.page, _SETTLED_ON, tiles)
    found = tab.page.evaluate(_STYLE)
    assert found["source"] == {"type": entry["kind"], "tiles": tiles}
    layers = found["layers"]
    mine = [i for i, layer in enumerate(layers) if layer.startswith("nogat-basemap-")]
    assert layers[0] == "background" and mine == list(range(1, len(mine) + 1))
    order = [
        layers.index(layer)
        for layer in ("sheets-fill", "footprints-fill", "area-fill", "draw-line")
    ]
    assert max(mine) < order[0] and order == sorted(order)
    assert tab.asked(*KINDS[entry_id]) > 0


def bare(tab: Tab) -> None:
    """Wait until no base map is on the map and the map is idle."""
    _until(tab.page, _BARE)


def _plan(tab: Tab, answer_plan: Callable[[Any, str], Any]) -> None:
    """Draw a rectangle near Warsaw and check its plan: two footprints on the map."""
    answer_plan(tab.page, "plan_nmt.json")
    _draw_rectangle(tab.page)
    tab.page.get_by_role("button", name="Sprawdź plan").click()
    expect(tab.page.locator("#plan-footprints")).to_have_text(
        "Zarysy na mapie: 2 z 2 jednostek."
    )


@pytest.mark.parametrize("width", WIDTHS)
def test_basemaps_switcher_lists_the_catalogue_then_none_and_opens_on_openfreemap(
    tabs, basemaps_url, width
):
    tab = tabs(basemaps_url, width=width)

    shown(tab, "openfreemap")

    # The server's CSP names the two providers' origins and no scheme source
    for directive in ("img-src 'self' data: blob:", "connect-src 'self'"):
        assert f"{directive} {GEOPORTAL} {OPENFREEMAP};" in tab.policy
    for lang, other in (("pl", None), ("en", "en")):
        if other:
            tab.page.locator(f"[data-lang={other}]").click()
            shown(tab, "openfreemap")
        expect(tab.page.locator("section.basemaps h3")).to_have_text(GROUP[lang])
        group = switcher(tab).get_by_role("radiogroup", name=NAME[lang], exact=True)
        expect(group.locator(".nogat-basemaps-label")).to_have_text(LABELS[lang])
        expect(group.get_by_role("radio")).to_have_count(len(IDS) + 1)
        expect(
            group.get_by_role("radio", name=LABELS[lang][0], exact=True)
        ).to_be_checked()
        # The credit stays the catalogue's Polish on the English page too
        expect(tab.page.locator("#map .maplibregl-ctrl-attrib-inner")).to_contain_text(
            ENTRIES["openfreemap"]["credit"]["text"]
        )
    assert tab.asked("gugik-osm", "gugik-ortho") == 0
    assert stored(tab) is None
    assert tab.page.evaluate("document.documentElement.scrollWidth") <= width


@pytest.mark.parametrize("width", WIDTHS)
def test_basemaps_choice_draws_its_provider_keeps_the_view_and_survives_a_reload(
    tabs, basemaps_url, width
):
    tab = tabs(basemaps_url, width=width)
    shown(tab, "openfreemap")
    view = tab.page.evaluate(_VIEW)

    for entry_id in ("gugik-osm", "gugik-ortho", "openfreemap"):
        asked = tab.asked(*KINDS[entry_id])
        choose(tab, entry_id)
        shown(tab, entry_id)
        assert tab.asked(*KINDS[entry_id]) > asked
        assert stored(tab) == entry_id
        assert tab.page.evaluate(_VIEW) == view

    # „bez podkładu”: no base map, and no provider is asked any more
    choose(tab, "none")
    bare(tab)
    assert stored(tab) == "none"
    asked = tab.asked(*PROVIDED)
    tab.page.evaluate(f"window.kartograf.view.map.jumpTo({WARSAW})")
    _until(tab.page, _IDLE)
    assert tab.asked(*PROVIDED) == asked
    # A reload opens on the choice the browser keeps
    choose(tab, "gugik-ortho")
    shown(tab, "gugik-ortho")
    tab.page.reload()
    _ready(tab.page)
    shown(tab, "gugik-ortho")
    expect(radio(tab, "gugik-ortho")).to_be_checked()


@pytest.mark.parametrize("width", WIDTHS)
def test_basemaps_kept_id_no_longer_allowed_opens_on_the_default(
    tabs, narrowed_url, width
):
    tab = tabs(narrowed_url, width=width, kept="gugik-ortho")

    shown(tab, "openfreemap")

    labels = switcher(tab).locator(".nogat-basemaps-label")
    expect(labels).to_have_text([*LABELS["pl"][:2], LABELS["pl"][-1]])
    expect(radio(tab, "openfreemap")).to_be_checked()
    assert tab.asked("gugik-ortho", "gugik-osm") == 0
    assert f"connect-src 'self' {GEOPORTAL} {OPENFREEMAP};" in tab.policy


@pytest.mark.parametrize("width", WIDTHS)
def test_basemaps_none_allowed_shows_no_switcher_and_no_request_leaves_the_origin(
    tabs, gui_url, width
):
    tab = tabs(gui_url, width=width)

    tab.page.evaluate(f"window.kartograf.view.map.jumpTo({WARSAW})")
    bare(tab)

    assert "img-src 'self' data: blob:;" in tab.policy
    assert "connect-src 'self';" in tab.policy
    expect(tab.page.locator("section.basemaps")).to_be_hidden()
    expect(tab.page.locator("nogat-basemaps input")).to_have_count(0)
    expect(tab.page.locator("#map .maplibregl-ctrl-attrib-inner")).to_be_empty()
    assert [url for url in tab.requests if tab.off_origin(url)] == []
    assert stored(tab) is None


@pytest.mark.parametrize("width", WIDTHS)
def test_basemaps_area_and_footprints_draw_over_each_base_map(
    tabs, basemaps_url, answer_plan, width
):
    tab = tabs(basemaps_url, width=width)
    _plan(tab, answer_plan)

    for entry_id in IDS:
        if entry_id != "openfreemap":
            choose(tab, entry_id)
        shown(tab, entry_id)

        assert tab.page.evaluate(_RENDERED, "area-fill") > 0
        assert tab.page.evaluate(_RENDERED, "footprints-fill") > 0


@pytest.mark.parametrize("width", WIDTHS)
def test_basemaps_credit_is_in_the_maps_corner_and_never_in_the_sources_strip(
    tabs, basemaps_url, answer_plan, width
):
    tab = tabs(basemaps_url, width=width)
    corner = "#map .maplibregl-ctrl-bottom-right"
    control = tab.page.locator(f"{corner} .maplibregl-ctrl-attrib")
    inner = control.locator(".maplibregl-ctrl-attrib-inner")
    compact_show = re.compile(r"\bmaplibregl-compact-show\b")
    shown(tab, "openfreemap")
    if width <= 860:  # on a phone: shown when the map opens
        expect(control).to_have_class(compact_show)
    _plan(tab, answer_plan)
    strip = tab.page.locator("#plan-sources")
    expect(strip.locator(".nogat-sources-lines")).to_have_text("Źródło: GUGiK (NMT)")

    for entry_id, entry in ENTRIES.items():
        if entry_id != "openfreemap":
            choose(tab, entry_id)
        shown(tab, entry_id)
        credit = entry["credit"]
        expect(inner).to_contain_text(credit["text"])
        for word, address in credit["links"]:
            expect(inner.get_by_role("link", name=word, exact=True)).to_have_attribute(
                "href", re.compile(rf"^{re.escape(address)}/?$")
            )
        expect(strip).not_to_contain_text(credit["text"])

    font = "getComputedStyle(document.querySelector('#map .maplibregl-ctrl-attrib'))"
    assert tab.page.evaluate(f"{font}.fontSize") == "12px"
    if width > 860:
        expect(control).not_to_have_class(re.compile(r"\bmaplibregl-compact\b"))
        expect(inner).to_be_visible()
        return
    # On a phone: folded behind „i” at the first drag, a tap shows it again
    expect(control).to_have_class(compact_show)
    canvas = tab.page.locator("#map canvas.maplibregl-canvas")
    canvas.scroll_into_view_if_needed()
    box = canvas.bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 3
    tab.page.mouse.move(x, y)
    tab.page.mouse.down()
    tab.page.mouse.move(x + 60, y + 40, steps=5)
    tab.page.mouse.up()
    expect(control).not_to_have_class(compact_show)
    toggle = control.locator(".maplibregl-ctrl-attrib-button")
    expect(toggle).to_have_attribute("title", CREDIT_BUTTON)
    toggle.click()
    expect(control).to_have_class(compact_show)
    expect(inner).to_be_visible()
    expect(inner).to_contain_text(ENTRIES["gugik-ortho"]["credit"]["text"])


@pytest.mark.parametrize("width", WIDTHS)
def test_basemaps_provider_answering_503_is_marked_and_the_others_stay_selectable(
    tabs, basemaps_url, width
):
    tab = tabs(basemaps_url, width=width, failing=("gugik-ortho",))
    notice = tab.page.locator("#basemap-failed")
    shown(tab, "openfreemap")
    expect(notice).to_be_hidden()

    choose(tab, "gugik-ortho")

    expect(entry_row(tab, "gugik-ortho")).to_contain_text(FAILED, timeout=20_000)
    expect(notice).to_be_visible()
    expect(notice).to_have_text(NOTICE)
    bare(tab)
    expect(radio(tab, "gugik-ortho")).to_be_checked()  # nothing switches by itself
    assert tab.page.evaluate(_STYLE)["layers"][1] == "sheets-fill"
    # Another entry draws, the notice goes and the mark stays
    choose(tab, "gugik-osm")
    shown(tab, "gugik-osm")
    expect(notice).to_be_hidden()
    expect(entry_row(tab, "gugik-ortho")).to_contain_text(FAILED)
    expect(entry_row(tab, "gugik-osm")).not_to_contain_text(FAILED)
    # The provider back: chosen again, it draws and its mark goes
    tab.failing.clear()
    choose(tab, "gugik-ortho")
    shown(tab, "gugik-ortho")
    expect(entry_row(tab, "gugik-ortho")).not_to_contain_text(FAILED)


@pytest.mark.parametrize("width", WIDTHS)
def test_basemaps_default_whose_tilejson_fails_is_marked_when_the_map_opens(
    tabs, basemaps_url, width
):
    tab = tabs(basemaps_url, width=width, failing=("tilejson",))

    expect(entry_row(tab, "openfreemap")).to_contain_text(FAILED, timeout=20_000)

    bare(tab)
    expect(tab.page.locator("#basemap-failed")).to_be_visible()
    assert tab.asked("vector") == 0  # rejected before any tile is asked
    choose(tab, "gugik-osm")
    shown(tab, "gugik-osm")
    expect(tab.page.locator("#basemap-failed")).to_be_hidden()
    expect(entry_row(tab, "openfreemap")).to_contain_text(FAILED)
