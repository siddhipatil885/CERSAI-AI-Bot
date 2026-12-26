"""PostgreSQL schema.

search_requests 1─* job_logs
                1─* portal_payloads        (raw JSON captured from the portal; source of truth for re-processing)
                1─* search_results *─1 assets 1─* security_interests 1─* parties
                1─* documents                                       1─* si_transactions
"""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class SearchCategory(str, enum.Enum):
    ASSET = "asset"
    DEBTOR = "debtor"
    SEARCH_REPORT = "search_report"


class JobStatus(str, enum.Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    AWAITING_CAPTCHA = "AWAITING_CAPTCHA"
    AWAITING_USER = "AWAITING_USER"  # payment / declaration / manual assist in the bot window
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


ACTIVE_STATUSES = {
    JobStatus.PENDING,
    JobStatus.PROCESSING,
    JobStatus.AWAITING_CAPTCHA,
    JobStatus.AWAITING_USER,
}


class DocumentStatus(str, enum.Enum):
    DOWNLOADED = "DOWNLOADED"
    DUPLICATE = "DUPLICATE"
    RESTRICTED = "RESTRICTED"
    PAYMENT_REQUIRED = "PAYMENT_REQUIRED"
    FAILED = "FAILED"


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class SearchRequest(Base):
    __tablename__ = "search_requests"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    category: Mapped[str] = mapped_column(String(32), index=True)
    params: Mapped[dict] = mapped_column(JSONB, default=dict)  # sensitive values masked
    params_encrypted: Mapped[str | None] = mapped_column(Text)  # Fernet blob of the sensitive values

    status: Mapped[str] = mapped_column(String(32), default=JobStatus.PENDING.value, index=True)
    status_message: Mapped[str | None] = mapped_column(Text)
    awaiting_reason: Mapped[str | None] = mapped_column(String(32))  # captcha | payment | assist
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)

    # Human-in-the-loop hand-off
    captcha_image_path: Mapped[str | None] = mapped_column(String(512))
    captcha_answer: Mapped[str | None] = mapped_column(String(32))
    captcha_attempts: Mapped[int] = mapped_column(Integer, default=0)
    user_action_done: Mapped[bool] = mapped_column(Boolean, default=False)
    live_screenshot_path: Mapped[str | None] = mapped_column(String(512))
    # Which bot agent (tester PC) runs this search; NULL = any agent.
    agent_id: Mapped[str | None] = mapped_column(String(64), index=True)
    # Asset whose report to download (the portal allows one report per search).
    report_asset_id: Mapped[str | None] = mapped_column(String(64))

    # Portal identifiers
    search_reference_number: Mapped[str | None] = mapped_column(String(64), index=True)
    transaction_id: Mapped[str | None] = mapped_column(String(64))
    fee_amount: Mapped[str | None] = mapped_column(String(32))
    total_reported: Mapped[int | None] = mapped_column(Integer)
    result_count: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    logs: Mapped[list["JobLog"]] = relationship(
        back_populates="search_request", cascade="all, delete-orphan", order_by="JobLog.id"
    )
    payloads: Mapped[list["PortalPayload"]] = relationship(
        back_populates="search_request", cascade="all, delete-orphan", order_by="PortalPayload.id"
    )
    results: Mapped[list["SearchResult"]] = relationship(
        back_populates="search_request", cascade="all, delete-orphan", order_by="SearchResult.position"
    )
    documents: Mapped[list["Document"]] = relationship(back_populates="search_request")


class JobLog(Base):
    __tablename__ = "job_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    search_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("search_requests.id", ondelete="CASCADE"), index=True
    )
    level: Mapped[str] = mapped_column(String(16), default="INFO")
    step: Mapped[str | None] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text)
    screenshot_path: Mapped[str | None] = mapped_column(String(512))
    created_at: Mapped[datetime] = _now()

    search_request: Mapped[SearchRequest] = relationship(back_populates="logs")


