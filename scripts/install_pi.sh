#!/usr/bin/env bash
# Install an extracted SpoolPilot TEST release in place. Never replace the user's alpha service or data.
set -euo pipefail
umask 077
if [[ -z "${BASH_SOURCE[0]:-}" ]]; then
  echo "Pobierz i rozpakuj SpoolPilot-Raspberry-Pi-test.tar.gz z Releases." >&2
  exit 2
fi
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
data="${SPOOLPILOT_DATA_DIR:-$HOME/.local/share/spoolpilot-test}"
port="${SPOOLPILOT_PORT:-8090}"
run_user="$(id -un)"
service=spoolpilot-test
mode="${1:---install}"

fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ "$mode" == --install || "$mode" == --check || "$mode" == --print-unit ]] || fail "Użycie: bash scripts/install_pi.sh [--check | --print-unit]"
[[ "$port" =~ ^[1-9][0-9]{3,4}$ ]] && (( port >= 1024 && port <= 65535 )) || fail "Port musi być w zakresie 1024–65535."
[[ "$run_user" =~ ^[a-zA-Z_][a-zA-Z0-9_-]*$ ]] || fail "Nieobsługiwana nazwa użytkownika."
for path in "$root" "$data"; do
  [[ "$path" =~ ^/[a-zA-Z0-9_./-]+$ && "$path" != *'/../'* ]] || fail "Użyj pełnej ścieżki bez spacji i znaków specjalnych."
done
cd "$root"
[[ -s backend/main.py && -s backend/pi_server.py && -s scripts/pi_control.py && -s requirements-pi.txt ]] || fail "Niekompletny pakiet serwera."
[[ -s frontend/dist/index.html ]] || fail "Brak interfejsu TEST. Pobierz pakiet Raspberry Pi z Releases lub wykonaj npm ci i npm run build:pc w ui."
python3 - <<'PY'
import re,sys
from pathlib import Path
if sys.version_info < (3,11):
    sys.exit("Wymagany jest Python 3.11 lub nowszy.")
page=Path("frontend/dist/index.html").read_text(encoding="utf-8")
files=re.findall(r'(?:src|href)="/(assets/[^"]+)"',page)
if not any(f.endswith(".js") for f in files) or not all((Path("frontend/dist")/f).is_file() for f in files):
    sys.exit("Brak plików interfejsu TEST.")
PY

unit() {
cat <<UNIT
[Unit]
Description=SpoolPilot TEST Raspberry Pi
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
echo "SpoolPilot TEST · $(uname -m) · port $port · dane $data"
if [[ "$mode" == --check ]]; then
  echo "Pliki i Python OK. Kontrola nie zmieniła systemu."
  exit 0
fi
(( EUID != 0 )) || fail "Uruchom jako zwykły użytkownik bez sudo. Skrypt użyje sudo tylko do obsługi systemd."
command -v systemctl >/dev/null && [[ -d /run/systemd/system ]] || fail "Uruchom na Raspberry Pi OS z systemd."
command -v sudo >/dev/null || fail "Potrzebne jest sudo do instalacji usługi."
if ! systemctl is-active --quiet "$service"; then
  python3 - "$port" <<'PY'
import socket,sys
try:
    with socket.socket() as sock:
        sock.bind(("0.0.0.0",int(sys.argv[1])))
except OSError:
    sys.exit("Port jest zajęty. Wybierz inny przez SPOOLPILOT_PORT.")
PY
fi
mkdir -p "$data"
[[ -w "$data" ]] || fail "Brak uprawnień do katalogu danych."
python3 -m venv .venv || fail "Zainstaluj pakiet python3-venv."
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
echo "Parowanie na Raspberry Pi: python3 scripts/pi_control.py pair --port $port"
