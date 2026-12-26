import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import init_db
from app.routers import agents, records, searches

settings = get_settings()


def require_api_key(request: Request) -> None:
    if not settings.api_key:
        return
    if not secrets.compare_digest(request.headers.get("x-api-key", ""), settings.api_key):
        raise HTTPException(401, "invalid or missing X-API-Key")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="CERSAI Automation Bot API",
    version="1.0.0",
    description=(
        "Queue public searches on cersai.org.in, hand CAPTCHA/payment steps to the user, "
        "and read back the extracted security-interest records and reports."
    ),
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}


app.include_router(searches.router, dependencies=[Depends(require_api_key)])
app.include_router(records.router, dependencies=[Depends(require_api_key)])
app.include_router(agents.router, dependencies=[Depends(require_api_key)])
app.include_router(agents.agent_router)  # own token check
