"""Optional browser walkthrough; requires Playwright and installed Microsoft Edge.

Uses an isolated local Streamlit server with GROQ_API_KEY explicitly blank.
Screenshots go to ignored .cache/stage6/visual-huksha. No browser profile is reused.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def main():
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desktop-only", action="store_true")
    parser.add_argument("--home-only", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / ".cache/stage6/visual-huksha")
    args = parser.parse_args()
    destination = args.output
    destination.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    environment = dict(os.environ, GROQ_API_KEY="", F1_LOG_DIR=str(ROOT / ".cache/stage6/visual-logs"))
    with (destination / "server.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app.py",
            "--server.address=127.0.0.1", f"--server.port={port}"], cwd=ROOT, env=environment,
            stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            url = f"http://127.0.0.1:{port}"
            for _ in range(60):
                try:
                    urllib.request.urlopen(url + "/_stcore/health", timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.5)
            with sync_playwright() as p:
                browser = p.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page.set_default_timeout(30000)
                page.goto(url)
                page.locator(".hero h1").wait_for()
                page.locator('[data-testid="stApp"][data-test-script-state="notRunning"]').wait_for(timeout=90000)
                page.evaluate("document.fonts.ready")
                page.wait_for_timeout(500)
                page.screenshot(path=str(destination / "desktop-home.png"), full_page=True)
                print("Welcome screenshot saved", flush=True)
                checks = []

                def check_layout(step):
                    check = dict(step=step, viewport=page.viewport_size,
                        horizontal_overflow=page.evaluate("document.documentElement.scrollWidth > window.innerWidth"),
                        streamlit_exceptions=page.locator('[data-testid="stException"]').count())
                    if page.locator('.st-key-composer').count():
                        box = page.locator('.st-key-composer').bounding_box()
                        check["composer_within_viewport"] = bool(box and box["x"] >= 0 and box["y"] >= 0
                            and box["x"] + box["width"] <= page.viewport_size["width"]
                            and box["y"] + box["height"] <= page.viewport_size["height"])
                    if page.locator('.st-key-suggestions').count():
                        cards = page.locator('.st-key-suggestions').bounding_box()
                        check["suggestions_above_composer"] = cards["y"] + cards["height"] < box["y"]
                    checks.append(check)
                    print(json.dumps(check), flush=True)
                    assert not check["horizontal_overflow"] and not check["streamlit_exceptions"], check
                    assert check.get("composer_within_viewport", True), check
                    assert check.get("suggestions_above_composer", True), check

                check_layout("welcome")
                page.set_viewport_size({"width": 1366, "height": 768})
                page.wait_for_timeout(300)
                check_layout("laptop welcome")
                page.screenshot(path=str(destination / "desktop-laptop.png"))
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.get_by_role("button", name="New chat", exact=True).focus()
                page.keyboard.press("Tab")
                focused_navigation = page.evaluate("""() => {
                    const label = document.activeElement.closest('label');
                    return label && getComputedStyle(label).outlineStyle !== 'none';
                }""")
                assert focused_navigation, "Keyboard navigation needs a visible focus indicator"
                page.get_by_role("button", name="Collapse sidebar", exact=True).click()
                page.wait_for_timeout(400)
                check_layout("collapsed sidebar")
                page.screenshot(path=str(destination / "desktop-collapsed.png"))
                page.get_by_role("button", name="Expand sidebar", exact=True).click()
                page.wait_for_timeout(400)
                if args.home_only:
                    browser.close()
                    return
                page.get_by_role("button", name="Race podiums", exact=False).click()
                page.get_by_text("Evidence & query", exact=True).first.wait_for()
                page.locator('[data-testid="stApp"][data-test-script-state="notRunning"]').wait_for(timeout=90000)
                check_layout("paired answers")
                page.screenshot(path=str(destination / "desktop-answers.png"))
                page.get_by_text("Evidence & query", exact=True).first.click()
                page.wait_for_timeout(500)
                page.screenshot(path=str(destination / "desktop-chat.png"), full_page=True)
                print("Chat screenshot saved", flush=True)
                page.get_by_placeholder("Ask about drivers, teams, races...").fill("Predict Norris at the 2024 Miami Grand Prix.")
                page.get_by_placeholder("Ask about drivers, teams, races...").press("Enter")
                page.get_by_role("button", name="Predict", exact=True).wait_for()
                page.locator('[data-testid="stApp"][data-test-script-state="notRunning"]').wait_for(timeout=90000)
                check_layout("prediction form")
                page.screenshot(path=str(destination / "desktop-form.png"), full_page=True)
                page.get_by_role("button", name="Predict", exact=True).click()
                page.get_by_text("Podium probability", exact=True).wait_for()
                page.get_by_text("Actual finish", exact=False).wait_for()
                page.locator('[data-testid="stApp"][data-test-script-state="notRunning"]').wait_for(timeout=90000)
                page.get_by_text("Podium probability", exact=True).scroll_into_view_if_needed()
                check_layout("prediction results")
                summary = page.locator('.prediction-summary').bounding_box()
                chart = page.locator('.prediction-chart').bounding_box()
                assert page.locator('.prediction-summary-row').count() == 4
                assert abs(summary['y'] - chart['y']) <= 1
                assert abs(summary['height'] - chart['height']) <= 1
                heights = page.locator('.prediction-summary-row').evaluate_all('(cards) => cards.map(card => card.getBoundingClientRect().height)')
                assert max(heights) - min(heights) <= 1
                page.screenshot(path=str(destination / "desktop-prediction.png"), full_page=True)
                print("Prediction screenshot saved", flush=True)
                if not args.desktop_only:
                    page.set_viewport_size({"width": 390, "height": 844})
                    collapse = page.locator('[data-testid="stSidebarCollapseButton"]')
                    if collapse.count():
                        collapse.click(force=True)
                    page.wait_for_timeout(500)
                    page.get_by_text("Podium probability", exact=True).scroll_into_view_if_needed()
                    page.screenshot(path=str(destination / "mobile-prediction.png"), full_page=True)
                overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
                errors = page.locator('[data-testid="stException"]').count()
                report = dict(desktop=[1440, 1000], mobile=None if args.desktop_only else [390, 844], horizontal_overflow=overflow,
                    streamlit_exceptions=errors, provider_calls=0,
                    keyboard_navigation_focus=focused_navigation, checks=checks,
                    steps=["welcome", "race podium evidence", "chat handoff", "reviewed prediction"] + ([] if args.desktop_only else ["narrow prediction"]),
                    screenshots=[f.name for f in destination.glob("*.png")])
                (destination / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                print(json.dumps(report))
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=20)


if __name__ == "__main__":
    main()
