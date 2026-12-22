"""Search parameters are keyed by the portal's own form element IDs (see docs/PORTAL_FINDINGS.md),
so the worker can fill them without a translation table. Select values are the option labels."""

PAGES = {
    "asset": "asstsrch.prg",
    "debtor": "dbtrsrch.prg",
    "search_report": "searchreport.prg",
}

# Selects that reveal more fields; filled first and in this order.
DRIVER_SELECTS = ["debtorType", "assetCategory", "assetType", "vehicleType", "assetTypeList"]

ALLOWED_FIELDS = {
    "asset": {
        "assetCategory", "assetType", "vehicleType", "assetTypeList",
        # immovable
        "SurveyNumber", "PlotNumber", "House/FlatNumber", "FloorNo", "BuildingNumber", "NameoftheProject",
        "StreetNumber", "Pocket", "Locality/Sector", "immovableAssetAddressstate",
        "immovableAssetAddressdistrictName", "immovableAssetAddresscitytown", "immovableAssetAddresspincode",
        # movable
        "registerationNumber", "engineNumber", "chassisNumber", "shipName", "imo", "mmsi",
        "make", "model", "SerialNumber", "assetDescription", "identificationNumber",
        "movableAddressInvstate", "movableAddressInvdistrictName", "movableAddressInvcitytown",
        "movableAddressInvpincode", "movableAddressInvaddressLine1", "movableAddressInvaddressLine2",
        "movableAddressInvaddressLine3",
        # intangible
        "DiaryNumber", "ClassOfWork", "TitleOfWork", "PatentNumber", "Date", "LicenceNumber",
        "LicenceIssuingAuthority", "Category", "DesignNumber", "Class", "ApplicationNumber",
        "ApplicationDate", "AssetDistinct/IdentificationNumber", "assetDescriptionOthers",
    },
    "debtor": {
        "debtorType", "assetCategory", "individualBorrowerName", "borrowerName", "borrowerPan",
        "borrowerDOB", "ckycNumber", "regNumberborr", "incorporationDate",
    },
    "search_report": {"SearchReferenceNumber", "transactionId"},
}

DEBTOR_IDENTIFIERS = {"individualBorrowerName", "borrowerName", "borrowerPan", "ckycNumber", "regNumberborr"}


def validate(category: str, params: dict) -> list[str]:
    """Mirror of the portal's mandatory-field rules. Returns a list of problems."""
    if category not in ALLOWED_FIELDS:
        return [f"unknown category '{category}'"]
    errs = [f"unknown field '{k}'" for k in params if k not in ALLOWED_FIELDS[category]]
    p = {k: v for k, v in params.items() if str(v).strip()}

    def need(*keys: str) -> None:
        for k in keys:
            if k not in p:
                errs.append(f"'{k}' is required")

    if category == "asset":
        need("assetCategory")
        cat = p.get("assetCategory")
        if cat == "Immovable":
            need("assetType", "immovableAssetAddressstate", "immovableAssetAddressdistrictName",
                 "immovableAssetAddresscitytown", "immovableAssetAddresspincode")
            if not ({"SurveyNumber", "PlotNumber", "House/FlatNumber"} & p.keys()):
                errs.append("one of Survey/Municipal Number, Plot Number or House/Flat Number is required")
        elif cat == "Movable":
            need("assetType")
            if p.get("assetType") == "Vehicle":
                need("vehicleType")
            elif p.get("assetType") in ("Inventory (incl. Receivables)", "Others"):
                need("movableAddressInvstate", "movableAddressInvdistrictName", "movableAddressInvcitytown",
                     "movableAddressInvpincode")
        elif cat == "Intangible":
            need("assetTypeList")
            if p.get("assetTypeList") == "Patents":
                need("Date")
        elif cat:
            errs.append("assetCategory must be Immovable, Movable or Intangible")
    elif category == "debtor":
        need("debtorType", "assetCategory")
        if not (DEBTOR_IDENTIFIERS & p.keys()):
            errs.append("enter at least a name, PAN, CKYC or registration number")
    elif category == "search_report":
        # The portal disables one box once the other is filled: exactly one is used.
        if not ({"SearchReferenceNumber", "transactionId"} & p.keys()):
            errs.append("enter the Search Reference Number or the Transaction ID")
        if "SearchReferenceNumber" in p and len(p["SearchReferenceNumber"]) < 13:
            errs.append("Search Reference Number must be at least 13 characters")
    return errs
