from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Asset, Document, Party, SearchRequest, SearchResult, SecurityInterest
from app.schemas import (
    AssetOut,
    DocumentOut,
    Page,
    SearchSummary,
    SecurityInterestOut,
    SecurityInterestSummary,
    Stats,
)
from app.storage import resolve

router = APIRouter(tags=["records"])


def _count(db: Session, q) -> int:
    return db.scalar(select(func.count()).select_from(q.subquery()))


@router.get("/records", response_model=Page, summary="Security interests found so far")
def list_records(
    q: str | None = Query(None, description="Matches creditor, borrower, survey no., asset ID or SI ID"),
    state: str | None = None,
    status: str | None = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
    db: Session = Depends(get_db),
):
    stmt = select(SecurityInterest).outerjoin(Asset, SecurityInterest.asset_id == Asset.id)
    if q:
        like = f"%{q}%"
        borrower_match = select(Party.security_interest_id).where(Party.name.ilike(like))
        stmt = stmt.where(
            or_(
                SecurityInterest.secured_creditor_name.ilike(like),
                SecurityInterest.si_id.ilike(like),
                Asset.survey_number.ilike(like),
                Asset.portal_asset_id.ilike(like),
                SecurityInterest.id.in_(borrower_match),
            )
        )
    if state:
        stmt = stmt.where(Asset.state.ilike(state))
    if status:
        stmt = stmt.where(SecurityInterest.status == status)
    total = _count(db, stmt)
    rows = db.scalars(stmt.order_by(SecurityInterest.last_seen_at.desc()).limit(limit).offset(offset)).all()
    return Page(total=total, items=[SecurityInterestSummary.model_validate(r) for r in rows])


@router.get("/records/{record_id}", response_model=SecurityInterestOut)
def get_record(record_id: int, db: Session = Depends(get_db)):
    si = db.get(SecurityInterest, record_id)
    if si is None:
        raise HTTPException(404, "record not found")
    searches = db.scalars(
        select(SearchRequest)
        .join(SearchResult, SearchResult.search_request_id == SearchRequest.id)
        .where(SearchResult.security_interest_id == si.id)
        .order_by(SearchRequest.created_at.desc())
    ).all()
    out = SecurityInterestOut.model_validate(si)
    out.searches = [SearchSummary.model_validate(s) for s in searches]
    return out


@router.get("/assets", response_model=Page, summary="All matching assets seen in searches")
def list_assets(
    q: str | None = None,
    category: str | None = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
    db: Session = Depends(get_db),
):
    stmt = select(Asset)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(Asset.portal_asset_id.ilike(like), Asset.survey_number.ilike(like),
                Asset.locality.ilike(like), Asset.district.ilike(like))
        )
    if category:
        stmt = stmt.where(Asset.asset_category == category)
    total = _count(db, stmt)
    rows = db.scalars(stmt.order_by(Asset.last_seen_at.desc()).limit(limit).offset(offset)).all()
    return Page(total=total, items=[AssetOut.model_validate(r) for r in rows])


@router.get("/documents", response_model=Page)
def list_documents(limit: int = Query(50, le=200), offset: int = 0, db: Session = Depends(get_db)):
    stmt = select(Document)
    total = _count(db, stmt)
    rows = db.scalars(stmt.order_by(Document.created_at.desc()).limit(limit).offset(offset)).all()
    return Page(total=total, items=[DocumentOut.model_validate(r) for r in rows])


@router.get("/documents/{doc_id}/download", response_class=FileResponse)
def download_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if doc is None or not doc.storage_path:
        raise HTTPException(404, "document not available")
    return FileResponse(resolve(doc.storage_path), filename=doc.filename,
                        media_type=doc.content_type or "application/octet-stream")


@router.get("/stats", response_model=Stats)
def stats(db: Session = Depends(get_db)):
    by_status = dict(db.execute(select(SearchRequest.status, func.count()).group_by(SearchRequest.status)).all())
    return Stats(
        searches=by_status,
        assets=db.scalar(select(func.count(Asset.id))),
        security_interests=db.scalar(select(func.count(SecurityInterest.id))),
        documents=db.scalar(select(func.count(Document.id)).where(Document.storage_path.is_not(None))),
    )