class PortalPayload(Base):
    """Raw JSON response of a cersaisearch_* action captured from the browser."""

    __tablename__ = "portal_payloads"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    search_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("search_requests.id", ondelete="CASCADE"), index=True
    )
    endpoint: Mapped[str] = mapped_column(String(128), index=True)
    status_code: Mapped[int] = mapped_column(Integer)
    response_body: Mapped[dict | None] = mapped_column(JSONB)
    captured_at: Mapped[datetime] = _now()

    search_request: Mapped[SearchRequest] = relationship(back_populates="payloads")


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    portal_asset_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    asset_category: Mapped[str | None] = mapped_column(String(64), index=True)
    asset_type: Mapped[str | None] = mapped_column(String(128))
    asset_sub_type: Mapped[str | None] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)

    # Immovable
    survey_number: Mapped[str | None] = mapped_column(String(256), index=True)
    plot_number: Mapped[str | None] = mapped_column(String(128))
    house_flat_number: Mapped[str | None] = mapped_column(String(128))
    floor_number: Mapped[str | None] = mapped_column(String(16))
    building: Mapped[str | None] = mapped_column(String(256))
    project_society: Mapped[str | None] = mapped_column(String(256))
    street: Mapped[str | None] = mapped_column(String(256))
    pocket: Mapped[str | None] = mapped_column(String(128))
    locality: Mapped[str | None] = mapped_column(String(256))
    area: Mapped[str | None] = mapped_column(String(64))
    # Address (immovable and movable inventory)
    address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(128))
    district: Mapped[str | None] = mapped_column(String(128), index=True)
    state: Mapped[str | None] = mapped_column(String(128), index=True)
    pincode: Mapped[str | None] = mapped_column(String(16))
    # Movable / intangible identifiers (registration no., chassis, patent no., ...)
    identifiers: Mapped[dict] = mapped_column(JSONB, default=dict)

    raw: Mapped[dict | None] = mapped_column(JSONB)
    first_seen_at: Mapped[datetime] = _now()
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    security_interests: Mapped[list["SecurityInterest"]] = relationship(back_populates="asset")


