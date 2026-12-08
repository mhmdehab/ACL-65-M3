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
                page.evaluate("document.fonts.load('18px \"Titillium Web\"')")
                assert page.evaluate("document.fonts.check('18px \"Titillium Web\"')")
                page.wait_for_timeout(500)
                page.screenshot(path=str(destination / "desktop-home.png"), full_page=True)
                bounds = page.locator('.st-key-chat_messages').evaluate("e => e.parentElement.getBoundingClientRect().bottom")
                assert bounds <= page.locator('.st-key-composer').bounding_box()['y']
                print("Welcome screenshot saved", flush=True)
                setup = page.get_by_role("button", name="Race setup", exact=True)
                area = page.get_by_role("textbox", name="Your question")
                one_line = area.bounding_box()['height']
                area.fill('fefv' * 40)
                page.wait_for_timeout(200)
                assert area.bounding_box()['height'] > one_line
                assert area.evaluate('e => e.scrollWidth <= e.clientWidth')
                area.fill('')
                page.wait_for_timeout(200)
                composer_bottom = page.locator('.st-key-composer').bounding_box()
                area.fill('\n'.join(['A line of text'] * 5))
                page.wait_for_timeout(200)
                assert abs(area.bounding_box()['height'] - one_line * 5) < 2
                grown = page.locator('.st-key-composer').bounding_box()
                assert abs(composer_bottom['y'] - grown['y'] - one_line * 4) < 2
                assert area.evaluate('e => getComputedStyle(e).overflowY') == 'hidden'
                area.fill('\n'.join(['A line of text'] * 12))
                page.wait_for_timeout(200)
                assert abs(area.bounding_box()['height'] - one_line * 5) < 2
                assert area.evaluate('e => getComputedStyle(e).overflowY') == 'auto'
                assert area.evaluate('e => e.scrollHeight > e.clientHeight')
                area.fill('A long wrapped question ' * 100)
                page.wait_for_timeout(200)
                assert abs(area.bounding_box()['height'] - one_line * 5) < 2
                area.fill('Short')
                page.wait_for_timeout(200)
                assert abs(area.bounding_box()['height'] - one_line) < 2
                area.fill('')
                print('PASS: input grows to five lines, scrolls beyond the cap, and shrinks', flush=True)
                assert page.get_by_role("button", name="Send", exact=True).is_disabled()
                assert page.get_by_role("button", name="Compare two drivers", exact=True).count() == 0
                area.fill("Compare two drivers")
                setup.click()
                dialog = page.get_by_role("dialog", name="Race setup")
                page.wait_for_timeout(250)
                before = dialog.bounding_box()
                page.get_by_role("button", name="Model A:").click()
                menu = page.get_by_role("group", name="Model A:")
                menu.wait_for()
                page.wait_for_timeout(250)
                after = dialog.bounding_box()
                assert abs(before["height"]-after["height"]) < 1
                page.screenshot(path=str(destination / "setup-dropdown.png"))
                menu.get_by_role("button", name="gpt-oss-120b Swap with B").click()
                page.get_by_role("button", name="Model A: gpt-oss-120b", exact=True).wait_for()
                page.get_by_role("button", name="Model B: gpt-oss-20b", exact=True).wait_for()
                page.get_by_role("button", name="Model B:").click()
                page.keyboard.press("Escape")
                assert page.get_by_role("group", name="Model B:").count() == 0
                assert dialog.is_visible()
                page.keyboard.press("Escape")
                assert dialog.count() == 0
                setup.click()
                page.locator('.hero h1').click()
                assert dialog.count() == 0
                setup.click()
                page.get_by_role("button", name="Few-shot Learns from examples").click()
                page.keyboard.press("Escape")
                assert 'Few-shot' in page.get_by_role("button", name="Race setup summary").inner_text()
                for width,height in [(1366,768)]:
                    page.set_viewport_size({"width":width,"height":height})
                    page.wait_for_timeout(300)
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
                    setup.click()
                    page.wait_for_timeout(250)
                    box = dialog.bounding_box()
                    assert box['y'] >= 0, box
                    page.screenshot(path=str(destination / f"setup-{width}.png"))
                    page.keyboard.press("Escape")
                area.fill("What is the weather forecast?")
                page.get_by_role("button", name="Send", exact=True).click()
                page.get_by_text("What is the weather forecast?", exact=True).first.wait_for()
                page.locator('[data-testid="stApp"][data-test-script-state="notRunning"]').wait_for(timeout=90000)
                assert not page.locator('[data-testid="stException"]').count()
                assert area.input_value() == ''
                # Build a conversation taller than the viewport and verify the actual
                # page scroll owner, fixed composer, and send-to-latest behavior.
                for index in range(5):
                    area.fill(f"What is the weather forecast? {index}")
                    area.press("Enter")
                    page.get_by_text(f"What is the weather forecast? {index}", exact=True).first.wait_for()
                    page.locator('[data-testid="stApp"][data-test-script-state="notRunning"]').wait_for(timeout=90000)
                page.wait_for_timeout(500)
                main = page.locator('[data-testid="stMain"]')
                assert main.evaluate('e => e.scrollHeight > e.clientHeight')
                assert main.evaluate('e => e.scrollHeight - e.clientHeight - e.scrollTop < 5')
                assert page.locator('.st-key-chat_messages').evaluate(
                    "e => !['auto','scroll'].includes(getComputedStyle(e.parentElement).overflowY)")
                fixed = page.locator('.st-key-composer').bounding_box()
                assert abs(fixed['y'] + fixed['height'] - page.viewport_size['height']) < 2
                assert main.evaluate('e => e.getBoundingClientRect().bottom') <= fixed['y'] + 1
                assert page.locator('[data-testid="stChatMessage"]').last.evaluate(
                    'e => e.getBoundingClientRect().bottom') <= fixed['y']
                area.fill('\n'.join(['Draft line'] * 5))
                page.wait_for_timeout(300)
                raised = page.locator('.st-key-composer').bounding_box()
                assert raised['y'] < fixed['y'] - 90
                assert main.evaluate('e => e.getBoundingClientRect().bottom') <= raised['y'] + 1
                assert page.locator('[data-testid="stChatMessage"]').last.evaluate(
                    'e => e.getBoundingClientRect().bottom') <= raised['y']
                area.fill('')
                page.wait_for_timeout(300)
                main.evaluate('e => e.scrollTop = 0')
                page.wait_for_timeout(300)
                assert abs(page.locator('.st-key-composer').bounding_box()['y'] - fixed['y']) < 2
                main.evaluate('e => e.scrollTop = (e.scrollHeight-e.clientHeight)/2')
                page.wait_for_timeout(300)
                assert main.evaluate('e => e.getBoundingClientRect().bottom') <= fixed['y'] + 1
                area.fill('What is the weather forecast? newest')
                area.press('Enter')
                page.get_by_text('What is the weather forecast? newest', exact=True).first.wait_for()
                page.locator('[data-testid="stApp"][data-test-script-state="notRunning"]').wait_for(timeout=90000)
                page.wait_for_timeout(500)
                assert main.evaluate('e => e.scrollHeight - e.clientHeight - e.scrollTop < 5')
                area.focus()
                assert page.locator('.box').evaluate('e => getComputedStyle(e).borderTopColor') != 'rgb(255, 45, 45)'
                page.screenshot(path=str(destination / 'chat-scroll.png'))
                # Simulate a long arriving reply without requiring a live provider.
                latest = page.locator('[data-testid="stChatMessage"]').last
                reply_id = latest.locator('.chat-answer-start').get_attribute('data-turn-id')
                assert page.locator('.composer-root').evaluate(
                    'e => e.composerState.targetTurnId') == reply_id
                latest.evaluate("""e => {
                    const content = document.createElement('div');
                    content.style.height = '1800px';
                    content.textContent = 'Long answer regression fixture';
                    e.appendChild(content);
                }""")
                page.wait_for_timeout(500)
                assert abs(latest.bounding_box()['y'] - main.bounding_box()['y'] - 64) < 5, {
                    'answer': latest.bounding_box(), 'main': main.bounding_box(),
                    'scroll': main.evaluate('e => e.scrollTop')}
                assert main.evaluate('e => e.scrollHeight - e.clientHeight - e.scrollTop > 500')
                main.hover()
                page.mouse.wheel(0, 300)
                page.wait_for_timeout(300)
                reading_position = main.evaluate('e => e.scrollTop')
                latest.evaluate("e => e.lastElementChild.style.height = '2000px'")
                page.wait_for_timeout(300)
                assert abs(main.evaluate('e => e.scrollTop') - reading_position) < 5
                print('PASS: long replies open at the top and allow manual reading', flush=True)
                print('PASS: page scrolling, fixed bottom composer, send-to-latest, neutral focus border', flush=True)
                print("PASS: removed chips, disabled send, overlay geometry, swaps, modes, Escape, outside click, responsive layout, send", flush=True)
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=20)


if __name__ == "__main__":
    main()

