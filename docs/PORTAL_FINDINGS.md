# CERSAI Portal Inspection

Inspected on 2026-12-22 without submitting a search and without solving any CAPTCHA.

**The portal returns HTTP 403 to headless browsers.** The worker runs a normal, visible browser
window, which the user needs anyway for the payment step.
Field IDs come from the live DOM. The flow and endpoints come from the portal's own public JavaScript
(`/CERSAI/fragments/PostLoginManagement/assetBasedSearchFragment/component/assetBasedSearch.js`).

Portal: https://www.cersai.org.in (CERSAI 2.0, Vue 3 front end, pages end in `.prg`, built on the TCS framework).

## Public search facilities

The "Public Search" menu works without login. The session is treated as public user `PUSER`, and CAPTCHA is mandatory.

| Facility | URL | Implemented |
|---|---|---|
| Asset Based Search | `/CERSAI/asstsrch.prg` | yes (`asset`) |
| Borrower / Debtor Based Search | `/CERSAI/dbtrsrch.prg` | yes (`debtor`) |
| Search Report (re-download a paid report) | `/CERSAI/searchreport.prg` | yes (`search_report`) |
| Assignment of Receivables Search | `/CERSAI/aorsrch.prg` | not yet |

**Fee:** Rs. 10 + tax per search (Fee Structure page).

## End-to-end flow (from the portal's JS)

```
1. Fill form + CAPTCHA ──► POST CaptchaHashValidation          (null → "Captcha Validation Failed !" popup, new image)
2.                     ──► POST cersaisearch_performSearchAction
                            → { searchRefNo, transactionId, feeAmount, pgStatus, inputSearch }
3. Confirmation screen (#referenceConf): shows fee and Search Reference No.; user ticks the declaration
4. "Proceed to Pay" → Paynimo payment gateway (pgStatus 'I'), modal or new window
5. Payment success (statusCode 0300) ──► POST cersaisearch_displaySearchResultAction
                            → { searchRefNo, assetSearchResult: { m_listSearchResult: [...], m_longTotalCount } }
   empty list → "no record" screen, whose report is still downloadable (DownloadSearchReportForNoMatchAction)
6. "Next" pages ──► POST cersaisearch_paginationSearchResultAction (pageNumber)
7. Select an asset ──► POST cersaisearch_selectedAssetDetailsAction / cersaisearch_SearchResultAction
                            → SI details, borrowers, SI holder (creditor), transaction history
8. "Download Report" ──► POST cersaisearch_SearchTransactionReportAction (may ask for CAPTCHA again; error 11518 = max limit)
                      ──► form download cersaisearch_DownloadSearchReportAction (PDF)
```

The bot drives the UI like a person would and **records these JSON responses** as they pass through the browser.
It doesn't call the endpoints directly. The responses are stored raw in `portal_payloads` and normalised from there.

### Result item fields (matching-asset list)
`assetId, assetCategoryDesc, assetTypeDesc, assetSubTypeDesc, assetDescription, srvyMncplNumber, plotId,
houseFlatUnitNumber, floorNumber, area, areaUnit, bldgTowerNameNumber, prjctSchmSociety, strtNameNumber, pocket,
lcltySector, stateName, district, ctyTwnVillage, pincode, registrationNumber, engineNumber, chassisNumber, shipName,
imo, mmsi, make, model, serialNum, addressLine1-3, diaryNumber, patentNumber, licenseNumber, trmkApplNumber, ...`

### Security-interest detail fields
- `securityInterest.{securityInterestCreationDate, financingType, typeOfCharge, registrationTimestamp, entityName}`
- `attachmentOrder.{issuingAuthority, caseNumber, caseTitle}`
- `borrowers[].{type, name, isAssetOwner}`
- `siHolder.{officeName, siHolderAddress.{addressLine1-3, stateName, district, cityTownVillage, pincode}}` (the secured creditor)
- Transaction history: `transactionId, transactionType, transactionSubType, processName, createdBy, creationTimestamp, modifiedBy, modificationTimestamp`

### Result screens (from the portal's Vue templates; same on asset and debtor pages)

- `#matchingAssetComp`: "Matching Records found. Your Transaction Id is …", one row per asset with
  `input[type=radio][name=assetId][value=<assetId>]`, **Show Details** (disabled until a row is picked),
  **< Previous** / **Next >** (50 rows per page; `paginationSearchResultAction` with `pageNumber`).
- **Show Details** posts `cersaisearch_SearchResultAction` with `SearchInput.assetId` and opens
  `#selectedAssetDisplay`, rendered by `debtor-asset-si-id-based-search-component.js` from
  `{asset, securityInterestSearchDetails: [{securityInterestDetailsCurrent, securityInterestDetailsOriginal,
  crs1SecurityInterestDetailsOriginal, modfnRectfnTransaction}]}`:
  - `securityInterest.{securityInterestId, securityInterestCreationDate, registrationTimestamp, financingTypeId,
    typeOfCharge, totalSecuredAmount, entityName, isSatisfied, satisfactionDate, satisfactionReason,
    lenders[].{entityName, chargeType, share}}`
  - `borrowers[].{type, name | individualName, isAssetOwner}`, `assetOwners[]`, `siHolder.officeName`,
    `attachmentOrder.{issuingAuthority, attachmentOrderDate}`, `transaction`
  - `modfnRectfnTransaction[]` = transaction history (`transactionId, transactionType, transactionSubType,
    processName, createdBy, creationTimestamp, modifiedBy, modificationTimestamp`)
  - `crs1…` = registrations migrated from CERSAI 1.0 (`crs1SecurityInterest`, `crs1Borrower`, …)
