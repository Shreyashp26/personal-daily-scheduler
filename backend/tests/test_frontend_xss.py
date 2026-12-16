"""Hostile task / note text must show up as plain text in every view.

Needs a real browser, so it is skipped unless Playwright and a Chromium are
available (`pip install playwright`; set CHROMIUM_PATH to use an existing
Chromium). It is not part of the default CI run.
"""
import os
import socket
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

sync_api = pytest.importorskip("playwright.sync_api")

BACKEND = Path(__file__).resolve().parents[1]
TOMORROW = str(date.today() + timedelta(days=1))
PAYLOADS = [
    '<img src=x onerror="window.__xss=(window.__xss||0)+1">',
    '"><svg onload="window.__xss=(window.__xss||0)+1">',
    '</script><script>window.__xss=99</script>',
    '<b id="injected">bold</b>',
]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    env = {
        **os.environ,
        "SERVE_FRONTEND": "1",
        "SCHEDULER_DB": str(tmp_path_factory.mktemp("db") / "xss.db"),
        "PYTHONPATH": str(BACKEND),
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "daylight.main:app", "--port", str(port)],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            httpx.get(base + "/tasks/", timeout=1)
            break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        process.kill()
        pytest.skip("could not start the test server")
    yield base
    process.terminate()


@pytest.fixture(scope="module")
def page(server):
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(
                executable_path=os.environ.get("CHROMIUM_PATH"),
                args=["--no-sandbox"],
            )
        except Exception as error:  # no browser installed
            pytest.skip(f"no Chromium: {error}")
        page = browser.new_page()
        page.on("dialog", lambda dialog: dialog.dismiss())
        yield page
        browser.close()


def test_hostile_text_is_shown_as_text_in_every_view(server, page):
    for index, payload in enumerate(PAYLOADS):
        start = f"{9 + index:02d}:00:00"
        end = f"{9 + index:02d}:50:00"
        task = httpx.post(server + "/tasks/", json={
            "name": payload[:120], "task_date": TOMORROW, "start_time": start,
            "end_time": end, "notes": payload})
        assert task.status_code == 201, task.text
        note = httpx.post(server + "/personal-notes", json={
            "title": payload[:100], "content": payload})
        assert note.status_code in (200, 201), note.text

    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(server + "/")
    page.wait_for_timeout(500)

    for view in ["upcoming", "all", "weekly", "monthly", "notes"]:
        page.click(f'[data-view="{view}"]')
        page.wait_for_timeout(500)
        assert page.locator("#injected, img[src='x'], svg[onload]").count() == 0, view
        assert page.evaluate("window.__xss || 0") == 0, view

    page.click('[data-view="all"]')
    page.wait_for_timeout(500)
    # The payload really is on screen, as text (so the check above is not vacuous).
    assert "<img src=x" in page.locator("#task-list").inner_text()

    page.fill("#task-search", "<img")
    page.wait_for_timeout(500)
    page.locator('[data-action="edit"], [data-action="details"]').first.click()
    page.wait_for_timeout(300)
    assert page.evaluate("window.__xss || 0") == 0
    assert not errors
