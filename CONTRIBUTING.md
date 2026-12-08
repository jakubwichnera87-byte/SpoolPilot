# Contributing to SpoolPilot

Thank you for helping improve **SpoolPilot** — the open-source, local-first 3D Printer & Filament Command Center!

## Development Setup

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\pip install pytest pytest-asyncio httpx
```

Run the backend locally (always using an isolated data directory during testing):

```powershell
$env:SPOOLPILOT_DATA_DIR = "$env:TEMP\spoolpilot_dev_data"
.\.venv\Scripts\python.exe run_server.py
```

## Required Quality Checks Before Opening a PR

All checks below are enforced automatically in `.github/workflows/ci.yml`:

1. **Pytest suite (isolated temp data directory):**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/ -v
   ```
2. **Static Zero-Polish-Leak EN & Anti-AI-Slop Gate:**
   ```powershell
   .\.venv\Scripts\python.exe scripts/qa_browser_audit.py --static-only
   ```
3. **JS bundle syntax checks (Node.js 22+):**
   ```powershell
   node --check frontend/app.js
   node --check frontend/i18n.js
   node --check frontend/gcode_studio.js
   node --check android/assets/www/gcode_studio_mobile.js
   node --check android/assets/www/gcode_studio_offline.js
   ```
4. **Never commit secrets or personal data:** Databases (`*.db`, `*.sqlite`), keystores (`*.keystore`, `*.jks`), `seed_bundle.json`, and `data/` are strictly forbidden by the CI Security Gate.

## Localization Guidelines
- Default UI language is **English (`en`)**; Polish (`pl`) must have 100% key parity.
- Always use `data-i18n` / `data-i18n-placeholder` / `data-i18n-title` attributes for new UI elements so the Zero-Polish-Leak EN Gate stays 100% green.
- If you update G-code Studio offline data, regenerate `android/assets/www/gcode_studio_offline.js` via `python scripts/export_gcode_studio_offline.py`.
