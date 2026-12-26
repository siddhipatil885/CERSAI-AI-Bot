import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import crypto, portal_fields, storage
from app.db import get_db
from app.models import ACTIVE_STATUSES, JobLog, JobStatus, SearchRequest
from app.schemas import CaptchaAnswer, Page, ReportAssetChoice, SearchCreate, SearchDetail, SearchSummary
from app.services import ingest

router = APIRouter(prefix="/searches", tags=["searches"])


def _get(db: Session, search_id: uuid.UUID) -> SearchRequest:
    req = db.get(SearchRequest, search_id)
    if req is None:
        raise HTTPException(404, "search not found")
    return req


def _detail(req: SearchRequest) -> SearchDetail:
    return SearchDetail.model_validate(
        {
            **SearchSummary.model_validate(req).model_dump(),
            "captcha_attempts": req.captcha_attempts,
            "has_captcha": bool(req.captcha_image_path) and req.status == JobStatus.AWAITING_CAPTCHA,
            "has_screenshot": bool(req.live_screenshot_path),
            "logs": req.logs,
            "results": req.results,
            "documents": req.documents,
        }
    )


def _log(db: Session, req: SearchRequest, message: str, step: str = "api") -> None:
    db.add(JobLog(search_request_id=req.id, step=step, message=message))


@router.post("", response_model=SearchDetail, status_code=201)
def create_search(body: SearchCreate, db: Session = Depends(get_db)):
    params = {k: v.strip() for k, v in body.params.items() if v and v.strip()}
    errors = portal_fields.validate(body.category, params)
    if errors:
        raise HTTPException(422, {"errors": errors})
    try:
        masked, blob = crypto.split_sensitive(params)
    except RuntimeError as e:
        raise HTTPException(500, str(e)) from e

    # Don't queue an identical search while one is still running (each one costs a portal fee).
    for active in db.scalars(
        select(SearchRequest).where(
            SearchRequest.category == body.category,
            SearchRequest.status.in_([s.value for s in ACTIVE_STATUSES]),
        )
    ):
        if active.params == masked and crypto.merge_sensitive(active.params, active.params_encrypted) == params:
            raise HTTPException(409, {"message": "an identical search is already running", "id": str(active.id)})

    req = SearchRequest(category=body.category, params=masked, params_encrypted=blob, agent_id=body.agent_id,
                        status=JobStatus.PENDING.value, status_message="Queued")
    db.add(req)
    db.flush()
    _log(db, req, "Search queued")
    db.commit()
    db.refresh(req)
    return _detail(req)


@router.get("", response_model=Page)
def list_searches(
    status: str | None = None,
    category: str | None = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
    db: Session = Depends(get_db),
):
    q = select(SearchRequest)
    if status:
        q = q.where(SearchRequest.status == status)
    if category:
        q = q.where(SearchRequest.category == category)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(SearchRequest.created_at.desc()).limit(limit).offset(offset)).all()
    return Page(total=total, items=[SearchSummary.model_validate(r) for r in rows])


@router.get("/{search_id}", response_model=SearchDetail)
def get_search(search_id: uuid.UUID, db: Session = Depends(get_db)):
    return _detail(_get(db, search_id))


@router.post("/{search_id}/captcha", response_model=SearchDetail)
def submit_captcha(search_id: uuid.UUID, body: CaptchaAnswer, db: Session = Depends(get_db)):
    req = _get(db, search_id)
    if req.status != JobStatus.AWAITING_CAPTCHA:
        raise HTTPException(409, "this search is not waiting for a CAPTCHA")
    req.captcha_answer = body.answer.strip()
    _log(db, req, "CAPTCHA answer received from dashboard")
    db.commit()
    return _detail(req)


@router.post("/{search_id}/continue", response_model=SearchDetail)
def user_action_done(search_id: uuid.UUID, db: Session = Depends(get_db)):
    """User finished a manual step (declaration, payment, assist) in the bot's browser window."""
    req = _get(db, search_id)
    if req.status != JobStatus.AWAITING_USER:
        raise HTTPException(409, "this search is not waiting for a manual step")
    req.user_action_done = True
    _log(db, req, "User marked the manual step as done")
    db.commit()
    return _detail(req)


@router.post("/{search_id}/report-asset", response_model=SearchDetail)
def choose_report_asset(search_id: uuid.UUID, body: ReportAssetChoice, db: Session = Depends(get_db)):
    """Pick which matching asset's report to download (the portal allows one report per search)."""
    req = _get(db, search_id)
    if req.status not in {s.value for s in ACTIVE_STATUSES}:
        raise HTTPException(409, "search is not active")
    if not any(r.asset.portal_asset_id == body.asset_id for r in req.results):
        raise HTTPException(422, "asset is not one of this search's results")
    req.report_asset_id = body.asset_id
    _log(db, req, f"Report asset chosen: {body.asset_id}")
    db.commit()
    return _detail(req)


@router.post("/{search_id}/cancel", response_model=SearchDetail)
def cancel(search_id: uuid.UUID, db: Session = Depends(get_db)):
    req = _get(db, search_id)
    if req.status not in {s.value for s in ACTIVE_STATUSES}:
        raise HTTPException(409, "search is not active")
    if req.status == JobStatus.PENDING:
        req.status = JobStatus.CANCELLED.value
        req.finished_at = datetime.now(timezone.utc)
    req.cancel_requested = True
    _log(db, req, "Cancellation requested")
    db.commit()
    return _detail(req)


@router.post("/{search_id}/retry", response_model=SearchDetail)
def retry(search_id: uuid.UUID, db: Session = Depends(get_db)):
    req = _get(db, search_id)
    if req.status not in (JobStatus.FAILED, JobStatus.CANCELLED):
        raise HTTPException(409, "only failed or cancelled searches can be retried")
    req.status = JobStatus.PENDING.value
    req.status_message = "Queued (retry)"
    req.error = None
    req.cancel_requested = False
    req.attempts = 0
    req.awaiting_reason = None
    req.captcha_answer = None
    req.captcha_attempts = 0
    req.captcha_image_path = None
    req.user_action_done = False
    req.report_asset_id = None
    req.finished_at = None
    _log(db, req, "Manual retry queued")
    db.commit()
    return _detail(req)


@router.post("/{search_id}/reprocess", response_model=SearchDetail)
def reprocess(search_id: uuid.UUID, db: Session = Depends(get_db)):
    """Re-run normalisation over the stored raw portal payloads (no new portal request or fee)."""
    req = _get(db, search_id)
    n = ingest.reprocess(db, req)
    _log(db, req, f"Re-processed {n} stored portal payloads")
    db.commit()
    db.refresh(req)
    return _detail(req)


@router.get("/{search_id}/captcha.png", response_class=FileResponse)
def captcha_image(search_id: uuid.UUID, db: Session = Depends(get_db)):
    req = _get(db, search_id)
    if req.status != JobStatus.AWAITING_CAPTCHA or not req.captcha_image_path:
        raise HTTPException(404, "no CAPTCHA pending")
    return storage.response(req.captcha_image_path, media_type="image/png")


@router.get("/{search_id}/screenshot.png", response_class=FileResponse)
def live_screenshot(search_id: uuid.UUID, db: Session = Depends(get_db)):
    req = _get(db, search_id)
    if not req.live_screenshot_path:
        raise HTTPException(404, "no screenshot yet")
    return storage.response(req.live_screenshot_path)