- **Go Back** returns to the list (details can be opened repeatedly). **Download Report** posts
  `SearchTransactionReportAction` (re-using the search CAPTCHA), then submits form `#srchrpt` to
  `DownloadSearchReportAction` and redirects to `home.prg`. The page itself warns: *"the report can be
  downloaded only once for the selected Asset ID … no further download will be permitted for the current
  Search transaction"*, so the bot downloads last.

## Confirmed in live runs (2026-12-23)

- **Request URLs:** the page code calls e.g. `url: 'cersaisearch_performSearchAction'`, which
  `tcsServeComm.rest()` turns into `POST /CERSAI/SERVICES/cersaisearch/performSearchAction`.
  The bot records every `/SERVICES/cersaisearch/*` response.
- **performSearchAction** returned `searchRefNo` (13 digits), `transactionId` (12 digits), `feeAmount: 10`
  and `pgStatus: 'I'` (payment required).
- **Payment** now goes through **BillDesk** (`cersaisearch/initiateBillDeskOrderAction`), not Paynimo.
  After payment the page itself calls `displaySearchResultAction`.
- **No match:** `m_listSearchResult` is empty and `m_longTotalCount` is 0. The portal still offers the official
  "Asset Based Search Report" PDF (2 pages: search criteria, "No Match Found", fee Rs 10.00 + GST Rs 1.80).
- The CAPTCHA can be typed in the bot's window or in the dashboard; both work.

## Form fields

### Asset Based Search
`#assetCategory`: Immovable | Movable | Intangible

**Immovable:** `#assetType` (required) Residential | Commercial | Others.
At least one of Survey/Municipal no., Plot no. or House/Flat no. is required.
`#SurveyNumber`, `#PlotNumber`, `#House/FlatNumber`, `#FloorNo` (-3…100), `#BuildingNumber`, `#NameoftheProject`,
`#StreetNumber`, `#Pocket`, `#Locality/Sector`, `#immovableAssetAddressstate` (required), `#immovableAssetAddressdistrictName`,
`#immovableAssetAddresscitytown`, `#immovableAssetAddresspincode`.
District, City/Town/Village and PIN become **mandatory once a State is chosen** (observed in a dry run; District is free text).

**Movable:** `#assetType` Vehicle | Equipment and Machinery | Inventory (incl. Receivables) | Others
- Vehicle → `#vehicleType` (required) Two-Wheeler | Three-wheeler | Car, Jeep, Van | LCV / Minibus | Bus / Truck | Multi-Axle Vehicle | Ship | Yacht | Aircraft | Others
  - Ship: `#shipName`, `#imo`, `#mmsi`
  - All others: `#registerationNumber` (sic), `#engineNumber`, `#chassisNumber`
- Equipment and Machinery: `#make`, `#model`, `#SerialNumber`, `#assetDescription`
- Inventory / Others: `#assetDescription`, `#identificationNumber`, `#movableAddressInvstate` (required),
  `#movableAddressInvdistrictName`, `#movableAddressInvcitytown`, `#movableAddressInvpincode`, `#movableAddressInvaddressLine1..3`

**Intangible:** `#assetTypeList`
| Subtype | Fields |
|---|---|
| Copyright | `#DiaryNumber`, `#ClassOfWork`, `#TitleOfWork` |
| Patents | `#PatentNumber`, `#Date` (required) |
| Licences | `#LicenceNumber`, `#LicenceIssuingAuthority`, `#Category` |
| IPR / Designs | `#DesignNumber`, `#Class` |
| Trade-Marks | `#ApplicationNumber`, `#ApplicationDate` |
| Others | `#AssetDistinct/IdentificationNumber`, `#assetDescriptionOthers` |

### Borrower / Debtor Based Search
`#debtorType` (required): Individual, Sole Proprietorship, Partnership Firm, HUF, Indian Company, Foreign Company,
Society, AOP, BOI, Trust, LLP, Government Bodies, Not Categorised. `#assetCategory` (required).
- Individual: `#individualBorrowerName`, `#borrowerPan`, `#borrowerDOB`, `#ckycNumber`
- Others: `#borrowerName`, `#borrowerPan`, `#regNumberborr` (CIN / FCRN / LLPIN), `#ckycNumber`
- Indian Company / Foreign Company / LLP also: `#incorporationDate`

### Search Report
`#SearchReferenceNumber` **or** `#transactionId` (filling one disables the other), then `#jcaptcha1`.

## What the task asks for that the portal does not offer publicly
- **Search by Security Interest Registration Number:** no public form. Reports can be fetched again by Search Reference No. + Transaction ID.
- **Modification / satisfaction history:** only visible inside a paid result, as transaction history.
- **Results without payment:** not possible. Every search goes through the Rs. 10 payment step, which the user completes.
