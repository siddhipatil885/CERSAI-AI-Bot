"""Playwright automation of the public CERSAI search (see docs/PORTAL_FINDINGS.md).

Automated: navigation, form filling, CAPTCHA capture and submission, result paging, opening
record details, report download, data capture.
Handed to the user: reading the CAPTCHA, the fee declaration and payment. The bot never
ticks the declaration, never enters payment details and never tries to get around a portal restriction.
Whenever a UI step can't be automated (e.g. after a portal redesign), the bot asks the user to
do it in the bot window. Capture keeps recording the data either way."""

from __future__ import annotations

import mimetypes
import re
import time
from pathlib import Path

from playwright.sync_api import Download, Locator, sync_playwright
from sqlalchemy import select

from app import crypto, storage
from app.db import session_scope
from app.models import Document, DocumentStatus, JobStatus
from app.portal_fields import PAGES
from worker.browser import PortalBrowser, PortalError, launch
from worker.capture import Capture
from worker.job import Cancelled, Job

CAPTCHA_FAILED_TEXT = re.compile(r"captcha validation failed|invalid captcha", re.I)


class CersaiBot(PortalBrowser):
    """Full search flow on top of PortalBrowser's navigation and form handling."""

    def __init__(self, job: Job):
        self.job = job
        self.s = job.settings
        self.capture: Capture
        self.downloads: list[Download] = []
        self.payment_stage_reached = False

    # ================================================================== entry

    def run(self) -> str:
        req = self.job.snapshot()
        params = crypto.merge_sensitive(req.params, req.params_encrypted)
        with sync_playwright() as pw:
            browser = launch(pw, self.s)
            ctx = browser.new_context(accept_downloads=True, viewport={"width": 1366, "height": 900},
                                      locale="en-IN")
            ctx.on("page", lambda p: p.on("download", self.downloads.append))
            PortalBrowser.__init__(self, ctx.new_page(), self.s,
                                   log=lambda m: self.job.status(JobStatus.PROCESSING, m))
            self.page.on("download", self.downloads.append)
            self.capture = Capture(self.page, self.job)
            try:
                self.open(PAGES[req.category])
                if req.category == "search_report":
                    return self.run_search_report(params)
                return self.run_search(params)
            except Cancelled:
                raise
            except Exception:
                self.job.log("Error state captured", level="ERROR", step="error", page=self.page)
                raise
            finally:
                ctx.close()
                browser.close()

    # ================================================================== navigation

    def open(self, path: str) -> None:
        super().open(path)
        self.job.live(self.page, force=True)

    # ================================================================== form

    def fill_form(self, params: dict) -> None:
        self.job.status(JobStatus.PROCESSING, "Filling the search form")
        super().fill_form(params)
        self.job.log("Form filled", step="form", page=self.page)

    # ================================================================== captcha


    def submit_with_captcha(self, captcha_input: str, success: tuple[str, ...]) -> None:
        """Ask the user for the CAPTCHA, submit, and retry with a fresh image if it's rejected.
        Returns once one of the `success` endpoints responds OK (or a download starts)."""
        for attempt in range(1, self.s.captcha_max_attempts + 1):
            self.job.check_cancel()
            img = self.captcha_image()
            self.page.wait_for_function("e => e.complete && e.naturalWidth > 0", arg=img.element_handle(),
                                        timeout=15_000)
            shot = self.job.dir / f"captcha_{attempt}.png"
            img.screenshot(path=str(shot))
            before = self.capture.mark()
            answer = self.job.wait_captcha(
                self.page, shot, attempt,
                answered_in_browser=lambda: any(
                    e.ok and any(s in e.endpoint for s in success) for e in self.capture.since(before)),
            )
            if answer is None:
                self.job.log("CAPTCHA was entered directly in the bot window; continuing", step="captcha",
                             page=self.page)
                return

            self.field(captcha_input).fill(answer)
            submit = self.visible_button(r"^\s*submit\s*$")
            if submit is None:
                raise PortalError("Submit button not found")
            if not submit.is_enabled():
                raise PortalError("The portal did not accept the form: "
                                  + ("; ".join(self.validation_messages()) or "required fields missing"))
            mark = self.capture.mark()
            n_downloads = len(self.downloads)
            submit.click()

            outcome = self._await_submit(mark, n_downloads, success)
            if outcome == "ok":
                self.job.log(f"Search submitted (CAPTCHA attempt {attempt})", step="submit", page=self.page)
                return
            if outcome == "captcha":
                self.job.log(f"CAPTCHA rejected by the portal (attempt {attempt})", level="WARN", step="captcha")
                self.close_error_popup()
                self.page.wait_for_timeout(800)  # portal reloads the image itself
                continue
            raise PortalError(outcome)
        raise PortalError(f"CAPTCHA rejected {self.s.captcha_max_attempts} times")

    def _await_submit(self, mark: int, n_downloads: int, success: tuple[str, ...]) -> str:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            for e in self.capture.since(mark):
                if "CaptchaHashValidation" in e.endpoint and not e.ok:
                    return "captcha"
                if any(s in e.endpoint for s in success):
                    return "ok" if e.ok else f"Portal error: {e.error_message}"
            if len(self.downloads) > n_downloads:
                return "ok"
            if self.page.get_by_text(CAPTCHA_FAILED_TEXT).first.is_visible():
                return "captcha"
            self.check_session()
            self.page.wait_for_timeout(500)
        msgs = self.validation_messages()
        return "No response from the portal after submitting" + (f": {'; '.join(msgs)}" if msgs else "")

    def close_error_popup(self) -> None:
        for pattern in (r"^\s*ok\s*$", r"^\s*close\s*$", r"^\s*×\s*$"):
            btn = self.visible_button(pattern)
            if btn is not None:
                btn.click()
                return
        self.page.keyboard.press("Escape")

    # ================================================================== asset / debtor search

    def run_search(self, params: dict) -> str:
        self.page.locator("select:visible").first.wait_for()
        self.fill_form(params)
        self.submit_with_captcha("jcaptcha", success=("performSearchAction",))

        req = self.job.snapshot()
        fee = f"₹{req.fee_amount}" if req.fee_amount else "the search fee"
        ref = req.search_reference_number or "-"
        self.payment_stage_reached = True
        self.job.wait_user(
            self.page,
            reason="payment",
            message=(f"Search Reference No. {ref}. In the bot's browser window, check the details, tick the "
                     f"declaration, click 'Proceed to Pay' and pay {fee}. The bot continues once results load."),
            until=lambda: self.capture.has("displaySearchResultAction"),
        )
        if not self._wait_for(lambda: self.capture.has("displaySearchResultAction"), 20):
            raise PortalError(f"No search results received; was the payment completed? "
                              f"If it was, fetch the report with Search Reference No. {ref}.")

        result_event = self.capture.since(0, "displaySearchResultAction")[-1]
        if not result_event.ok:
            raise PortalError(f"Portal error after payment: {result_event.error_message}")

        req = self.job.snapshot()
        if req.result_count == 0:
            self.job.status(JobStatus.PROCESSING, "No matching records on the portal; downloading the search report")
            self.download_report(kind="NO_MATCH_REPORT")
            return f"No matching records (Search Ref {ref}); search report saved"

        self.job.status(JobStatus.PROCESSING,
                        f"{req.total_reported or req.result_count} matching asset(s); collecting details")
        self.collect_all_pages()
        self.download_report(kind="SEARCH_REPORT")
        req = self.job.snapshot()
        return f"{req.result_count} matching asset(s) saved (Search Ref {ref})"

    # ------------------------------------------------------------------ results

    def _wait_for(self, cond, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if cond():
                return True
            self.page.wait_for_timeout(500)
        return cond()

    def result_rows(self) -> Locator:
        return self.page.locator("#matchingAssetComp input[type=radio]:visible, "
                                 "#matchingAssetComp input[type=checkbox]:visible")

    def collect_all_pages(self) -> None:
        seen_pages = 0
        while True:
            seen_pages += 1
            self.open_details_on_page()
            nxt = self.visible_button(r"^\s*next\s*$", "#matchingAssetComp")
            if nxt is None or not nxt.is_enabled() or seen_pages > 200:
                break
            mark = self.capture.mark()
            nxt.click()
            if not self._wait_for(lambda: self.capture.has("paginationSearchResultAction", mark), 30):
                self.job.log("Next page did not load", level="WARN", step="paginate")
                break
            self.job.log(f"Moved to results page {seen_pages + 1}", step="paginate")

        req = self.job.snapshot()
        missing_details = self._results_without_details()
        if (req.total_reported and req.result_count < req.total_reported) or missing_details:
            self.job.wait_user(
                self.page,
                reason="assist",
                message=(f"Saved {req.result_count}/{req.total_reported or '?'} results; {missing_details} without "
                         "details. Please open the remaining records in the bot window (select a row → "
                         "Submit/View). Everything you open is saved automatically. Click 'Done' when finished."),
                until=lambda: self._results_without_details() == 0
                and (not req.total_reported or self.job.snapshot().result_count >= req.total_reported),
            )

    def _results_without_details(self) -> int:
        from app.models import SearchResult

        with session_scope() as db:
            return db.query(SearchResult).filter(SearchResult.search_request_id == self.job.id,
                                                 SearchResult.security_interest_id.is_(None)).count()

    def open_details_on_page(self) -> None:
        count = self.result_rows().count()
        self.job.log(f"{count} result row(s) on this page", step="details", page=self.page)
        for i in range(count):
            self.job.check_cancel()
            try:
                rows = self.result_rows()
                if i >= rows.count():
                    break
                rows.nth(i).check()
                btn = self.visible_button(r"^\s*(submit|view|select|proceed)\s*$", "#matchingAssetComp")
                if btn is None:
                    raise PortalError("no view button")
                mark = self.capture.mark()
                btn.click()
                got = self._wait_for(lambda: self.capture.has("selectedAssetDetailsAction", mark)
                                     or self.capture.has("cersaisearch/SearchResultAction", mark), 25)
                self.job.log(f"Row {i + 1}: details {'captured' if got else 'not received'}",
                             level="INFO" if got else "WARN", step="details", page=self.page)
                back = self.visible_button(r"go\s*back|^\s*back\s*$")
                if back is not None and not self.result_rows().count():
                    back.click()
                    self.result_rows().first.wait_for(timeout=15_000)
            except Exception as e:  # unexpected layout → leave it to the assist step
                self.job.log(f"Could not open row {i + 1} automatically ({e})", level="WARN", step="details")
                break

    # ------------------------------------------------------------------ report download

    def download_report(self, kind: str) -> None:
        req = self.job.snapshot()
        ref = req.search_reference_number
        if ref and self._existing_report(ref):
            self.job.log(f"Report for Search Ref {ref} already downloaded; skipping", step="download")
            return

        n_before = len(self.downloads)
        mark = self.capture.mark()
        btn = self.visible_button(r"download\s*report")
        if btn is not None:
            btn.click()
            self._wait_for(lambda: len(self.downloads) > n_before or self._report_rejected(mark), 30)
            # The report action may require a fresh CAPTCHA for public users.
            if len(self.downloads) == n_before and self.page.locator('input[id^="jcaptcha"]:visible').count():
                cap_id = self.page.locator('input[id^="jcaptcha"]:visible').first.get_attribute("id")
                try:
                    self.submit_with_captcha(cap_id, success=("DownloadSearchReport", "SearchTransactionReportAction"))
                except PortalError as e:
                    self.job.log(f"Report CAPTCHA step failed: {e}", level="WARN", step="download")
                self._wait_for(lambda: len(self.downloads) > n_before, 30)

        rejected = self._report_rejected(mark)
        if rejected:
            self._record_restricted(kind, ref, rejected)
            return
        if len(self.downloads) == n_before:
            self.job.wait_user(
                self.page,
                reason="assist",
                message="Click 'Download Report' in the bot's browser window (complete the CAPTCHA if asked).",
                until=lambda: len(self.downloads) > n_before,
                timeout=300,
            )
        if len(self.downloads) > n_before:
            self.save_download(self.downloads[-1], kind, ref)
        else:
            self._record_restricted(kind, ref, "Report was not offered for download")

    def _report_rejected(self, mark: int) -> str | None:
        for e in self.capture.since(mark, "SearchTransactionReportAction"):
            if not e.ok:
                return e.error_message
            reason = e.body.get("rejectionReason")
            if reason:
                return str(reason)
        return None

    def _existing_report(self, ref: str) -> Document | None:
        with session_scope() as db:
            return db.scalar(select(Document).where(Document.search_reference_number == ref,
                                                    Document.status == DocumentStatus.DOWNLOADED.value))

    def _record_restricted(self, kind: str, ref: str | None, note: str) -> None:
        status = (DocumentStatus.PAYMENT_REQUIRED if re.search(r"pay|fee", note, re.I)
                  else DocumentStatus.RESTRICTED)
        with session_scope() as db:
            db.add(Document(search_request_id=self.job.id, kind=kind, status=status.value,
                            search_reference_number=ref, note=note))
        self.job.log(f"Report not downloaded: {note}", level="WARN", step="download")

    def save_download(self, dl: Download, kind: str, ref: str | None) -> None:
        name = dl.suggested_filename or f"{ref or 'report'}.pdf"
        safe = re.sub(r"[^\w.\-]+", "_", f"{ref + '_' if ref and ref not in name else ''}{name}")
        target: Path = storage.job_dir(str(self.job.id), "documents") / safe
        dl.save_as(str(target))
        digest = storage.sha256_file(target)
        with session_scope() as db:
            dup = db.scalar(select(Document).where(Document.sha256 == digest))
            if dup is not None:
                target.unlink(missing_ok=True)
                db.add(Document(search_request_id=self.job.id, kind=kind, status=DocumentStatus.DUPLICATE.value,
                                search_reference_number=ref, filename=dup.filename, storage_path=dup.storage_path,
                                size_bytes=dup.size_bytes, content_type=dup.content_type,
                                note=f"Identical to document #{dup.id}"))
                self.job.log(f"Downloaded report is identical to document #{dup.id}", step="download")
                return
            db.add(Document(search_request_id=self.job.id, kind=kind, status=DocumentStatus.DOWNLOADED.value,
                            search_reference_number=ref, filename=safe, storage_path=storage.relative(target),
                            sha256=digest, size_bytes=target.stat().st_size,
                            content_type=mimetypes.guess_type(safe)[0] or "application/pdf"))
        self.job.log(f"Saved report {safe} ({target.stat().st_size} bytes)", step="download")

    # ================================================================== search report (re-download)

    def run_search_report(self, params: dict) -> str:
        # The portal accepts either the Search Reference Number or the Transaction ID (one disables the other).
        ref = params.get("SearchReferenceNumber")
        key, value = ("SearchReferenceNumber", ref) if ref else ("transactionId", params["transactionId"])
        self.job.update(search_reference_number=ref, transaction_id=params.get("transactionId"))
        if ref and self._existing_report(ref):
            return f"Report for Search Ref {ref} is already stored; nothing downloaded"
        self.field(key).wait_for()
        self.set_value(key, value)
        n_before = len(self.downloads)
        self.submit_with_captcha("jcaptcha1", success=("SearchTransactionReportAction", "DownloadSearchReport"))
        self._wait_for(lambda: len(self.downloads) > n_before, 15)
        if len(self.downloads) == n_before:
            self.download_report(kind="SEARCH_REPORT")
        else:
            self.save_download(self.downloads[-1], "SEARCH_REPORT", ref)
        return f"Search report for {value} processed"
