"""DB-backed job context: status updates, logs and the human-in-the-loop waits.

Waits poll the database (the dashboard writes the CAPTCHA answer / "done" flag through the API)
and use page.wait_for_timeout so Playwright keeps processing browser events meanwhile."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import Page

from app import storage
from app.config import get_settings
from app.db import session_scope
from app.models import JobLog, JobStatus, SearchRequest
from worker.browser import PortalError  # noqa: F401  (re-exported for worker.run)


class Cancelled(Exception):
    pass


class UserTimeout(Exception):
    """The user did not complete a manual step in time. Not retried automatically."""


class Job:
    def __init__(self, job_id: uuid.UUID):
        self.id = job_id
        self.settings = get_settings()
        self.dir = storage.job_dir(str(job_id))
        self._last_live = 0.0

    # ------------------------------------------------------------ state

    def snapshot(self) -> SearchRequest:
        with session_scope() as db:
            req = db.get(SearchRequest, self.id)
            db.expunge(req)
            return req

    def update(self, **fields) -> None:
        with session_scope() as db:
            req = db.get(SearchRequest, self.id)
            for k, v in fields.items():
                setattr(req, k, v)

    def status(self, status: JobStatus, message: str, **fields) -> None:
        self.update(status=status.value, status_message=message, **fields)
        self.log(message, step=status.value.lower())

    def log(self, message: str, level: str = "INFO", step: str | None = None, page: Page | None = None) -> None:
        shot = None
        if page is not None:
            try:
                path = self.dir / f"step_{int(time.time() * 1000)}.jpg"
                page.screenshot(path=str(path), full_page=False, type="jpeg", quality=55)
                shot = storage.relative(path)
            except Exception:
                pass
        with session_scope() as db:
            db.add(JobLog(search_request_id=self.id, level=level, step=step, message=message, screenshot_path=shot))
        try:
            print(f"[{self.id}] {level} {message}", flush=True)
        except Exception:  # console output must never break a running search
            pass

    def check_cancel(self) -> None:
        if self.snapshot().cancel_requested:
            raise Cancelled()

    def live(self, page: Page, force: bool = False) -> None:
        """Refresh the dashboard's live view of the bot browser (throttled)."""
        if not force and time.monotonic() - self._last_live < 3:
            return
        self._last_live = time.monotonic()
        path = self.dir / "live.jpg"
        try:
            page.screenshot(path=str(path), type="jpeg", quality=60)
            self.update(live_screenshot_path=storage.relative(path))
        except Exception:
            pass

    # ------------------------------------------------------------ human-in-the-loop

    def wait_captcha(self, page: Page, image: Path, attempt: int,
                     answered_in_browser: Callable[[], bool] = lambda: False) -> str | None:
        """Wait for the dashboard answer. Returns None if the user solved it in the bot window instead."""
        self.update(
            status=JobStatus.AWAITING_CAPTCHA.value,
            awaiting_reason="captcha",
            status_message=f"Enter the CAPTCHA shown in the dashboard (attempt {attempt})",
            captcha_image_path=storage.relative(image),
            captcha_answer=None,
            captcha_attempts=attempt,
        )
        self.log(f"Waiting for CAPTCHA answer (attempt {attempt})", step="captcha")
        deadline = time.monotonic() + self.settings.captcha_wait_seconds
        while time.monotonic() < deadline:
            req = self.snapshot()
            if req.cancel_requested:
                raise Cancelled()
            if answered_in_browser():
                self.update(status=JobStatus.PROCESSING.value, awaiting_reason=None,
                            status_message="CAPTCHA entered in the bot window")
                return None
            if req.captcha_answer:
                self.update(status=JobStatus.PROCESSING.value, awaiting_reason=None,
                            status_message="Submitting CAPTCHA", captcha_answer=None)
                return req.captcha_answer
            self.live(page)
            page.wait_for_timeout(1000)
        raise UserTimeout("No CAPTCHA answer received in time")

    def wait_user(
        self,
        page: Page,
        reason: str,
        message: str,
        until: Callable[[], bool] | None = None,
        timeout: int | None = None,
    ) -> bool:
        """Hand control to the user in the bot window.

        Returns True when `until()` became true (the bot saw the expected result itself),
        False when the user clicked "Done" in the dashboard first."""
        self.update(status=JobStatus.AWAITING_USER.value, awaiting_reason=reason,
                    status_message=message, user_action_done=False)
        self.log(message, step=reason, page=page)
        deadline = time.monotonic() + (timeout or self.settings.user_action_wait_seconds)
        try:
            while time.monotonic() < deadline:
                if until is not None and until():
                    return True
                req = self.snapshot()
                if req.cancel_requested:
                    raise Cancelled()
                if req.user_action_done:
                    return False
                self.live(page)
                page.wait_for_timeout(1000)
            raise UserTimeout(f"Manual step not completed in time: {message}")
        finally:
            self.update(status=JobStatus.PROCESSING.value, awaiting_reason=None, user_action_done=False)

    def wait_choice(self, page: Page, message: str, seconds: int) -> str | None:
        """Ask the user (dashboard) to choose the report asset; None if they don't within `seconds`."""
        self.update(status=JobStatus.AWAITING_USER.value, awaiting_reason="report_choice",
                    status_message=message, user_action_done=False)
        self.log(message, step="report_choice")
        deadline = time.monotonic() + seconds
        try:
            while time.monotonic() < deadline:
                req = self.snapshot()
                if req.cancel_requested:
                    raise Cancelled()
                if req.report_asset_id:
                    return req.report_asset_id
                if req.user_action_done:
                    return None
                self.live(page)
                page.wait_for_timeout(1000)
            return None
        finally:
            self.update(status=JobStatus.PROCESSING.value, awaiting_reason=None, user_action_done=False)

    def finish(self, status: JobStatus, message: str, error: str | None = None) -> None:
        self.update(status=status.value, status_message=message, error=error, awaiting_reason=None,
                    finished_at=datetime.now(timezone.utc))
        self.log(message, level="ERROR" if status == JobStatus.FAILED else "INFO", step="finish")
