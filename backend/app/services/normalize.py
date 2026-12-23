"""Pure functions that turn raw cersaisearch_* JSON into normalised dicts.

The portal returns {"header": {...}, "body": "<json string>"}. Field names follow the
portal's own front-end code (see docs/PORTAL_FINDINGS.md). Lookups are recursive and
tolerant so that a nesting change on the portal degrades to "missing field" rather than a crash.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from datetime import date, datetime, timezone
from typing import Any

from dateutil import parser as dateparser


# ---------------------------------------------------------------- envelope


def parse_envelope(raw: Any) -> tuple[dict, dict]:
    """Return (header, body) with the body JSON string decoded."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return {}, {}
    if not isinstance(raw, dict):
        return {}, {}
    header = raw.get("header") or {}
    body = raw.get("body")
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except json.JSONDecodeError:
            body = {"_text": body}
    if body is None and "header" not in raw:
        body = raw
    return header, body if isinstance(body, dict) else {"_value": body}


def is_error(header: dict) -> bool:
    return str(header.get("status", "")).lower() not in ("", "success")


# ---------------------------------------------------------------- helpers


def walk(obj: Any) -> Iterator[Any]:
    """Depth-first walk over every dict and list, decoding nested JSON strings."""
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, str) and cur[:1] in "{[":
            try:
                cur = json.loads(cur)
            except json.JSONDecodeError:
                continue
        if isinstance(cur, dict):
            yield cur
            stack.extend(cur.values())
        elif isinstance(cur, list):
            yield cur
            stack.extend(cur)


def first_key(obj: Any, *keys: str) -> Any:
    """First non-empty value for any of `keys`, searching recursively."""
    wanted = {k.lower() for k in keys}
    for node in walk(obj):
        if isinstance(node, dict):
            for k, v in node.items():
                if k.lower() in wanted and v not in (None, "", [], {}):
                    return v
    return None


def s(v: Any) -> str | None:
    if v is None:
        return None
    v = str(v).strip()
    return v or None


def to_date(v: Any) -> date | None:
    dt = to_datetime(v)
    return dt.date() if dt else None


