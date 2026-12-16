# SpoolPilot 10.0.5 TEST

[Polska instrukcja instalacji i obsługi GitHub](README_PL.md) · [Raspberry Pi](docs/RASPBERRY_PI_3B.md) · [Releases](https://github.com/jakubwichnera87-byte/SpoolPilot/releases)

This branch combines Windows, Android and Raspberry Pi support for a Bambu Lab workshop. Use the **TEST** pre-release assets from the same commit. Back up your inventory before switching builds. The Android package uses a separate application ID and a test signature. Export data before uninstalling any previous test APK. The Windows portable build stores its data beside the launch scripts. Use manual TEST updates while testing this channel.

## New in this build

The dashboard reconnects after network changes and requests fresh printer data when the first reports are lost. Inventory now includes shelf locations, guided weighing, core calibration and partial deliveries. Filter print history by printer, date and favorites, add notes and export the current selection. The sync center keeps unacknowledged edits on the phone until the shared server supports them.

## Moving to TEST 10.0.5

1. Finish any print and sync outstanding phone edits. Export a JSON backup from Settings and verify you can open it somewhere outside the app. It is unencrypted and may contain account credentials and printer codes. Keep it private.
2. Update the shared server first. Extract Windows into a fresh folder and keep the original data directory. Each TEST APK has a new signing key, so back up before removing the old TEST app. Android removes its local data when you uninstall.
3. In Settings, import your JSON file. For a shared database, **Preview on server** sends the file to your server and runs a trial import. For a phone-only restore, explicitly select standalone mode first. Review the destination, inventory, grams and history before confirming. Equal counts can still mean different records.
4. If the server is already up to date, pair the phone and sync. Restoring a second copy can replace newer changes. See the [TEST release notes](docs/releases/v10.0.5.md) in Polish.

The GitHub update check in Settings looks for TEST pre-releases. Installation remains manual.

## Workflows

- Track active AMS and external rolls, live progress, material warnings and a color-change timeline when a sliced plan is available.
- Inspect per-spool usage, weigh rolls, set tare, track drying and estimate material for repeat prints.
- Link older history without charging stock a second time. Correct actual debits separately and review uncertainty for interrupted layers.
- Preview a local G-code header or 3MF summary on Android. Use the server for full G-code Studio analysis, changes and LAN transfers. Confirm the printer, sliced plate and material mapping before printing.
- Use one Raspberry Pi server for shared storage when the PC is off. Direct Android LAN and cloud modes depend on printer firmware, network access and Android background restrictions. Completion percentage alone cannot determine weight.

## Development

Use Python 3.11+ in a virtual environment and a recent Node.js LTS.

```bash
python -m pip install -r requirements.txt
cd ui
npm ci
npm run typecheck
npm run lint
npm test
npm run build:all
cd ..
python -m pytest tests
python run_server.py
```

Open `http://127.0.0.1:8090`. Use `python desktop_app.py` for the native Windows window. For the browser integration tests install Playwright and its Chromium runtime. Use `python scripts/build_pi_bundle.py` after the frontend build to package the headless server with the matching web client.
