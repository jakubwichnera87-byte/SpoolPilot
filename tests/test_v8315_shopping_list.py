"""v8.3.15: refill flag on spools and the filament shopping list."""

from __future__ import annotations


def _client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from backend import main as main_mod

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BAMBUSPOOL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    main_mod.DEFAULT_BAMBUDDY_DATA_DIR = tmp_path / "_no_bambuddy"
    monkeypatch.setattr(main_mod, "_trigger_studio_filament_autosync", lambda: None)
    return TestClient(main_mod.app), main_mod


def test_refill_flag_round_trip(tmp_path, monkeypatch) -> None:
    client, _ = _client(tmp_path, monkeypatch)
    with client:
        r = client.post("/api/spools", json={"material": "PLA", "subtype": "Basic", "color_name": "Black", "is_refill": True})
        sp = r.json()
        assert sp["is_refill"] is True
        r2 = client.patch(f"/api/spools/{sp['id']}", json={"is_refill": False})
        assert r2.json()["is_refill"] is False
        r3 = client.patch(f"/api/spools/{sp['id']}", json={"notes": "x"})  # untouched flag stays
        assert r3.json()["is_refill"] is False


def test_shopping_list_flow(tmp_path, monkeypatch) -> None:
    client, _ = _client(tmp_path, monkeypatch)
    with client:
        low = client.post(
            "/api/spools",
            json={"material": "PETG", "subtype": "Basic", "color_name": "Black", "remaining_grams": 120, "color_hex": "#000000"},
        ).json()
        client.post("/api/spools", json={"material": "PLA", "subtype": "Matte", "color_name": "Ash Gray", "remaining_grams": 900})
        lst = client.get("/api/shopping-list").json()
        assert [s["color_name"] for s in lst["suggestions"]] == ["Black"]  # only the one running low

        a = client.post(
            "/api/shopping-list",
            json={"material": "PETG", "subtype": "Basic", "color_name": "Black", "color_hex": "#000000", "source_spool_id": low["id"]},
        ).json()
        b = client.post("/api/shopping-list", json={"material": "PETG", "subtype": "Basic", "color_name": "Black", "qty": 2}).json()
        assert a["id"] == b["id"] and b["qty"] == 3  # same filament + same type -> count goes up
        refill = client.post("/api/shopping-list", json={"material": "PETG", "subtype": "Basic", "color_name": "Black", "is_refill": True}).json()
        # v8.3.35: same filament merges into one line tracking exact refill_qty vs spool_qty split
        assert refill["id"] == a["id"] and refill["qty"] == 4 and refill["refill_qty"] == 1 and refill["spool_qty"] == 3
        other = client.post("/api/shopping-list", json={"material": "PLA", "subtype": "Matte", "color_name": "Ash Gray", "is_refill": True}).json()
        assert other["id"] != a["id"]
        lst = client.get("/api/shopping-list").json()
        assert lst["suggestions"] == []  # already on the list
        assert "bambulab.com" in a["store_url"]

        p = client.patch(f"/api/shopping-list/{a['id']}", json={"qty": 2, "is_refill": True}).json()
        assert p["qty"] == 2 and p["is_refill"] is True
        assert client.patch(f"/api/shopping-list/{a['id']}", json={"qty": 0}).status_code == 422

        before = len([s for s in client.get("/api/spools").json() if not s["archived"]])
        st = client.post(f"/api/shopping-list/{a['id']}/to-stock").json()
        assert len(st["spool_ids"]) == 2
        spools = client.get("/api/spools").json()
        assert len([s for s in spools if not s["archived"]]) == before + 2
        new = [s for s in spools if s["id"] in st["spool_ids"]]
        assert all(s["is_refill"] and s["remaining_g"] == 1000 and s["color_name"] == "Black" for s in new)
        assert all(i["id"] != a["id"] for i in client.get("/api/shopping-list").json()["items"])
        assert client.delete(f"/api/shopping-list/{other['id']}").json()["ok"]


def test_catalog_has_petg_basic(tmp_path, monkeypatch) -> None:
    client, _ = _client(tmp_path, monkeypatch)
    with client:
        cols = client.get("/api/catalogs").json()["colors"]
        names = {c["color_name"] for c in cols if c["manufacturer"] == "Bambu Lab" and c["material"] == "PETG Basic"}
        assert {"Black", "White", "Gray", "Reflex Blue"} <= names
        # no duplicates after a second start-up
        from backend.db import init_db

        client.portal.call(init_db)
        cols2 = client.get("/api/catalogs").json()["colors"]
        assert len(cols2) == len(cols)
