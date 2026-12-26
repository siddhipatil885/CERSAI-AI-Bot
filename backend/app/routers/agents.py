"""Bot agents: worker processes on testers' PCs. The portal blocks headless browsers and the user has to
see the browser to pay, so the automation runs where the user is; the API and dashboard are hosted."""

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Agent
from app.schemas import AgentOut

ONLINE_SECONDS = 30

router = APIRouter(tags=["agents"])


def is_online(a: Agent) -> bool:
    return a.last_seen_at is not None and a.last_seen_at > datetime.now(timezone.utc) - timedelta(
        seconds=ONLINE_SECONDS)


@router.get("/agents", response_model=list[AgentOut])
def list_agents(db: Session = Depends(get_db)):
    rows = db.scalars(select(Agent).order_by(Agent.last_seen_at.desc())).all()
    return [AgentOut.model_validate(a).model_copy(update={"online": is_online(a)}) for a in rows]


agent_router = APIRouter(prefix="/agent", tags=["agents"])


@agent_router.get("/config")
def agent_config(x_agent_token: str = Header("")):
    """Settings a new bot agent needs (used by agent/setup scripts). Protected by AGENT_TOKEN."""
    s = get_settings()
    if not s.agent_token or not secrets.compare_digest(x_agent_token, s.agent_token):
        raise HTTPException(401, "invalid or missing X-Agent-Token")
    return {
        "DATABASE_URL": s.database_url,
        "ENCRYPTION_KEY": s.encryption_key,
        "STORAGE_BACKEND": "db",
        "PORTAL_BASE_URL": s.portal_base_url,
    }