class SecurityInterest(Base):
    __tablename__ = "security_interests"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # Security Interest ID / registration number, when the portal exposes it.
    si_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    # Fallback dedupe key: sha1 of (asset, creation date, creditor, charge type).
    natural_key: Mapped[str] = mapped_column(String(64), unique=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id"), index=True)

    registration_type: Mapped[str | None] = mapped_column(String(32))  # SECURITY_INTEREST | ATTACHMENT_ORDER
    status: Mapped[str | None] = mapped_column(String(32))  # ACTIVE | MODIFIED | SATISFIED
    creation_date: Mapped[date | None] = mapped_column(Date)
    registration_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    financing_type: Mapped[str | None] = mapped_column(String(128))
    type_of_charge: Mapped[str | None] = mapped_column(String(128))
    total_secured_amount: Mapped[str | None] = mapped_column(String(64))
    satisfaction_date: Mapped[date | None] = mapped_column(Date)
    satisfaction_reason: Mapped[str | None] = mapped_column(Text)

    secured_creditor_name: Mapped[str | None] = mapped_column(String(512), index=True)
    creditor_office_name: Mapped[str | None] = mapped_column(String(512))
    creditor_address: Mapped[dict | None] = mapped_column(JSONB)
    attachment_order: Mapped[dict | None] = mapped_column(JSONB)

    raw: Mapped[dict | None] = mapped_column(JSONB)
    first_seen_at: Mapped[datetime] = _now()
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    asset: Mapped[Asset | None] = relationship(back_populates="security_interests")
    parties: Mapped[list["Party"]] = relationship(
        back_populates="security_interest", cascade="all, delete-orphan"
    )
    transactions: Mapped[list["SITransaction"]] = relationship(
        back_populates="security_interest",
        cascade="all, delete-orphan",
        order_by="SITransaction.created_at_portal",
    )
    documents: Mapped[list["Document"]] = relationship(back_populates="security_interest")


class Party(Base):
    """Borrower / debtor / asset owner / secured creditor attached to a security interest."""

    __tablename__ = "parties"
    __table_args__ = (UniqueConstraint("security_interest_id", "role", "name"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    security_interest_id: Mapped[int] = mapped_column(
        ForeignKey("security_interests.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(32))  # BORROWER | ASSESSEE | SECURED_CREDITOR
    party_type: Mapped[str | None] = mapped_column(String(128))
    name: Mapped[str] = mapped_column(String(512), index=True)
    is_asset_owner: Mapped[bool | None] = mapped_column(Boolean)
    raw: Mapped[dict | None] = mapped_column(JSONB)

    security_interest: Mapped[SecurityInterest] = relationship(back_populates="parties")


class SITransaction(Base):
    """Transaction history row: creation, modification, satisfaction, ..."""

    __tablename__ = "si_transactions"
    __table_args__ = (UniqueConstraint("security_interest_id", "portal_transaction_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    security_interest_id: Mapped[int] = mapped_column(
        ForeignKey("security_interests.id", ondelete="CASCADE"), index=True
    )
    portal_transaction_id: Mapped[str] = mapped_column(String(64))
    event_kind: Mapped[str] = mapped_column(String(32))  # CREATION | MODIFICATION | SATISFACTION | OTHER
    transaction_type: Mapped[str | None] = mapped_column(String(256))
    transaction_sub_type: Mapped[str | None] = mapped_column(String(256))
    process_name: Mapped[str | None] = mapped_column(String(256))
    created_by: Mapped[str | None] = mapped_column(String(256))
    created_at_portal: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    modified_by: Mapped[str | None] = mapped_column(String(256))
    modified_at_portal: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw: Mapped[dict | None] = mapped_column(JSONB)

    security_interest: Mapped[SecurityInterest] = relationship(back_populates="transactions")


class SearchResult(Base):
    """Links a search request to each matching asset (and its security interest once opened)."""

    __tablename__ = "search_results"
    __table_args__ = (UniqueConstraint("search_request_id", "asset_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    search_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("search_requests.id", ondelete="CASCADE"), index=True
    )
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    security_interest_id: Mapped[int | None] = mapped_column(ForeignKey("security_interests.id"))
    page_number: Mapped[int] = mapped_column(Integer, default=1)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _now()

    search_request: Mapped[SearchRequest] = relationship(back_populates="results")
    asset: Mapped[Asset] = relationship()
    security_interest: Mapped[SecurityInterest | None] = relationship()


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    search_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("search_requests.id", ondelete="SET NULL"), index=True
    )
    security_interest_id: Mapped[int | None] = mapped_column(ForeignKey("security_interests.id"))
    kind: Mapped[str] = mapped_column(String(32))  # SEARCH_REPORT | NO_MATCH_REPORT | OTHER
    status: Mapped[str] = mapped_column(String(32))
    search_reference_number: Mapped[str | None] = mapped_column(String(64), index=True)
    filename: Mapped[str | None] = mapped_column(String(512))
    storage_path: Mapped[str | None] = mapped_column(String(1024))
    sha256: Mapped[str | None] = mapped_column(String(64), unique=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    content_type: Mapped[str | None] = mapped_column(String(128))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()

    search_request: Mapped[SearchRequest | None] = relationship(back_populates="documents")
    security_interest: Mapped[SecurityInterest | None] = relationship(back_populates="documents")


class Agent(Base):
    """A bot agent: the worker process running on a tester's PC (real browser, user present to pay)."""

    __tablename__ = "agents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    hostname: Mapped[str | None] = mapped_column(String(256))
    browser: Mapped[str | None] = mapped_column(String(64))
    busy_with: Mapped[str | None] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = _now()
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StoredFile(Base):
    """File bytes kept in PostgreSQL (STORAGE_BACKEND=db) so the hosted API can serve files that a bot
    agent saved on another machine (reports, CAPTCHA images, live screenshots)."""

    __tablename__ = "stored_files"

    path: Mapped[str] = mapped_column(String(1024), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    content_type: Mapped[str | None] = mapped_column(String(128))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())
