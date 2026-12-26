import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SearchCreate(BaseModel):
    category: Literal["asset", "debtor", "search_report"]
    params: dict[str, str] = Field(
        description="Keyed by the portal's form element IDs; select values are option labels.",
        examples=[{"assetCategory": "Immovable", "assetType": "Residential", "SurveyNumber": "123/4",
                   "immovableAssetAddressstate": "Maharashtra"}],
    )
    agent_id: str | None = Field(None, description="Bot agent (PC) that should run it; default: any agent.")


class ReportAssetChoice(BaseModel):
    asset_id: str = Field(description="Portal asset ID whose report should be downloaded.")


class AgentOut(ORM):
    id: str
    name: str
    hostname: str | None
    browser: str | None
    busy_with: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    online: bool = False


class CaptchaAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=32)


class JobLogOut(ORM):
    id: int
    level: str
    step: str | None
    message: str
    screenshot_path: str | None
    created_at: datetime


class AssetOut(ORM):
    id: int
    portal_asset_id: str | None
    asset_category: str | None
    asset_type: str | None
    asset_sub_type: str | None
    description: str | None
    survey_number: str | None
    plot_number: str | None
    house_flat_number: str | None
    floor_number: str | None
    building: str | None
    project_society: str | None
    street: str | None
    pocket: str | None
    locality: str | None
    area: str | None
    address: str | None
    city: str | None
    district: str | None
    state: str | None
    pincode: str | None
    identifiers: dict
    first_seen_at: datetime
    last_seen_at: datetime


class PartyOut(ORM):
    role: str
    party_type: str | None
    name: str
    is_asset_owner: bool | None


class TransactionOut(ORM):
    portal_transaction_id: str
    event_kind: str
    transaction_type: str | None
    transaction_sub_type: str | None
    process_name: str | None
    created_by: str | None
    created_at_portal: datetime | None
    modified_by: str | None
    modified_at_portal: datetime | None


class DocumentOut(ORM):
    id: int
    search_request_id: uuid.UUID | None
    security_interest_id: int | None
    kind: str
    status: str
    search_reference_number: str | None
    filename: str | None
    sha256: str | None
    size_bytes: int | None
    content_type: str | None
    note: str | None
    created_at: datetime


class SecurityInterestSummary(ORM):
    id: int
    si_id: str | None
    registration_type: str | None
    status: str | None
    creation_date: date | None
    financing_type: str | None
    type_of_charge: str | None
    secured_creditor_name: str | None
    asset: AssetOut | None


class SecurityInterestOut(SecurityInterestSummary):
    registration_timestamp: datetime | None
    total_secured_amount: str | None = None
    satisfaction_date: date | None = None
    satisfaction_reason: str | None = None
    creditor_office_name: str | None
    creditor_address: dict | None
    attachment_order: dict | None
    parties: list[PartyOut]
    transactions: list[TransactionOut]
    documents: list[DocumentOut]
    first_seen_at: datetime
    last_seen_at: datetime
    searches: list["SearchSummary"] = []


class SearchResultOut(ORM):
    id: int
    page_number: int
    position: int
    asset: AssetOut
    security_interest: SecurityInterestSummary | None


class SearchSummary(ORM):
    id: uuid.UUID
    category: str
    params: dict
    status: str
    status_message: str | None
    awaiting_reason: str | None
    search_reference_number: str | None
    transaction_id: str | None
    fee_amount: str | None
    total_reported: int | None
    result_count: int
    attempts: int
    agent_id: str | None = None
    report_asset_id: str | None = None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class SearchDetail(SearchSummary):
    captcha_attempts: int
    has_captcha: bool
    has_screenshot: bool
    logs: list[JobLogOut]
    results: list[SearchResultOut]
    documents: list[DocumentOut]


class Page(BaseModel):
    total: int
    items: list


class Stats(BaseModel):
    searches: dict[str, int]
    assets: int
    security_interests: int
    documents: int


SecurityInterestOut.model_rebuild()
