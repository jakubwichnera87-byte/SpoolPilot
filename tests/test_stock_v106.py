"""A length from the slicer must fit a single roll with the requested reserve."""
import csv
import io
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("language", "width"), [("pl", 320), ("en", 1024)])
def test_compare_length_on_device_and_export(language, width):
    pw = pytest.importorskip("playwright.sync_api")
    bundle = json.loads((ROOT / "tests/fixtures/restock.json").read_text())
    bundle["settings"]["language"] = language
    bundle["spools"] = [
        {**bundle["spools"][0], "id": i, "weight_used": 0, "diameter_mm": d, "density_g_cm3": 1.24,
         "label_weight": 1000, "remaining_g": 1000, "notes": "private"}
        for i, d in enumerate((1.75, 2.85), start=1)
    ]
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 720}, offline=True)
        page.set_default_timeout(6000)
        page.add_init_script('localStorage.spoolpilot_v10_snapshot = JSON.stringify(' + json.dumps(bundle) + ')')
        page.add_init_script('window.NativeBridge = {saveExportViaSafPicker: (n,m,text) => {window.saved=text}}')
        page.goto((ROOT / "android/assets/www/index.html").as_uri())
        tid = page.get_by_test_id
        tid(("mob-" if width < 768 else "") + "nav-spools").click()
        tid("inv-options").click()
        tid("inv-unit").select_option("m")
        tid("inv-min").fill("100,00")
        tid("inv-reserve").fill("100")
        assert "3×" in tid("roll-fit").first.inner_text()
        assert "1×" in tid("roll-fit").last.inner_text()
        assert "335.28" in tid("roll-metres").first.inner_text().replace(",", ".")
        tid("inv-reserve").fill("701.74")
        assert tid("roll-fit").count() == 1
        tid("csv-inventory").click()
        exported = page.evaluate("window.saved")
        assert "private" not in exported
        rows = list(csv.reader(io.StringIO(exported), delimiter=";" if language == "pl" else ","))
        assert len(rows) == 2 and rows[1][-1].replace(",", ".") == "335.28"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        tid("inv-reserve").fill("701,75")
        assert not tid("inventory-roll").count()
        tid("inv-reserve").fill("-1")
        assert tid("inv-reserve").get_attribute("aria-invalid") == "true"
        assert tid("csv-inventory").is_disabled()
        tid("inv-reset").click()
        assert tid("inventory-roll").count() == 2
        assert tid("inv-unit").input_value() == "g"
        assert not tid("roll-fit").count()
        example = bundle["diameter_example"]
        tid("roll-edit").first.click()
        assert float(tid("roll-diameter").input_value()) == 1.75
        for field, invalid in [("roll-diameter", "3.51"), ("roll-density", "0.5")]:
            tid(field).fill(invalid)
            assert not tid(field).evaluate("e => e.checkValidity()")
        tid("roll-diameter").fill(str(example["diameter_mm"]))
        tid("roll-density").fill(str(example["density_g_cm3"]))
        tid("roll-save").click()
        tid("roll-save").wait_for(state="detached")
        assert str(example["metres"]) in tid("roll-metres").first.inner_text().replace(",", ".")
        tid("roll-edit").first.click()
        assert float(tid("roll-diameter").input_value()) == example["diameter_mm"]
        browser.close()
