"""Real Native Runtime CDP E2E Verifier for SpoolPilot v10.0.

Connects directly to an existing Chromium DevTools Protocol endpoint exposed by:
  - Real Windows SpoolPilot.exe WebView2 (`--platform windows --cdp-url http://127.0.0.1:9222`)
  - Real Android Emulator WebView (`--platform android --cdp-url http://127.0.0.1:9223`)

Captures CDP screenshots into `--artifacts-dir`, asserts zero JS exceptions / console errors /
HTTP >= 400 errors / horizontal overflow, and on Android also verifies the real Java NativeBridge
and hardware Back button (`adb shell input keyevent 4`).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import websockets


def _discover_page_ws(cdp_url: str, timeout_s: float = 45.0) -> str:
    base = cdp_url.rstrip("/")
    deadline = time.time() + timeout_s
    last_err = ""
    while time.time() < deadline:
        for path in ("/json/list", "/json"):
            try:
                with urlopen(f"{base}{path}", timeout=2.0) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                if isinstance(targets, list):
                    # Prefer page target pointing at SpoolPilot or file:///android_asset
                    candidates = [t for t in targets if isinstance(t, dict) and t.get("webSocketDebuggerUrl")]
                    for t in candidates:
                        url = str(t.get("url") or "")
                        ttype = str(t.get("type") or "")
                        if ttype == "page" and ("127.0.0.1" in url or "localhost" in url or "android_asset" in url or "index.html" in url):
                            print(f"[CDP] Attached to target: type={ttype} url={url}")
                            return str(t["webSocketDebuggerUrl"])
                    for t in candidates:
                        if t.get("type") == "page":
                            print(f"[CDP] Attached to fallback page target: url={t.get('url')}")
                            return str(t["webSocketDebuggerUrl"])
            except Exception as exc:
                last_err = str(exc)
        time.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for CDP page target at {base} (last_err={last_err})")


class NativeCdpSession:
    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self.ws: Any = None
        self._id = 0
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._reader_task: asyncio.Task[Any] | None = None
        self.console_errors: list[str] = []
        self.extension_errors: list[str] = []
        self.page_errors: list[str] = []
        self.http_errors: list[str] = []

    async def __aenter__(self) -> "NativeCdpSession":
        self.ws = await websockets.connect(self.ws_url, max_size=32 * 1024 * 1024)
        self._reader_task = asyncio.create_task(self._reader())
        await self.send("Runtime.enable")
        await self.send("Page.enable")
        await self.send("Log.enable")
        await self.send("Network.enable")
        return self

    async def __aexit__(self, *_args: Any) -> None:
        if self._reader_task:
            self._reader_task.cancel()
        if self.ws:
            await self.ws.close()

    async def _reader(self) -> None:
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                if "id" in msg:
                    fut = self._pending.pop(int(msg["id"]), None)
                    if fut and not fut.done():
                        fut.set_result(msg)
                    continue
                method = msg.get("method")
                params = msg.get("params") or {}
                if method == "Runtime.exceptionThrown":
                    det = params.get("exceptionDetails") or {}
                    txt = det.get("text") or ""
                    exc = (det.get("exception") or {}).get("description") or ""
                    self.page_errors.append(f"{txt}: {exc}".strip(": "))
                elif method == "Runtime.consoleAPICalled":
                    if params.get("type") == "error":
                        args = [str(a.get("value", a.get("description", ""))) for a in (params.get("args") or [])]
                        frames = (params.get("stackTrace") or {}).get("callFrames") or []
                        source = str(frames[0].get("url") or "") if frames else ""
                        # Managed Chromium may inject extensions into otherwise isolated test profiles.
                        # Keep their diagnostics separate only when CDP confirms the caller's origin.
                        if source.startswith("chrome-extension://"):
                            self.extension_errors.append(" ".join(args))
                        else:
                            self.console_errors.append(" ".join(args))
                elif method == "Network.responseReceived":
                    resp = params.get("response") or {}
                    status = int(resp.get("status") or 0)
                    url = str(resp.get("url") or "")
                    if status >= 400 and "/api/" in url:
                        self.http_errors.append(f"{status} {url}")
        except asyncio.CancelledError:
            pass

    async def send(self, method: str, params: dict[str, Any] | None = None, timeout: float = 15.0) -> dict[str, Any]:
        self._id += 1
        mid = self._id
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        res = await asyncio.wait_for(fut, timeout=timeout)
        if "error" in res:
            raise RuntimeError(f"CDP {method} error: {res['error']}")
        return res.get("result") or {}

    async def eval_js(self, expr: str) -> Any:
        res = await self.send(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": True},
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return (res.get("result") or {}).get("value")

    async def wait_for(self, predicate_js: str, timeout: float = 20.0) -> None:
        deadline = time.time() + timeout
        last_val = None
        while time.time() < deadline:
            try:
                last_val = await self.eval_js(f"Boolean({predicate_js})")
                if last_val:
                    return
            except Exception:
                pass
            await asyncio.sleep(0.15)
        raise TimeoutError(f"Timed out after {timeout}s waiting for {predicate_js!r} (last={last_val!r})")

    async def screenshot(self, out_path: Path) -> None:
        try:
            res = await self.send("Page.captureScreenshot", {"format": "png"}, timeout=10.0)
            b64 = res.get("data") or ""
            if b64:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(base64.b64decode(b64))
                print(f"[CDP] Saved screenshot: {out_path}")
        except Exception as exc:
            print(f"[CDP] Warning: screenshot failed ({exc})")


async def run_windows_webview2_e2e(session: NativeCdpSession, artifacts_dir: Path) -> None:
    print("[E2E-WIN] Waiting for Dashboard screen inside real WebView2...")
    await session.wait_for("document.querySelector('[data-testid=\"screen-dashboard\"]')", timeout=30.0)
    await session.screenshot(artifacts_dir / "win_01_dashboard.png")

    # 1. Spools tab + Add Spool modal + subtabs
    await session.eval_js("document.querySelector('[data-testid=\"nav-spools\"]').click()")
    await session.wait_for("document.querySelector('[data-testid=\"screen-spools\"]')")
    await session.eval_js("document.querySelector('[data-testid=\"btn-add-spool\"]').click()")
    await session.wait_for("document.querySelector('[role=\"dialog\"]')")
    await session.eval_js("document.querySelector('[role=\"dialog\"] button[type=\"submit\"]').click()")
    await asyncio.sleep(0.5)
    await session.eval_js("document.querySelector('[data-testid=\"spools-sub-drying\"]').click()")
    await session.eval_js("document.querySelector('[data-testid=\"spools-sub-shopping\"]').click()")
    await session.eval_js("document.querySelector('[data-testid=\"spools-sub-inventory\"]').click()")
    await session.screenshot(artifacts_dir / "win_02_spools.png")

    # 2. History tab (Analytics Waste + 14d Daily + Service PEI Reset + Prints)
    await session.eval_js("document.querySelector('[data-testid=\"nav-history\"]').click()")
    await session.wait_for("document.querySelector('[data-testid=\"screen-history\"]')")
    await session.eval_js("document.querySelector('[data-testid=\"history-sub-analytics\"]').click()")
    await session.wait_for("document.querySelector('[data-testid=\"analytics-waste-strip\"]')", timeout=8.0)
    await session.wait_for("document.querySelector('[data-testid=\"analytics-daily-14d\"]')", timeout=8.0)
    await session.eval_js("document.querySelector('[data-testid=\"history-sub-service\"]').click()")
    await session.wait_for("document.querySelector('[data-testid=\"btn-service-pei-reset\"]')", timeout=8.0)
    await session.eval_js("document.querySelector('[data-testid=\"history-sub-prints\"]').click()")
    await session.screenshot(artifacts_dir / "win_03_history.png")

    # 3. G-code Wizard tab (verify M1006 melodies, .3mf patcher card, Save to Slicer, Templates & RTTTL)
    await session.eval_js("document.querySelector('[data-testid=\"nav-gcode\"]').click()")
    await session.wait_for("document.querySelector('[data-testid=\"screen-gcode\"]')")
    await session.wait_for("document.querySelector('pre') && document.querySelector('pre').innerText.length > 40", timeout=15.0)
    await session.wait_for("document.querySelectorAll('[data-testid=\"select-start-melody\"] option').length >= 5", timeout=10.0)
    assert await session.eval_js("!!document.querySelector('[data-testid=\"gcode-patch-file-card\"]')"), "Missing .3mf patcher card!"
    assert await session.eval_js("!!document.querySelector('[data-testid=\"btn-gcode-save-slicer\"]')"), "Missing Save to Slicer button!"
    assert await session.eval_js("!!document.querySelector('[data-testid=\"gcode-template-name-input\"]')"), "Missing Wizard Templates input!"
    await session.eval_js("document.querySelector('[data-testid=\"btn-gcode-parse-rtttl\"]').click()")
    await session.wait_for("document.querySelector('[data-testid=\"gcode-rtttl-result\"]') && document.querySelector('[data-testid=\"gcode-rtttl-result\"]').innerText.includes('M1006')", timeout=10.0)
    await session.screenshot(artifacts_dir / "win_04_gcode.png")

    # 4. Settings tab + Add/Bind Printer Modal + Quiet Hours + Repair modal + Debug Logs modal + Language EN->PL->EN
    await session.eval_js("document.querySelector('[data-testid=\"nav-settings\"]').click()")
    await session.wait_for("document.querySelector('[data-testid=\"screen-settings\"]')")
    await session.eval_js("document.querySelector('[data-testid=\"btn-add-printer\"]').click()")
    await session.wait_for("document.querySelector('[data-testid=\"modal-printer-bind\"]')", timeout=8.0)
    await session.eval_js(
        """(() => {
          const setVal = (sel, val) => {
            const el = document.querySelector(sel);
            if (!el) return;
            const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
            setter.call(el, val);
            el.dispatchEvent(new Event('input', { bubbles: true }));
          };
          setVal('[data-testid="input-printer-name"]', 'WebView2 A1 Mini');
          setVal('[data-testid="input-printer-serial"]', '0309WV200001234');
        })()"""
    )
    await session.eval_js("document.querySelector('[data-testid=\"btn-save-printer\"]').click()")
    await session.wait_for("!document.querySelector('[data-testid=\"modal-printer-bind\"]')", timeout=10.0)
    await session.wait_for("document.querySelector('main').innerText.includes('WebView2 A1 Mini')", timeout=10.0)

    assert await session.eval_js("!!document.querySelector('[data-testid=\"chk-quiet-hours\"]')"), "Missing Quiet Hours toggle!"
    assert await session.eval_js("!!document.querySelector('[data-testid=\"btn-pei-wash-reset\"]')"), "Missing PEI Wash Reset button!"

    await session.eval_js("document.querySelector('[data-testid=\"btn-connection-diagnostic\"]').click()")
    await session.wait_for("document.querySelector('[data-testid=\"modal-connection-diagnostic\"]')", timeout=8.0)
    await session.wait_for("document.querySelector('[data-testid=\"diag-step-printer_config\"]')", timeout=10.0)
    await session.eval_js("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
    await session.wait_for("!document.querySelector('[role=\"dialog\"]')", timeout=8.0)

    await session.eval_js("document.querySelector('[data-testid=\"btn-repair-accounting\"]').click()")
    await session.wait_for("document.querySelector('[role=\"dialog\"]')")
    await session.eval_js("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
    await session.wait_for("!document.querySelector('[role=\"dialog\"]')")
    await session.eval_js("document.querySelector('[data-testid=\"btn-view-debug-logs\"]').click()")
    await session.wait_for("document.querySelector('[role=\"dialog\"]')")
    assert await session.eval_js("!!document.querySelector('[data-testid=\"btn-download-support-package\"]')"), "Missing Support Package ZIP button!"
    await session.eval_js("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
    await session.wait_for("!document.querySelector('[role=\"dialog\"]')")
    await session.screenshot(artifacts_dir / "win_05_settings.png")

    overflow = await session.eval_js("document.documentElement.scrollWidth > window.innerWidth + 2")
    assert not overflow, "Windows WebView2 horizontal overflow detected!"
    assert not session.page_errors, f"Windows WebView2 JS exceptions: {session.page_errors}"
    assert not session.console_errors, f"Windows WebView2 console errors: {session.console_errors}"
    assert not session.http_errors, f"Windows WebView2 backend HTTP errors: {session.http_errors}"
    print("[E2E-WIN] 100% PASSED: Real Windows SpoolPilot.exe WebView2 verified!")


async def run_android_emulator_e2e(session: NativeCdpSession, artifacts_dir: Path, adb_back_test: bool) -> None:
    print("[E2E-AND] Waiting for Dashboard screen inside real Android WebView...")
    await session.wait_for("document.querySelector('[data-testid=\"screen-dashboard\"]')", timeout=35.0)
    await session.screenshot(artifacts_dir / "and_01_dashboard.png")

    # Verify real Java NativeBridge object & synchronous window.* callbacks
    bridge_check = await session.eval_js(
        """(() => ({
          hasNativeBridge: typeof window.NativeBridge === 'object' && window.NativeBridge !== null,
          hasHttpCb: typeof window.__onNativeHttpAsync === 'function',
          hasMqttCb: typeof window.onNativeMqttMessage === 'function',
          hasMobTab: typeof window.mobTab === 'function',
          hasBack: typeof window.handleAndroidBack === 'function',
          hasFlush: typeof window.flushPersistNow === 'function',
          proto: window.location.protocol
        }))()"""
    )
    print(f"[E2E-AND] NativeBridge & callbacks: {bridge_check}")
    assert bridge_check["hasNativeBridge"], "Real Java NativeBridge is missing!"
    assert bridge_check["hasHttpCb"] and bridge_check["hasMqttCb"] and bridge_check["hasMobTab"] and bridge_check["hasBack"]
    assert bridge_check["proto"] == "file:", f"Expected file: protocol in Android WebView, got {bridge_check['proto']}"

    # Push live MQTT payload through real onNativeMqttMessage callback (RUNNING -> FINISH triggers native notification)
    await session.eval_js(
        """(() => {
          window.onNativeMqttStatus(true, "connected");
          window.onNativeMqttMessage("device/EMU01/report", JSON.stringify({
            print: {
              gcode_state: "RUNNING",
              mc_percent: 37,
              layer_num: 40,
              total_layer_num: 110,
              mc_remaining_time: 52,
              nozzle_temper: 220,
              bed_temper: 65,
              subtask_name: "Emulator_Real_WebView_Job"
            }
          }));
        })()"""
    )
    await session.wait_for("document.querySelector('main').innerText.includes('Emulator_Real_WebView_Job')", timeout=8.0)

    # Trigger RUNNING -> FINISH transition through real Java NativeBridge.notifyUser & clearFinishedPrintState
    await session.eval_js(
        """(() => {
          window.onNativeMqttMessage("device/EMU01/report", JSON.stringify({
            print: {
              gcode_state: "FINISH",
              mc_percent: 100,
              layer_num: 110,
              total_layer_num: 110,
              mc_remaining_time: 0,
              nozzle_temper: 45,
              bed_temper: 35,
              subtask_name: "Emulator_Real_WebView_Job"
            }
          }));
        })()"""
    )
    await asyncio.sleep(0.3)

    # Navigate all 5 bottom nav tabs & verify History Analytics, offline G-code card, Printer Binding Modal, Repair, Debug Logs & Android Native Tools
    for tab in ("spools", "history", "gcode", "settings"):
        await session.eval_js(f"document.querySelector('[data-testid=\"mob-nav-{tab}\"]').click()")
        await asyncio.sleep(0.25)
        if tab == "history":
            await session.wait_for("document.querySelector('[data-testid=\"screen-history\"]')", timeout=8.0)
            await session.eval_js("document.querySelector('[data-testid=\"history-sub-analytics\"]').click()")
            await session.wait_for("document.querySelector('[data-testid=\"analytics-waste-strip\"]')", timeout=8.0)
            await session.wait_for("document.querySelector('[data-testid=\"analytics-daily-14d\"]')", timeout=8.0)
        elif tab == "gcode":
            await session.wait_for("document.querySelector('[data-testid=\"gcode-offline-card\"]')", timeout=8.0)
            await session.screenshot(artifacts_dir / "and_02_gcode_offline.png")
        elif tab == "settings":
            await session.wait_for("document.querySelector('[data-testid=\"screen-settings\"]')", timeout=8.0)
            assert await session.eval_js("!!document.querySelector('[data-testid=\"android-native-tools\"]')"), "Missing Android native tools panel!"
            # Test Add/Bind Printer Modal on Offline Android Standalone
            await session.eval_js("document.querySelector('[data-testid=\"btn-add-printer\"]').click()")
            await session.wait_for("document.querySelector('[data-testid=\"modal-printer-bind\"]')", timeout=8.0)
            await session.eval_js(
                """(() => {
                  const setVal = (sel, val) => {
                    const el = document.querySelector(sel);
                    if (!el) return;
                    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
                    setter.call(el, val);
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                  };
                  setVal('[data-testid="input-printer-name"]', 'Android A1 Mini');
                  setVal('[data-testid="input-printer-serial"]', '0309AND00001234');
                })()"""
            )
            await session.eval_js("document.querySelector('[data-testid=\"btn-save-printer\"]').click()")
            await session.wait_for("!document.querySelector('[data-testid=\"modal-printer-bind\"]')", timeout=8.0)
            await session.wait_for("document.querySelector('main').innerText.includes('Android A1 Mini')", timeout=8.0)
            assert await session.eval_js("!!document.querySelector('[data-testid=\"chk-quiet-hours\"]')"), "Missing Quiet Hours toggle on Android!"
            await session.eval_js("document.querySelector('[data-testid=\"btn-connection-diagnostic\"]').click()")
            await session.wait_for("document.querySelector('[data-testid=\"modal-connection-diagnostic\"]')", timeout=8.0)
            await session.wait_for("document.querySelector('[data-testid=\"diag-step-printer_config\"]')", timeout=8.0)
            await session.eval_js("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
            await session.wait_for("!document.querySelector('[role=\"dialog\"]')", timeout=8.0)
            await session.eval_js("document.querySelector('[data-testid=\"btn-android-test-notif\"]').click()")
            await asyncio.sleep(0.2)
            await session.eval_js("document.querySelector('[data-testid=\"btn-android-lockbar-stop\"]').click()")
            await asyncio.sleep(0.2)
            await session.eval_js("document.querySelector('[data-testid=\"btn-repair-accounting\"]').click()")
            await session.wait_for("document.querySelector('[role=\"dialog\"]')", timeout=8.0)
            await session.eval_js("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
            await session.wait_for("!document.querySelector('[role=\"dialog\"]')", timeout=8.0)
            await session.eval_js("document.querySelector('[data-testid=\"btn-view-debug-logs\"]').click()")
            await session.wait_for("document.querySelector('[role=\"dialog\"] pre') && document.querySelector('[role=\"dialog\"] pre').innerText.includes('android_standalone')", timeout=8.0)
            await session.eval_js("document.querySelector('[role=\"dialog\"] button[data-testid=\"modal-close\"]').click()")
            await session.wait_for("!document.querySelector('[role=\"dialog\"]')", timeout=8.0)
            await session.screenshot(artifacts_dir / "and_03_settings.png")

    # Hardware Android Back button test via adb keyevent 4 -> should return from Settings to Dashboard without exiting app!
    if adb_back_test:
        print("[E2E-AND] Pressing Android hardware Back button (input keyevent 4)...")
        subprocess.run(["adb", "shell", "input", "keyevent", "4"], check=True)
        await session.wait_for("document.querySelector('[data-testid=\"screen-dashboard\"]')", timeout=10.0)
        await session.screenshot(artifacts_dir / "and_04_after_back.png")
        print("[E2E-AND] Hardware Back button returned cleanly to Dashboard!")

    overflow = await session.eval_js("document.documentElement.scrollWidth > window.innerWidth + 2")
    assert not overflow, "Android real WebView horizontal overflow detected!"
    assert not session.page_errors, f"Android real WebView JS exceptions: {session.page_errors}"
    assert not session.console_errors, f"Android real WebView console errors: {session.console_errors}"
    print("[E2E-AND] 100% PASSED: Real Android Emulator APK + Java NativeBridge + WebView verified!")


async def verify_android_cold_start(printer: Any, artifacts_dir: Path) -> int:
    """Restart only the CI emulator app. Verify a value the old process has never seen."""
    def adb(*args: str) -> str:
        return subprocess.check_output(["adb", *args], timeout=12, text=True).strip()

    if adb("shell", "getprop", "ro.kernel.qemu") != "1":
        raise RuntimeError("Cold-start test requires the Android emulator")
    adb("shell", "am", "force-stop", "app.bambuspool")
    printer.disconnect_clients()
    printer.state.update(mc_percent=94, layer_num=94, mc_remaining_time=6)
    started = time.monotonic()
    adb("shell", "am", "start", "-n", "app.bambuspool/.MainActivity")
    while time.monotonic() - started < 20:
        pid = adb("shell", "pidof -s app.bambuspool || true")
        endpoint = f"webview_devtools_remote_{pid}"
        if pid.isdigit() and endpoint in adb("shell", "cat", "/proc/net/unix"):
            break
        await asyncio.sleep(.2)
    else:
        raise TimeoutError("Android WebView did not return after stop")
    local_port = adb("forward", "tcp:0", f"localabstract:{endpoint}")
    try:
        url = _discover_page_ws(f"http://127.0.0.1:{local_port}", timeout_s=10)
        async with NativeCdpSession(url) as fresh:
            await fresh.wait_for(
                "document.querySelector('main') && document.querySelector('main').innerText.includes('NativeLanJob') "
                "&& document.querySelector('main').innerText.includes('94%')", timeout=10,
            )
            ms = round(1000 * (time.monotonic() - started))
            print(f"[LAN-android] cold relaunch with saved printer -> 94% in {ms} ms including CDP attach", flush=True)
            assert not fresh.page_errors and not fresh.console_errors, (fresh.page_errors, fresh.console_errors)
            await fresh.screenshot(artifacts_dir / "android_lan_cold.png")
            return ms
    finally:
        adb("forward", "--remove", f"tcp:{local_port}")


async def verify_native_lan(session: NativeCdpSession, artifacts_dir: Path, android: bool, cold_test: bool = False) -> None:
    """Bind the app to a local TLS MQTT simulator, cut the wire and check new on-screen progress."""
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from tests.simulators.bambu_lan_emulator import BambuLanPrinterEmulator

    case = json.loads((root / "tests/fixtures/mqtt_ams_telemetry.json").read_text())["initial_link"]
    printer = BambuLanPrinterEmulator(serial_number=case["serial"], model=case["model"])
    printer.state.update(subtask_name="NativeLanJob", total_layer_num=100)
    printer.simulate_print_progress(percent=case["first"], layer=34, remaining_min=66)
    # Android Emulator maps 10.0.2.2 to the host loopback. Keep the printer's
    # simulated Wi-Fi link independent of the ADB tunnel used for WebView CDP.
    endpoint = f"10.0.2.2:{printer.mqtt_port}" if android else printer.ip_with_mqtt_port
    platform = "android" if android else "windows"
    nav = "mob-nav-" if android else "nav-"
    measurements = {}

    async def click(tid):
        target = f"document.querySelector('[data-testid=\"{tid}\"]')"
        await session.wait_for(target, timeout=8)
        await session.eval_js(target + ".click()")

    async def expect_progress(phase, start):
        pct = str(case[phase]) + "%"
        await session.wait_for(
            "document.querySelector('main').innerText.includes('NativeLanJob') && "
            f"document.querySelector('main').innerText.includes('{pct}')",
            timeout=18.0 if phase == "silent" else 10.0,
        )
        measurements[phase] = round(1000 * (time.monotonic() - start))
        print(f"[LAN-{platform}] {phase} -> {pct} on dashboard in {measurements[phase]} ms", flush=True)

    printer.start()
    try:
        await click(nav + "settings")
        await click("btn-add-printer")
        await session.wait_for("document.querySelector('[data-testid=\"input-printer-ip\"]')")
        fields = {"name": case["name"], "serial": printer.serial_number, "ip": endpoint,
                  "access-code": printer.access_code}
        await session.eval_js("""((fields) => {
            const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
            for (const [field, value] of Object.entries(fields)) {
                const el = document.querySelector('[data-testid="input-printer-' + field + '"]');
                setter.call(el, value);
                el.dispatchEvent(new Event('input', { bubbles: true }));
            }
        })(""" + json.dumps(fields) + ")")
        start = time.monotonic()
        await click("btn-save-printer")
        await session.wait_for("!document.querySelector('[data-testid=\"modal-printer-bind\"]')", timeout=8)
        await click(nav + "dashboard")
        await expect_progress("first", start)
        # Avoid pausing the mobile compositor between the read and cable cut.
        if not android:
            await session.screenshot(artifacts_dir / f"{platform}_lan_first.png")
        # No JS telemetry injection. Only a fresh subscription can receive this progress update.
        start = time.monotonic()
        printer.disconnect_clients()
        printer.state.update(mc_percent=case["reconnected"], layer_num=57)
        print(f"[LAN-{platform}] dropped first socket, waiting for fresh progress", flush=True)
        await expect_progress("reconnected", start)
        if android:
            subprocess.run(["adb", "shell", "input", "keyevent", "3"], check=True, timeout=10)
            await asyncio.sleep(1.0)
            printer.simulate_print_progress(percent=case["resumed"], layer=72, remaining_min=28)
            start = time.monotonic()
            subprocess.run(["adb", "shell", "am", "start", "-n", "app.bambuspool/.MainActivity"], check=True, timeout=12)
        else:
            start = time.monotonic()
            printer.simulate_print_progress(percent=case["resumed"], layer=72, remaining_min=28)
        await expect_progress("resumed", start)
        assert any(p.get("pushing", {}).get("command") == "pushall" for p in printer.received_commands)
        # A version response and a successful command ACK do not include progress.
        # Only a retried status request may expose the next dashboard value.
        send_full = printer.publish_report
        withheld = []

        def partial_start(extra_print=None):
            if len(withheld) < 2:
                frame = case["version_only" if not withheld else "ack_only"]
                withheld.append(frame)
                printer.publish_frame(frame)
            else:
                send_full(extra_print)

        printer.publish_report = partial_start
        start = time.monotonic()
        printer.disconnect_clients()
        printer.state.update(mc_percent=case["retry"], layer_num=83)
        await expect_progress("retry", start)
        assert len(withheld) == 2
        # Simulate lost Wi-Fi with no socket close or network-change event.
        # Only a new MQTT session can deliver this progress to the dashboard.
        printer.publish_report = send_full
        start = time.monotonic()
        printer.silence_clients()
        printer.state.update(mc_percent=case["silent"], layer_num=89)
        await expect_progress("silent", start)
        assert not session.page_errors and not session.console_errors, (session.page_errors, session.console_errors)
        assert not session.http_errors, session.http_errors
        await session.screenshot(artifacts_dir / f"{platform}_lan_recovered.png")
        if android and cold_test:
            measurements["cold"] = await verify_android_cold_start(printer, artifacts_dir)
        (artifacts_dir / "lan_ms.json").write_text(json.dumps(measurements, indent=2))
    except Exception:
        if android:
            # Preserve the original test exception even if the device lost ADB.
            try:
                details = await asyncio.wait_for(session.eval_js("NativeBridge.getMqttDiagnostic()"), 3)
                print("[LAN-android] Connection diagnostic:", details)
            except Exception:
                print("[LAN-android] Device diagnostics unavailable", flush=True)
        raise
    finally:
        printer.stop()


async def _async_main(args: argparse.Namespace) -> int:
    artifacts_dir = Path(args.artifacts_dir)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    ws_url = _discover_page_ws(args.cdp_url, timeout_s=args.timeout)
    async with NativeCdpSession(ws_url) as session:
        try:
            if args.platform == "windows":
                await run_windows_webview2_e2e(session, artifacts_dir)
            else:
                await run_android_emulator_e2e(session, artifacts_dir, adb_back_test=args.adb_back_test)
            await verify_native_lan(session, artifacts_dir, android=args.platform == "android",
                                    cold_test=args.android_cold_test)
        except Exception:
            await session.screenshot(artifacts_dir / f"{args.platform}_failure.png")
            raise
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Real Native Runtime CDP E2E Verifier (WebView2 + Android Emulator)")
    parser.add_argument("--platform", choices=["windows", "android"], required=True)
    parser.add_argument("--cdp-url", required=True, help="e.g. http://127.0.0.1:9222 or http://127.0.0.1:9223")
    parser.add_argument("--artifacts-dir", default="e2e_artifacts")
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--adb-back-test", action="store_true", help="Test hardware Back key (adb shell input keyevent 4)")
    parser.add_argument("--android-cold-test", action="store_true", help="Restart the isolated Android emulator app")
    args = parser.parse_args()
    return asyncio.run(_async_main(args))


if __name__ == "__main__":
    sys.exit(main())
