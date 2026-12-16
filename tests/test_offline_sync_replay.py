"""Simulate lost acknowledgements with a real server and independent integer centigram totals.

Set SPOOLPILOT_REPLAY_ROUNDS to a larger number to repeat the soak test locally.
"""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import sqlite3

import httpx

from tests._cdp_browser import IsolatedSpoolPilotServer


def test_parallel_mobile_replay_and_corrected_totals(tmp_path: Path):
    rounds = int(os.environ.get("SPOOLPILOT_REPLAY_ROUNDS", "9"))
    assert rounds > 0
    randomizer = random.Random(233321)
    with (
        IsolatedSpoolPilotServer(tmp_path) as server,
        httpx.Client(base_url=server.base_url, trust_env=False, timeout=22) as api,
        ThreadPoolExecutor(3) as pool,
    ):
        def sync(operations):
            response = api.post("/api/mobile/sync-ops", json={"ops": operations})
            response.raise_for_status()
            return response.json()

        def replay(operations):
            replies = list(pool.map(sync, [operations] * 3))
            assert sum(reply["applied"] for reply in replies) == len(operations), replies
            assert sum(reply["skipped_duplicates"] for reply in replies) == 2 * len(operations), replies
            assert all(reply["id_map"] == replies[0]["id_map"] for reply in replies)
            return replies[0]["id_map"]

        created = replay([
            {
                "kind": "spool_create",
                "op_id": f"mockreel{i}",
                "client_temp_id": -i,
                "spool_data": {"material": "PLA", "brand": "Lab", "color_name": f"QA {i}",
                               "rgba": f"{i * 1920000:06X}FF", "label_weight": 1000},
            }
            for i in range(1, 7)
        ])
        ids = [int(created[str(-i)]) for i in range(1, 7)]
        assert len(set(ids)) == 6
        expected = dict.fromkeys(ids, 0)
        for n in range(1, rounds + 1):
            batch = []
            for i in range(4 if n % 8 == 0 else 1):
                key = randomizer.choice(ids)
                amount = randomizer.randint(1, 435)
                expected[key] += amount
                title = f"Test_{n:04d}_{i:02d}"
                batch.append({
                    "kind": "print_manual", "op_id": f"sp{n}_{i}",
                    "print_data": {"title": title, "spool_id": key, "filament_grams": amount / 100,
                                   "duration_minutes": randomizer.randrange(1, 300)},
                })
            replay(batch)

            # Split the latest record over two reels. A retry must apply only the difference.
            if n % 3 == 0:
                with sqlite3.connect(server.db_path) as db:
                    pid = db.execute("SELECT id FROM prints WHERE title=?", (title,)).fetchone()[0]
                second = randomizer.choice([other for other in ids if other != key])
                delta = randomizer.randint(1, 80)
                correction = {"entries": [{"spool_id": key, "grams": amount / 100},
                                          {"spool_id": second, "grams": delta / 100}]}
                for _ in range(2):
                    api.post(f"/api/prints/{pid}/correct-usage", json=correction).raise_for_status()
                expected[second] += delta
                if n % 6 == 0:
                    api.delete(f"/api/prints/{pid}?restore_grams=true").raise_for_status()
                    expected[key] -= amount
                    expected[second] -= delta
            if n % 25 == 0:
                server.stop()
                server.start(reuse_port=True)
                assert sync(batch)["applied"] == 0
            with sqlite3.connect(server.db_path) as db:
                inventory = db.execute("SELECT id, weight_used FROM spools")
                ledger = db.execute("SELECT spool_id, SUM(grams_used) FROM spool_usage_logs GROUP BY spool_id")
                total = db.execute("SELECT COALESCE(SUM(filament_grams),0) FROM prints").fetchone()[0]
                assert {sid: round(g * 100) for sid, g in inventory} == expected
                logged = {sid: round(g * 100) for sid, g in ledger}
                assert all(logged.get(sid, 0) == value for sid, value in expected.items())
                assert round(total * 100) == sum(expected.values())
