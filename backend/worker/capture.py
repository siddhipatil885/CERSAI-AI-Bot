"""Records the portal's own JSON responses as the browser receives them.

The bot only drives the UI; whatever the page loads (whether the bot or the user clicked)
is stored raw in portal_payloads and normalised into the record tables."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from playwright.sync_api import Page, Response

from app.db import session_scope
from app.models import PortalPayload, SearchRequest
from app.services import ingest
from app.services.normalize import is_error, parse_envelope

# The portal's tcsServeComm.rest() maps url "cersaisearch_performSearchAction" to
# "SERVICES/cersaisearch/performSearchAction".
WATCHED = ("/cersaisearch/", "CaptchaHashValidation")


@dataclass
class Event:
    endpoint: str
    status: int
    raw: object
    header: dict = field(default_factory=dict)
    body: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status < 400 and not is_error(self.header)

    @property
    def error_message(self) -> str | None:
        if self.ok:
            return None
        msg = self.header.get("errorMessage") or f"HTTP {self.status}"
        details = self.header.get("errorDetails")
        if isinstance(details, str) and "Failure" in details:
            try:
                msg = f"{msg}: {json.loads(details)['Failure']}"
            except (ValueError, KeyError, TypeError):
                pass
        return msg


class Capture:
    def __init__(self, page: Page, job):
        self.job = job
        self.events: list[Event] = []
        self.page_number = 1
        self.last_selected_asset: str | None = None
        page.on("response", self._on_response)

    def mark(self) -> int:
        return len(self.events)

    def since(self, mark: int, endpoint: str | None = None) -> list[Event]:
        return [e for e in self.events[mark:] if endpoint is None or endpoint in e.endpoint]

    def has(self, endpoint: str, mark: int = 0) -> bool:
        return bool(self.since(mark, endpoint))

    def _on_response(self, resp: Response) -> None:
        url = resp.url
        if not any(w in url for w in WATCHED):
            return
        path = url.split("?")[0].rstrip("/")
        endpoint = path.split("/SERVICES/", 1)[1] if "/SERVICES/" in path else path.rsplit("/", 1)[-1]
        try:
            text = resp.text()
        except Exception:  # binary download / body unavailable
            text = None
        raw: object = None
        if text is not None:
            try:
                raw = json.loads(text) if text.strip() else None
            except json.JSONDecodeError:
                raw = {"_text": text[:20000]}
        header, body = parse_envelope(raw) if isinstance(raw, (dict, str)) else ({}, {})
        if "CaptchaHashValidation" in endpoint:
            # Returns a hash on success and null/empty on failure; don't keep the hash.
            ok = bool(text and text.strip() not in ("null", '""'))
            header = {"status": "success" if ok else "error", "errorMessage": None if ok else "CAPTCHA rejected"}
            raw = {"captcha_ok": ok}
        selected_asset = None
        if endpoint.endswith("/SearchResultAction") or endpoint.endswith("selectedAssetDetailsAction"):
            try:
                req_body = resp.request.post_data_json or {}
                inp = req_body.get("SearchInput") or req_body.get("SelectedAssetInput") or req_body
                selected_asset = str(inp.get("assetId")) if inp.get("assetId") else None
            except Exception:
                selected_asset = None
            self.last_selected_asset = selected_asset
        event = Event(endpoint, resp.status, raw, header, body)
        self.events.append(event)

        if "paginationSearchResultAction" in endpoint and event.ok:
            self.page_number += 1
        try:
            with session_scope() as db:
                stored = raw if isinstance(raw, dict) else {"_value": raw}
                if selected_asset and isinstance(stored, dict):
                    stored = {**stored, "_selected_asset_id": selected_asset}
                db.add(PortalPayload(search_request_id=self.job.id, endpoint=endpoint, status_code=resp.status,
                                     response_body=stored))
                req = db.get(SearchRequest, self.job.id)
                summary = (ingest.ingest(db, req, endpoint, raw, self.page_number, selected_asset_id=selected_asset)
                           if event.ok else {})
            if "CaptchaHashValidation" not in endpoint:
                note = f" {summary}" if summary else ""
                self.job.log(f"Captured {endpoint} ({'ok' if event.ok else event.error_message}){note}",
                             level="INFO" if event.ok else "WARN", step="capture")
        except Exception as e:  # never break the browser session over a storage problem
            self.job.log(f"Failed to store {endpoint}: {e}", level="ERROR", step="capture")
