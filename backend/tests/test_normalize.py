"""Payload shapes follow the portal's front-end code (docs/PORTAL_FINDINGS.md).
Values are synthetic test fixtures, not real registry data."""

import json

from app.services import normalize as n


def envelope(body: dict, status: str = "success") -> str:
    return json.dumps({"header": {"status": status}, "body": json.dumps(body)})


PERFORM = envelope(
    {"searchRefNo": "SR-TEST-1", "transactionId": 9001, "feeAmount": "11.8", "pgStatus": "I", "inputSearch": {}}
)

DISPLAY = envelope(
    {
        "searchRefNo": "SR-TEST-1",
        "assetSearchResult": {
            "m_longTotalCount": 2,
            "m_listSearchResult": [
                {
                    "assetId": 111,
                    "assetCategoryDesc": "Immovable",
                    "assetTypeDesc": "Residential",
                    "assetSubTypeDesc": "Structure with Land",
                    "genericAsset": {"srvyMncplNumber": "TEST-1", "floorNumber": 4, "stateName": "Test State",
                                     "pincode": "000000", "lcltySector": "Test Sector"},
                },
                {"assetId": 222, "assetCategoryDesc": "Movable", "assetTypeDesc": "Vehicle",
                 "registrationNumber": "XX00TEST0000", "chassisNumber": "CHASSIS-TEST"},
            ],
        },
    }
)

DETAILS = envelope(
    {
        "siDetails": {
            "securityInterest": {
                "securityInterestCreationDate": "01-02-2020",
                "financingType": "Term Loan",
                "typeOfCharge": "Mortgage by deposit of title deeds",
                "registrationTimestamp": 1580515200000,
                "entityName": "Test Bank Ltd",
            },
            "attachmentOrder": None,
            "borrowers": [{"type": "Individual", "name": "Test Borrower", "isAssetOwner": True}],
            "siHolder": {"officeName": "Test Branch", "siHolderAddress": {"stateName": "Test State"}},
            "asset": {"assetId": 111, "assetCategoryDesc": "Immovable", "srvyMncplNumber": "TEST-1"},
            "trxnHistory": [
                {"transactionId": 1, "transactionType": "Security Interest", "transactionSubType": "Creation",
                 "creationTimestamp": "01-02-2020 10:00:00"},
                {"transactionId": 2, "transactionType": "Security Interest", "transactionSubType": "Modification",
                 "creationTimestamp": "05-03-2021 10:00:00"},
            ],
        }
    }
)


def test_envelope_decodes_body_string():
    header, body = n.parse_envelope(PERFORM)
    assert header["status"] == "success"
    assert body["searchRefNo"] == "SR-TEST-1"


def test_error_header():
    header, _ = n.parse_envelope(envelope({}, status="error"))
    assert n.is_error(header)


def test_search_meta():
    _, body = n.parse_envelope(PERFORM)
    meta = n.extract_search_meta(body)
    assert meta["search_reference_number"] == "SR-TEST-1"
    assert meta["transaction_id"] == "9001"
    assert meta["fee_amount"] == "11.8"


def test_asset_list_and_normalisation():
    _, body = n.parse_envelope(DISPLAY)
    items, total = n.extract_asset_list(body)
    assert total == 2 and len(items) == 2

    immovable = n.normalize_asset(items[0])
    assert immovable["portal_asset_id"] == "111"
    assert immovable["survey_number"] == "TEST-1"  # flattened from genericAsset
    assert immovable["floor_number"] == "4"
    assert immovable["state"] == "Test State"

    vehicle = n.normalize_asset(items[1])
    assert vehicle["identifiers"] == {
        "vehicle_registration_number": "XX00TEST0000",
        "chassis_number": "CHASSIS-TEST",
    }


def test_asset_list_fallback_without_known_key():
    body = {"whatever": {"rows": [{"assetId": 1}, {"assetId": 2}]}}
    items, total = n.extract_asset_list(body)
    assert [i["assetId"] for i in items] == [1, 2] and total is None


def test_si_details():
    _, body = n.parse_envelope(DETAILS)
    [si] = n.extract_si_details(body)
    assert si["secured_creditor_name"] == "Test Bank Ltd"
    assert si["creation_date"].isoformat() == "2020-02-01"  # dd-mm-yyyy
    assert si["registration_type"] == "SECURITY_INTEREST"
    assert si["status"] == "MODIFIED"
    assert si["asset"]["portal_asset_id"] == "111"
    roles = {(p["role"], p["name"]) for p in si["parties"]}
    assert roles == {("BORROWER", "Test Borrower"), ("SECURED_CREDITOR", "Test Bank Ltd")}
    assert [t["event_kind"] for t in si["transactions"]] == ["CREATION", "MODIFICATION"]


def test_natural_key_is_stable():
    a = n.natural_key("111", "01-02-2020", "Bank", "Mortgage")
    assert a == n.natural_key("111", "01-02-2020", "Bank", "Mortgage")
    assert a != n.natural_key("112", "01-02-2020", "Bank", "Mortgage")


def test_classify_transaction():
    assert n.classify_transaction("Satisfaction of SI") == "SATISFACTION"
    assert n.classify_transaction(None, "Modification") == "MODIFICATION"
    assert n.classify_transaction("Creation") == "CREATION"
    assert n.classify_transaction("Something") == "OTHER"
