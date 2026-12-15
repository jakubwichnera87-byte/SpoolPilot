#!/usr/bin/env bash
# ==============================================================================
# SpoolPilot 24/7 Headless Server Installer for Raspberry Pi 3B / 4 / 5 (Linux)
# - Runs SpoolPilot 24/7 with Bambu Cloud (NO LAN Only mode required!)
# - Safe for 1 GB RAM Raspberry Pi 3B (no Node.js / Vite build needed on Pi,
#   uses prebuilt frontend/dist/ and enforces systemd MemoryMax=512M)
# ==============================================================================
set -euo pipefail

APP_DIR="${SPOOLPILOT_DIR:-$HOME/SpoolPilot}"
REPO_URL="${SPOOLPILOT_REPO:-https://github.com/jakubwichnera87-byte/SpoolPilot.git}"
BRANCH="${SPOOLPILOT_BRANCH:-alpha}"
PORT="${SPOOLPILOT_PORT:-8090}"
SERVICE_NAME="spoolpilot"
RUN_USER="${USER:-$(whoami)}"

echo "=================================================================="
echo " SpoolPilot 24/7 Raspberry Pi Headless Installer"
echo " Target dir : ${APP_DIR}"
echo " Branch     : ${BRANCH}"
echo " Port       : ${PORT}"
echo "=================================================================="

# 1. Inspect Pi hardware & memory (warn on <=1 GB RAM without swap)
if [ -r /proc/device-tree/model ]; then
  PI_MODEL="$(tr -d '\0' < /proc/device-tree/model)"
  echo "[INFO] Detected hardware: ${PI_MODEL}"
fi

MEM_TOTAL_MB="$(awk '/MemTotal:/ {printf "%d", $2/1024}' /proc/meminfo 2>/dev/null || echo 0)"
SWAP_TOTAL_MB="$(awk '/SwapTotal:/ {printf "%d", $2/1024}' /proc/meminfo 2>/dev/null || echo 0)"
echo "[INFO] RAM: ${MEM_TOTAL_MB} MB | Swap: ${SWAP_TOTAL_MB} MB"
if [ "${MEM_TOTAL_MB}" -gt 0 ] && [ "${MEM_TOTAL_MB}" -le 1150 ] && [ "${SWAP_TOTAL_MB}" -lt 512 ]; then
  echo "[WARN] Low RAM (${MEM_TOTAL_MB} MB) and small swap (${SWAP_TOTAL_MB} MB)."
  echo "       Recommended on Pi 3B: sudo dphys-swapfile swapoff && sudo sed -i 's/^CONF_SWAPSIZE=.*/CONF_SWAPSIZE=1024/' /etc/dphys-swapfile && sudo dphys-swapfile setup && sudo dphys-swapfile swapon"
fi

# 2. Ensure base system packages (Python 3, venv, git, libjpeg/zlib for Pillow)
if command -v apt-get >/dev/null 2>&1; then
  echo "[STEP 1/5] Checking apt packages (python3, python3-venv, git, libjpeg, zlib)..."
  sudo apt-get update -qq
  sudo apt-get install -y -qq python3 python3-venv python3-pip git libjpeg62-turbo-dev zlib1g-dev || \
    sudo apt-get install -y -qq python3 python3-venv python3-pip git libjpeg-dev zlib1g-dev
fi

# 3. Clone or update SpoolPilot repository
echo "[STEP 2/5] Syncing SpoolPilot (${BRANCH})..."
if [ -d "${APP_DIR}/.git" ]; then
  git -C "${APP_DIR}" fetch origin "${BRANCH}" --depth=1
  git -C "${APP_DIR}" checkout "${BRANCH}"
  git -C "${APP_DIR}" pull --ff-only origin "${BRANCH}"
else
  git clone --depth=1 --branch "${BRANCH}" "${REPO_URL}" "${APP_DIR}"
fi

# 4. Create isolated Python virtual environment & install lightweight Pi deps
echo "[STEP 3/5] Installing lightweight Python headless dependencies..."
if [ ! -d "${APP_DIR}/.venv" ]; then
  python3 -m venv "${APP_DIR}/.venv"