def to_datetime(v: Any) -> datetime | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):  # epoch millis
        return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, tz=timezone.utc)
    try:
        dt = dateparser.parse(str(v), dayfirst=True)
    except (ValueError, OverflowError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- search meta


def extract_search_meta(body: dict) -> dict:
    return {
        "search_reference_number": s(first_key(body, "searchRefNo", "searchReferenceNumber")),
        "transaction_id": s(first_key(body, "transactionId")),
        "fee_amount": s(first_key(body, "feeAmount")),
        "pg_status": s(first_key(body, "pgStatus")),
    }


# ---------------------------------------------------------------- asset list


def extract_asset_list(body: dict) -> tuple[list[dict], int | None]:
    """Matching assets from display/pagination responses, plus the total count."""
    total = first_key(body, "m_longTotalCount", "totalCount")
    items = first_key(body, "m_listSearchResult")
    if not isinstance(items, list):
        # Fallback: any list of dicts carrying an assetId.
        items = next(
            (
                n
                for n in walk(body)
                if isinstance(n, list) and n and all(isinstance(i, dict) and "assetId" in i for i in n)
            ),
            [],
        )
    try:
        total = int(total) if total is not None else None
    except (TypeError, ValueError):
        total = None
    return [i for i in items if isinstance(i, dict)], total


_IDENTIFIER_KEYS = {
    "registrationNumber": "vehicle_registration_number",
    "engineNumber": "engine_number",
    "chassisNumber": "chassis_number",
    "shipName": "ship_name",
    "imo": "imo",
    "mmsi": "mmsi",
    "make": "make",
    "model": "model",
    "serialNum": "serial_number",
    "identificationNumber": "identification_number",
    "diaryNumber": "copyright_diary_number",
    "copyrightClass": "copyright_class",
    "copyrightTitle": "copyright_title",
    "patentNumber": "patent_number",
    "patentDate": "patent_date",
    "licenseNumber": "licence_number",
    "licenseIssuingAuthority": "licence_issuing_authority",
    "licenseCategory": "licence_category",
    "iprDesignNumber": "design_number",
    "iprDesignClass": "design_class",
    "trmkApplNumber": "trademark_application_number",
    "trmkApplDate": "trademark_application_date",
}


def normalize_asset(item: dict) -> dict:
    g = item.get("genericAsset") if isinstance(item.get("genericAsset"), dict) else {}
    src = {**g, **item}

    def get(*keys: str) -> str | None:
        for k in keys:
            if s(src.get(k)):
                return s(src.get(k))
        return None

    address = ", ".join(
        p for p in (get("addressLine1"), get("addressLine2"), get("addressLine3")) if p
    ) or None
    area = get("area")
    if area and get("areaUnit"):
        area = f"{area} {get('areaUnit')}"

    return {
        "portal_asset_id": get("assetId"),
        "asset_category": get("assetCategoryDesc"),
        "asset_type": get("assetTypeDesc"),
        "asset_sub_type": get("assetSubTypeDesc"),
        "description": get("assetDescription"),
        "survey_number": get("srvyMncplNumber"),
        "plot_number": get("plotId"),
        "house_flat_number": get("houseFlatUnitNumber"),
        "floor_number": get("floorNumber"),
        "building": get("bldgTowerNameNumber"),
        "project_society": get("prjctSchmSociety"),
        "street": get("strtNameNumber"),
        "pocket": get("pocket"),
        "locality": get("lcltySector"),
        "area": area,
        "address": address,
        "city": get("ctyTwnVillage", "cityTownVillage"),
        "district": get("district", "districtName"),
        "state": get("stateName", "state"),
        "pincode": get("pincode"),
        "identifiers": {v: s(src[k]) for k, v in _IDENTIFIER_KEYS.items() if s(src.get(k))},
        "raw": item,
    }


# ---------------------------------------------------------------- security interest details


def classify_transaction(*texts: str | None) -> str:
    t = " ".join(x for x in texts if x).lower()
    if "satisf" in t or "closure" in t or "release" in t:
        return "SATISFACTION"
    if "modif" in t:
        return "MODIFICATION"
    if "creat" in t or "registration" in t or "register" in t:
        return "CREATION"
    return "OTHER"


def _find_si_models(body: dict) -> list[dict]:
    """Dicts that hold a `securityInterest` or `attachmentOrder` block (one per SI)."""
    out = []
    for node in walk(body):
        if isinstance(node, dict) and (
            isinstance(node.get("securityInterest"), dict) or isinstance(node.get("attachmentOrder"), dict)
        ):
            out.append(node)
    return out


def _find_transactions(obj: Any) -> list[dict]:
    for node in walk(obj):
        if (
            isinstance(node, list)
            and node
            and all(isinstance(i, dict) and "transactionId" in i and "transactionType" in i for i in node)
        ):
            return node
    return []


def natural_key(asset_portal_id: str | None, creation: Any, creditor: str | None, charge: str | None) -> str:
    basis = "|".join(str(x or "") for x in (asset_portal_id, creation, creditor, charge))
    return hashlib.sha1(basis.encode()).hexdigest()


def normalize_si(model: dict, fallback_txns: list[dict] | None = None) -> dict:
    si = model.get("securityInterest") if isinstance(model.get("securityInterest"), dict) else {}
    ao = model.get("attachmentOrder") if isinstance(model.get("attachmentOrder"), dict) else None
    holder = model.get("siHolder") if isinstance(model.get("siHolder"), dict) else {}
    asset = model.get("asset") if isinstance(model.get("asset"), dict) else None

    si_id = s(
        first_key(si, "securityInterestId", "siId", "siID", "securityInterestRegnId")
        or first_key(model, "securityInterestId", "siId", "siID")
    )
    creation = si.get("securityInterestCreationDate")
    creditor = s(si.get("entityName"))
    charge = s(si.get("typeOfCharge"))
    asset_portal_id = s((asset or {}).get("assetId"))

    borrowers = []
    for b in model.get("borrowers") or []:
        if isinstance(b, dict) and s(b.get("name")):
            borrowers.append(
                {
                    "role": "ASSESSEE" if ao is not None else "BORROWER",
                    "party_type": s(b.get("type")),
                    "name": s(b.get("name")),
                    "is_asset_owner": bool(b.get("isAssetOwner")) if "isAssetOwner" in b else None,
                    "raw": b,
                }
            )
    if creditor:
        borrowers.append(
            {"role": "SECURED_CREDITOR", "party_type": "Financial Institution", "name": creditor,
             "is_asset_owner": None, "raw": {"entityName": creditor}}
        )

    txns = []
    for t in _find_transactions(model) or fallback_txns or []:
        txns.append(
            {
                "portal_transaction_id": s(t.get("transactionId")) or "",
                "event_kind": classify_transaction(
                    s(t.get("transactionType")), s(t.get("transactionSubType")), s(t.get("processName"))
                ),
                "transaction_type": s(t.get("transactionType")),
                "transaction_sub_type": s(t.get("transactionSubType")),
                "process_name": s(t.get("processName")),
                "created_by": s(t.get("createdBy")),
                "created_at_portal": to_datetime(t.get("creationTimestamp")),
                "modified_by": s(t.get("modifiedBy")),
                "modified_at_portal": to_datetime(t.get("modificationTimestamp")),
                "raw": t,
            }
        )

    kinds = {t["event_kind"] for t in txns}
    status = "SATISFIED" if "SATISFACTION" in kinds else "MODIFIED" if "MODIFICATION" in kinds else "ACTIVE"
    explicit_status = s(first_key(si, "siStatus", "status", "securityInterestStatus"))

    addr = holder.get("siHolderAddress") if isinstance(holder.get("siHolderAddress"), dict) else None
    return {
        "si_id": si_id,
        "natural_key": natural_key(asset_portal_id, creation, creditor, charge),
        "registration_type": "ATTACHMENT_ORDER" if ao is not None and not si else "SECURITY_INTEREST",
        "status": explicit_status or status,
        "creation_date": to_date(creation),
        "registration_timestamp": to_datetime(si.get("registrationTimestamp")),
        "financing_type": s(si.get("financingType")),
        "type_of_charge": charge,
        "secured_creditor_name": creditor,
        "creditor_office_name": s(holder.get("officeName")),
        "creditor_address": addr,
        "attachment_order": ao,
        "asset": normalize_asset(asset) if asset else None,
        "parties": borrowers,
        "transactions": txns,
        "raw": model,
    }


def extract_si_details(body: dict) -> list[dict]:
    txns = _find_transactions(body)
    return [normalize_si(m, txns) for m in _find_si_models(body)]
