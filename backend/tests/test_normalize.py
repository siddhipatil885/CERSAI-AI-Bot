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


# Shape of cersaisearch/SearchResultAction as rendered by the portal's
# debtor-asset-si-id-based-search-component.js (field names from its template). Synthetic values.
REAL_DETAIL = envelope(
    {
        "asset": {"assetId": 555, "assetCategoryDesc": "Immovable", "assetTypeDesc": "Residential",
                  "genericAsset": {"srvyMncplNumber": "SY-9", "stateName": "Test State", "district": "Test District",
                                   "ctyTwnVillage": "Test Town", "pincode": "000001"}},
        "securityInterestSearchDetails": [
            {
                "securityInterestDetailsCurrent": {
                    "securityInterest": {
                        "securityInterestId": 400012345678, "securityInterestCreationDate": 1577836800000,
                        "registrationTimestamp": 1578009600000, "financingTypeId": "Term Loan",
                        "typeOfCharge": "Equitable Mortgage", "totalSecuredAmount": 2500000,
                        "isSatisfied": False,
                        "lenders": [{"entityName": "Test Bank A", "chargeType": "First", "share": 60},
                                    {"entityName": "Test Bank B", "chargeType": "Pari Passu", "share": 40}],
                    },
                    "borrowers": [{"type": "Individual", "individualName": "Test Person", "isAssetOwner": "Y"}],
                    "assetOwners": [{"type": "Individual", "individualName": "Test Owner"}],
                    "siHolder": {"officeName": "Test Branch"},
                    "transaction": {"transactionId": 900002, "createdBy": "maker", "creationTimestamp": 1600000000000},
                },
                "securityInterestDetailsOriginal": {
                    "securityInterest": {"securityInterestId": 400012345678, "entityName": "Test Bank A"},
                    "transaction": {"transactionId": 900001, "creationTimestamp": 1578009600000},
                },
                "modfnRectfnTransaction": [
                    {"transactionId": 900002, "transactionType": "Security Interest",
                     "transactionSubType": "Modification", "creationTimestamp": 1600000000000},
                ],
            },
            {
                "securityInterestDetailsCurrent": {
                    "securityInterest": {"securityInterestId": 400099999999, "entityName": "Test NBFC",
                                         "securityInterestCreationDate": 1500000000000, "isSatisfied": True,
                                         "satisfactionDate": 1650000000000, "satisfactionReason": "Loan repaid"},
                    "borrowers": [{"type": "Company", "name": "Test Pvt Ltd"}],
                },
                "modfnRectfnTransaction": [],
            },
            {
                "crs1SecurityInterestDetailsOriginal": {
                    "crs1SecurityInterest": {"securityInterestId": 200000000001, "registeringEntityName": "Old Bank",
                                             "typeOfCharge": "Hypothecation"},
                    "crs1Borrower": [{"name": "Legacy Borrower"}],
                },
            },
        ],
    }
)


def test_real_detail_shape():
    _, body = n.parse_envelope(REAL_DETAIL)
    si1, si2, si3 = n.extract_si_details(body)

    assert si1["si_id"] == "400012345678"
    assert si1["asset"]["portal_asset_id"] == "555" and si1["asset"]["survey_number"] == "SY-9"
    assert si1["secured_creditor_name"] == "Test Bank A"  # first lender when entityName is absent
    assert si1["total_secured_amount"] == "2500000"
    assert si1["creation_date"].isoformat() == "2020-01-01"
    roles = {(p["role"], p["name"]) for p in si1["parties"]}
    assert ("BORROWER", "Test Person") in roles  # individualName
    assert ("ASSET_OWNER", "Test Owner") in roles
    assert {("SECURED_CREDITOR", "Test Bank A"), ("SECURED_CREDITOR", "Test Bank B")} <= roles
    kinds = [(t["portal_transaction_id"], t["event_kind"]) for t in si1["transactions"]]
    assert ("900001", "CREATION") in kinds and ("900002", "MODIFICATION") in kinds
    assert si1["status"] == "MODIFIED"

    assert si2["status"] == "SATISFIED"
    assert si2["satisfaction_reason"] == "Loan repaid"
    assert si2["asset"]["portal_asset_id"] == "555"  # top-level asset applies to every registration
    assert any(t["event_kind"] == "SATISFACTION" for t in si2["transactions"])

    assert si3["si_id"] == "200000000001"
    assert si3["secured_creditor_name"] == "Old Bank"
    assert ("BORROWER", "Legacy Borrower") in {(p["role"], p["name"]) for p in si3["parties"]}


def test_selected_asset_used_when_response_has_no_asset():
    body = {"securityInterestSearchDetails": [
        {"securityInterestDetailsCurrent": {"securityInterest": {"securityInterestId": 1, "entityName": "B"}}}]}
    [si] = n.extract_si_details(body, selected_asset_id="777")
    assert si["asset"]["portal_asset_id"] == "777"
