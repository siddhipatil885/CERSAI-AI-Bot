"""Playwright browser setup and form handling for the public CERSAI search pages
(field IDs and rules: docs/PORTAL_FINDINGS.md).

The portal answers HTTP 403 to headless browsers, so this opens a normal, visible browser
window. The user needs that window anyway for the CAPTCHA/payment steps."""

from __future__ import annotations

import re

from playwright.sync_api import Browser, Locator, Page, Playwright
from playwright.sync_api import TimeoutError as PWTimeout

from app.config import Settings
from app.portal_fields import DRIVER_SELECTS

SESSION_LOST = re.compile(r"somethingwentwrong|sessionexpired|login\.prg", re.I)


class PortalError(Exception):
    """The portal rejected the input or a manual step was not completed. Not retried automatically."""


class SessionLost(Exception):
    """Portal session expired or an unexpected page appeared. Retried if no fee was paid yet."""


def launch(pw: Playwright, s: Settings) -> Browser:
    """Open a visible browser: BROWSER_CHANNEL if set, else installed Edge or Chrome, else Playwright's
    own Chromium (needs `playwright install chromium`)."""
    channels = [s.browser_channel] if s.browser_channel else []
    channels += [c for c in ("msedge", "chrome", None) if c not in channels]
    errors = []
    for ch in channels:
        try:
            return pw.chromium.launch(headless=s.headless, slow_mo=s.slow_mo_ms, channel=ch)
        except Exception as e:  # channel not installed or blocked by the OS
            errors.append(f"{ch or 'chromium'}: {str(e).splitlines()[0]}")
    raise RuntimeError("Could not start a browser. Install Microsoft Edge or Google Chrome, or run "
                       "'python -m playwright install chromium'. Details: " + " | ".join(errors))


class PortalBrowser:
    def __init__(self, page: Page, settings: Settings, log=print):
        self.page = page
        self.s = settings
        self.log = log
        page.set_default_timeout(settings.nav_timeout_ms)

    # ------------------------------------------------------------ navigation

    def open(self, path: str) -> None:
        url = f"{self.s.portal_base_url}/{path}"
        self.log(f"Opening {url}")
        resp = self.page.goto(url, wait_until="domcontentloaded")
        if resp is not None and resp.status == 403:
            raise PortalError("Portal returned 403 Forbidden (it blocks headless browsers; set HEADLESS=false)")
        self.page.wait_for_load_state("networkidle")
        self.dismiss_popups()
        self.check_session()

    def check_session(self) -> None:
        if SESSION_LOST.search(self.page.url):
            raise SessionLost(f"Portal redirected to {self.page.url}")

    def dismiss_popups(self) -> None:
        """Close the announcement modals if one is covering the form."""
        for sel in (".modal.show .close", ".modal.show button:has-text('×')", ".modal.show button:has-text('Close')"):
            loc = self.page.locator(sel)
            if loc.count() and loc.first.is_visible():
                loc.first.click()
                self.page.wait_for_timeout(300)
        self.page.keyboard.press("Escape")

    # ------------------------------------------------------------ form

    def field(self, element_id: str) -> Locator:
        return self.page.locator(f'[id="{element_id}"]').first

    def fill_form(self, params: dict) -> None:
        """Fill fields by portal element id; selects that reveal more fields go first."""
        for key in DRIVER_SELECTS:
            if key in params:
                self.set_value(key, params[key])
                self.page.wait_for_timeout(800)  # dependent fields render on change
        for key, value in params.items():
            if key not in DRIVER_SELECTS:
                self.set_value(key, value)

    def set_value(self, element_id: str, value: str) -> None:
        loc = self.field(element_id)
        try:
            loc.wait_for(state="visible", timeout=10_000)
        except PWTimeout as e:
            raise PortalError(f"Form field '{element_id}' not found on the portal page") from e
        if loc.evaluate("e => e.tagName") == "SELECT":
            try:
                loc.select_option(label=value, timeout=5_000)
            except PWTimeout:
                try:
                    loc.select_option(value=value, timeout=5_000)
                except PWTimeout as e:
                    raise PortalError(f"'{value}' is not an option of '{element_id}' on the portal") from e
        else:
            loc.fill(value)
            loc.dispatch_event("change")
            loc.blur()

    def validation_messages(self) -> list[str]:
        msgs = self.page.locator(".text-danger:visible, .invalid-feedback:visible, span.error:visible")
        return [t.strip() for t in msgs.all_inner_texts() if t.strip()][:5]

    def visible_button(self, pattern: str, scope: str = "body") -> Locator | None:
        loc = self.page.locator(scope).get_by_role("button", name=re.compile(pattern, re.I))
        for i in range(loc.count()):
            if loc.nth(i).is_visible():
                return loc.nth(i)
        return None

    # ------------------------------------------------------------ captcha

    def captcha_image(self) -> Locator:
        for sel in ('img[alt="captcha" i]:visible', 'img[src*="captcha" i]:visible'):
            loc = self.page.locator(sel)
            if loc.count():
                return loc.first
        raise PortalError("CAPTCHA image not found on the page")

    def save_captcha(self, path: str) -> None:
        img = self.captcha_image()
        self.page.wait_for_function("e => e.complete && e.naturalWidth > 0", arg=img.element_handle(), timeout=15_000)
        img.screenshot(path=path)
