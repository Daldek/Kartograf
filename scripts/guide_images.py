"""Capture the USAGE screenshots of a running local Kartograf GUI."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Page, Route, expect, sync_playwright

from kartograf import __version__

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "tests/fixtures/gui/real_2026_11_25/plan_nmt.json"
IMAGES = ROOT / "docs/images"


def example_plan(route: Route) -> None:
    """Use the fixture's sheet outlines and licence with invented file details."""
    document = json.loads(PLAN.read_text(encoding="utf-8"))
    plan = document["result"]
    document.update(version=__version__, notices=[])
    plan.update(
        kartograf_version=__version__,
        checked_at="2026-12-01T11:00:00+00:00",
        notices=[],
    )
    for i, item in enumerate(plan["items"], 3):
        if item["fetch"] is None:
            continue
        url = f"https://example.invalid/nmt/{item['name']}"
        item.update(
            available_label="2025-06-15_example",
            available_signal={"url": url, "date": "2025-06-15"},
            fetch={"url": url, "size_bytes": i * 4_194_304, "sha256": None},
        )
    route.fulfill(json=document)


def wait_for_map(page: Page, layer: str | None = None) -> None:
    """Wait for tiles and the requested overlay without relaxing the page's CSP."""
    page.evaluate(
        """layer => {
      const map = window.kartograf.view.map;
      const ready = () => map.loaded() && !map.isMoving() &&
        (!layer || map.queryRenderedFeatures({layers: [layer]}).length > 0);
      if (ready()) return;
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          map.off("idle", onIdle);
          reject(new Error("Map or overlay did not finish drawing"));
        }, 15000);
        const onIdle = () => {
          if (!ready()) return;
          clearTimeout(timer);
          map.off("idle", onIdle);
          resolve();
        };
        map.on("idle", onIdle);
      });
    }""",
        layer,
    )


def capture(page: Page, url: str) -> None:
    """Draw an example rectangle, check it and show the finished direct script."""
    page.route("**/api/v1/elevation/download?check=true", example_plan)
    with page.expect_response(
        lambda response: (
            response.ok
            and urlsplit(response.url).hostname == "tiles.openfreemap.org"
            and urlsplit(response.url).path.endswith(".pbf")
        )
    ):
        page.goto(url)
        expect(page.locator("nogat-command-form input").first).to_be_visible()
        page.evaluate(
            "window.kartograf.view.map.jumpTo({center: [21.01, 52.205], zoom: 13})"
        )
    wait_for_map(page)

    page.get_by_role("button", name="Zaznacz prostokąt").click()
    start, end = page.evaluate("""() => {
      const map = window.kartograf.view.map;
      const box = map.getContainer().getBoundingClientRect();
      return [[21.004, 52.211], [21.017, 52.201]].map(coords => {
        const p = map.project(coords);
        return [box.left + p.x, box.top + p.y];
      });
    }""")
    page.mouse.move(*start)
    page.mouse.down()
    page.mouse.move(*end, steps=8)
    page.mouse.up()
    expect(page.locator('[data-option="bbox"] input').first).not_to_have_value("")
    wait_for_map(page, "area-line")
    page.screenshot(path=IMAGES / "gui-area.png", animations="disabled")

    page.locator('[data-group="target"] label[title="output_dir"]').click()
    page.locator('[data-option="output_dir"] input').fill("./dane/nmt")
    page.get_by_role("button", name="Sprawdź plan").click()
    expect(page.locator("#plan-footprints")).to_have_text(
        "Zarysy na mapie: 2 z 2 jednostek."
    )
    expect(page.locator("#output-text")).to_contain_text("-o ./dane/nmt")
    wait_for_map(page)
    page.screenshot(path=IMAGES / "gui-plan.png", animations="disabled")

    page.get_by_role("tab", name="Skrypt bezpośredni").click()
    expect(page.locator("#output-note")).to_contain_text("Plików do pobrania: 2.")
    expect(page.locator("#output-text")).to_contain_text("#!/usr/bin/env bash")
    expect(page.locator("#output-save")).to_be_enabled()
    page.locator("#outputs").screenshot(
        path=IMAGES / "gui-script.png", animations="disabled"
    )


def main() -> None:
    """Run the screenshot flow in headless Chromium."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="local URL printed by kartograf gui serve")
    url = parser.parse_args().url
    if urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("use a loopback URL")
    IMAGES.mkdir(exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            args=[
                "--use-gl=angle",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
            ]
        )
        page = browser.new_page(
            viewport={"width": 1440, "height": 900},
            locale="pl-PL",
            timezone_id="Europe/Warsaw",
            color_scheme="light",
        )
        capture(page, url)
        browser.close()


if __name__ == "__main__":
    main()
