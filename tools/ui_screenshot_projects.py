"""Screenshot of the Projects view (synthetic data). Usage: UI_URL=... UI_EMAIL=... UI_PASSWORD=... python tools/ui_screenshot_projects.py"""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = os.environ.get("UI_URL", "http://localhost:8010")
ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "tests" / "fixtures" / "projects" / "example_project_a.csv"
OUT = ROOT / "docs" / "screenshots"


def main() -> None:
    errors: list[str] = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(URL)
        pg.fill("input[name=email]", os.environ["UI_EMAIL"])
        pg.fill("input[name=password]", os.environ["UI_PASSWORD"])
        pg.click("button:has-text('Sign in')")
        pg.click("a[data-tab=projects]")
        pg.fill("input[name=pname]", "Example Project A")
        pg.set_input_files("input[name=csv]", str(CSV))
        pg.click("button:has-text('Create project')")
        pg.wait_for_selector("input[name=rev]")
        pg.eval_on_selector("input[name=rev]", "e => { e.value = 10; e.dispatchEvent(new Event('input', {bubbles: true})); }")
        pg.wait_for_selector("text=Calculated, not an AI interpretation >> nth=0")
        pg.wait_for_timeout(800)
        pg.screenshot(path=str(OUT / "07-project-cashflow.png"), full_page=True)
        b.close()
    print("console/page errors:", errors or "none")


if __name__ == "__main__":
    main()
