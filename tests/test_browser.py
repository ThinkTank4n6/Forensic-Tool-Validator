"""The page, driven in Chromium the way an examiner uses it.

Build a test image from the ribbon, run a validation, find it in the log,
verify its report, and check nothing on the page throws. At 1280 x 720,
every ribbon group is on screen.
"""

import os
import sys
import threading

from _util import ROOT, check, done, not_checked, workdir

tmp = workdir("ftv-browser")
print("test_browser: the page works in a browser")

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    not_checked("the browser test: Playwright is not installed")
    done()
    sys.exit(0)

import logging

from werkzeug.serving import make_server

logging.getLogger("werkzeug").setLevel(logging.ERROR)

from ftv import profiles
from ftv.web import app as web

carver = os.path.join(ROOT, "tests", "fixtures", "standin_carver.py")
profiles.save({"name": "Stand-in", "kind": "command", "program": sys.executable,
               "args": f'"{carver}" "{{image}}" "{{out}}"',
               "version_args": f'"{carver}" --version', "ignore": ["*.txt"]})

server = make_server("127.0.0.1", 0, web.app, threaded=True)
port = server.server_port
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{port}/"


def launch(p):
    try:
        return p.chromium.launch()
    except Exception:
        for exe in ("/usr/bin/google-chrome", "/usr/bin/chromium"):
            if os.path.exists(exe):
                return p.chromium.launch(executable_path=exe, args=["--no-sandbox"])
        raise


with sync_playwright() as p:
    try:
        browser = launch(p)
    except Exception as exc:
        not_checked(f"the browser test: no Chromium to drive ({exc})")
        done()
        sys.exit(0)
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(url)
    page.wait_for_selector(".ribbon-tab")
    tabs = page.eval_on_selector_all(".ribbon-tab", "els => els.map(e => e.textContent)")
    check("five ribbon tabs, in order", tabs == ["file", "reference sets", "tools", "validate", "records"], str(tabs))

    for tab in tabs:
        page.click(f'[data-ribbon="{tab}"]')
        over = page.evaluate("""() => [...document.querySelectorAll('.ribbon-group')]
            .some(g => g.getBoundingClientRect().right > window.innerWidth)""")
        check(f"'{tab}': every group is on screen at 1280 px", not over)

    page.click('[data-ribbon="reference sets"]')
    page.click('.ribbon-item:has-text("Build a test image")')
    page.fill("#build-name", "Browser set")
    page.fill("#build-folder", f"{tmp}/ref")
    page.click("#build-go")
    page.wait_for_selector('.case:has-text("Browser set")', timeout=60000)
    page.wait_for_selector("#rd-name", timeout=10000)
    check("a built set appears and opens", page.input_value("#rd-name") == "Browser set")
    check("its 21 files are listed", page.locator("#rd-files tr").count() == 21)
    check("a built set's states are not editable", page.locator("[data-state]").count() == 0)

    page.fill('[data-acc="allocated"]', "10")
    page.fill('[data-acc="deleted"]', "10")
    page.fill('[data-acc="unallocated"]', "10")
    page.click("#rd-save")
    page.wait_for_timeout(600)

    page.click('.ribbon-item:has-text("NIST test data")')
    page.wait_for_selector("#nist-list [data-nist]")
    check("the NIST window lists the three data sets, with a Download each",
          page.locator("#nist-list [data-nist]").count() == 4
          and page.locator("#nist-list [data-fetch]").count() == 4)
    check("only one is marked as having hashes published by NIST",
          page.locator("#nist-list .pill.ok").count() == 1 and page.locator("#nist-list .pill.warn").count() == 3)
    check("Check and Make reference sets are off for a set not downloaded",
          page.locator("#nist-list [data-check][disabled]").count() == 4
          and page.locator("#nist-list [data-refs][disabled]").count() == 4)
    check("the set NIST keeps elsewhere asks for its folder", page.locator("#nist-local").count() == 1)
    page.keyboard.press("Escape")

    page.click('[data-ribbon="validate"]')
    cancel_off = page.locator('.ribbon-item:has-text("Cancel")').get_attribute("class")
    check("Cancel is off while nothing runs", "disabled" in cancel_off)
    page.fill("#run-note", "browser test")
    page.on("dialog", lambda d: d.accept())         # no signing key: run anyway
    page.click("#run-go")
    page.wait_for_selector(".outcomebox", timeout=60000)
    text = page.inner_text(".outcomebox")
    check("the run's result is shown", "Criteria met" in text, text)
    check("'Open report' is on once there is a result",
          "disabled" not in page.locator('.ribbon-item:has-text("Open report")').get_attribute("class"))

    page.click('[data-ribbon="records"]')
    check("the run is in the log", page.locator("#log-rows tr").count() == 1)
    page.click('.ribbon-item:has-text("Check the log")')
    page.wait_for_timeout(400)
    check("the log checks intact", "intact" in page.inner_text("#chain-state"))

    with page.expect_popup() as pop:
        page.click('#log-rows [data-report]')
    report = pop.value
    report.wait_for_load_state()
    check("the report opens", "Tool validation record" in report.content())
    report.close()

    page.click('[data-ribbon="file"]')
    page.click('.ribbon-item:has-text("Signing key")')
    page.fill("#key-owner", "Det. Browser")
    page.click("#key-make")
    page.wait_for_selector("#key-body .fp")
    check("a key is made from the page", len(page.inner_text("#key-body .fp").split()) == 16)
    page.keyboard.press("Escape")
    check("nothing on the page threw", not errors, "; ".join(errors[:3]))
    browser.close()

server.shutdown()
done()
