import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend import db as database

cases = json.loads((Path(__file__).parent / "fixtures/precision_accounting_v2.json").read_text())


@pytest.mark.parametrize("sizes", cases["nozzle_samples"])
@pytest.mark.parametrize("action", ["finish", "weigh"])
def test_profile_isolation(tmp_path, monkeypatch, sizes, action):
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path))
    db = database.get_db_path()
    c = cases["empty_spool"]
    with TestClient(app) as client:
        with sqlite3.connect(db) as con:
            con.execute("""INSERT INTO spools(id,material,rgba,label_weight,weight_used,grams_used_since_last_weigh)
                           VALUES(1,'PLA','008844FF',?,?,?)""", (c["label"], c["used"], c["used"]))
            for i, size in enumerate(sizes, 1):
                parts = [{"spool_id": 1, "nozzle_mm": size, "filament_type": "PLA"}]
                con.execute("""INSERT INTO prints(id,title,status,slot_breakdown_json,grams_deducted)
                            VALUES(?,'job','completed',?,1)""", (i, json.dumps(parts)))
                con.execute("INSERT INTO spool_usage_logs(spool_id,print_id,grams_used) VALUES(1,?,?)",
                            (i, c["used"] / len(sizes)))
        res = client.post("/api/spools/1/" + action, json={"remaining_filament_g": 0} if action == "weigh" else None)
        assert res.is_success, res.text
        result = res.json()["waste_calibration"]
        settings = client.get("/api/dashboard").json()["settings"]
        assert settings["waste_multiplier_pct"] == c["old"]
        profiles = settings["material_waste_factors"]
        if len(sizes) == 1 and sizes[0]:
            key = f"PLA @{sizes[0]}"
            assert list(profiles) == [key]
            assert profiles[key]["waste_pct"] == c["new"]
            assert result["nozzle_mm"] == sizes[0]
            if action == "finish":
                assert client.post("/api/spools/1/undo-finish", json=res.json()["undo_snapshot"]).is_success
                assert not client.get("/api/dashboard").json()["settings"]["material_waste_factors"]
        else:
            assert not profiles and not result["updated"]
            assert result["reason"] == ("unknown_nozzle" if None in sizes else "mixed_nozzles")
