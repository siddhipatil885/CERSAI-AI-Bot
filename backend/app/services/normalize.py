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


def _party_name(p: dict) -> str | None:
    return s(p.get("name")) or s(p.get("individualName")) or s(p.get("entityName"))


def _txn(t: dict, kind: str | None = None) -> dict:
    return {
        "portal_transaction_id": s(t.get("transactionId")) or "",
        "event_kind": kind or classify_transaction(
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


def _truthy(v: Any) -> bool:
    return str(v).strip().lower() in ("true", "1", "y", "yes")


def normalize_si(model: dict, fallback_txns: list[dict] | None = None, original: dict | None = None) -> dict:
    """One registration. `model` holds securityInterest/attachmentOrder, borrowers, assetOwners,
    siHolder, asset, transaction (the portal's securityInterestDetailsCurrent block)."""
    si = model.get("securityInterest") if isinstance(model.get("securityInterest"), dict) else {}
    ao = model.get("attachmentOrder") if isinstance(model.get("attachmentOrder"), dict) else None
    holder = model.get("siHolder") if isinstance(model.get("siHolder"), dict) else {}
    asset = model.get("asset") if isinstance(model.get("asset"), dict) else None
    lenders = [x for x in (si.get("lenders") or []) if isinstance(x, dict)]

    si_id = s(
        si.get("securityInterestId")
        or first_key(si, "securityInterestId", "siId", "siID", "securityInterestRegnId")
        or first_key(model, "securityInterestId", "siId", "siID")
    )
    creation = si.get("securityInterestCreationDate") or (ao or {}).get("attachmentOrderDate")
    creditor = s(si.get("entityName")) or s(si.get("registeringEntityName")) or (
        _party_name(lenders[0]) if lenders else None)
    charge = s(si.get("typeOfCharge")) or (s(lenders[0].get("chargeType")) if lenders else None)
    asset_portal_id = s((asset or {}).get("assetId"))

    parties: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add(role: str, p: dict, party_type: str | None = None, owner: bool | None = None) -> None:
        name = _party_name(p)
        if name and (role, name) not in seen:
            seen.add((role, name))
            parties.append({"role": role, "party_type": party_type or s(p.get("type")), "name": name,
                            "is_asset_owner": owner, "raw": p})

    for b in model.get("borrowers") or []:
        if isinstance(b, dict):
            add("ASSESSEE" if ao is not None and not si else "BORROWER", b,
                owner=_truthy(b["isAssetOwner"]) if "isAssetOwner" in b else None)
    for o in model.get("assetOwners") or []:
        if isinstance(o, dict):
            add("ASSET_OWNER", o, owner=True)
    for lendr in lenders:
        add("SECURED_CREDITOR", lendr, party_type="Financial Institution")
    if creditor:
        add("SECURED_CREDITOR", {"entityName": creditor}, party_type="Financial Institution")

    txns: list[dict] = []
    ids: set[str] = set()

    def add_txn(t: dict, kind: str | None = None) -> None:
        if isinstance(t, dict) and s(t.get("transactionId")) and s(t.get("transactionId")) not in ids:
            ids.add(s(t.get("transactionId")))
            txns.append(_txn(t, kind))

    if original and isinstance(original.get("transaction"), dict):
        add_txn(original["transaction"], "CREATION")
    for t in _find_transactions(model) or fallback_txns or []:
        add_txn(t)
    cur_t = model.get("transaction") if isinstance(model.get("transaction"), dict) else None
    if cur_t:  # the transaction behind the current version: the creation itself, or the latest change
        add_txn(cur_t, "CREATION" if not original else "MODIFICATION")

    satisfied = _truthy(si.get("isSatisfied"))
    if satisfied and not any(t["event_kind"] == "SATISFACTION" for t in txns):
        txns.append({
            "portal_transaction_id": f"satisfaction-{si_id or ''}",
            "event_kind": "SATISFACTION", "transaction_type": "Satisfaction",
            "transaction_sub_type": s(si.get("satisfactionReason")), "process_name": None, "created_by": None,
            "created_at_portal": to_datetime(si.get("satisfactionDate")), "modified_by": None,
            "modified_at_portal": None, "raw": {k: si.get(k) for k in ("isSatisfied", "satisfactionDate",
                                                                        "satisfactionReason")},
        })

    kinds = {t["event_kind"] for t in txns}
    status = ("SATISFIED" if satisfied or "SATISFACTION" in kinds
              else "MODIFIED" if "MODIFICATION" in kinds else "ACTIVE")
    explicit_status = s(first_key(si, "siStatus", "securityInterestStatus"))

    addr = holder.get("siHolderAddress") if isinstance(holder.get("siHolderAddress"), dict) else None
    return {
        "si_id": si_id,
        "natural_key": natural_key(asset_portal_id, creation, creditor, charge),
        "registration_type": "ATTACHMENT_ORDER" if ao is not None and not si else "SECURITY_INTEREST",
        "status": explicit_status or status,
        "creation_date": to_date(creation),
        "registration_timestamp": to_datetime(si.get("registrationTimestamp")),
        "financing_type": s(si.get("financingType")) or s(si.get("financingTypeId")),
        "type_of_charge": charge,
        "total_secured_amount": s(si.get("totalSecuredAmount")),
        "satisfaction_date": to_date(si.get("satisfactionDate")),
        "satisfaction_reason": s(si.get("satisfactionReason")),
        "secured_creditor_name": creditor,
        "creditor_office_name": s(holder.get("officeName")),
        "creditor_address": addr,
        "attachment_order": ao,
        "asset": normalize_asset(asset) if asset else None,
        "parties": parties,
        "transactions": txns,
        "raw": {"current": model, "original": original} if original else model,
    }


def _crs1(block: dict) -> dict:
    """Map a CERSAI 1.0 (legacy) registration block onto the current shape."""
    return {
        "securityInterest": block.get("crs1SecurityInterest") or {},
        "borrowers": block.get("crs1Borrower") or [],
        "assetOwners": block.get("crs1AssetOwner") or [],
        "siHolder": block.get("crs1SiHolder") or {},
        "attachmentOrder": block.get("crs1AttachmentOrder"),
        "transaction": block.get("transaction"),
    }


def _usable(block: Any) -> bool:
    return isinstance(block, dict) and (
        isinstance(block.get("securityInterest"), dict) or isinstance(block.get("attachmentOrder"), dict))


def extract_si_details(body: dict, selected_asset_id: str | None = None) -> list[dict]:
    """SI details from cersaisearch/SearchResultAction:
    {asset, securityInterestSearchDetails: [{securityInterestDetailsCurrent, securityInterestDetailsOriginal,
     crs1SecurityInterestDetailsOriginal, modfnRectfnTransaction}]}"""
    items = first_key(body, "securityInterestSearchDetails")
    top_asset = first_key(body, "asset") if isinstance(first_key(body, "asset"), dict) else None
    if top_asset is None and selected_asset_id:
        top_asset = {"assetId": selected_asset_id}
    if isinstance(items, list) and items:
        out = []
        for it in items:
            if not isinstance(it, dict):
                continue
            cur, orig = it.get("securityInterestDetailsCurrent"), it.get("securityInterestDetailsOriginal")
            legacy = it.get("crs1SecurityInterestDetailsOriginal")
            model = cur if _usable(cur) else orig if _usable(orig) else (
                _crs1(legacy) if isinstance(legacy, dict) and legacy.get("crs1SecurityInterest") else None)
            if model is None:
                continue
            model = dict(model)
            if not isinstance(model.get("asset"), dict) and top_asset:
                model["asset"] = top_asset
            txns = [t for t in (it.get("modfnRectfnTransaction") or []) if isinstance(t, dict)]
            out.append(normalize_si(model, txns, original=orig if _usable(orig) and orig is not model else None))
        return out
    # Older/other shapes: any dict holding a securityInterest block.
    txns = _find_transactions(body)
    models = _find_si_models(body)
    for m in models:
        if not isinstance(m.get("asset"), dict) and top_asset:
            m["asset"] = top_asset
    return [normalize_si(m, txns) for m in models]
