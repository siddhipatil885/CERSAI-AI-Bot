from app.portal_fields import validate


def test_immovable_requires_address_and_one_identifier():
    errs = validate("asset", {"assetCategory": "Immovable", "assetType": "Residential",
                              "immovableAssetAddressstate": "Goa"})
    assert any("Survey" in e for e in errs)
    assert "'immovableAssetAddresspincode' is required" in errs


def test_valid_immovable():
    assert validate("asset", {
        "assetCategory": "Immovable", "assetType": "Residential", "SurveyNumber": "12/3",
        "immovableAssetAddressstate": "Goa", "immovableAssetAddressdistrictName": "North Goa",
        "immovableAssetAddresscitytown": "Panaji", "immovableAssetAddresspincode": "403001",
    }) == []


def test_vehicle_requires_vehicle_type():
    assert "'vehicleType' is required" in validate("asset", {"assetCategory": "Movable", "assetType": "Vehicle"})


def test_debtor_needs_an_identifier():
    assert validate("debtor", {"debtorType": "Individual", "assetCategory": "Movable"})
    assert validate("debtor", {"debtorType": "Individual", "assetCategory": "Movable",
                               "individualBorrowerName": "A Name"}) == []


def test_search_report_either_field():
    assert validate("search_report", {}) != []
    assert validate("search_report", {"transactionId": "123"}) == []
    assert validate("search_report", {"SearchReferenceNumber": "123"}) != []  # too short


def test_unknown_field_rejected():
    assert "unknown field 'evil'" in validate("debtor", {"evil": "x"})
