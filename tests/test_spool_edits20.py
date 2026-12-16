"""Keep two edits to different fields, explicitly review conflicts on the same field."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from tests._cdp_browser import IsolatedSpoolPilotServer
from tests.test_v10_mobile_sync_ops_roundtrip import _setup_isolated_db

ROLL = json.loads((Path(__file__).parent / "fixtures/roll_shelf.json").read_text(encoding="utf-8"))


def test_competing_changes_and_weighing(tmp_path, monkeypatch):
    _setup_isolated_db(tmp_path, monkeypatch)
    with TestClient(app) as api:
        original = api.post("/api/spools", json=ROLL).raise_for_status().json()
        uri = f"/api/spools/{original['id']}"
        assert api.patch(uri, json={"notes": "x", "expected_fields": {"other": 1}}).status_code == 422

        def edit(position):
            return api.patch(uri, json={
                "storage_location": f"Shelf {position}", "cost_per_kg": position,
                "expected_fields": {"storage_location": ROLL["storage_location"], "archived": False},
            }).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            codes = list(pool.map(edit, range(1, 5)))
        assert sorted(codes) == [200, 409, 409, 409]
        winner = codes.index(200) + 1
        api.post(uri + "/weigh", json={"gross_weight_g": 500}).raise_for_status()
        saved = api.patch(uri, json={
            "notes": "Sprawdzone", "expected_fields": {"notes": ROLL["notes"]},
        }).raise_for_status().json()
        assert saved["storage_location"] == f"Shelf {winner}" and saved["cost_per_kg"] == winner
        assert saved["notes"] == "Sprawdzone" and saved["remaining_g"] == 500 - ROLL["core_weight"]
        api.post(uri + "/finish").raise_for_status()
        assert api.patch(uri, json={"notes": "Late", "expected_fields": {"archived": False}}).status_code == 409


@pytest.mark.parametrize(("language", "width", "keep"), [("pl", 320, True), ("en", 1120, False)])
def test_two_live_editors_keep_their_input(tmp_path, language, width, keep):
    pw = pytest.importorskip("playwright.sync_api")
    with IsolatedSpoolPilotServer(tmp_path) as server, httpx.Client(base_url=server.base_url, trust_env=False) as api:
        api.patch("/api/settings", json={"language": language}).raise_for_status()
        original = api.post("/api/spools", json={**ROLL, "core_weight": 178.5, "cost_per_kg": 54.99}).json()
        uri = f"/api/spools/{original['id']}"
        with pw.sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            page = browser.new_page(viewport={"width": width, "height": 730})
            page.set_default_timeout(6500)
            tid = page.get_by_test_id
            page.goto(server.base_url)
            tid(("mob-" if width < 768 else "") + "nav-spools").click()
            tid("roll-edit").click()
            tid("roll-notes").fill("Part ")
            # A concurrent write triggers a dashboard refresh while the user is typing.
            api.patch(uri, json={"cost_per_kg": 0, "storage_location": "B-12"}).raise_for_status()
            tid("roll-notes").press_sequentially("one", delay=80)
            assert tid("roll-notes").input_value() == "Part one"
            tid("roll-save").click()
            tid("roll-save").wait_for(state="detached")
            row, = api.get("/api/spools").json()
            assert (row["cost_per_kg"], row["storage_location"], row["notes"]) == (0, "B-12", "Part one")

            tid("roll-edit").click()
            tid("roll-notes").fill("Manually edited")
            api.patch(uri, json={"notes": "From second device", "storage_location": "C-45"}).raise_for_status()
            tid("roll-save").click()
            conflict = tid("edit-conflict")
            conflict.wait_for()
            for value in ("Manually edited", "From second device", "Twój wpis" if language == "pl" else "Your entry"):
                assert value in conflict.inner_text()
            assert tid("roll-save").is_disabled()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            tid("edit-keep" if keep else "edit-load").click()
            expected = "Manually edited" if keep else "From second device"
            assert tid("roll-notes").input_value() == expected
            assert tid("roll-location").input_value() == "C-45"
            # Resolving the conflict only changes the draft, never writes automatically.
            assert api.get("/api/spools").json()[0]["notes"] == "From second device"
            tid("roll-save").click()
            tid("roll-save").wait_for(state="detached")
            row, = api.get("/api/spools").json()
            assert (row["cost_per_kg"], row["storage_location"], row["notes"]) == (0, "C-45", expected)
            browser.close()
