"""Drive the real UI with Playwright and save screenshots to docs/screenshots. Usage: UI_URL=... UI_EMAIL=... UI_PASSWORD=... python tools/ui_screenshots.py"""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = os.environ.get("UI_URL", "http://localhost:8010")
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("response", lambda r: errors.append(f"HTTP {r.status} {r.request.method} {r.url}") if r.status >= 400 else None)
        pg.goto(URL)
        pg.fill("input[name=email]", os.environ["UI_EMAIL"])
        pg.fill("input[name=password]", os.environ["UI_PASSWORD"])
        pg.click("text=Sign in >> nth=1") if pg.locator("button:has-text('Sign in')").count() else None
        pg.wait_for_selector("table")
        pg.screenshot(path=str(OUT / "01-companies.png"), full_page=True)
        pg.click("a.link >> text=TELEFONICA SA")
        pg.wait_for_selector("section.ai")
        pg.wait_for_timeout(800)
        pg.screenshot(path=str(OUT / "02-company-score-history.png"), full_page=True)
        pg.fill("input[name=rev]", "-10")
        pg.fill("input[name=bp]", "200")
        pg.fill("input[name=flo]", "0.5")
        pg.click("button:has-text('Run scenario')")
        pg.wait_for_selector("text=Score >> nth=0")
        pg.wait_for_timeout(800)
        pg.locator("section.calc", has_text="Scenario analysis").scroll_into_view_if_needed()
        pg.locator("section.calc", has_text="Scenario analysis").screenshot(path=str(OUT / "03-scenario.png"))
        pg.locator("section.ai").screenshot(path=str(OUT / "04-ai-disabled-panel.png"))
        pg.click("a[data-tab=macro]")
        pg.wait_for_selector("canvas")
        pg.wait_for_timeout(800)
        pg.screenshot(path=str(OUT / "05-macro.png"), full_page=True)
        pg.click("a[data-tab=alerts]")
        pg.wait_for_selector("text=Evaluation log")
        pg.screenshot(path=str(OUT / "06-alerts.png"), full_page=True)
        b.close()
    print("console/page errors:", errors or "none")


if __name__ == "__main__":
    main()
