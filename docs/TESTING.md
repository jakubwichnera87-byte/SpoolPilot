# How to verify SpoolPilot 20

[Polski](TESTING_PL.md) · [Home](../README.md) · [Manual](DOCUMENTATION_EN.md) · [Comparison](COMPARISON.md) · [GitHub Actions](https://github.com/jakubwichnera87-byte/SpoolPilot/actions)

## Stable 20.0.8

Sync a running job, disconnect the PC and simulate a completed cloud task. After two refreshes and a relaunch, check one entry, one stock change and no charge for a conflicting material.

`ui/src/standalone/__tests__/cloudSync.test.ts`

## Stable 20.0.7

After the server reads a 3MF, stop it, remove the file from the simulator and restart against the same database. Check one debit on FINISH. IDLE without completion evidence requires review. Test resubmission, weighing and history-only adjustments.

`tests/test_offline_print_recovery.py`

## Stable 20.0.6

Simulate rejected login, network failure, a missing file and a layer mismatch. Provide a valid 3MF while printing and check plan recovery with no premature deduction. Verify material conflicts, dual task identifiers and local MCP restrictions.

`tests/test_desktop_helpers.py` · `tests/test_live_resume.py`

## Stable 20.0.5

Restart with an open job, one feed and no FTPS. Confirm that the same job resumes, a matching Cloud plan updates the dashboard and repeated completion reports produce just one deduction. Repeat with no plan and check that time alone yields no estimate.

`tests/test_live_resume.py` · `tests/test_golden_fixtures_parity.py`

## Stable 20.0.4

- SpoolPilot checks the material before charging a reel. If a PETG job points to a slot assigned to PLA, usage stays available for review. History flags conflicting materials. This update leaves previous records and weigh-ins intact.
- Late Bambu Cloud reports check when the reel was assigned. Corrections after swapping two reels calculate each reel’s net usage separately and respect later weigh-ins.
- Android Stable detects an installed TEST app and shows transfer instructions in Settings, including a backup picker in standalone mode.

[GitHub Actions](https://github.com/jakubwichnera87-byte/SpoolPilot/actions)

## Stable 20.0.3

[Release and full results](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/v20.0.3) · [App tests](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/runs/49926967120) · [Windows and Android emulator](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/runs/49926874804) · [Package builds](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/runs/49926969748)

In 360 trials with A1, A1 mini and P1S profiles, we measured the time until a fresh temperature appeared on the dashboard. The server from the Raspberry Pi archive, browser and printer simulator ran on the same computer. The table shows the time within which 95% of readings arrived in each scenario.

| After saving a profile | After a dropped connection | After two replies without temperature data |
| --- | --- | --- |
| 176 ms | 338 ms | 1,796 ms |

After publication, we verified the SHA-256 checksums of the downloads. We used the public release metadata to test update detection in the Windows updater code and the web interface extracted from the Android APK. Both detected the update from 9.5.8 and reported 20.0.3 as up to date.

Four test groups and one A1 mini simulation failed when the host ran out of threads. After we reduced the number of concurrent browser sessions, each group passed twice and the simulation passed on retry. The cause of each individual failure remains uncertain. We excluded two interrupted simulations. Connection times on physical printers still need separate measurements.

## Earlier tests in the 20.0 series

The following observations come from development builds in the 20.0 series. They describe the test environment. Network speed, firmware, access rights and background restrictions can change results on a real device.

| Check | Observed result and scope |
| --- | --- |
| [Windows and Android native run](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/runs/49875892104) | A simulated printer reported 34% on the dashboard in 359 ms in Windows WebView2 and 1,271 ms in an Android API 34 emulator. After a socket drop, the next progress value appeared in 484 and 1,009 ms respectively. These are individual samples. |
| LAN recovery | A1, A1 Mini and P1S profiles with delayed reports, MQTT acknowledgements, network interruption, resume, server restart and repeated finish messages. Check that the job appears once and both reels keep the correct final weights. |
| Data upgrade | Databases created using 9.5.8 and TEST 10.0.5. Each had 800 active and 200 archived reels plus 2,000 jobs. Two starts preserved the records, assignment, zero prices and non-ASCII names. SQLite integrity checks passed. |
| Backups during disconnection | [Restore tests](../tests/test_restore_preview.py) cover a lost connection, switching profiles, server restart and the final debit. The preview remains available. The server blocks database replacement while the job is pending. |
| Changing a reel during a print | The [simulator test](../tests/test_active_feed.py) replaces a reel in an inactive slot, restarts the server and retries the same change from the phone. We check each of the three debits, their total and the number of history records. |
| Weighing and delayed sync | The [two-reel test](../tests/test_weighed_history.py) shares its [inputs](../tests/fixtures/cloud_tasks_grams.json) with Android. It checks time zone offsets, corrections after weighing and restoring desktop or phone backups. |
| Labels | Rendered 100 A4 labels and 100 roll labels as PDF, then decoded the rasters at 150, 203 and 300 dpi. All 600 codes matched. Results on paper depend on print scale, contrast and focus. |
| G-code | Checked 172 preview cases across nine profiles and two interface languages with synthetic files. Inspect modified files in a slicer before printing. |
| Server | Tested the packaged backend in ARM64 emulation and against local test clients. Physical Pi storage, Wi-Fi and power loss need separate checks. |

The tests use synthetic jobs and a local printer emulator. Live Bambu Cloud account verification, a specific printer, an actual AMS swap, a physical print and a scale measurement require the equipment and account involved.

## Reproduce the software checks

Use a fresh Git checkout on Linux with Python 3.12, Node.js 22, npm, Java 21 and space for Chromium. Run from the repository root. Installing browser dependencies may require administrator access. Use a disposable user profile with no private printer or slicer data.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-pi.txt pytest pytest-asyncio playwright
python -m playwright install --with-deps chromium
(cd ui && npm ci && npm run typecheck && npm run lint && npm test && npm run build:all)
python -m pytest tests/ -q
python scripts/check_api_coverage.py
```

The [HTTP audit](../scripts/check_api_coverage.py) reruns pytest in a temporary copy of Git-tracked files and the PC build. Stage new test files before running it. The observer records only method, route template and response status. Every documented HTTP operation under `/api/` must return a 2xx at least once. Any observed 5xx fails the check. This measures operation coverage. WebSockets, native actions and the correctness of response contents need separate assertions. The review of 20.0 covered 181 such operations.

### Recheck a specific workflow

```bash
python -m pytest -q tests/test_link_v106.py tests/test_diagnostics20.py tests/test_lan_only_emulator_e2e.py
python -m pytest -q tests/test_spool_split.py tests/test_golden_fixtures_parity.py tests/test_history_range.py
python -m pytest -q tests/test_offline_sync_replay.py tests/test_restore_ui.py tests/test_android_sync_center.py
python -m pytest -q tests/test_labels20.py tests/test_stock_v106.py tests/test_weigh_series.py
```

For the desktop smoke test use the [desktop dependencies](../requirements.txt) with `python desktop_app.py --smoke-test` in a clean data directory. With the Android SDK and build tools configured, `python scripts/build_apk_linux.py --output /tmp/spoolpilot-test.apk` produces a local test build. Keep your stable installation and its data intact. The [native workflow](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/workflows/e2e-native.yml) drives a Windows executable and Android WebView with debugging enabled for CI. The [release workflow](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/workflows/stable-release.yml) verifies a separate production APK against the stable signing certificate.

## Hardware acceptance checklist

1. **Before connecting** · Complete any active print and back up your data. Record the printer, firmware, AMS configuration, platform and network. Select one installation to account for the print.
2. **First report** · Save the profile. Time the first changing reading, such as a new bed temperature. Compare with the printer display. Record the median and maximum of five starts including any failures. A login response alone is insufficient.
3. **Recovery** · With the printer idle, temporarily disconnect only the monitoring device. Confirm that the last reading ages, then that new readings resume on reconnection. Repeat after returning the phone from the background.
4. **Inventory** · Weigh a reel and record its tare. Print a sample QR at actual size, scan it and check the reel and shelf. Select grams, then metres, and verify that the reserved quantity is excluded.
5. **Accounting** · On a supervised job, note the spool and slot changes. Compare the final record with physical weights. Check the effect of purge and startup. Restart the monitor and confirm that the same print is not charged twice.
6. **Recovery copy** · Restore a backup only to a separate test installation. Compare active and archived reels, assignments, last print and service entries. Keep the original until the match is confirmed.

Report failures with expected and observed results. Remove pairing codes, serials and private data first. See the [security policy](../SECURITY.md).
