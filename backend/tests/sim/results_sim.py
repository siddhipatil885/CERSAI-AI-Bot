"""Bot test against a local replica of CERSAI's result screens (no portal access, no fee).

The live result pages appear only after a paid search, so this harness reproduces their DOM and request
flow, taken from the portal's own front-end code (assetBasedSearch.js, matching-asset-comp.js,
debtor-asset-si-id-based-search-component.js):

  #matchingAssetComp     radio input[name=assetId][value=<id>], "Show Details" (disabled until a radio is
                         picked), "< Previous" / "Next >" (50 per page) → POST SERVICES/cersaisearch/
                         paginationSearchResultAction / SearchResultAction
  #selectedAssetDisplay  "Go Back", "Download Report" → POST SearchTransactionReportAction, then a form
                         download (DownloadSearchReportAction) and a redirect to home.prg

All data is synthetic. Run (needs PostgreSQL from .env and a visible browser):

    python -m tests.sim.results_sim
"""

from __future__ import annotations

import json
import threading
import uuid

from playwright.sync_api import Route, sync_playwright

from app import crypto
from app.config import get_settings
from app.db import init_db, session_scope
from app.models import Document, JobStatus, SearchRequest, SearchResult, SecurityInterest
from worker.bot import CersaiBot
from worker.browser import PortalBrowser, launch
from worker.capture import Capture
from worker.job import Job

BASE = "https://sim.cersai.test/CERSAI"
TOTAL = 60  # two result pages
REF = "SIM" + uuid.uuid4().hex[:10].upper()


def asset(i: int) -> dict:
    return {"assetId": 910000 + i, "assetCategoryDesc": "Immovable", "assetTypeDesc": "Residential",
            "assetSubTypeDesc": "Flat", "srvyMncplNumber": f"SIM-{i}", "stateName": "Sim State",
            "district": "Sim District", "ctyTwnVillage": "Sim Town", "pincode": "000000"}


def envelope(body: dict) -> str:
    return json.dumps({"header": {"status": "success"}, "body": json.dumps(body)})


def page_of(n: int) -> list[dict]:
    return [asset(i) for i in range((n - 1) * 50, min(n * 50, TOTAL))]


def detail(asset_id: int) -> dict:
    i = asset_id - 910000
    return {"asset": asset(i), "securityInterestSearchDetails": [{
        "securityInterestDetailsCurrent": {
            "securityInterest": {"securityInterestId": 400000000000 + i, "entityName": f"Sim Bank {i % 3}",
                                 "securityInterestCreationDate": 1577836800000, "typeOfCharge": "Mortgage",
                                 "totalSecuredAmount": 100000 * (i + 1), "isSatisfied": i % 7 == 0,
                                 "satisfactionReason": "Repaid" if i % 7 == 0 else None,
                                 "lenders": [{"entityName": f"Sim Bank {i % 3}"}]},
            "borrowers": [{"type": "Company", "name": f"Sim Borrower {i}"}],
            "siHolder": {"officeName": "Sim Branch"},
            "transaction": {"transactionId": 800000 + i, "creationTimestamp": 1577836800000}},
        "modfnRectfnTransaction": [],
    }]}


PAGE = """<!doctype html><html><body><h3>Asset Based Search (SIMULATION)</h3>
<div id="matchingAssetComp"><div id="list">
 <div class="alert">Matching Records found.</div>
 <table><tbody id="rows"></tbody></table>
 <button type="button" id="prev" onclick="go(cur-1)">&lt; Previous</button> <span id="pg"></span>
 <button type="button" id="next" onclick="go(cur+1)"> Next &gt;</button><br>
 <button type="button" id="show" disabled onclick="show()">Show Details</button>
</div></div>
<div id="selectedAssetDisplay"></div>
<form id="srchrpt" method="post" action="SERVICES/cersaisearch/DownloadSearchReportAction"></form>
<script>
let cur=1, sel=null; const TOTAL=__TOTAL__;
async function post(u,d){const r=await fetch('SERVICES/cersaisearch/'+u,{method:'POST',
  headers:{'content-type':'application/json'},body:JSON.stringify(d)});return JSON.parse(JSON.parse(await r.text()).body);}
function render(items){document.getElementById('rows').innerHTML=items.map(a=>
 `<tr><td><input type="radio" name="assetId" value="${a.assetId}" onchange="sel=this.value;document.getElementById('show').disabled=false"></td><td>${a.assetId}</td><td>${a.srvyMncplNumber}</td></tr>`).join('');
 document.getElementById('pg').textContent='Page '+cur;
 document.getElementById('prev').style.display=cur>1?'':'none';
 document.getElementById('next').style.display=cur<TOTAL/50?'':'none';
 document.getElementById('show').disabled=true; sel=null;}
async function go(n){const b=await post('paginationSearchResultAction',{paginationInput:{pageNumber:n}});
 cur=n; render(b.assetSearchResult.m_listSearchResult);}
async function show(){const b=await post('SearchResultAction',{SearchInput:{assetId:sel}});
 document.getElementById('list').style.display='none';
 document.getElementById('selectedAssetDisplay').innerHTML=`<div>SI details for asset ${b.asset.assetId}</div>
 <button onclick="back()" class="btn btn-back float-left">Go Back</button>
 <button type="submit" onclick="dl()" class="btn btn-back float-right">Download Report</button>`;}
function back(){document.getElementById('selectedAssetDisplay').innerHTML='';
 document.getElementById('list').style.display='';}
async function dl(){const b=await post('SearchTransactionReportAction',{SearchReferenceNumber:'__REF__'});
 if(b.transationStatus==='C'){document.getElementById('srchrpt').submit();}}
(async()=>{const b=await post('displaySearchResultAction',{});render(b.assetSearchResult.m_listSearchResult);})();
</script></body></html>""".replace("__TOTAL__", str(TOTAL)).replace("__REF__", REF)

