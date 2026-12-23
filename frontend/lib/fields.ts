// Form definitions mirroring the CERSAI portal's public search forms (docs/PORTAL_FINDINGS.md).
// Field ids are the portal's element ids; select values are the portal's option labels.

export type Category = "asset" | "debtor" | "search_report";

export type Field = {
  id: string;
  label: string;
  type?: "text" | "date" | "select";
  options?: string[];
  required?: boolean;
  hint?: string;
};

export const STATES = [
  "Andaman And Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
  "Chhattisgarh", "Delhi", "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jammu And Kashmir", "Jharkhand",
  "Karnataka", "Kerala", "Ladakh", "Lakshadweep", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya",
  "Mizoram", "Nagaland", "Not Available", "Odisha", "Puducherry", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu",
  "Telangana", "The Dadra and Nagar Haveli and Daman and Diu", "Tripura", "Uttar Pradesh", "Uttarakhand",
  "West Bengal",
];

const FLOORS = Array.from({ length: 104 }, (_, i) => String(i - 3));

const sel = (id: string, label: string, options: string[], required = true): Field => ({
  id, label, type: "select", options, required,
});
const txt = (id: string, label: string, required = false, hint?: string): Field => ({ id, label, required, hint });
const date = (id: string, label: string, required = false): Field => ({ id, label, type: "date", required });

function address(prefix: "immovableAsset" | "movableAddressInv"): Field[] {
  const p = prefix === "immovableAsset" ? "immovableAssetAddress" : "movableAddressInv";
  const fields = [
    sel(`${p}state`, "State", STATES),
    txt(`${p}districtName`, "District", true),
    txt(`${p}citytown`, "City / Town / Village", true),
    txt(`${p}pincode`, "PIN code", true),
  ];
  if (prefix === "movableAddressInv") {
    fields.push(txt(`${p}addressLine1`, "Address line 1"), txt(`${p}addressLine2`, "Address line 2"),
      txt(`${p}addressLine3`, "Address line 3"));
  }
  return fields;
}

function assetFields(v: Record<string, string>): Field[] {
  const f: Field[] = [sel("assetCategory", "Asset category", ["Immovable", "Movable", "Intangible"])];
  if (v.assetCategory === "Immovable") {
    f.push(
      sel("assetType", "Immovable category", ["Residential", "Commercial", "Others"]),
      txt("SurveyNumber", "Survey / Municipal number", false, "Commas separate several numbers"),
      txt("PlotNumber", "Plot number"),
      txt("House/FlatNumber", "House / Flat number"),
      { ...sel("FloorNo", "Floor no.", FLOORS, false) },
      txt("BuildingNumber", "Building (/ Tower) name / number"),
      txt("NameoftheProject", "Project / Scheme / Society"),
      txt("StreetNumber", "Street name / number"),
      txt("Pocket", "Pocket"),
      txt("Locality/Sector", "Locality / Sector"),
      ...address("immovableAsset"),
    );
  } else if (v.assetCategory === "Movable") {
    f.push(sel("assetType", "Asset type", ["Vehicle", "Equipment and Machinery", "Inventory (incl. Receivables)", "Others"]));
    if (v.assetType === "Vehicle") {
      f.push(sel("vehicleType", "Type of vehicle", ["Two-Wheeler", "Three-wheeler", "Car, Jeep, Van", "LCV / Minibus",
        "Bus / Truck", "Multi-Axle Vehicle", "Ship", "Yacht", "Aircraft", "Others"]));
      if (v.vehicleType === "Ship") f.push(txt("shipName", "Ship name"), txt("imo", "IMO"), txt("mmsi", "MMSI"));
      else if (v.vehicleType)
        f.push(txt("registerationNumber", "Registration no."), txt("engineNumber", "Engine number"),
          txt("chassisNumber", "Chassis number"));
    } else if (v.assetType === "Equipment and Machinery") {
      f.push(txt("make", "Make"), txt("model", "Model"), txt("SerialNumber", "Serial number"),
        txt("assetDescription", "Description"));
    } else if (v.assetType) {
      f.push(txt("assetDescription", "Description"), txt("identificationNumber", "Asset distinct / identification no."),
        ...address("movableAddressInv"));
    }
  } else if (v.assetCategory === "Intangible") {
    f.push(sel("assetTypeList", "Intangible category",
      ["Copyright", "Patents", "Licences", "IPR", "Designs", "Trade-Marks", "Others"]));
    const sub: Record<string, Field[]> = {
      Copyright: [txt("DiaryNumber", "Diary number"), txt("ClassOfWork", "Class of work"), txt("TitleOfWork", "Title of work")],
      Patents: [txt("PatentNumber", "Patent number"), date("Date", "Patent date", true)],
      Licences: [txt("LicenceNumber", "Licence number"), txt("LicenceIssuingAuthority", "Issuing authority"),
        txt("Category", "Category")],
      IPR: [txt("DesignNumber", "Design number"), txt("Class", "Class")],
      Designs: [txt("DesignNumber", "Design number"), txt("Class", "Class")],
      "Trade-Marks": [txt("ApplicationNumber", "Application number"), date("ApplicationDate", "Application date")],
      Others: [txt("AssetDistinct/IdentificationNumber", "Asset distinct / identification no."),
        txt("assetDescriptionOthers", "Description")],
    };
    f.push(...(sub[v.assetTypeList] ?? []));
  }
  return f;
}

