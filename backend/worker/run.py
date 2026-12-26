"""Worker process: claims PENDING searches from PostgreSQL and runs the Playwright bot.

    python -m worker.run

Run it on a machine with a display (HEADLESS=false) so the user can do the payment step
in the bot's browser window. Each worker is a "bot agent": it registers itself in the agents table and
sends a heartbeat, so several testers can each run one on their own PC against the same hosted API and
database. A search assigned to an agent is only picked up by that agent; unassigned ones by any agent.
Claiming uses SELECT ... FOR UPDATE SKIP LOCKED."""

import platform
import socket
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime, timezone

from sqlalchemy import or_, select

from app import storage
from app.config import get_settings
from app.db import init_db, session_scope
from app.models import Agent, JobLog, JobStatus, SearchRequest
from worker.bot import CersaiBot
from worker.browser import PortalError, SessionLost
from worker.job import Cancelled, Job, UserTimeout

IN_FLIGHT = [JobStatus.PROCESSING.value, JobStatus.AWAITING_CAPTCHA.value, JobStatus.AWAITING_USER.value]


def agent_identity() -> tuple[str, str]:
    """Stable ID for this machine (kept in STORAGE_DIR) and a display name."""
    f = storage.root() / "agent_id"
    if not f.exists():
        f.write_text(uuid.uuid4().hex[:16])
    name = get_settings().agent_name or socket.gethostname()
    return f.read_text().strip(), name


AGENT_ID, AGENT_NAME = agent_identity()
_busy: dict[str, str | None] = {"job": None}


def heartbeat() -> None:
    with session_scope() as db:
        a = db.get(Agent, AGENT_ID)
        if a is None:
            a = Agent(id=AGENT_ID, name=AGENT_NAME)
            db.add(a)
        a.name = AGENT_NAME
        a.hostname = f"{socket.gethostname()} ({platform.system()})"
        a.browser = get_settings().browser_channel or "Edge / Chrome (auto)"
        a.busy_with = _busy["job"]
        a.last_seen_at = datetime.now(timezone.utc)


def _heartbeat_loop() -> None:
    while True:
        try:
            heartbeat()
        except Exception as e:  # DB hiccup: keep going
            print(f"heartbeat failed: {e}", flush=True)
        time.sleep(10)


def recover_orphans() -> None:
    """A browser session can't survive a worker restart; fail this agent's jobs that were mid-flight."""
    with session_scope() as db:
        for req in db.scalars(select(SearchRequest).where(SearchRequest.status.in_(IN_FLIGHT),
                                                          SearchRequest.agent_id == AGENT_ID)):
            req.status = JobStatus.FAILED.value
            req.error = req.status_message = "Worker restarted while this search was running"
            req.finished_at = datetime.now(timezone.utc)
            db.add(JobLog(search_request_id=req.id, level="ERROR", step="worker", message=req.error))


def claim_next():
    with session_scope() as db:
        req = db.scalars(
            select(SearchRequest)
            .where(SearchRequest.status == JobStatus.PENDING.value, SearchRequest.cancel_requested.is_(False),
                   or_(SearchRequest.agent_id.is_(None), SearchRequest.agent_id == AGENT_ID))
            .order_by(SearchRequest.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        ).first()
        if req is None:
            return None
        req.status = JobStatus.PROCESSING.value
        req.agent_id = AGENT_ID
        req.status_message = f"Starting browser on {AGENT_NAME}"
        req.attempts += 1
        req.started_at = datetime.now(timezone.utc)
        return req.id


def run_job(job_id) -> None:
    job = Job(job_id)
    bot = CersaiBot(job)
    try:
        summary = bot.run()
        job.finish(JobStatus.COMPLETED, summary)
    except Cancelled:
        job.finish(JobStatus.CANCELLED, "Cancelled by user")
    except (UserTimeout, PortalError) as e:
        job.finish(JobStatus.FAILED, str(e), error=str(e))
    except Exception as e:  # timeouts, session loss, network errors
        detail = f"{type(e).__name__}: {e}"
        job.log(traceback.format_exc()[-4000:], level="ERROR", step="exception")
        attempts = job.snapshot().attempts
        if bot.payment_stage_reached:
            ref = job.snapshot().search_reference_number
            msg = (f"{detail}. Not retried automatically because the fee step was reached; use a "
                   f"'Search Report' search with Search Ref {ref} to fetch the report.")
            job.finish(JobStatus.FAILED, msg, error=msg)
        elif attempts < get_settings().job_max_attempts:
            reason = "Portal session lost" if isinstance(e, SessionLost) else detail
            job.update(status=JobStatus.PENDING.value, status_message=f"Retrying after error: {reason}",
                       error=detail, awaiting_reason=None)
            job.log(f"Will retry (attempt {attempts + 1})", level="WARN", step="retry")
        else:
            job.finish(JobStatus.FAILED, detail, error=detail)


def main() -> None:
    # Windows consoles default to cp1252, which can't print '₹'.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    settings = get_settings()
    init_db()
    heartbeat()
    recover_orphans()
    threading.Thread(target=_heartbeat_loop, daemon=True).start()
    print(f"CERSAI bot agent '{AGENT_NAME}' ({AGENT_ID}) started (headless={settings.headless}, "
          f"storage={settings.storage_backend}); waiting for searches…", flush=True)
    while True:
        job_id = claim_next()
        if job_id is None:
            time.sleep(settings.worker_poll_seconds)
            continue
        print(f"Running search {job_id}", flush=True)
        _busy["job"] = str(job_id)
        try:
            run_job(job_id)
        finally:
            _busy["job"] = None


if __name__ == "__main__":
    main()
