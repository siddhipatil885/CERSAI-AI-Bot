"""Selector check against the live portal: open the search page, fill the form, save the
CAPTCHA image and a screenshot, then stop. Nothing is submitted, no fee is involved, and
no database is needed.

    python -m worker.dryrun asset '{"assetCategory":"Immovable","assetType":"Residential",
        "SurveyNumber":"12","immovableAssetAddressstate":"Goa",
        "immovableAssetAddressdistrictName":"North Goa","immovableAssetAddresscitytown":"Panaji",
        "immovableAssetAddresspincode":"403001"}'
"""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from app import portal_fields
from app.config import get_settings
from worker.browser import PortalBrowser, launch


def main() -> None:
    category, params = sys.argv[1], json.loads(sys.argv[2])
    if errors := portal_fields.validate(category, params):
        sys.exit(f"Invalid params: {errors}")
    settings = get_settings()
    out = Path("storage/dryrun")
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = launch(pw, settings)
        pb = PortalBrowser(browser.new_page(viewport={"width": 1366, "height": 900}), settings)
        pb.open(portal_fields.PAGES[category])
        if category == "search_report":
            # Either/or: the portal disables one box once the other is filled.
            key = "SearchReferenceNumber" if params.get("SearchReferenceNumber") else "transactionId"
            pb.set_value(key, params[key])
        else:
            pb.page.locator("select:visible").first.wait_for()
            pb.fill_form(params)
        pb.save_captcha(str(out / "captcha.png"))
        pb.page.screenshot(path=str(out / "form.png"), full_page=True)
        submit = pb.visible_button(r"^\s*submit\s*$")
        print("Form filled. Submit button found:", submit is not None)
        print("Portal validation messages:", pb.validation_messages() or "none")
        print(f"Saved {out / 'form.png'} and {out / 'captcha.png'}. Nothing was submitted.")
        browser.close()


if __name__ == "__main__":
    main()
