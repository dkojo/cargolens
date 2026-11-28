"""Capture CargoLens app screenshots from the LOCAL Docker stack (http://localhost).

Usage (stack running, demo data freshly loaded with --reset):
    python scripts/capture_screenshots.py <credentials-file> docs/screenshots
Needs Playwright and Google Chrome. Runs against localhost only, never the live site.
"""
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost"
creds = Path(sys.argv[1]).read_text(encoding="utf-8")
OUT = Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)


def pw(user):
    return re.search(rf"^{user}\s+(\S+)", creds, re.M).group(1)


def ctx(browser, theme):
    c = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2,
                            color_scheme="dark" if theme == "dark" else "light")
    c.add_init_script(f"try {{ localStorage.setItem('cargolens-theme', '{theme}') }} catch (e) {{}}")
    return c


def settle(page):
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(900)


def full(page, path):
    """The app scrolls inside its own panel, so grow the window to the panel's content height first."""
    h = page.evaluate("""() => Math.max(document.documentElement.scrollHeight,
        ...[...document.querySelectorAll('*')].filter(e => /(auto|scroll)/.test(getComputedStyle(e).overflowY))
            .map(e => e.scrollHeight + e.getBoundingClientRect().top))""")
    page.set_viewport_size({"width": 1440, "height": min(int(h) + 8, 6000)})
    page.wait_for_timeout(700)
    page.screenshot(path=OUT / path)
    page.set_viewport_size({"width": 1440, "height": 900})


def login(page, user, shot=None):
    page.goto(BASE + "/")
    page.wait_for_selector("#u")
    if shot:
        settle(page)
        page.screenshot(path=OUT / shot)
    page.fill("#u", user)
    page.fill("#p", pw(user))
    page.click("button[type=submit], form button")
    page.wait_for_selector("#u", state="detached")
    settle(page)


def shipment(page, sid, name, full=True):  # noqa: shadowing is intentional
    page.goto(f"{BASE}/shipments/{sid}")
    settle(page)
    if full:
        globals()["full"](page, name)
    else:
        page.screenshot(path=OUT / name)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")

    c = ctx(browser, "light"); page = c.new_page()
    login(page, "officer", "01-login.png")
    page.screenshot(path=OUT / "02-risk-queue.png")
    shipment(page, "CL-003677", "03-shipment-undeclared-electronics.png")
    shipment(page, "CL-003862", "04-shipment-repeat-personal-relief.png")
    shipment(page, "CL-003882", "05-shipment-hs-misclassification.png")
    shipment(page, "CL-003910", "06-shipment-context-only-risk.png")
    page.goto(f"{BASE}/shipments/CL-003908"); settle(page)
    page.fill("#note", "Agree: dense object among hand tools. Request devanning.")
    page.get_by_role("button", name="Inspect").click()
    page.get_by_text(re.compile(r"Finding:|Inspection found nothing")).wait_for()
    settle(page)
    globals()["full"](page, "07-decision-simulated-outcome.png")
    page.goto(BASE + "/how-it-works"); settle(page)
    globals()["full"](page, "08-how-it-works.png")
    c.close()

    c = ctx(browser, "light"); page = c.new_page()
    login(page, "supervisor")
    page.goto(BASE + "/dashboard"); page.wait_for_timeout(1500); settle(page)
    globals()["full"](page, "09-supervisor-dashboard.png")
    c.close()

    c = ctx(browser, "light"); page = c.new_page()
    login(page, "auditor")
    page.goto(BASE + "/audit"); settle(page)
    page.get_by_role("button", name=re.compile("Verify chain integrity")).click()
    page.wait_for_timeout(800); settle(page)
    globals()["full"](page, "10-audit-trail-verified.png")
    c.close()

    c = ctx(browser, "dark"); page = c.new_page()
    login(page, "officer")
    page.screenshot(path=OUT / "11-risk-queue-dark.png")
    shipment(page, "CL-003677", "12-shipment-dark.png", full=False)
    c.close()
    browser.close()
print("done")