PDF = b"%PDF-1.4\n% synthetic CERSAI search report for simulation\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def handle(route: Route) -> None:
    url = route.request.url
    if url.endswith("asstsrch.prg"):
        return route.fulfill(body=PAGE, content_type="text/html")
    if "/SERVICES/cersaisearch/" in url:
        action = url.rsplit("/", 1)[-1]
        data = route.request.post_data_json if route.request.post_data else {}
        if action == "displaySearchResultAction":
            body = {"searchRefNo": REF, "assetSearchResult": {"m_listSearchResult": page_of(1),
                                                              "m_longTotalCount": TOTAL}}
        elif action == "paginationSearchResultAction":
            body = {"assetSearchResult": {"m_listSearchResult": page_of(data["paginationInput"]["pageNumber"])}}
        elif action == "SearchResultAction":
            body = detail(int(data["SearchInput"]["assetId"]))
        elif action == "SearchTransactionReportAction":
            body = {"transationStatus": "C"}
        elif action == "DownloadSearchReportAction":
            return route.fulfill(body=PDF, headers={
                "content-type": "application/pdf",
                "content-disposition": f'attachment; filename="{REF}_CERSAI_Search_Report_SIM.pdf"'})
        else:
            body = {}
        return route.fulfill(body=envelope(body), content_type="application/json")
    route.fulfill(status=404, body="")


def main() -> None:
    s = get_settings()
    init_db()
    masked, blob = crypto.split_sensitive({"assetCategory": "Immovable"})
    with session_scope() as db:
        req = SearchRequest(category="asset", params={**masked, "_simulation": "results_sim"},
                            params_encrypted=blob, status=JobStatus.PROCESSING.value,
                            status_message="Simulation", search_reference_number=REF)
        db.add(req)
        db.flush()
        job_id = req.id
    job = Job(job_id)
    bot = CersaiBot(job)
    with sync_playwright() as pw:
        browser = launch(pw, s)
        ctx = browser.new_context(accept_downloads=True)
        ctx.route("https://sim.cersai.test/**", handle)
        page = ctx.new_page()
        PortalBrowser.__init__(bot, page, s, log=print)
        page.on("download", bot.downloads.append)
        bot.capture = Capture(page, job)
        page.goto(f"{BASE}/asstsrch.prg")
        bot._wait_for(lambda: bot.capture.has("displaySearchResultAction"), 15)

        # Pick a page-1 asset for the report from "the dashboard" while the bot waits.
        def choose() -> None:
            import time
            for _ in range(600):
                if job.snapshot().awaiting_reason == "report_choice":
                    job.update(report_asset_id="910003")
                    return
                time.sleep(0.5)
        threading.Thread(target=choose, daemon=True).start()

        bot.collect_all_pages()
        bot.download_match_report()
        ctx.close()
        browser.close()

    with session_scope() as db:
        results = db.query(SearchResult).filter_by(search_request_id=job_id).count()
        with_si = db.query(SearchResult).filter(SearchResult.search_request_id == job_id,
                                                SearchResult.security_interest_id.is_not(None)).count()
        sis = db.query(SecurityInterest).filter(SecurityInterest.si_id.like("4000000000%")).count()
        docs = db.query(Document).filter_by(search_request_id=job_id).all()
        print(f"\nRESULT rows={results} with_details={with_si} security_interests={sis} "
              f"documents={[(d.status, d.filename, d.security_interest_id) for d in docs]}")
        ok = results == TOTAL and with_si == min(TOTAL, s.max_detail_records) and docs and docs[0].status in (
            "DOWNLOADED", "DUPLICATE")
        print("SIMULATION PASSED" if ok else "SIMULATION FAILED")
    cleanup(job_id)


def cleanup(job_id) -> None:
    """Remove the synthetic rows so they never show up as real records."""
    from app.models import Asset, StoredFile

    with session_scope() as db:
        req = db.get(SearchRequest, job_id)
        for d in db.query(Document).filter_by(search_request_id=job_id):
            if d.storage_path:
                db.query(StoredFile).filter_by(path=d.storage_path).delete()
            db.delete(d)
        db.query(StoredFile).filter(StoredFile.path.like(f"jobs/{job_id}/%")).delete(synchronize_session=False)
        if req is not None:
            db.delete(req)
        db.flush()
        for si in db.query(SecurityInterest).filter(SecurityInterest.si_id.like("4000000000%")):
            db.delete(si)
        db.flush()
        db.query(Asset).filter(Asset.portal_asset_id.like("910%"), Asset.state == "Sim State").delete(
            synchronize_session=False)


if __name__ == "__main__":
    main()