fi
"${APP_DIR}/.venv/bin/pip" install --upgrade pip --no-cache-dir
"${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements-pi.txt" --no-cache-dir

# Ensure prebuilt Web UI exists (download tiny prebuilt archive so Pi 3B never needs Node.js!)
WEBUI_URL="${SPOOLPILOT_WEBUI_URL:-https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/alpha-latest/SpoolPilot-webui-alpha.tar.gz}"
if [ ! -f "${APP_DIR}/frontend/dist/index.html" ]; then
  echo "[STEP 3b/5] Fetching prebuilt Web UI bundle (no Node.js required on Pi 3B)..."
  mkdir -p "${APP_DIR}/frontend/dist"
  if curl -fsSL "${WEBUI_URL}" -o /tmp/spoolpilot-webui.tar.gz; then
    tar -xzf /tmp/spoolpilot-webui.tar.gz -C "${APP_DIR}/frontend/dist"
    rm -f /tmp/spoolpilot-webui.tar.gz
    echo "[OK] Prebuilt Web UI installed to ${APP_DIR}/frontend/dist/"
  elif command -v npm >/dev/null 2>&1; then
    echo "[INFO] Prebuilt archive unavailable; building Web UI locally with npm..."
    (cd "${APP_DIR}/ui" && npm ci && npm run build:pc)
  elif [ -f "${APP_DIR}/android/assets/www/index.html" ]; then
    echo "[WARN] Using single-file fallback UI from android/assets/www/index.html"
    cp "${APP_DIR}/android/assets/www/index.html" "${APP_DIR}/frontend/dist/index.html"
  fi
fi

# 5. Install & start systemd service (24/7 background service with 512M RAM guard)
echo "[STEP 4/5] Configuring systemd service (${SERVICE_NAME}.service)..."
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
sudo tee "${SERVICE_FILE}" >/dev/null <<EOF
[Unit]
Description=SpoolPilot 24/7 Bambu Lab Filament & Print Tracker (Headless)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
WorkingDirectory=${APP_DIR}
Environment="SPOOLPILOT_HEADLESS=1"
Environment="SPOOLPILOT_ALLOW_LAN_UI=1"
Environment="SPOOLPILOT_ALLOW_LAN_PAIRING=1"
Environment="SPOOLPILOT_HOST=0.0.0.0"
Environment="SPOOLPILOT_PORT=${PORT}"
Environment="PYTHONUNBUFFERED=1"
ExecStart=${APP_DIR}/.venv/bin/python ${APP_DIR}/run_server.py
Restart=always
RestartSec=5
MemoryMax=512M
CPUQuota=85%

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable "${SERVICE_NAME}.service"
sudo systemctl restart "${SERVICE_NAME}.service"

# 6. Wait for HTTP health check & print LAN / Tailscale URLs
echo "[STEP 5/5] Verifying SpoolPilot health..."
sleep 2
LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
TS_IP="$(command -v tailscale >/dev/null 2>&1 && tailscale ip -4 2>/dev/null | head -n1 || true)"

if curl -fsS "http://127.0.0.1:${PORT}/api/system/info" >/dev/null 2>&1; then
  echo "[OK] SpoolPilot is live and healthy!"
else
  echo "[INFO] Service starting up — check logs with: journalctl -u ${SERVICE_NAME} -f"
fi

echo ""
echo "=================================================================="
echo " SpoolPilot 24/7 Ready!"
if [ -n "${LAN_IP}" ]; then
  echo " Web UI (LAN)       : http://${LAN_IP}:${PORT}"
fi
if [ -n "${TS_IP}" ]; then
  echo " Web UI (Tailscale) : http://${TS_IP}:${PORT}"
fi
echo ""
echo " Next steps:"
echo "  1. Open the Web UI above in any browser on your phone or PC."
echo "  2. Go to Settings -> Bambu Cloud and sign in (NO LAN Only needed!)."
echo "  3. Scan the Pairing QR Code in SpoolPilot Android to link 24/7!"
echo ""
echo " Useful commands:"
echo "  sudo systemctl status ${SERVICE_NAME}"
echo "  journalctl -u ${SERVICE_NAME} -f"
echo "  sudo systemctl restart ${SERVICE_NAME}"
echo "=================================================================="
