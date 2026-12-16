"""Backup recovery is still guarded if the printer drops off the network."""
import sqlite3

from tests.test_printer_runtime import eventually, machine  # noqa: F401


def test_network_loss_during_job_blocks_database_replacement(machine):
    api, emu, _, server = machine

    def state():
        return api.get("/api/dashboard").raise_for_status().json()["printer"]

    emu.state.update(subtask_id="753308", subtask_name="Resume", total_layer_num=10)
    emu.simulate_print_progress(percent=30, layer=3, remaining_min=2)
    eventually(lambda: state()["gcode_state"] == "RUNNING")
    backup = api.get("/api/backup/download").raise_for_status().content
    bundle = api.get("/api/backup/export-json").raise_for_status().json()
    handler = emu._handle_mqtt_client
    try:
        emu._handle_mqtt_client = lambda sock: sock.close()
        emu.disconnect_clients()
        eventually(lambda: state()["gcode_state"] == "OFFLINE")
        plan = api.post("/api/backup/preview-json", json={"bundle": bundle}).raise_for_status().json()
        assert plan["print_pending"]
        body = {"bundle": bundle, "revision": plan["revision"]}
        assert api.post("/api/backup/apply-json", json=body).status_code == 409
        assert api.post("/api/backup/import-json", json=bundle).status_code == 409
        assert api.post("/api/backups/restore", files={"file": ("snapshot.db", backup)}).status_code == 409
        assert not (server.data_dir / "pre_restore_safety.db").exists()
    finally:
        emu._handle_mqtt_client = handler
    eventually(lambda: state()["gcode_state"] == "RUNNING")
    emu.simulate_print_finish()
    eventually(lambda: state()["gcode_state"] == "FINISH")
    eventually(lambda: not api.post("/api/backup/preview-json", json={"bundle": bundle}).json()["print_pending"])
    with sqlite3.connect(server.db_path) as conn:
        assert conn.execute("SELECT status,active_feed_json FROM prints").fetchall() == [("completed", None)]
