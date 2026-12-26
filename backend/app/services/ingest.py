"""Persist normalised portal data. Upserts deduplicate on portal IDs (asset ID, SI ID)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Asset, Party, PortalPayload, SearchRequest, SearchResult, SecurityInterest, SITransaction
from app.services import normalize as n

ASSET_LIST_ENDPOINTS = ("displaySearchResultAction", "paginationSearchResultAction")
SI_DETAIL_ENDPOINTS = ("selectedAssetDetailsAction", "SearchResultAction")
META_ENDPOINTS = ("performSearchAction",)


def _apply(obj, values: dict, skip: tuple[str, ...] = ()) -> None:
    for k, v in values.items():
        if k in skip:
            continue
        if v is not None or getattr(obj, k, None) is None:
            setattr(obj, k, v)


def upsert_asset(db: Session, data: dict) -> Asset:
    asset = None
    if data.get("portal_asset_id"):
        asset = db.scalar(select(Asset).where(Asset.portal_asset_id == data["portal_asset_id"]))
    if asset is None:
        asset = Asset()
        db.add(asset)
    _apply(asset, data)
    db.flush()
    return asset


def upsert_si(db: Session, data: dict) -> SecurityInterest:
    si = None
    if data.get("si_id"):
        si = db.scalar(select(SecurityInterest).where(SecurityInterest.si_id == data["si_id"]))
    if si is None:
        si = db.scalar(select(SecurityInterest).where(SecurityInterest.natural_key == data["natural_key"]))
    if si is None:
        si = SecurityInterest(natural_key=data["natural_key"])
        db.add(si)

    if data.get("asset"):
        si.asset = upsert_asset(db, data["asset"])
    _apply(si, data, skip=("asset", "parties", "transactions", "natural_key"))
    db.flush()

    existing_parties = {(p.role, p.name) for p in si.parties}
    for p in data["parties"]:
        if (p["role"], p["name"]) not in existing_parties:
            si.parties.append(Party(**p))
            existing_parties.add((p["role"], p["name"]))

    existing_txns = {t.portal_transaction_id for t in si.transactions}
    for t in data["transactions"]:
        if t["portal_transaction_id"] not in existing_txns:
            si.transactions.append(SITransaction(**t))
            existing_txns.add(t["portal_transaction_id"])
    db.flush()
    return si


def _link_result(db: Session, req: SearchRequest, asset: Asset, page: int, position: int) -> SearchResult:
    res = db.scalar(
        select(SearchResult).where(SearchResult.search_request_id == req.id, SearchResult.asset_id == asset.id)
    )
    if res is None:
        res = SearchResult(search_request_id=req.id, asset_id=asset.id, page_number=page, position=position)
        db.add(res)
        db.flush()
    return res


def ingest(db: Session, req: SearchRequest, endpoint: str, raw: dict | str | None, page: int = 1,
           selected_asset_id: str | None = None) -> dict:
    """Apply one captured payload. Returns a small summary for logging."""
    if isinstance(raw, dict) and "_selected_asset_id" in raw:
        selected_asset_id = selected_asset_id or raw.get("_selected_asset_id")
        raw = {k: v for k, v in raw.items() if k != "_selected_asset_id"}
    header, body = n.parse_envelope(raw)
    if n.is_error(header):
        return {"error": header.get("errorMessage") or "portal returned an error"}

    summary: dict = {}
    if any(e in endpoint for e in META_ENDPOINTS):
        meta = n.extract_search_meta(body)
        req.search_reference_number = meta["search_reference_number"] or req.search_reference_number
        req.transaction_id = meta["transaction_id"] or req.transaction_id
        req.fee_amount = meta["fee_amount"] or req.fee_amount
        summary = {k: v for k, v in meta.items() if v}

    elif any(e in endpoint for e in ASSET_LIST_ENDPOINTS):
        items, total = n.extract_asset_list(body)
        ref = n.extract_search_meta(body)["search_reference_number"]
        if ref:
            req.search_reference_number = ref
        if total is not None:
            req.total_reported = total
        start = db.query(SearchResult).filter(SearchResult.search_request_id == req.id).count()
        for i, item in enumerate(items):
            asset = upsert_asset(db, n.normalize_asset(item))
            _link_result(db, req, asset, page, start + i)
        db.flush()
        req.result_count = db.query(SearchResult).filter(SearchResult.search_request_id == req.id).count()
        summary = {"assets": len(items), "total": total}

    elif any(e in endpoint for e in SI_DETAIL_ENDPOINTS):
        details = n.extract_si_details(body, selected_asset_id)
        for d in details:
            si = upsert_si(db, d)
            if si.asset_id:
                res = db.scalar(
                    select(SearchResult).where(
                        SearchResult.search_request_id == req.id, SearchResult.asset_id == si.asset_id
                    )
                )
                if res is None:
                    res = _link_result(db, req, si.asset, page, req.result_count)
                if res.security_interest_id is None:
                    res.security_interest_id = si.id
        req.result_count = db.query(SearchResult).filter(SearchResult.search_request_id == req.id).count()
        summary = {"security_interests": len(details)}

    db.flush()
    return summary


def reprocess(db: Session, req: SearchRequest) -> int:
    """Re-run normalisation from the stored raw payloads (e.g. after improving the mapping)."""
    for r in list(req.results):
        db.delete(r)
    db.flush()
    payloads = db.scalars(
        select(PortalPayload).where(PortalPayload.search_request_id == req.id).order_by(PortalPayload.id)
    ).all()
    page = 1
    for p in payloads:
        if "paginationSearchResultAction" in p.endpoint:
            page += 1
        ingest(db, req, p.endpoint, p.response_body, page)
    return len(payloads)
