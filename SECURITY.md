# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `8.4.x` (Stable) | ✅ Yes |
| `8.3.x` | ⚠️ Security backports via `8.4.x` upgrade |
| `< 8.3` | ❌ Unsupported |

## Local-First Security Architecture

SpoolPilot is designed to keep all user data 100% local:
- **Zero telemetry / zero third-party analytics:** SQLite databases (`bambuspool.db`), cloud tokens, LAN access codes, API keys, and backups live exclusively in `%LOCALAPPDATA%\SpoolPilotData` (frozen Windows app) or the user-configured `SPOOLPILOT_DATA_DIR`.
- **Paired Mobile Token Gate:** Sensitive desktop settings (API keys, webhooks, Smart Plug credentials, Windows autostart/tray toggles) require either localhost PC access or an authenticated QR-paired mobile token.
- **Hardened Auto-Updater:** In-app updaters only accept signed releases from `https://github.com/jakubwichnera87-byte/SpoolPilot` with SHA-256 verification and automatic pre-update backups.
- **CI Security Gate:** Every commit and release is scanned to guarantee zero tracked `*.db`, `*.keystore`, `*.jks`, or `seed_bundle.json` files.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities. Instead, report it privately via **GitHub Security Advisories** (`Security → Advisories → Report a vulnerability`) or contact the repository maintainer directly with reproduction steps. We aim to acknowledge reports within 48 hours.