const DEBTOR_TYPES = ["Individual", "Sole Proprietorship", "Partnership Firm", "Hindu Undivided Family(HUF)",
  "Indian Company", "Foreign Company", "Society", "Association of Persons (AOP)", "Body Of Individuals (BOI)",
  "Trust", "Limited Liability Partnership (LLP)", "Government Bodies", "Not Categorised"];

const REG_LABEL: Record<string, string> = {
  "Indian Company": "Registration number (CIN)",
  "Foreign Company": "Registration number (FCRN)",
  "Limited Liability Partnership (LLP)": "Registration no. (LLPIN)",
};

function debtorFields(v: Record<string, string>): Field[] {
  const f: Field[] = [
    sel("debtorType", "Type of debtor", DEBTOR_TYPES),
    sel("assetCategory", "Asset category", ["Immovable", "Movable", "Intangible"]),
  ];
  if (!v.debtorType) return f;
  if (v.debtorType === "Individual") {
    f.push(txt("individualBorrowerName", "Name of debtor"), txt("borrowerPan", "PAN"),
      date("borrowerDOB", "Date of birth"), txt("ckycNumber", "CKYC number"));
  } else {
    f.push(txt("borrowerName", "Name of debtor"), txt("borrowerPan", "PAN"));
    if (v.debtorType !== "Government Bodies") f.push(txt("regNumberborr", REG_LABEL[v.debtorType] ?? "Registration no."));
    f.push(txt("ckycNumber", "CKYC number"));
    if (REG_LABEL[v.debtorType]) f.push(date("incorporationDate", "Date of incorporation"));
  }
  return f;
}

const REPORT_FIELDS: Field[] = [
  txt("SearchReferenceNumber", "Search reference number", false, "At least 13 characters"),
  txt("transactionId", "Transaction ID", false, "Use either this or the search reference number"),
];

export function fieldsFor(category: Category, values: Record<string, string>): Field[] {
  if (category === "asset") return assetFields(values);
  if (category === "debtor") return debtorFields(values);
  return REPORT_FIELDS;
}

// Readable label for a portal field id, for showing stored search parameters.
const LABELS: Record<string, string> = (() => {
  const out: Record<string, string> = {};
  const combos: Array<[Category, Record<string, string>]> = [
    ["asset", { assetCategory: "Immovable" }],
    ...["Vehicle", "Equipment and Machinery", "Others"].flatMap((t) =>
      ["Car, Jeep, Van", "Ship"].map((v): [Category, Record<string, string>] =>
        ["asset", { assetCategory: "Movable", assetType: t, vehicleType: v }])),
    ...["Copyright", "Patents", "Licences", "IPR", "Trade-Marks", "Others"].map((s): [Category, Record<string, string>] =>
      ["asset", { assetCategory: "Intangible", assetTypeList: s }]),
    ["debtor", { debtorType: "Individual" }],
    ["debtor", { debtorType: "Indian Company" }],
    ["search_report", {}],
  ];
  for (const [c, v] of combos) for (const f of fieldsFor(c, v)) out[f.id] ??= f.label;
  return out;
})();

export const labelFor = (id: string) => LABELS[id] ?? id;

export const CATEGORY_INFO: Record<Category, { title: string; blurb: string }> = {
  asset: {
    title: "Asset-based search",
    blurb: "Immovable property (survey no., address), vehicles, machinery, inventory or intangible assets.",
  },
  debtor: {
    title: "Borrower / debtor search",
    blurb: "Individuals or entities by name, PAN, CKYC or registration number (CIN, LLPIN, …).",
  },
  search_report: {
    title: "Fetch earlier search report",
    blurb: "Download the report of a search you've already paid for, by Search Ref. No. or Transaction ID.",
  },
};
