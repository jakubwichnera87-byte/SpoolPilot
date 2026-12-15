"""Regression tests for v8.3.42 Mega Toolbox & Deep Stability."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
PL_DIACRITICS_RE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")


def test_printer_hub_non_blocking_finalization_releases_mqtt_lock():
    """Slow print finalization must run outside _mqtt_payload_lock so telemetry never stalls."""
    from backend.printer_hub import PrinterHub

    async def _run():
        hub = PrinterHub.__new__(PrinterHub)
        hub._mqtt_payload_locks = {}
        hub._deferred_finalizations = []
        hub._finalizing_tasks = set()
        hub.state = {"job_settings": {"layer_height": 0.2}, "ams_mapping": [0]}
        hub._ams_mapping_from_command = True
        hub._ams_mapping_mono = 123.0
        hub._active_session = SimpleNamespace(task_id="job-42", subtask_name="benchy.3mf", finalized=False, print_db_id=None)
        hub._seen_packets = []

        finalize_started = asyncio.Event()
        release_finalize = asyncio.Event()
        finalized = []

        async def _noop():
            return None

        async def _fake_finalize_detached(sess, outcome):
            finalize_started.set()
            await release_finalize.wait()
            finalized.append((sess.task_id, outcome))

        async def _fake_handle_locked(payload):
            hub._seen_packets.append(payload.get("seq"))
            if payload.get("trigger_finish"):
                await hub._queue_finalize_print_session("success")

        hub._update_active_session_metrics = _noop
        hub._flush_runtime_seconds = _noop
        hub._finalize_detached_session = _fake_finalize_detached
        hub._handle_mqtt_payload_locked = _fake_handle_locked

        # First payload triggers a slow print finalization
        await hub._handle_mqtt_payload({"seq": 1, "trigger_finish": True})
        await asyncio.wait_for(finalize_started.wait(), timeout=2.0)

        # Lock MUST already be free while finalization is still running!
        assert not hub._mqtt_payload_lock.locked()
        assert hub._active_session is None
        assert "ams_mapping" not in hub.state
        await asyncio.wait_for(hub._handle_mqtt_payload({"seq": 2}), timeout=1.0)
        assert hub._seen_packets == [1, 2]
        assert finalized == []

        # Allow background finalization to complete and await it cleanly
        release_finalize.set()
        await hub.wait_for_finalizations(timeout=3.0)
        assert finalized == [("job-42", "success")]
        assert len(hub._finalizing_tasks) == 0

    asyncio.run(_run())


def test_android_main_activity_guards_child_activities_in_on_user_leave_hint():
    """Launching Camera/Gallery/SAF pickers must set launchingChildActivity so telemetry stays attached."""
    java_src = (ROOT / "android/src/app/bambuspool/MainActivity.java").read_text(encoding="utf-8")
    assert "private volatile boolean launchingChildActivity = false;" in java_src
    assert "private void launchChildForResult(Intent intent, int requestCode)" in java_src
    assert re.search(r"onUserLeaveHint\(\)[\s\S]{0,160}if\s*\(launchingChildActivity\)\s*\{[\s\S]{0,160}return;", java_src)
    assert "launchingChildActivity = false;" in java_src

    # Every startActivityForResult call outside launchChildForResult helper must go through launchChildForResult
    raw_calls = re.findall(r"\bstartActivityForResult\s*\(", java_src)
    assert len(raw_calls) == 1, f"Expected exactly 1 raw startActivityForResult inside helper, found {len(raw_calls)}"
    helper_calls = re.findall(r"\blaunchChildForResult\s*\(", java_src)
    assert len(helper_calls) >= 5, f"Expected >=5 guarded launchChildForResult calls, found {len(helper_calls)}"






