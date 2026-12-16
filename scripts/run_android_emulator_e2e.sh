#!/usr/bin/env bash
set -eo pipefail

mkdir -p e2e_artifacts_android
adb logcat -c
# Keep the crash buffer on the host even if the simulator itself exits.
adb logcat -b crash -v brief > e2e_artifacts_android/crashes.txt 2>&1 &
CRASH_READER=$!
trap 'kill "$CRASH_READER" 2>/dev/null || true' EXIT
adb install -r dist/SpoolPilot-e2e-debug.apk
adb shell pm grant app.bambuspool android.permission.POST_NOTIFICATIONS || true
adb shell am start -n app.bambuspool/.MainActivity

# Wait for app process PID and WebView DevTools abstract unix socket
PID=""
SOCKET_NAME=""
for i in $(seq 1 45); do
  PID=$(adb shell pidof -s app.bambuspool | tr -d '\r\n' || true)
  if [ -n "$PID" ]; then
    if adb shell cat /proc/net/unix | grep -q "webview_devtools_remote_${PID}"; then
      SOCKET_NAME="webview_devtools_remote_${PID}"
      break
    fi
  fi
  sleep 1
done

if [ -z "$SOCKET_NAME" ]; then
  echo "::error::Could not find webview_devtools_remote socket for app.bambuspool (PID=${PID})"
  adb shell cat /proc/net/unix | grep -i devtools || true
  timeout 15s adb logcat -d > e2e_artifacts_android/logcat.txt || true
  timeout 15s adb exec-out screencap -p > e2e_artifacts_android/emulator_screen.png || true
  exit 1
fi

echo "Found app.bambuspool PID=${PID} (${SOCKET_NAME}), forwarding to tcp:9223..."
adb forward tcp:9223 "localabstract:${SOCKET_NAME}"

set +e
python scripts/e2e_native_cdp.py \
  --platform android \
  --cdp-url http://127.0.0.1:9223 \
  --artifacts-dir e2e_artifacts_android \
  --adb-back-test \
  --android-cold-test \
  --timeout 60
E2E_RC=$?
set -e

timeout 15s adb logcat -d > e2e_artifacts_android/logcat.txt || true
timeout 15s adb exec-out screencap -p > e2e_artifacts_android/emulator_screen.png || true

if ! timeout 5s adb get-state | grep -q '^device'; then
  echo "::error::Android emulator disconnected before the test completed"
  grep -E 'MemAvailable|MemTotal' /proc/meminfo || true
  cat /sys/fs/cgroup/memory.events 2>/dev/null || true
  exit 1
fi

if grep -E "FATAL EXCEPTION|AndroidRuntime: FATAL" e2e_artifacts_android/{logcat,crashes}.txt; then
  echo "::error::Android FATAL EXCEPTION detected in logcat!"
  exit 1
fi

exit "$E2E_RC"
