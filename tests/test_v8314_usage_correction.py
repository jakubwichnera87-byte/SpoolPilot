"""v8.3.14: correcting what a finished print used (per spool, delta-based, no double counting)."""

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


def test_cancelled_print_charged_in_full_on_wrong_spool_is_corrected(tmp_path, monkeypatch) -> None:
    client, main_mod = _client(tmp_path, monkeypatch)
    with client:
        ids = []
        for name in ("Black", "Ash Gray"):
            r = client.post(
                "/api/spools",
                json={"brand": "Bambu Lab", "material": "PLA", "color_name": name, "label_weight": 1000, "remaining_grams": 500},
            )
            assert r.status_code in (200, 201), r.text
            ids.append(int(r.json()["id"]))
        black, gray = ids

        async def seed():  # a cancelled print that was charged 39 g on Black + 4.4 g on Gray
            conn = await main_mod.get_db()
            try:
                cur = await conn.execute(
                    "INSERT INTO prints (title, status, filament_grams, grams_deducted, slot_breakdown_json, started_at) "
                    "VALUES ('Counter', 'failed', 43.41, 1, ?, datetime('now'))",
                    (f'[{{"spool_id": {black}, "grams": 39.01, "ams_id": 0, "slot_id": 0}}, {{"spool_id": {gray}, "grams": 4.4, "ams_id": 0, "slot_id": 1}}]',),
                )
                pid = cur.lastrowid
                for sid, g in ((black, 39.01), (gray, 4.4)):
                    await conn.execute("UPDATE spools SET weight_used = weight_used + ? WHERE id = ?", (g, sid))
                    await conn.execute(
                        "INSERT INTO spool_usage_logs (spool_id, print_id, grams_used, cost_pln, status, source, created_at) "
                        "VALUES (?, ?, ?, 0, 'failed', 'lan', datetime('now'))",
                        (sid, pid, g),
                    )
                await conn.commit()
                return pid
            finally:
                await conn.close()

        pid = client.portal.call(seed)
        rem = lambda sid: next(s for s in client.get("/api/spools").json() if s["id"] == sid)["remaining_g"]  # noqa: E731
        b0, g0 = rem(black), rem(gray)

        r = client.post(f"/api/prints/{pid}/correct-usage", json={"entries": [{"spool_id": gray, "grams": 7.1}]})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["print"]["filament_grams"] == 7.1
        near = lambda a, b: abs(a - b) < 0.06  # noqa: E731 - remaining_g is shown with 1 decimal
        assert near(rem(black) - b0, 39.01)  # refunded
        assert near(g0 - rem(gray), 2.7)  # 7.1 - 4.4 more
        # repeating the same correction changes nothing (ledger is the reference)
        client.post(f"/api/prints/{pid}/correct-usage", json={"entries": [{"spool_id": gray, "grams": 7.1}]})
        assert near(rem(black) - b0, 39.01) and near(g0 - rem(gray), 2.7)

        # record-only fix (spools already corrected by hand)
        b1, g1 = rem(black), rem(gray)
        r2 = client.post(f"/api/prints/{pid}/correct-usage", json={"entries": [{"spool_id": gray, "grams": 6.0}], "adjust_spools": False})
        assert r2.json()["print"]["filament_grams"] == 6.0
        assert rem(black) == b1 and rem(gray) == g1
