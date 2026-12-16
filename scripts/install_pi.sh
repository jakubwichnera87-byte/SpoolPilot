#!/usr/bin/env bash
# Install one release in place. Keep TEST data and service separate from stable.
set -euo pipefail
umask 077
export SP_LANG="${SPOOLPILOT_LANG:-${LC_ALL:-${LANG:-en}}}"
message() { if [[ "$SP_LANG" == pl* ]]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }
if [[ -z "${BASH_SOURCE[0]:-}" ]]; then
  echo "$(message "Pobierz i rozpakuj SpoolPilot-Raspberry-Pi*.tar.gz z Releases." "Download and extract the Raspberry Pi package from Releases.")" >&2
  exit 2
fi
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
service=spoolpilot-stable
if [[ -f "$root/build_info.json" ]] && grep -Eq '"channel"[[:space:]]*:[[:space:]]*"test"' "$root/build_info.json"; then
  service=spoolpilot-test
fi
data="${SPOOLPILOT_DATA_DIR:-$HOME/.local/share/$service}"
port="${SPOOLPILOT_PORT:-8090}"
run_user="$(id -un)"
mode="${1:---install}"

fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ "$mode" == --install || "$mode" == --check || "$mode" == --print-unit ]] || fail "$(message "Użycie: bash scripts/install_pi.sh [--check | --print-unit]" "Usage: bash scripts/install_pi.sh [--check | --print-unit]")"
[[ "$port" =~ ^[1-9][0-9]{3,4}$ ]] && (( port >= 1024 && port <= 65535 )) || fail "$(message "Port musi być w zakresie 1024–65535." "Port must be between 1024 and 65535.")"
[[ "$run_user" =~ ^[a-zA-Z_][a-zA-Z0-9_-]*$ ]] || fail "$(message "Nieobsługiwana nazwa użytkownika." "Unsupported username.")"
for path in "$root" "$data"; do
  [[ "$path" =~ ^/[a-zA-Z0-9_./-]+$ && "$path" != *'/../'* ]] || fail "$(message "Użyj pełnej ścieżki bez spacji i znaków specjalnych." "Use absolute paths without spaces or special characters.")"
done
cd "$root"
[[ -s backend/main.py && -s backend/pi_server.py && -s scripts/pi_control.py && -s requirements-pi.txt ]] || fail "$(message "Niekompletny pakiet serwera." "Incomplete server package.")"
[[ -s frontend/dist/index.html ]] || fail "$(message "Brak interfejsu. Pobierz pakiet Raspberry Pi z Releases lub wykonaj npm ci i npm run build:pc w ui." "Missing UI. Download the Pi package or run npm ci and npm run build:pc in ui.")"
python3 - <<'PY'
import os,re,sys
from pathlib import Path
if sys.version_info < (3,11):
    sys.exit("Wymagany jest Python 3.11 lub nowszy." if os.environ["SP_LANG"].startswith("pl") else "Python 3.11 or later is required.")
page=Path("frontend/dist/index.html").read_text(encoding="utf-8")
files=re.findall(r'(?:src|href)="/(assets/[^"]+)"',page)
if not any(f.endswith(".js") for f in files) or not all((Path("frontend/dist")/f).is_file() for f in files):
    sys.exit("Brak plików interfejsu." if os.environ["SP_LANG"].startswith("pl") else "Missing frontend assets.")
PY

unit() {
cat <<UNIT
[Unit]
Description=SpoolPilot Raspberry Pi ($service)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$run_user
WorkingDirectory=$root
Environment=SPOOLPILOT_HEADLESS=1
Environment=SPOOLPILOT_PI=1
Environment=SPOOLPILOT_HOST=0.0.0.0
Environment=SPOOLPILOT_PORT=$port
Environment=SPOOLPILOT_DATA_DIR=$data
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=$root/.venv/bin/python $root/run_server.py
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
MemoryMax=512M
CPUQuota=85%
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full

[Install]
WantedBy=multi-user.target
UNIT
}
if [[ "$mode" == --print-unit ]]; then unit; exit 0; fi
echo "SpoolPilot · $service · $(uname -m) · port $port · $data"
if [[ "$mode" == --check ]]; then
  echo "$(message "Pliki i Python OK. Kontrola nie zmieniła systemu." "Files and Python verified. No system changes made.")"
  exit 0
fi
(( EUID != 0 )) || fail "$(message "Uruchom jako zwykły użytkownik bez sudo. Skrypt użyje sudo tylko do obsługi systemd." "Run as a regular user. The installer uses sudo for systemd only.")"
command -v systemctl >/dev/null && [[ -d /run/systemd/system ]] || fail "$(message "Uruchom na Raspberry Pi OS z systemd." "Requires Raspberry Pi OS with systemd.")"
command -v sudo >/dev/null || fail "$(message "Potrzebne jest sudo do instalacji usługi." "Install sudo to set up the service.")"
if ! systemctl is-active --quiet "$service"; then
  python3 - "$port" <<'PY'
import os,socket,sys
try:
    with socket.socket() as sock:
        sock.bind(("0.0.0.0",int(sys.argv[1])))
except OSError:
    sys.exit("Port jest zajęty. Wybierz inny przez SPOOLPILOT_PORT." if os.environ["SP_LANG"].startswith("pl") else "Port in use. Set SPOOLPILOT_PORT to another port.")
PY
fi
mkdir -p "$data"
[[ -w "$data" ]] || fail "$(message "Brak uprawnień do katalogu danych." "Cannot write to the data folder.")"
python3 -m venv .venv || fail "$(message "Zainstaluj pakiet python3-venv." "Install python3-venv.")"
.venv/bin/python -m pip install --no-cache-dir --prefer-binary -r requirements-pi.txt
.venv/bin/python -m pip check
.venv/bin/python -c 'import fastapi,uvicorn,sqlite3,aiosqlite,paho.mqtt.client,httpx,websockets,qrcode,PIL.Image,python_multipart'
if systemctl is-active --quiet "$service"; then
  python3 scripts/pi_control.py backup --port "$port" --out "$data/before-update-$(date -u +%Y%m%dT%H%M%SZ).db"
fi
unit_file="$(mktemp)"
trap 'rm -f -- "$unit_file"' EXIT
unit > "$unit_file"
sudo install -m 0644 "$unit_file" "/etc/systemd/system/$service.service"
sudo systemctl daemon-reload
sudo systemctl enable "$service.service"
sudo systemctl restart "$service.service"
python3 scripts/pi_control.py wait --port "$port"
echo "$(message "Parowanie na Raspberry Pi: python3 scripts/pi_control.py pair --port $port" "Pair your Pi: python3 scripts/pi_control.py pair --port $port")"
