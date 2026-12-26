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
        self.download_match_report()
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

    # The result screens (same on the asset and debtor pages, from the portal's Vue templates):
    #   #matchingAssetComp     list of matching assets, 50 per page: radio input[name=assetId][value=<assetId>],
    #                          "Show Details", "< Previous" / "Next >"
    #   #selectedAssetDisplay  one asset's security-interest details: "Go Back", "Download Report"
    # Viewing details can be repeated; the report can be downloaded ONCE per search, for one asset,
    # after which the portal returns to its home page. So: open every record first, download last.
    LIST = "#matchingAssetComp"
    DETAIL = "#selectedAssetDisplay"

    def radios(self) -> Locator:
        return self.page.locator(f"{self.LIST} input[type=radio][name=assetId]")

    def _button(self, scope: str, pattern: str) -> Locator:
        return self.page.locator(f"{scope} button", has_text=re.compile(pattern, re.I)).first

    def page_asset_ids(self) -> list[str]:
        self.radios().first.wait_for(state="attached", timeout=30_000)
        return [v for v in (r.get_attribute("value") for r in self.radios().all()) if v]

    def collect_all_pages(self) -> None:
        cap = self.s.max_detail_records
        opened, page_no = 0, 1
        self.current_page = 1
        while True:
            ids = self.page_asset_ids()
            self.job.log(f"Results page {page_no}: {len(ids)} matching asset(s)", step="results", page=self.page)
            for aid in ids:
                if opened >= cap:
                    break
                self.job.check_cancel()
                if self.open_details(aid):
                    opened += 1
                self.back_to_list()
            if opened >= cap:
                self.job.log(f"Opened details for the first {cap} assets (MAX_DETAIL_RECORDS); the rest are saved "
                             "from the result list", level="WARN", step="details")
                break
            if not self.next_page():
                break
            page_no += 1
            self.current_page = page_no

        missing = self._results_without_details()
        if missing and opened == 0:
            # Layout changed or details failed: let the user open them; capture still records everything.
            self.job.wait_user(
                self.page, reason="assist",
                message=("The bot could not open the record details automatically. In the bot window, select an "
                         "Asset ID, click 'Show Details', then 'Go Back' for the next one. Everything you open is "
                         "saved. Click 'Done' in the dashboard when finished (don't click Download Report)."),
                until=lambda: self._results_without_details() == 0,
            )

    def next_page(self) -> bool:
        nxt = self._button(self.LIST, r"next")
        if not nxt.count() or not nxt.is_visible():
            return False
        mark = self.capture.mark()
        nxt.click()
        if not self._wait_for(lambda: self.capture.has("paginationSearchResultAction", mark), 40):
            self.job.log("Next results page did not load", level="WARN", step="paginate")
            return False
        self.page.wait_for_timeout(500)
        return True

    def prev_page(self) -> bool:
        prev = self._button(self.LIST, r"previous")
        if not prev.count() or not prev.is_visible():
            return False
        mark = self.capture.mark()
        prev.click()
        ok = self._wait_for(lambda: self.capture.has("paginationSearchResultAction", mark), 40)
        self.page.wait_for_timeout(500)
        return ok

    def open_details(self, asset_id: str) -> bool:
        """Select one asset and open its security-interest details (cersaisearch/SearchResultAction)."""
        try:
            radio = self.page.locator(f'{self.LIST} input[type=radio][name=assetId][value="{asset_id}"]')
            radio.check()
            btn = self._button(self.LIST, r"show\s*details")
            self._wait_for(lambda: btn.is_enabled(), 5)
            mark = self.capture.mark()
            btn.click()
            got = self._wait_for(lambda: self.capture.has("cersaisearch/SearchResultAction", mark), 40)
            event = (self.capture.since(mark, "cersaisearch/SearchResultAction") or [None])[-1]
            if not got or event is None or not event.ok or not self._detail_visible(10):
                reason = event.error_message if event is not None and not event.ok else "details did not load"
                self.job.log(f"Asset {asset_id}: {reason}", level="WARN", step="details", page=self.page)
                self.close_error_popup()
                return False
            self.job.log(f"Asset {asset_id}: security-interest details captured", step="details", page=self.page)
            return True
        except Exception as e:
            self.job.log(f"Asset {asset_id}: could not open details ({str(e).splitlines()[0]})",
                         level="WARN", step="details")
            return False

    def _detail_visible(self, seconds: float) -> bool:
        back = self._button(self.DETAIL, r"go\s*back")
        return self._wait_for(lambda: back.count() > 0 and back.is_visible(), seconds)

    def back_to_list(self) -> None:
        back = self._button(self.DETAIL, r"go\s*back")
        if back.count() and back.is_visible():
            back.click()
        try:
            self.radios().first.wait_for(state="visible", timeout=15_000)
        except Exception:
            pass

    def go_to_asset(self, asset_id: str) -> bool:
        """Page back/forward until the asset's radio button is on screen."""
        sel = f'{self.LIST} input[type=radio][name=assetId][value="{asset_id}"]'
        for move in (self.prev_page, self.next_page):
            for _ in range(200):
                if self.page.locator(sel).count():
                    return True
                if not move():
                    break
        return self.page.locator(sel).count() > 0

    def choose_report_asset(self) -> str | None:
        from app.models import Asset, SearchResult

        with session_scope() as db:
            ids = [a for (a,) in db.query(Asset.portal_asset_id).join(SearchResult, SearchResult.asset_id == Asset.id)
                   .filter(SearchResult.search_request_id == self.job.id)
                   .order_by(SearchResult.page_number, SearchResult.position).all() if a]
        if not ids:
            return None
        if len(ids) == 1:
            return ids[0]
        mins = max(1, self.s.report_choice_seconds // 60)
        chosen = self.job.wait_choice(
            self.page,
            f"{len(ids)} matching assets saved. Choose which asset's search report to download in the dashboard "
            f"(the portal allows one report per search). The first asset is used if you don't choose within "
            f"{mins} min.",
            self.s.report_choice_seconds,
        )
        return chosen if chosen in ids else ids[0]

    def download_match_report(self) -> None:
        req = self.job.snapshot()
        ref = req.search_reference_number
        if ref and self._existing_report(ref):
            self.job.log(f"Report for Search Ref {ref} already downloaded; skipping", step="download")
            return
        asset_id = self.choose_report_asset()
        if asset_id is None:
            self._record_restricted("SEARCH_REPORT", ref, "No asset available to download a report for")
            return
        self.job.status(JobStatus.PROCESSING, f"Downloading the search report for asset {asset_id}")
        if not (self.go_to_asset(asset_id) and self.open_details(asset_id)):
            self.job.wait_user(
                self.page, reason="assist",
                message=(f"Please open asset {asset_id} in the bot window (select it, 'Show Details') and click "
                         "'Download Report'."),
                until=lambda: len(self.downloads) > self._n_downloads_before_report, timeout=300)
        self._click_download(self.DETAIL, "SEARCH_REPORT", ref, asset_id)

    _n_downloads_before_report = 0

    def _click_download(self, scope: str, kind: str, ref: str | None, asset_id: str | None = None) -> None:
        n_before = len(self.downloads)
        self._n_downloads_before_report = n_before
        mark = self.capture.mark()
        btn = self._button(scope, r"download\s*report")
        if not (btn.count() and btn.is_visible()):
            btn = self.visible_button(r"download\s*report")
        if btn is not None and btn.count():
            btn.click()
            self._wait_for(lambda: len(self.downloads) > n_before or self._report_rejected(mark) is not None, 60)
        rejected = self._report_rejected(mark)
        if rejected:
            self._record_restricted(kind, ref, rejected)
            return
        if len(self.downloads) == n_before:
            self.job.wait_user(
                self.page, reason="assist",
                message="Click 'Download Report' in the bot's browser window.",
                until=lambda: len(self.downloads) > n_before, timeout=300)
        if len(self.downloads) > n_before:
            self.save_download(self.downloads[-1], kind, ref, asset_id)
        else:
            self._record_restricted(kind, ref, "Report was not offered for download")

    def _results_without_details(self) -> int:
        from app.models import SearchResult

        with session_scope() as db:
            return db.query(SearchResult).filter(SearchResult.search_request_id == self.job.id,
                                                 SearchResult.security_interest_id.is_(None)).count()

    # ------------------------------------------------------------------ report download

    def download_report(self, kind: str) -> None:
        """Report on the no-match screen or the search-report page."""
        req = self.job.snapshot()
        ref = req.search_reference_number
        if ref and self._existing_report(ref):
            self.job.log(f"Report for Search Ref {ref} already downloaded; skipping", step="download")
            return
        self._click_download("body", kind, ref)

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

    def _si_for_asset(self, db, asset_id: str | None) -> int | None:
        if not asset_id:
            return None
        from app.models import Asset, SearchResult

        row = (db.query(SearchResult.security_interest_id).join(Asset, SearchResult.asset_id == Asset.id)
               .filter(SearchResult.search_request_id == self.job.id, Asset.portal_asset_id == asset_id).first())
        return row[0] if row else None

    def save_download(self, dl: Download, kind: str, ref: str | None, asset_id: str | None = None) -> None:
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
                                security_interest_id=self._si_for_asset(db, asset_id),
                                search_reference_number=ref, filename=dup.filename, storage_path=dup.storage_path,
                                size_bytes=dup.size_bytes, content_type=dup.content_type,
                                note=f"Identical to document #{dup.id}" + (f" (asset {asset_id})" if asset_id else "")))
                self.job.log(f"Downloaded report is identical to document #{dup.id}", step="download")
                return
            db.add(Document(search_request_id=self.job.id, kind=kind, status=DocumentStatus.DOWNLOADED.value,
                            security_interest_id=self._si_for_asset(db, asset_id),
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
