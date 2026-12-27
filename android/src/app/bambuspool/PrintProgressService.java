package app.bambuspool;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.DataInputStream;
import java.io.OutputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.Locale;

import javax.net.ssl.SSLSocket;

/**
 * Foreground Service keeping read-only live MQTT telemetry (LAN or Bambu Cloud with PC OFF)
 * and rendering the Android Lock-Screen Live Progress Notification:
 *  - Shows %, Layer X/Y, ETA minutes, Nozzle & PEI Bed °C
 *  - Direct 1-tap "↗ Bambu Handy" button (honoring Bambu Handy = remote / BambuSpool = workshop brain)
 *  - Immediately zeroes ETA on FINISH / IDLE / FAILED
 *  - Automatically transitions to PEI Bed Cooldown tracking after print completion
 */
public class PrintProgressService extends Service {

    public static final String CHANNEL_PROGRESS = "bambuspool_live_progress";
    public static final String CHANNEL_ALERTS = "bambuspool_alerts";
    public static final String CHANNEL_WATCH = "bambuspool_watch";
    public static final int NOTIF_PROGRESS_ID = 8090;
    public static final String PUSHALL_PAYLOAD = "{\"pushing\":{\"sequence_id\":\"9\",\"command\":\"pushall\"}}";

    public static final String ACTION_START_OR_RECONNECT = "app.bambuspool.START_OR_RECONNECT";
    public static final String ACTION_PREVIEW_LOCKSCREEN = "app.bambuspool.PREVIEW_LOCKSCREEN";
    public static final String ACTION_PUSHALL = "app.bambuspool.PUSHALL";
    public static final String ACTION_CLEAR_FINISHED = "app.bambuspool.CLEAR_FINISHED";
    public static final String ACTION_STOP = "app.bambuspool.STOP_SERVICE";

    public static final String EXTRA_HOST = "app.bambuspool.EXTRA_HOST";
    public static final String EXTRA_PORT = "app.bambuspool.EXTRA_PORT";
    public static final String EXTRA_PASS = "app.bambuspool.EXTRA_PASS";
    public static final String EXTRA_SERIAL = "app.bambuspool.EXTRA_SERIAL";

    public interface UiTelemetryListener {
        void onStatus(String status, String modeLabel);
        void onMqttPayload(String topic, String rawJson, long receivedMs);
        void onAccessCodeRefreshed(String serial, String newAccessCode);
        default void onWifiReconnected() {}
    }

    private static volatile UiTelemetryListener uiListener;
    private static volatile PrintProgressService instance;
    private static volatile boolean lockBarSuppressed = false;

    private volatile SSLSocket mqttSocket;
    private volatile Thread workerThread;
    private volatile boolean running = false;
    private volatile boolean previewForced = false;
    private ConnectivityManager.NetworkCallback netCallback;
    private volatile String lastTransport = "";

    private volatile String printerName = "Bambu Lab 3D";
    private volatile String serial = "";
    private volatile String gcodeState = "OFFLINE";
    private volatile String jobName = "";
    private volatile int pct = 0;
    private volatile int layer = 0;
    private volatile int totLayers = 0;
    private volatile int etaMin = 0;
    // Absolute print end time; only re-anchored when the printer reports a new ETA so it does not drift.
    private volatile int etaEndForMin = -1;
    private volatile long etaEndMs = 0L;
    private volatile double nozzleTemp = 0.0;
    private volatile double nozzleTarget = 0.0;
    private volatile double bedTemp = 0.0;
    private volatile double bedTarget = 0.0;
    private volatile double bedTargetCooldownC = 35.0;
    private volatile double bedCooldownStartC = 0.0;
    private volatile int maxPctInPrint = 0;
    private volatile int maxLayerInPrint = 0;
    private volatile double maxBedTempInPrint = 0.0;
    private volatile boolean bedCooldownArmed = false;
    private volatile boolean plateCleared = false;
    private volatile boolean inForeground = false;
    private volatile boolean printerOnline = false;
    private volatile boolean brokerConnected = false;
    private volatile boolean isCloudModeSession = false;
    private volatile long brokerConnectedSinceMs = 0L;
    private volatile String activeConnModeLabel = "";
    private volatile String overrideIp = "";
    private volatile String overrideCode = "";
    private volatile String overrideSerial = "";
    private volatile String activeIp = "";
    private volatile String activeCode = "";
    private static final class TelemetryFrame {
        final String topic;
        final String json;
        final long receivedMs;
        TelemetryFrame(String topic, String json, long receivedMs) {
            this.topic = topic;
            this.json = json;
            this.receivedMs = receivedMs;
        }
    }
    private volatile TelemetryFrame lastTelemetry;
    private volatile String lastConnDiag = "";
    private volatile long lastCloudCodeRefreshMs = 0L;
    private volatile boolean lastLanAuthFailed = false;
    private volatile boolean lastSessionWasAuthFailed = false;
    private volatile String lastSessionError = "";

    // Stale-data watchdog: the printer can disappear after a print (smart plug auto-off, sleep, Wi-Fi drop, or a
    // cloud MQTT session that stays connected with no printer messages). Without fresh data the last state
    // ("printing 97 %" / "cooling 39 °C → 35 °C") was kept forever and the ongoing notification never went away.
    private static final long STALE_COOLING_MS = 10L * 60_000L;        // cooling + no data → done
    private static final long MAX_COOLING_MS = 60L * 60_000L;          // cooling never reaches threshold → done
    private static final long STALE_ACTIVE_WARN_MS = 20L * 60_000L;    // "printing" + no data → swipeable warning
    private static final long STALE_ACTIVE_CLEAR_MS = 3L * 3_600_000L; // "printing" + no data → clear
    private volatile long lastPrinterDataMs = 0L;
    private volatile long finishSeenMs = 0L;
    private volatile boolean printerDataStale = false;
    private final Handler watchdogHandler = new Handler(Looper.getMainLooper());
    private final Runnable staleWatchdog = new Runnable() {
        @Override
        public void run() {
            try { checkStaleState(); } catch (Exception ignored) {}
            watchdogHandler.postDelayed(this, 60_000L);
        }
    };
    private volatile String lastState = "IDLE";
    private volatile String lastNonOfflineState = "IDLE";
    private volatile String lastSubtaskId = "";
    private volatile String lastTaskId = "";

    // The widget snapshot becomes OFFLINE on power loss. Keep the final MQTT
    // receipt independently so the WebView can recover after being suspended.
    private void saveJobResult(String state, long receivedMs) {
        try {
            JSONObject result = new JSONObject();
            result.put("serial", serial);
            result.put("task", lastTaskId);
            result.put("subtask", lastSubtaskId);
            result.put("state", state);
            result.put("received", receivedMs);
            getSharedPreferences("print_result", MODE_PRIVATE).edit()
                .putString("last", result.toString()).apply();
        } catch (Exception ignored) {}
    }

    private final java.util.concurrent.atomic.AtomicInteger alertSeq = new java.util.concurrent.atomic.AtomicInteger(2000);
    private volatile long lastUiNotifMs = 0;

    public static void setUiListener(UiTelemetryListener l) {
        uiListener = l;
    }

    public static void clearUiListener(UiTelemetryListener l, boolean triggerDetached) {
        if (l != null && uiListener == l) {
            uiListener = null;
            if (triggerDetached) {
                onUiDetached();
            }
        }
    }

    /**
     * "Background watch" (settings.bg_watch, default on): with the app closed and the printer idle the service keeps
     * its MQTT connection behind a silent, minimised notification, so a print started from the PC / Studio / Handy
     * still gets the live bar and the finish alert. Off = old behaviour (service stops when idle and the app is closed).
     */
    public static boolean isBgWatchEnabled(Context ctx) {
        if (ctx == null) return true;
        try {
            JSONObject store = new JSONObject(MqttHelper.loadStoreRaw(ctx));
            JSONObject st = store.optJSONObject("settings");
            if (st == null || !st.has("bg_watch")) return true;
            return st.optBoolean("bg_watch", true);
        } catch (Exception e) {
            return true;
        }
    }

    /** True when a printer serial is stored (nothing to connect to otherwise). */
    public static boolean hasPrinterSerial(Context ctx) {
        try {
            // Only the user's own saved store counts (loadStoreRaw falls back to the bundled seed on a fresh install).
            if (!new java.io.File(ctx.getFilesDir(), "bambuspool_mobile_store.json").exists()) return false;
            JSONObject store = new JSONObject(MqttHelper.loadStoreRaw(ctx));
            JSONObject pr = store.optJSONObject("printer");
            return pr != null && !MqttHelper.optStr(pr, "serial_number", "").trim().isEmpty();
        } catch (Exception e) {
            return false;
        }
    }

    public static boolean isBambuConfigured(Context ctx) {
        if (ctx == null) return true;
        try {
            JSONObject store = new JSONObject(MqttHelper.loadStoreRaw(ctx));
            JSONObject pr = store.optJSONObject("printer");
            if (pr == null) return true;
            return "bambu".equalsIgnoreCase(MqttHelper.optStr(pr, "driver_type", "bambu"));
        } catch (Exception e) {
            return true;
        }
    }

    private volatile long lastWakeRetryMs = 0L;

    public static void onUiAttached() {
        PrintProgressService svc = instance;
        if (svc == null) return;
        if (svc.idleWatching) {
            svc.idleWatching = false;
            boolean isActivePrint = "RUNNING".equals(svc.gcodeState) || "PREPARE".equals(svc.gcodeState) || "PAUSE".equals(svc.gcodeState);
            boolean isCoolingAfterPrint = ("FINISH".equals(svc.gcodeState) || "IDLE".equals(svc.gcodeState))
                && svc.bedCooldownArmed && svc.bedTemp > svc.bedTargetCooldownC;
            if (isActivePrint || isCoolingAfterPrint || svc.previewForced) {
                svc.refreshLockScreenNotification(true);
            } else {
                svc.detachForeground(true);
                svc.cancelProgressNotif();
            }
        }
        svc.wakeOrRetryIfOffline();
    }

    public static boolean wakeOrRetryIfOfflineStatic() {
        PrintProgressService svc = instance;
        if (svc == null || !svc.running) return false;
        svc.wakeOrRetryIfOffline();
        return true;
    }

    public static String getLastConnDiagStatic() {
        PrintProgressService svc = instance;
        return (svc != null && svc.lastConnDiag != null) ? svc.lastConnDiag : "";
    }

    private void replayOnlineStateToUi() {
        String mode = (activeConnModeLabel != null && !activeConnModeLabel.isEmpty()) ? activeConnModeLabel : "MQTT";
        notifyUiStatus("connected", mode);
        TelemetryFrame cached = lastTelemetry;
        UiTelemetryListener l = uiListener;
        if (l != null && cached != null && cached.topic.equals("device/" + serial + "/report")) {
            try { l.onMqttPayload(cached.topic, cached.json, cached.receivedMs); } catch (Exception ignored) {}
        }
        if (!serial.isEmpty()) publishRequestAsync(serial, PUSHALL_PAYLOAD);
    }

    private void wakeOrRetryIfOffline() {
        if (!running) return;
        if (printerOnline) {
            replayOnlineStateToUi();
            return;
        }
        long now = System.currentTimeMillis();
        if ((now - lastWakeRetryMs) < 2500L) return;
        lastWakeRetryMs = now;
        mqttFailStreak = 0;
        final SSLSocket s = mqttSocket;
        if (s == null || s.isClosed()) {
            // Worker is sleeping in backoffLock.wait(...) — wake immediately so LAN is retried right away.
            wakeBackoff();
            return;
        }
        if (!serial.isEmpty()) {
            publishRequestAsync(serial, PUSHALL_PAYLOAD);
        }
    }

    public static void onUiDetached() {
        PrintProgressService svc = instance;
        if (svc == null) return;
        boolean isActivePrint = "RUNNING".equals(svc.gcodeState) || "PREPARE".equals(svc.gcodeState) || "PAUSE".equals(svc.gcodeState);
        boolean isCoolingAfterPrint = ("FINISH".equals(svc.gcodeState) || "IDLE".equals(svc.gcodeState))
            && svc.bedCooldownArmed && svc.bedTemp > svc.bedTargetCooldownC;
        if (lockBarSuppressed || (!isActivePrint && !isCoolingAfterPrint && !svc.previewForced)) {
            if (isBgWatchEnabled(svc)) {
                svc.enterIdleWatch();
                return;
            }
            svc.stopMqttLoop();
            svc.detachForeground(true);
            try {
                NotificationManager nm = (NotificationManager) svc.getSystemService(Context.NOTIFICATION_SERVICE);
                if (nm != null) nm.cancel(NOTIF_PROGRESS_ID);
            } catch (Exception ignored) {}
            try { svc.stopSelf(); } catch (Exception ignored) {}
        } else if (!svc.inForeground && !svc.printerDataStale) {
            svc.promoteForeground(svc.buildProgressNotification());
        }
    }

    public static boolean isServiceRunning() {
        PrintProgressService svc = instance;
        return svc != null && svc.running;
    }

    public static boolean sendMqttFromApp(String serialNum, String payloadJson) {
        PrintProgressService svc = instance;
        if (svc == null) return false;
        return svc.publishRequest(serialNum, payloadJson);
    }

    public static boolean requestPushAllStatic() {
        final PrintProgressService svc = instance;
        if (svc == null || !svc.running || svc.serial.isEmpty()) return false;
        SSLSocket s = svc.mqttSocket;
        if (s == null || s.isClosed()) return false;
        svc.publishRequestAsync(svc.serial, PUSHALL_PAYLOAD);
        return true;
    }

    public static void dismissFromNotificationStatic(Context ctx) {
        lockBarSuppressed = true;
        PrintProgressService svc = instance;
        if (svc != null) {
            svc.previewForced = false;
            svc.bedCooldownArmed = false;
            if (uiListener == null) {
                if (isBgWatchEnabled(svc)) {
                    // Stay in foreground while transitioning directly to idle watch so Android 12-15
                    // never throws ForegroundServiceStartNotAllowedException on background re-promotion!
                    svc.enterIdleWatch();
                    return;
                }
                svc.detachForeground(true);
                svc.stopMqttLoop();
                try { svc.stopSelf(); } catch (Exception ignored) {}
            } else {
                svc.detachForeground(true);
            }
        }
        Context effCtx = ctx != null ? ctx : svc;
        if (effCtx != null) {
            try {
                NotificationManager nm = (NotificationManager) effCtx.getSystemService(Context.NOTIFICATION_SERVICE);
                if (nm != null) nm.cancel(NOTIF_PROGRESS_ID);
            } catch (Exception ignored) {}
        }
    }

    public static void syncBedCooldownFromApp(Context ctx, boolean armed, double targetC, double startC) {
        double effTarget = Math.max(20.0, Math.min(65.0, Double.isFinite(targetC) ? targetC : 35.0));
        PrintProgressService svc = instance;
        if (svc != null) {
            svc.bedTargetCooldownC = effTarget;
            svc.bedCooldownArmed = armed;
            if (armed) {
                lockBarSuppressed = false;
                double curStart = Double.isFinite(startC) && startC > effTarget ? startC : svc.bedTemp;
                svc.bedCooldownStartC = Math.max(svc.bedCooldownStartC, Math.max(curStart, effTarget + 5.0));
                if (svc.bedTemp > effTarget && !("RUNNING".equals(svc.gcodeState) || "PREPARE".equals(svc.gcodeState) || "PAUSE".equals(svc.gcodeState))) {
                    svc.idleWatching = false;
                    svc.refreshLockScreenNotification(true);
                }
            } else {
                svc.bedCooldownStartC = 0.0;
                if (!("RUNNING".equals(svc.gcodeState) || "PREPARE".equals(svc.gcodeState) || "PAUSE".equals(svc.gcodeState)) && !svc.previewForced) {
                    if (uiListener == null && isBgWatchEnabled(svc)) {
                        svc.enterIdleWatch();
                    } else {
                        svc.detachForeground(true);
                        svc.cancelProgressNotif();
                    }
                }
            }
        }
        if (ctx != null) {
            try {
                JSONObject store = new JSONObject(MqttHelper.loadStoreRaw(ctx));
                JSONObject st = store.optJSONObject("settings");
                if (st == null) {
                    st = new JSONObject();
                    store.put("settings", st);
                }
                st.put("bed_cooled_temp_c", effTarget);
                MqttHelper.saveStoreRaw(ctx, store.toString());
            } catch (Exception ignored) {}
        }
    }

    public static void clearFinishedStateStatic(Context ctx) {
        try {
            JSONObject snap = MqttHelper.loadLiveSnapshot(ctx);
            snap.put("state", "IDLE");
            snap.put("job", "");
            snap.put("pct", 0);
            snap.put("layer", 0);
            snap.put("totLayers", 0);
            snap.put("eta", 0);
            MqttHelper.saveLiveSnapshot(ctx, snap);
            PrinterAppWidget.updateAllWidgets(ctx);
        } catch (Exception ignored) {}

        PrintProgressService svc = instance;
        if (svc != null) {
            svc.applyClearFinishedInternal();
        } else if (ctx != null) {
            try {
                NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
                if (nm != null) nm.cancel(NOTIF_PROGRESS_ID);
            } catch (Exception ignored) {}
        }
    }

    private void cancelProgressNotif() {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) nm.cancel(NOTIF_PROGRESS_ID);
        } catch (Exception ignored) {}
    }

    private void detachForeground(boolean removeNotification) {
        inForeground = false;
        try { stopForeground(removeNotification); } catch (Exception ignored) {}
    }

    private void applyClearFinishedInternal() {
        plateCleared = true;
        gcodeState = "IDLE";
        lastState = "IDLE";
        jobName = "";
        pct = 0;
        layer = 0;
        totLayers = 0;
        etaMin = 0;
        bedCooldownArmed = false;
        previewForced = false;
        persistSnapshotAndUpdateWidget();
        if (uiListener == null && isBgWatchEnabled(this)) {
            enterIdleWatch();
        } else if (uiListener == null) {
            stopMqttLoop();
            detachForeground(true);
            cancelProgressNotif();
            try { stopSelf(); } catch (Exception ignored) {}
        } else if (lockBarSuppressed) {
            detachForeground(true);
            cancelProgressNotif();
        } else {
            detachForeground(false);
            refreshLockScreenNotification(true);
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        instance = this;
        ensureChannels();
        try {
            JSONObject prevSnap = MqttHelper.loadLiveSnapshot(this);
            long prevSeen = prevSnap.optLong("lastSeenMs", prevSnap.optLong("savedAtMs", 0L));
            if (prevSeen > 0L) lastPrinterDataMs = prevSeen;
        } catch (Exception ignored) {}
        registerNetworkHandoff();
        watchdogHandler.postDelayed(staleWatchdog, 60_000L);
    }

    /** Ends cooling / printing states that can no longer be confirmed by the printer (see STALE_* constants). */
    void checkStaleState() {
        long now = System.currentTimeMillis();
        if (lastPrinterDataMs <= 0L) {
            if (brokerConnected && isCloudModeSession && !printerOnline && brokerConnectedSinceMs > 0L
                    && (now - brokerConnectedSinceMs) >= 18_000L) {
                markPrinterOfflineInternal(activeConnModeLabel, true);
            }
            return;
        }
        long silentMs = now - lastPrinterDataMs;
        if (silentMs > 5L * 60_000L && running && !serial.isEmpty()) {
            // Quiet is normal during a long pause: ask the printer for its full state first. A live printer answers
            // and refreshes lastPrinterDataMs, so only a really unreachable printer trips the checks below.
            SSLSocket sock = mqttSocket;
            if (sock != null && !sock.isClosed()) publishRequestAsync(serial, PUSHALL_PAYLOAD);
        }
        boolean isActivePrint = "RUNNING".equals(gcodeState) || "PREPARE".equals(gcodeState) || "PAUSE".equals(gcodeState);
        boolean isCooling = !isActivePrint && ("FINISH".equals(gcodeState) || "IDLE".equals(gcodeState))
            && bedCooldownArmed && bedTemp > bedTargetCooldownC;

        if (isCooling && (silentMs > STALE_COOLING_MS || (finishSeenMs > 0L && now - finishSeenMs > MAX_COOLING_MS))) {
            bedCooldownArmed = false;
            previewForced = false;
            finishIdleNotification();
            return;
        }
        if (isActivePrint && silentMs > STALE_ACTIVE_CLEAR_MS) {
            etaMin = 0;
            bedCooldownArmed = false;
            printerDataStale = false;
            markPrinterOfflineInternal(activeConnModeLabel, brokerConnected);
            finishIdleNotification();
            return;
        }
        if (isActivePrint && silentMs > STALE_ACTIVE_WARN_MS && !printerDataStale) {
            printerDataStale = true;
            // Only detach foreground when bg_watch won't need to re-promote from background later.
            if (uiListener != null || !isBgWatchEnabled(this)) {
                detachForeground(false);
            }
            refreshLockScreenNotification(true); // becomes swipeable + "no data since HH:mm"
        }
    }

    /** Same exit path as a normal "printer idle" update: stop when the app UI is closed, else show a plain card. */
    private void finishIdleNotification() {
        if (uiListener == null && isBgWatchEnabled(this)) {
            enterIdleWatch();
        } else if (uiListener == null) {
            stopMqttLoop();
            detachForeground(true);
            cancelProgressNotif();
            try { stopSelf(); } catch (Exception ignored) {}
        } else if (lockBarSuppressed) {
            detachForeground(true);
            cancelProgressNotif();
        } else {
            detachForeground(false);
            refreshLockScreenNotification(true);
        }
    }

    private final Object backoffLock = new Object();
    private volatile int mqttFailStreak = 0;
    private volatile long routeRevision = 0L;

    private void wakeBackoff() {
        synchronized (backoffLock) {
            backoffLock.notifyAll();
        }
    }

    private void handleTransportChange(boolean forceCloseSocket) {
        String cur = MqttHelper.getNetworkTransportName(PrintProgressService.this);
        String prev = lastTransport;
        if (!running) return;
        boolean changed = forceCloseSocket || !cur.equals(prev);
        if (changed) routeRevision++;
        lastTransport = cur;
        mqttFailStreak = 0;
        boolean nowLan = "wifi".equalsIgnoreCase(cur) || "vpn".equalsIgnoreCase(cur);
        boolean prevLan = "wifi".equalsIgnoreCase(prev) || "vpn".equalsIgnoreCase(prev);
        if (nowLan && !prevLan) {
            UiTelemetryListener l = uiListener;
            if (l != null) {
                try { l.onWifiReconnected(); } catch (Exception ignored) {}
            }
            try { PrinterAppWidget.updateAllWidgets(this); } catch (Exception ignored) {}
        }
        SSLSocket s = mqttSocket;
        if (changed && s != null) {
            try { s.close(); } catch (Exception ignored) {}
        }
        wakeBackoff();
    }

    private void registerNetworkHandoff() {
        try {
            ConnectivityManager cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return;
            lastTransport = MqttHelper.getNetworkTransportName(this);
            netCallback = new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(Network network) {
                    handleTransportChange(false);
                }

                @Override
                public void onCapabilitiesChanged(Network network, NetworkCapabilities caps) {
                    if (caps == null) return;
                    String cur = MqttHelper.getNetworkTransportName(PrintProgressService.this);
                    if (!cur.equals(lastTransport)) {
                        handleTransportChange(true);
                    }
                }

                @Override
                public void onLost(Network network) {
                    handleTransportChange(true);
                }
            };
            cm.registerDefaultNetworkCallback(netCallback);
        } catch (Exception ignored) {}
    }

    private void unregisterNetworkHandoff() {
        if (netCallback == null) return;
        try {
            ConnectivityManager cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm != null) cm.unregisterNetworkCallback(netCallback);
        } catch (Exception ignored) {}
        netCallback = null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        ensureChannels();
        String act = intent != null ? intent.getAction() : null;

        if (ACTION_PREVIEW_LOCKSCREEN.equals(act)) {
            lockBarSuppressed = false;
            previewForced = true;
            promoteForeground(buildProgressNotification());
            refreshLockScreenNotification(true);
            if (isBambuConfigured(this) && !running) {
                startMqttBackground();
            }
            return START_STICKY;
        }

        boolean activePrintNow = "RUNNING".equals(gcodeState) || "PREPARE".equals(gcodeState) || "PAUSE".equals(gcodeState);
        boolean coolingNow = !activePrintNow && ("FINISH".equals(gcodeState) || "IDLE".equals(gcodeState))
            && bedCooldownArmed && bedTemp > bedTargetCooldownC;
        if (!activePrintNow && !coolingNow && !previewForced) {
            if (uiListener != null) {
                // Satisfy startForegroundService() contract briefly, then detach so no idle notification lingers while UI is open
                idleWatching = false;
                promoteForeground(buildWatchNotification());
                detachForeground(true);
                cancelProgressNotif();
            } else {
                idleWatching = promoteForeground(buildWatchNotification());
            }
        } else {
            promoteForeground(buildProgressNotification());
        }

        if (ACTION_STOP.equals(act)) {
            stopMqttLoop();
            detachForeground(true);
            cancelProgressNotif();
            try { stopSelf(); } catch (Exception ignored) {}
            return START_NOT_STICKY;
        }

        if (NotificationActionReceiver.ACTION_DISMISS_BAR.equals(act)) {
            dismissFromNotificationStatic(this);
            return uiListener == null ? START_NOT_STICKY : START_STICKY;
        }

        if (!isBambuConfigured(this)) {
            stopMqttLoop();
            detachForeground(true);
            cancelProgressNotif();
            try { stopSelf(); } catch (Exception ignored) {}
            return START_NOT_STICKY;
        }

        if (lockBarSuppressed && !previewForced && !idleWatching) {
            detachForeground(true);
            cancelProgressNotif();
        }

        if (ACTION_CLEAR_FINISHED.equals(act)) {
            applyClearFinishedInternal();
            return uiListener == null ? START_NOT_STICKY : START_STICKY;
        }

        if (ACTION_PUSHALL.equals(act)) {
            PrinterAppWidget.updateAllWidgets(this);
            if (running && !serial.isEmpty()) {
                if (!printerOnline || mqttSocket == null || mqttSocket.isClosed()) {
                    wakeOrRetryIfOffline();
                } else {
                    publishRequestAsync(serial, PUSHALL_PAYLOAD);
                }
            } else {
                startMqttBackground();
            }
            return START_STICKY;
        }

        if (ACTION_START_OR_RECONNECT.equals(act)) {
            boolean hasExplicitCreds = intent != null
                && (intent.hasExtra(EXTRA_HOST) || intent.hasExtra(EXTRA_PASS) || intent.hasExtra(EXTRA_SERIAL));
            String exHost = intent != null ? intent.getStringExtra(EXTRA_HOST) : null;
            String exPass = intent != null ? intent.getStringExtra(EXTRA_PASS) : null;
            String exSerial = intent != null ? intent.getStringExtra(EXTRA_SERIAL) : null;
            String nextHost = exHost != null ? exHost.trim() : "";
            String nextPass = exPass != null ? exPass.trim() : "";
            String nextSn = exSerial != null ? exSerial.trim() : "";
            boolean credsChanged = false;
            if (hasExplicitCreds) {
                if (!nextHost.isEmpty() && !nextHost.equals(activeIp)) credsChanged = true;
                if (!nextPass.isEmpty() && !nextPass.equals(activeCode)) credsChanged = true;
                if (!nextSn.equals(serial)) credsChanged = true;
                overrideIp = nextHost;
                overrideCode = nextPass;
                overrideSerial = nextSn;
                lastLanAuthFailed = false;
                lastCloudCodeRefreshMs = 0L;
            }

            // Always reload updated user prefs (bed cooldown target, notify flags, quiet hours) even if socket stays online!
            reloadUserPrefsFromStore();

            // Keep an already-live, online MQTT socket alive when JS re-invokes connectMqttAuto() on open/resume!
            if (running && printerOnline && !credsChanged && mqttSocket != null && !mqttSocket.isClosed()) {
                replayOnlineStateToUi();
                return START_STICKY;
            }
            if (running && !credsChanged && workerThread != null && workerThread.isAlive()
                    && !serial.isEmpty() && hasExplicitCreds && !lastSessionWasAuthFailed) {
                // A second WebView startup callback must not cancel an in-flight handshake.
                wakeOrRetryIfOffline();
                return START_STICKY;
            }
            startMqttBackground();
        } else if (!running) {
            startMqttBackground();
        } else if (!serial.isEmpty()) {
            publishRequestAsync(serial, PUSHALL_PAYLOAD);
        }
        return START_STICKY;
    }

    public void onTimeout(int startId) {
        stopMqttLoop();
        detachForeground(true);
        cancelProgressNotif();
        try { stopSelf(startId); } catch (Exception ignored) {}
    }

    public void onTimeout(int startId, int fgsType) {
        stopMqttLoop();
        detachForeground(true);
        cancelProgressNotif();
        try { stopSelf(startId); } catch (Exception ignored) {}
    }

    @Override
    public void onDestroy() {
        watchdogHandler.removeCallbacks(staleWatchdog);
        unregisterNetworkHandoff();
        stopMqttLoop();
        inForeground = false;
        if (instance == this) instance = null;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private boolean promoteForeground(Notification notif) {
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(NOTIF_PROGRESS_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
            } else {
                startForeground(NOTIF_PROGRESS_ID, notif);
            }
            inForeground = true;
            return true;
        } catch (Exception ignored) {
            return inForeground;
        }
    }

    private void ensureChannels() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;

            NotificationChannel prog = new NotificationChannel(
                CHANNEL_PROGRESS,
                getString(R.string.notify_live),
                NotificationManager.IMPORTANCE_LOW
            );
            prog.setDescription(getString(R.string.notify_live_about));
            prog.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
            prog.setShowBadge(false);
            nm.createNotificationChannel(prog);

            NotificationChannel alerts = new NotificationChannel(
                CHANNEL_ALERTS,
                getString(R.string.notify_alerts),
                NotificationManager.IMPORTANCE_HIGH
            );
            alerts.setDescription(getString(R.string.notify_alerts_about));
            alerts.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
            nm.createNotificationChannel(alerts);

            NotificationChannel watch = new NotificationChannel(
                CHANNEL_WATCH,
                getString(R.string.notify_watch),
                NotificationManager.IMPORTANCE_MIN
            );
            watch.setDescription(getString(R.string.notify_watch_about));
            watch.setShowBadge(false);
            nm.createNotificationChannel(watch);
        }
    }

    private volatile int workerGen = 0;

    private synchronized void stopMqttLoop() {
        running = false;
        workerGen++;
        final SSLSocket sock = mqttSocket;
        mqttSocket = null;
        if (sock != null) {
            Thread closer = new Thread(new Runnable() {
                @Override
                public void run() {
                    try { sock.close(); } catch (Exception ignored) {}
                }
            }, "bambuspool-sock-close");
            closer.setDaemon(true);
            closer.start();
        }
        if (workerThread != null) {
            wakeBackoff();
            workerThread.interrupt();
            workerThread = null;
        }
    }

    private synchronized void startMqttBackground() {
        stopMqttLoop();
        running = true;
        workerGen++;
        workerThread = new Thread(new Runnable() {
            @Override
            public void run() {
                runPersistentLoop();
            }
        }, "bambuspool-fg-mqtt");
        workerThread.setDaemon(true);
        workerThread.start();
    }

    private long currentEtaEndMs() {
        if (etaMin <= 0) {
            etaEndForMin = -1;
            etaEndMs = 0L;
            return 0L;
        }
        // Paused: remaining minutes do not decrease, so keep the end time moving with the clock.
        if (etaMin != etaEndForMin || "PAUSE".equals(gcodeState)) {
            etaEndForMin = etaMin;
            etaEndMs = System.currentTimeMillis() + etaMin * 60000L;
        }
        return etaEndMs;
    }

    private volatile long lastWidgetPushMs = 0L;
    private volatile String lastWidgetSig = "";

    private void persistSnapshotAndUpdateWidget() {
        try {
            long nowMs = System.currentTimeMillis();
            String effState = printerOnline ? gcodeState : "OFFLINE";
            String connLbl = activeConnModeLabel != null ? activeConnModeLabel : "";
            JSONObject snap = new JSONObject();
            snap.put("printerName", printerName);
            snap.put("online", printerOnline);
            snap.put("state", effState);
            snap.put("connMode", connLbl);
            snap.put("job", jobName);
            snap.put("pct", pct);
            snap.put("layer", layer);
            snap.put("totLayers", totLayers);
            snap.put("eta", etaMin);
            snap.put("finishAtMs", currentEtaEndMs());
            snap.put("noz", printerOnline ? nozzleTemp : 0.0);
            snap.put("bed", printerOnline ? bedTemp : 0.0);
            snap.put("bedTargetCooldownC", bedTargetCooldownC);
            snap.put("nextCcShort", nextColorChangeShort(isPolishPref()));
            snap.put("lastSeenMs", lastPrinterDataMs);
            snap.put("savedAtMs", nowMs);
            MqttHelper.saveLiveSnapshot(this, snap);

            // Smart state-aware widget refresh: instant on any state/progress/layer/mode change,
            // every 15s while printing or cooling PEI bed, and every 5 min while IDLE/OFFLINE to save battery.
            boolean activeOrCooling = "RUNNING".equals(effState) || "PREPARE".equals(effState) || "PAUSE".equals(effState)
                || (bedCooldownArmed && bedTemp > bedTargetCooldownC);
            long minIntervalMs = activeOrCooling ? 15000L : 300000L;
            String sig = effState + "|" + pct + "|" + layer + "|" + connLbl + "|" + (jobName != null ? jobName : "");
            if (!sig.equals(lastWidgetSig) || (nowMs - lastWidgetPushMs) >= minIntervalMs) {
                lastWidgetSig = sig;
                lastWidgetPushMs = nowMs;
                PrinterAppWidget.updateAllWidgets(this);
            }
        } catch (Exception ignored) {}
    }

    /**
     * True only for the worker thread that is currently registered. startMqttBackground() sets running=true again
     * right after stopping the previous worker, so checking `running` alone let a superseded worker (whose
     * interrupt was swallowed by a catch-all) keep looping: two MQTT connections fighting over one notification.
     */
    private boolean isCurrentWorker() {
        return running && Thread.currentThread() == workerThread;
    }

    private volatile boolean notifyPrintFinish = true;
    private volatile boolean notifyPrintFailed = true;
    private volatile boolean notifyBedCooled = true;
    private volatile boolean notifySoundPref = true;
    private volatile boolean quietHoursEnabled = false;
    private volatile String quietHoursStart = "22:00";
    private volatile String quietHoursEnd = "07:00";

    private static boolean optBoolLoose(JSONObject obj, String key, boolean defVal) {
        if (obj == null || !obj.has(key) || obj.isNull(key)) return defVal;
        Object v = obj.opt(key);
        if (v instanceof Boolean) return (Boolean) v;
        if (v instanceof Number) return ((Number) v).intValue() != 0;
        String s = String.valueOf(v).trim().toLowerCase(Locale.US);
        if (s.equals("false") || s.equals("0") || s.equals("no") || s.equals("off")) return false;
        if (s.equals("true") || s.equals("1") || s.equals("yes") || s.equals("on")) return true;
        return defVal;
    }

    private void reloadUserPrefsFromStore() {
        try {
            JSONObject store = new JSONObject(MqttHelper.loadStoreRaw(this));
            JSONObject st = store.optJSONObject("settings");
            if (st != null) {
                double bc = st.optDouble("bed_cooled_temp_c", 35.0);
                if (!Double.isNaN(bc) && bc >= 20.0 && bc <= 80.0) {
                    bedTargetCooldownC = bc;
                }
                notifyPrintFinish = optBoolLoose(st, "notify_print_finish", true);
                notifyPrintFailed = optBoolLoose(st, "notify_print_failed", true);
                notifyBedCooled = optBoolLoose(st, "notify_bed_cooled", true);
                notifySoundPref = optBoolLoose(st, "notify_sound", true);
                quietHoursEnabled = optBoolLoose(st, "quiet_hours_enabled", false);
                String qs = MqttHelper.optStr(st, "quiet_hours_start", "22:00").trim();
                String qe = MqttHelper.optStr(st, "quiet_hours_end", "07:00").trim();
                if (!qs.isEmpty()) quietHoursStart = qs;
                if (!qe.isEmpty()) quietHoursEnd = qe;
            }
        } catch (Exception ignored) {}
    }

    private boolean isQuietHoursNow() {
        if (!quietHoursEnabled) return false;
        try {
            String[] sp = quietHoursStart.split(":");
            String[] ep = quietHoursEnd.split(":");
            int sMin = Integer.parseInt(sp[0]) * 60 + (sp.length > 1 ? Integer.parseInt(sp[1]) : 0);
            int eMin = Integer.parseInt(ep[0]) * 60 + (ep.length > 1 ? Integer.parseInt(ep[1]) : 0);
            java.util.Calendar cal = java.util.Calendar.getInstance();
            int nowMin = cal.get(java.util.Calendar.HOUR_OF_DAY) * 60 + cal.get(java.util.Calendar.MINUTE);
            if (sMin == eMin) return false;
            if (sMin < eMin) return nowMin >= sMin && nowMin < eMin;
            return nowMin >= sMin || nowMin < eMin;
        } catch (Exception ignored) {
            return false;
        }
    }

    private void runPersistentLoop() {
        mqttFailStreak = 0;
        while (isCurrentWorker()) {
            long routeAtStart = routeRevision;
            long startedNs = System.nanoTime();
            boolean hadLanTelemetry = false;
            try {
                reloadUserPrefsFromStore();
                JSONObject store = new JSONObject(MqttHelper.loadStoreRaw(this));
                JSONObject pr = store.optJSONObject("printer");
                JSONObject cl = store.optJSONObject("cloud");

                if (pr != null && !"bambu".equalsIgnoreCase(MqttHelper.optStr(pr, "driver_type", "bambu"))) {
                    serial = "";
                    running = false;
                    if (!previewForced) {
                        detachForeground(true);
                        cancelProgressNotif();
                        try { stopSelf(); } catch (Exception ignored) {}
                    }
                    break;
                }

                String ip = MqttHelper.optStr(pr, "ip_address", "").trim();
                String code = MqttHelper.optStr(pr, "access_code", "").trim();
                String nextSerial = MqttHelper.optStr(pr, "serial_number", "").trim();
                if (nextSerial.isEmpty() && !overrideSerial.isEmpty()) nextSerial = overrideSerial;
                boolean sameAsOverride = overrideSerial.isEmpty() || nextSerial.equals(overrideSerial);
                if (sameAsOverride && ip.isEmpty() && !overrideIp.isEmpty()) ip = overrideIp;
                if (sameAsOverride && code.isEmpty() && !overrideCode.isEmpty()) code = overrideCode;
                if (!ip.isEmpty()) overrideIp = ip;
                if (!code.isEmpty()) overrideCode = code;
                activeIp = ip;
                activeCode = code;
                String nextPrName = MqttHelper.optStr(pr, "name", "").trim();
                printerName = !nextPrName.isEmpty() ? nextPrName : "Bambu Lab 3D";
                if (!nextSerial.equals(serial)) {
                    boolean hadPrevSerial = !serial.isEmpty();
                    serial = nextSerial;
                    lastNonOfflineState = "IDLE";
                    lastTaskId = lastSubtaskId = "";
                    lastLanAuthFailed = false;
                    lastCloudCodeRefreshMs = 0L;
                    if (!sameAsOverride) {
                        overrideIp = "";
                        overrideCode = "";
                        overrideSerial = nextSerial;
                    }
                    // Only wipe cached live telemetry on a real printer switch; preserve last-known widget snapshot on cold start/reboot!
                    if (hadPrevSerial) {
                        gcodeState = "IDLE";
                        lastState = "IDLE";
                        jobName = "";
                        pct = 0;
                        layer = 0;
                        totLayers = 0;
                        etaMin = 0;
                        nozzleTemp = 0.0;
                        bedTemp = 0.0;
                        bedCooldownArmed = false;
                        plateCleared = false;
                        lastPrinterDataMs = 0L;
                        finishSeenMs = 0L;
                        printerDataStale = false;
                        lastTelemetry = null;
                        ccSched = null;
                        ccLoadedMs = 0L;
                        persistSnapshotAndUpdateWidget();
                    }
                }

                String token = MqttHelper.optStr(cl, "token", "").trim();
                String uid = MqttHelper.optStr(cl, "uid", "").trim();
                String region = MqttHelper.optStr(cl, "region", "global").trim();
                if (region.isEmpty()) region = "global";

                if (serial.isEmpty()) {
                    lastConnDiag = "Missing printer serial_number";
                    notifyUiStatus("disconnected", "Waiting for printer setup");
                    if (!previewForced) {
                        detachForeground(true);
                        cancelProgressNotif();
                    }
                    if (uiListener == null && !previewForced) {
                        running = false;
                        try { stopSelf(); } catch (Exception ignored) {}
                        break;
                    }
                    synchronized (backoffLock) {
                        if (isCurrentWorker()) backoffLock.wait(10000L);
                    }
                    continue;
                }

                boolean lanOnly = pr != null && pr.optBoolean("lan_only", false);
                boolean hasCloudCreds = !lanOnly && !token.isEmpty() && !uid.isEmpty();
                boolean preferCloud = hasCloudCreds && pr != null && !pr.isNull("lan_only");
                PrinterMqtt lan = PrinterMqtt.localEndpoint(ip, code);
                boolean canLan = !preferCloud && lan != null && MqttHelper.canAttemptHost(this, lan.host);
                boolean connectedOk = false;
                String lanError = "";
                if (isCurrentWorker() && canLan) {
                    connectedOk = connectAndReadOnce(lan.host, lan.port, "bblp", code, serial,
                            "Home Wi-Fi (LAN)", 3000, false, false);
                    lastLanAuthFailed = lastSessionWasAuthFailed;
                    if (!connectedOk && lastLanAuthFailed && hasCloudCreds && isCurrentWorker()) {
                        String refreshed = refreshAccessCodeFromCloudIfNeeded(token, region, serial, true);
                        if (!refreshed.isEmpty() && !refreshed.equals(code) && isCurrentWorker()) {
                            activeCode = overrideCode = refreshed;
                            connectedOk = connectAndReadOnce(lan.host, lan.port, "bblp", refreshed, serial,
                                    "Home Wi-Fi (LAN)", 3000, false, false);
                            lastLanAuthFailed = lastSessionWasAuthFailed;
                        }
                    }
                    hadLanTelemetry = connectedOk;
                    if (!connectedOk) lanError = lastLanAuthFailed ? "Check LAN access code" : lastSessionError;
                }
                if (routeAtStart != routeRevision) continue;
                if (!connectedOk && isCurrentWorker() && hasCloudCreds) {
                    String cloudHost = ("china".equalsIgnoreCase(region) || "cn".equalsIgnoreCase(region))
                            ? "cn.mqtt.bambulab.com" : "us.mqtt.bambulab.com";
                    String label = MqttHelper.isOnWifiOrVpn(this) ? "Bambu Cloud MQTT" : "LTE/5G Cloud";
                    connectedOk = connectAndReadOnce(cloudHost, 8883, "u_" + uid, token, serial, label,
                            8000, false, canLan && !lastLanAuthFailed);
                    if (!connectedOk) {
                        lastConnDiag = lastSessionWasAuthFailed ? "Bambu Cloud session expired" : lastSessionError;
                    }
                } else if (!connectedOk && isCurrentWorker()) {
                    lastConnDiag = canLan ? lanError : "Check printer LAN address, access code and Wi-Fi";
                    notifyUiStatus("disconnected", lastConnDiag);
                }
                if (!isCurrentWorker()) break;
                if (connectedOk) {
                    // A long session ended; retry promptly. Bound rapid connect/drop loops.
                    mqttFailStreak = System.nanoTime() - startedNs >= 15_000_000_000L
                            ? 0 : Math.min(mqttFailStreak + 1, 5);
                } else {
                    mqttFailStreak = Math.min(mqttFailStreak + 1, 5);
                    boolean activeOrCool = "RUNNING".equals(gcodeState) || "PREPARE".equals(gcodeState)
                            || "PAUSE".equals(gcodeState) || bedCooldownArmed;
                    if (mqttFailStreak >= 2 && uiListener == null && !previewForced && !isBgWatchEnabled(this) && !activeOrCool) {
                        running = false;
                        detachForeground(true);
                        cancelProgressNotif();
                        try { stopSelf(); } catch (Exception ignored) {}
                        break;
                    }
                }
            } catch (Exception ignored) {
                mqttFailStreak = Math.min(mqttFailStreak + 1, 5);
            }

            if (isCurrentWorker()) {
                long maxBackoffMs = (uiListener != null) ? 10_000L : 60_000L;
                long delayMs = mqttFailStreak <= 1 ? 4500L : Math.min(maxBackoffMs, 4500L * (1L << Math.min(mqttFailStreak - 1, 4)));
                if (uiListener != null && !lastLanAuthFailed && !lastSessionWasAuthFailed) {
                    delayMs = PrinterMqtt.retryDelayMs(mqttFailStreak, hadLanTelemetry);
                }
                synchronized (backoffLock) {
                    if (isCurrentWorker() && routeRevision == routeAtStart) {
                        try { backoffLock.wait(delayMs); } catch (InterruptedException ie) { break; }
                    }
                }
            }
        }
    }

    private void markPrinterOfflineInternal(String modeLabel, boolean keepBroker) {
        markPrinterOfflineInternal(modeLabel, keepBroker, -1, true);
    }

    private void markPrinterOfflineInternal(String modeLabel, boolean keepBroker, int expectedGen, boolean allowStopIfIdle) {
        // Ignore superseded workers so a dying socket can never clobber a newer active session.
        if (expectedGen >= 0 && expectedGen != workerGen) {
            return;
        }
        boolean wasOnline = printerOnline;
        printerOnline = false;
        brokerConnected = keepBroker;
        gcodeState = "OFFLINE";
        lastState = "OFFLINE";
        nozzleTemp = 0.0;
        bedTemp = 0.0;
        etaMin = 0;
        persistSnapshotAndUpdateWidget();
        if (idleWatching && inForeground) {
            try { promoteForeground(buildWatchNotification()); } catch (Exception ignored) {}
        }
        // Deliver status to WebView from worker, pinger, or staleWatchdog as long as session generation matches.
        if (running && (expectedGen < 0 || expectedGen == workerGen)) {
            notifyUiStatus(keepBroker ? "printer_offline" : "disconnected", modeLabel != null ? modeLabel : "");
        }
        if (allowStopIfIdle && !previewForced && inForeground) {
            if ((wasOnline && !idleWatching) || (uiListener == null && !isBgWatchEnabled(this))) {
                finishIdleNotification();
            }
        }
    }

    private volatile long lastCloudCodeFailMs = 0L;

    private String refreshAccessCodeFromCloudIfNeeded(String token, String region, String targetSn, boolean force) {
        if (token == null || token.isEmpty() || targetSn == null || targetSn.isEmpty()) return "";
        long now = System.currentTimeMillis();
        long minInterval = force ? 60_000L : 300_000L;
        if ((now - lastCloudCodeRefreshMs) < minInterval) return "";
        if (!force && (now - lastCloudCodeFailMs) < 15_000L) return "";
        try {
            String host = ("china".equalsIgnoreCase(region) || "cn".equalsIgnoreCase(region))
                    ? "https://api.bambulab.cn" : "https://api.bambulab.com";
            MqttHelper.HttpsRawResult res = MqttHelper.httpsViaDirectIpSni(
                this, "GET", new URL(host + "/v1/iot-service/api/user/bind"), "", token, false
            );
            if (res == null || res.status < 200 || res.status >= 300 || res.body == null || res.body.isEmpty()) {
                lastCloudCodeFailMs = now;
                return "";
            }
            lastCloudCodeRefreshMs = now;
            JSONObject root = new JSONObject(res.body);
            JSONArray devs = root.optJSONArray("devices");
            if (devs == null) return "";
            for (int i = 0; i < devs.length(); i++) {
                JSONObject d = devs.optJSONObject(i);
                if (d == null) continue;
                String devId = MqttHelper.optStr(d, "dev_id", "").trim();
                if (targetSn.equalsIgnoreCase(devId)) {
                    String newCode = MqttHelper.optStr(d, "dev_access_code", "").trim();
                    if (!newCode.isEmpty()) {
                        try {
                            JSONObject stObj = new JSONObject(MqttHelper.loadStoreRaw(this));
                            JSONObject prObj = stObj.optJSONObject("printer");
                            if (prObj != null && targetSn.equalsIgnoreCase(prObj.optString("serial_number"))) {
                                prObj.put("access_code", newCode);
                            }
                            JSONArray plist = stObj.optJSONArray("printers_list");
                            if (plist != null) {
                                for (int j = 0; j < plist.length(); j++) {
                                    JSONObject pItem = plist.optJSONObject(j);
                                    if (pItem != null && targetSn.equalsIgnoreCase(MqttHelper.optStr(pItem, "serial_number", "").trim())) {
                                        pItem.put("access_code", newCode);
                                    }
                                }
                            }
                            MqttHelper.saveStoreRaw(this, stObj.toString());
                        } catch (Exception ignored) {}
                        UiTelemetryListener l = uiListener;
                        if (l != null) {
                            try { l.onAccessCodeRefreshed(targetSn, newCode); } catch (Exception ignored) {}
                        }
                        return newCode;
                    }
                }
            }
        } catch (Exception ignored) {}
        return "";
    }

    private boolean connectAndReadOnce(String host, int port, String user, String pass, String sn, String modeLabel, int timeoutMs, boolean suppressOfflineOnFail, final boolean canRetryLan) {
        SSLSocket sock = null;
        final int myGen = workerGen;
        final boolean isCloudBroker = !"bblp".equals(user);
        final AtomicBoolean receivedState = new AtomicBoolean(false);
        lastSessionWasAuthFailed = false;
        lastSessionError = "";
        try {
            sock = MqttHelper.connectTlsWithSni(this, host, port, timeoutMs);
            if (!isCurrentWorker() || myGen != workerGen) {
                try { sock.close(); } catch (Exception ignored) {}
                return false;
            }

            final OutputStream out = sock.getOutputStream();
            DataInputStream in = new DataInputStream(sock.getInputStream());

            sock.setSoTimeout(timeoutMs);
            int rc = PrinterMqtt.subscribe(sock, user, pass, sn);
            if (rc != 0) {
                lastSessionWasAuthFailed = rc == 4 || rc == 5;
                lastSessionError = "CONNACK rc=" + rc;
                if (isCurrentWorker() && myGen == workerGen) {
                    notifyUiStatus(isCloudBroker && lastSessionWasAuthFailed ? "auth_failed" : "disconnected", modeLabel);
                }
                return false;
            }
            if (!isCurrentWorker() || myGen != workerGen) return false;
            // A sleeping LAN printer can be quiet but its broker still answers
            // PINGREQ. Allow two missed pings before replacing a silent socket.
            sock.setSoTimeout(isCloudBroker ? 90_000 : 12_000);
            mqttSocket = sock;

            final long sessionConnectMs = System.currentTimeMillis();
            brokerConnected = true;
            isCloudModeSession = isCloudBroker;
            brokerConnectedSinceMs = sessionConnectMs;
            activeConnModeLabel = modeLabel;
            lastConnDiag = "Connected via " + modeLabel + " (" + host + ":" + port + ")";

            // Neither LAN nor cloud login proves that the report topic works.
            printerOnline = false;
            if (isCurrentWorker() && myGen == workerGen) notifyUiStatus("broker_connected", modeLabel);

            final SSLSocket activeSock = sock;
            final String sessionSn = sn;
            Thread pinger = new Thread(new Runnable() {
                @Override
                public void run() {
                    long lastProbeSentMs = sessionConnectMs;
                    long offlineSinceMs = sessionConnectMs;
                    boolean offlineNotifiedThisSession = false;
                    // Recover a lost first state without waiting for the normal heartbeat.
                    // This is read-only. Never replay a user's printer control command.
                    try {
                        long[] waits = isCloudBroker ? new long[]{3000L} : new long[]{800L, 1700L, 5500L};
                        for (long pause : waits) {
                            Thread.sleep(pause);
                            if (!running || myGen != workerGen || mqttSocket != activeSock || activeSock.isClosed()) return;
                            if (receivedState.get()) break;
                            if (!isCloudBroker && pause == 5500L) {
                                activeSock.close();
                                return;
                            }
                            synchronized (out) {
                                out.write(MqttHelper.buildPublishPacket("device/" + sessionSn + "/request", PUSHALL_PAYLOAD));
                                out.flush();
                            }
                        }
                    } catch (Exception firstReportError) {
                        try { activeSock.close(); } catch (Exception ignored) {}
                        return;
                    }
                    while (running && myGen == workerGen && mqttSocket == activeSock && !activeSock.isClosed()) {
                        try {
                            Thread.sleep(isCloudBroker ? 16_000L : 5_000L);
                            if (!running || myGen != workerGen || mqttSocket != activeSock || activeSock.isClosed()) break;
                            synchronized (out) {
                                out.write(new byte[]{(byte) 0xC0, 0x00});
                                out.flush();
                            }
                            long now = System.currentTimeMillis();
                            long lastRx = lastPrinterDataMs;
                            if (isCloudBroker) {
                                boolean gotSessionMsg = lastRx >= sessionConnectMs;
                                if (!gotSessionMsg) {
                                    if (!offlineNotifiedThisSession && (now - sessionConnectMs) >= 15_000L) {
                                        offlineNotifiedThisSession = true;
                                        offlineSinceMs = now;
                                        markPrinterOfflineInternal(modeLabel, true, myGen, true);
                                    }
                                    // Periodically re-probe pushall while offline, and on home Wi-Fi retry LAN every ~25s ONLY if LAN is configured & valid
                                    if ((now - lastProbeSentMs) >= 20_000L) {
                                        lastProbeSentMs = now;
                                        synchronized (out) {
                                            out.write(MqttHelper.buildPublishPacket("device/" + sessionSn + "/request", PUSHALL_PAYLOAD));
                                            out.flush();
                                        }
                                    }
                                    if (canRetryLan && MqttHelper.isOnWifiOrVpn(PrintProgressService.this) && (now - sessionConnectMs) >= 25_000L) {
                                        try { activeSock.close(); } catch (Exception ignored) {}
                                        break;
                                    }
                                } else if (printerOnline) {
                                    offlineNotifiedThisSession = false;
                                    long silentMs = now - lastRx;
                                    if (silentMs >= 48_000L && lastProbeSentMs < lastRx) {
                                        lastProbeSentMs = now;
                                        synchronized (out) {
                                            out.write(MqttHelper.buildPublishPacket("device/" + sessionSn + "/request", PUSHALL_PAYLOAD));
                                            out.flush();
                                        }
                                    } else if (silentMs >= 72_000L) {
                                        offlineNotifiedThisSession = true;
                                        offlineSinceMs = now;
                                        markPrinterOfflineInternal(modeLabel, true, myGen, true);
                                    }
                                } else {
                                    // Printer went offline mid-session: keep re-probing PUSHALL every 20s & retry LAN every 25s on Wi-Fi if LAN is valid!
                                    if ((now - lastProbeSentMs) >= 20_000L) {
                                        lastProbeSentMs = now;
                                        synchronized (out) {
                                            out.write(MqttHelper.buildPublishPacket("device/" + sessionSn + "/request", PUSHALL_PAYLOAD));
                                            out.flush();
                                        }
                                    }
                                    if (canRetryLan && MqttHelper.isOnWifiOrVpn(PrintProgressService.this) && (now - offlineSinceMs) >= 25_000L) {
                                        try { activeSock.close(); } catch (Exception ignored) {}
                                        break;
                                    }
                                }
                            } else {
                                // A PING reply alone cannot confirm progress on an active print.
                                boolean active = "RUNNING".equals(gcodeState) || "PREPARE".equals(gcodeState)
                                        || "PAUSE".equals(gcodeState);
                                long silentMs = now - Math.max(lastRx, sessionConnectMs);
                                if (silentMs >= (active ? 10_000L : 48_000L) && lastProbeSentMs < Math.max(lastRx, sessionConnectMs)) {
                                    lastProbeSentMs = now;
                                    synchronized (out) {
                                        out.write(MqttHelper.buildPublishPacket("device/" + sessionSn + "/request", PUSHALL_PAYLOAD));
                                        out.flush();
                                    }
                                } else if (silentMs >= (active ? 20_000L : 72_000L)) {
                                    try { activeSock.close(); } catch (Exception ignored) {}
                                    break;
                                }
                            }
                        } catch (Exception e) {
                            break;
                        }
                    }
                }
            });
            pinger.setDaemon(true);
            pinger.start();

            while (isCurrentWorker() && myGen == workerGen && !sock.isClosed()) {
                int hdr = in.readUnsignedByte();
                int rlen = MqttHelper.readVarLen(in);
                if (rlen < 0 || rlen > 4 * 1024 * 1024) {
                    throw new java.io.IOException("MQTT packet too large: " + rlen);
                }
                byte[] payload = new byte[rlen];
                in.readFully(payload);

                int packetType = (hdr >> 4) & 0x0F;
                if (packetType == 3 && rlen > 2) {
                    int tlen = ((payload[0] & 0xFF) << 8) | (payload[1] & 0xFF);
                    int offset = 2 + tlen;
                    int qos = (hdr >> 1) & 0x03;
                    if (qos > 0) offset += 2;
                    if (offset < rlen) {
                        // A blocking read can finish after the active printer has changed.
                        if (myGen != workerGen || mqttSocket != activeSock || !sessionSn.equals(serial)) break;
                        String topic = new String(payload, 2, tlen, StandardCharsets.UTF_8);
                        if (!topic.equals("device/" + sessionSn + "/report")) continue;
                        String jsonMsg = new String(payload, offset, rlen - offset, StandardCharsets.UTF_8);
                        handleIncomingTelemetry(topic, jsonMsg, receivedState);
                    }
                }
            }
            return receivedState.get();
        } catch (Exception e) {
            if (!isCurrentWorker() || myGen != workerGen) return false;
            String errMsg = e.getMessage();
            lastSessionError = (errMsg != null && !errMsg.trim().isEmpty())
                    ? (e.getClass().getSimpleName() + ": " + errMsg.trim())
                    : e.getClass().getSimpleName();
            if (!suppressOfflineOnFail) {
                markPrinterOfflineInternal(modeLabel, false, myGen, false);
            }
            return receivedState.get();
        } finally {
            if (myGen == workerGen) {
                brokerConnected = false;
            }
            if (sock != null) {
                try { sock.close(); } catch (Exception ignored) {}
            }
        }
    }

    private void notifyUiStatus(String st, String mode) {
        UiTelemetryListener l = uiListener;
        if (l != null) {
            try { l.onStatus(st, mode); } catch (Exception ignored) {}
        }
    }

    public void publishRequestAsync(final String sn, final String commandJson) {
        if (sn == null || sn.isEmpty() || commandJson == null) return;
        Thread t = new Thread(new Runnable() {
            @Override
            public void run() {
                publishRequest(sn, commandJson);
            }
        }, "bambuspool-mqtt-pub");
        t.setDaemon(true);
        t.start();
    }

    public boolean publishRequest(final String sn, final String commandJson) {
        if (sn == null || sn.isEmpty() || !sn.equals(serial) || commandJson == null) return false;
        if (Looper.myLooper() == Looper.getMainLooper()) {
            SSLSocket s = mqttSocket;
            if (s == null || s.isClosed()) return false;
            publishRequestAsync(sn, commandJson);
            return true;
        }
        try {
            SSLSocket s = mqttSocket;
            if (s == null || s.isClosed()) return false;
            OutputStream out = s.getOutputStream();
            synchronized (out) {
                out.write(MqttHelper.buildPublishPacket("device/" + sn + "/request", commandJson));
                out.flush();
            }
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    private static boolean hasPrinterReading(JSONObject pr) {
        if (pr == null) return false;
        Object state = pr.opt("gcode_state");
        if (state instanceof String && !((String) state).trim().isEmpty()) return true;
        for (String key : new String[]{"mc_percent", "nozzle_temper", "bed_temper", "layer_num"}) {
            if (Double.isFinite(pr.optDouble(key, Double.NaN))) return true;
        }
        JSONObject ams = pr.optJSONObject("ams");
        JSONObject tray = pr.optJSONObject("vt_tray");
        return (ams != null && ams.length() > 0) || (tray != null && tray.length() > 0);
    }

    private void handleIncomingTelemetry(String topic, String jsonStr, AtomicBoolean receivedState) {
        long receivedMs = System.currentTimeMillis();
        UiTelemetryListener l = uiListener;
        if (l != null) {
            try { l.onMqttPayload(topic, jsonStr, receivedMs); } catch (Exception ignored) {}
        }

        try {
            JSONObject root = new JSONObject(jsonStr);
            JSONObject pr = root.optJSONObject("print");
            // Version replies and command acknowledgements must not suppress the
            // next pushall or replace the last usable dashboard frame on resume.
            if (!hasPrinterReading(pr)) return;
            lastTelemetry = new TelemetryFrame(topic, jsonStr, receivedMs);
            receivedState.set(true);

            boolean cameOnline = !printerOnline;
            printerOnline = true;
            lastPrinterDataMs = receivedMs;
            if (cameOnline) {
                if ("OFFLINE".equals(gcodeState)) gcodeState = "IDLE";
                notifyUiStatus("connected", (activeConnModeLabel != null && !activeConnModeLabel.isEmpty()) ? activeConnModeLabel : "MQTT");
                if (idleWatching && inForeground) {
                    try { promoteForeground(buildWatchNotification()); } catch (Exception ignored) {}
                }
            }
            boolean changed = cameOnline;
            boolean stateJustChanged = cameOnline;
            if (printerDataStale) {
                printerDataStale = false;
                stateJustChanged = true; // redraw without the "no data" warning
                changed = true;
                boolean stillActive = "RUNNING".equals(gcodeState) || "PREPARE".equals(gcodeState) || "PAUSE".equals(gcodeState);
                if (stillActive && !lockBarSuppressed) {
                    try { promoteForeground(buildProgressNotification()); } catch (Exception ignored) {}
                }
            }
            if (pr.has("nozzle_temper")) { nozzleTemp = pr.optDouble("nozzle_temper", nozzleTemp); changed = true; }
            if (pr.has("nozzle_target_temper")) { nozzleTarget = pr.optDouble("nozzle_target_temper", nozzleTarget); }
            if (pr.has("bed_temper")) { bedTemp = pr.optDouble("bed_temper", bedTemp); changed = true; }
            if (pr.has("bed_target_temper")) { bedTarget = pr.optDouble("bed_target_temper", bedTarget); }

            String rawState = pr.has("gcode_state") ? MqttHelper.optStr(pr, "gcode_state", "").toUpperCase(Locale.ROOT) : "";
            boolean isClearedFinish = plateCleared && ("FINISH".equals(rawState) || (rawState.isEmpty() && "IDLE".equals(gcodeState)));
            if (!isClearedFinish) {
                String task = MqttHelper.optStr(pr, "task_id", "").trim();
                String id = MqttHelper.optStr(pr, "subtask_id", "").trim();
                if ("0".equals(task) || "-1".equals(task)) task = "";
                if ("0".equals(id) || "-1".equals(id)) id = "";
                boolean newId = !id.isEmpty() && !"0".equals(id) && !lastSubtaskId.isEmpty()
                        && !"0".equals(lastSubtaskId) && !lastSubtaskId.equals(id);
                boolean starting = "PREPARE".equals(rawState) || "RUNNING".equals(rawState) || "PAUSE".equals(rawState);
                boolean newTask = !task.isEmpty() && !lastTaskId.isEmpty() && !lastTaskId.equals(task);
                if (starting && (newTask || newId || "IDLE".equals(lastNonOfflineState)
                        || "FINISH".equals(lastNonOfflineState) || "FAILED".equals(lastNonOfflineState))) {
                    pct = etaMin = layer = totLayers = 0;
                    maxPctInPrint = maxLayerInPrint = 0;
                    maxBedTempInPrint = 0.0;
                    bedCooldownStartC = 0.0;
                    jobName = lastSubtaskId = lastTaskId = "";
                    getSharedPreferences("print_result", MODE_PRIVATE).edit().remove("last").apply();
                }
                if (!id.isEmpty()) lastSubtaskId = id;
                if (!task.isEmpty()) lastTaskId = task;
                if (("FINISH".equals(rawState) || "FAILED".equals(rawState))
                        && (!rawState.equals(lastNonOfflineState) || newId || newTask)
                        && (!lastSubtaskId.isEmpty() || !lastTaskId.isEmpty())) {
                    saveJobResult(rawState, receivedMs);
                }
                if (pr.has("mc_percent")) { pct = pr.optInt("mc_percent", pct); changed = true; }
                if (pr.has("mc_remaining_time")) { etaMin = pr.optInt("mc_remaining_time", etaMin); changed = true; }
                if (pr.has("layer_num")) { layer = pr.optInt("layer_num", layer); changed = true; }
                if ("PREPARE".equals(rawState.isEmpty() ? gcodeState : rawState)) {
                    if (pct >= 99) pct = 0;
                    if (pct == 0 && layer > 1) layer = 0;
                }
                if (pr.optInt("total_layer_num", 0) > 0) { totLayers = pr.optInt("total_layer_num", totLayers); changed = true; }
                String subName = MqttHelper.optStr(pr, "subtask_name", "").trim();
                if (!subName.isEmpty()) { jobName = subName; changed = true; }
            }

            if (pr.has("gcode_state")) {
                String ns = rawState.isEmpty() ? gcodeState : rawState;
                if (!ns.isEmpty()) {
                    if (plateCleared && "FINISH".equals(ns)) {
                        ns = "IDLE";
                        pct = 0;
                        layer = 0;
                        totLayers = 0;
                        etaMin = 0;
                        jobName = "";
                    } else if ("RUNNING".equals(ns) || "PREPARE".equals(ns) || "PAUSE".equals(ns)) {
                        plateCleared = false;
                    }
                    if (!ns.equals(lastState)) {
                        stateJustChanged = true;
                    }
                    String prevEffectiveState = "OFFLINE".equals(lastState) ? lastNonOfflineState : lastState;
                    boolean wasActivePrint = "RUNNING".equals(prevEffectiveState) || "PREPARE".equals(prevEffectiveState) || "PAUSE".equals(prevEffectiveState);
                    gcodeState = ns;
                    if ("RUNNING".equals(ns) || "PREPARE".equals(ns) || "PAUSE".equals(ns)) {
                        if ("RUNNING".equals(ns) || "PAUSE".equals(ns)) {
                            if (pct > maxPctInPrint) maxPctInPrint = pct;
                            if (layer > maxLayerInPrint) maxLayerInPrint = layer;
                            if (bedTemp > maxBedTempInPrint) maxBedTempInPrint = bedTemp;
                        }
                        if ("RUNNING".equals(ns) || "PREPARE".equals(ns)) {
                            bedCooldownArmed = true;
                        }
                        if (!wasActivePrint && lockBarSuppressed) {
                            lockBarSuppressed = false;
                            idleWatching = false;
                            promoteForeground(buildProgressNotification());
                        } else if ((idleWatching || !inForeground) && !lockBarSuppressed) {
                            idleWatching = false;
                            promoteForeground(buildProgressNotification());
                        }
                    }
                    boolean likelyCompletedOnIdle = wasActivePrint && "IDLE".equals(ns) && (
                        maxPctInPrint >= 98
                        || (totLayers > 0 && maxLayerInPrint >= totLayers && maxPctInPrint >= 90)
                        || (maxPctInPrint >= 95 && nozzleTarget <= 0.1 && bedTarget <= 0.1)
                    );
                    if ((wasActivePrint && "FINISH".equals(ns)) || likelyCompletedOnIdle) {
                        if (likelyCompletedOnIdle) {
                            ns = "FINISH";
                            gcodeState = "FINISH";
                            if (!lastSubtaskId.isEmpty() || !lastTaskId.isEmpty()) {
                                saveJobResult("FINISH", receivedMs);
                            }
                        }
                        finishSeenMs = System.currentTimeMillis();
                        pct = 100;
                        etaMin = 0;
                        reloadUserPrefsFromStore();
                        bedCooldownStartC = Math.max(maxBedTempInPrint, Math.max(bedTemp, bedTargetCooldownC + 5.0));
                        bedCooldownArmed = bedTemp > bedTargetCooldownC;
                        if (notifyPrintFinish) {
                            boolean pl = isPolishPref();
                            fireHighAlert(
                                pl ? "✅ Wydruk zakończony!" : "✅ Print completed!",
                                pl
                                    ? ((jobName.isEmpty() ? "Model" : jobName) + " gotowy. Czekam aż stół ostygnie poniżej " + Math.round(bedTargetCooldownC) + "°C.")
                                    : ((jobName.isEmpty() ? "Model" : jobName) + " finished. Waiting for build plate to cool ≤ " + Math.round(bedTargetCooldownC) + "°C.")
                            );
                        }
                    } else if (!wasActivePrint && "FINISH".equals(ns) && !plateCleared && bedTemp > bedTargetCooldownC && !bedCooldownArmed) {
                        reloadUserPrefsFromStore();
                        if (bedTemp > bedTargetCooldownC) {
                            bedCooldownArmed = true;
                            bedCooldownStartC = Math.max(bedCooldownStartC, Math.max(bedTemp, bedTargetCooldownC + 5.0));
                        }
                    } else if (wasActivePrint && "FAILED".equals(ns)) {
                        etaMin = 0;
                        bedCooldownArmed = false;
                        bedCooldownStartC = 0.0;
                        reloadUserPrefsFromStore();
                        if (notifyPrintFailed) {
                            boolean pl = isPolishPref();
                            fireHighAlert(
                                pl ? "⚠️ Wydruk zatrzymany / błąd!" : "⚠️ Print stopped / failed!",
                                pl
                                    ? ("Sprawdź drukarkę " + printerName + " (" + jobName + ").")
                                    : ("Check printer " + printerName + " (" + jobName + ").")
                            );
                        }
                    } else if (wasActivePrint && "IDLE".equals(ns)) {
                        etaMin = 0;
                        bedCooldownArmed = false;
                        bedCooldownStartC = 0.0;
                    }
                    lastState = ns;
                    if (!"OFFLINE".equals(ns)) {
                        lastNonOfflineState = ns;
                    }
                    changed = true;
                }
            }

            if ("FINISH".equals(gcodeState) || "IDLE".equals(gcodeState) || "FAILED".equals(gcodeState)) {
                if (etaMin != 0) {
                    etaMin = 0;
                    changed = true;
                }
                if ("FINISH".equals(gcodeState) && pct < 100 && !jobName.isEmpty()) {
                    pct = 100;
                    changed = true;
                }
            }

            if (!changed) return;

            persistSnapshotAndUpdateWidget();

            boolean isActivePrint = "RUNNING".equals(gcodeState) || "PREPARE".equals(gcodeState) || "PAUSE".equals(gcodeState);
            boolean isCoolingAfterPrint = ("FINISH".equals(gcodeState) || "IDLE".equals(gcodeState))
                && bedCooldownArmed && bedTemp > bedTargetCooldownC;

            if (!isActivePrint && bedCooldownArmed && bedTemp > 1.0 && bedTemp <= bedTargetCooldownC) {
                bedCooldownArmed = false;
                previewForced = false;
                etaMin = 0;
                reloadUserPrefsFromStore();
                if (notifyBedCooled) {
                    boolean pl = isPolishPref();
                    fireHighAlert(
                        pl
                            ? String.format(Locale.US, "❄️ Stół PEI wystygł (%.1f°C)!", bedTemp)
                            : String.format(Locale.US, "❄️ Build plate cooled (%.1f°C)!", bedTemp),
                        pl
                            ? "Możesz bezpiecznie zdjąć wydruk ze stołu — drukarka gotowa na kolejny druk."
                            : "Safe to remove print — build plate is ready for your next job."
                    );
                }
                if (uiListener == null && isBgWatchEnabled(this)) {
                    enterIdleWatch();
                } else if (uiListener == null) {
                    stopMqttLoop();
                    detachForeground(true);
                    cancelProgressNotif();
                    stopSelf();
                } else {
                    idleWatching = false;
                    detachForeground(true);
                    cancelProgressNotif();
                }
                return;
            }

            if (isActivePrint || isCoolingAfterPrint || previewForced) {
                refreshLockScreenNotification(stateJustChanged);
            } else {
                if (uiListener == null && isBgWatchEnabled(this)) {
                    enterIdleWatch();
                } else if (uiListener == null) {
                    stopMqttLoop();
                    detachForeground(true);
                    cancelProgressNotif();
                    stopSelf();
                } else {
                    idleWatching = false;
                    detachForeground(true);
                    cancelProgressNotif();
                }
            }
        } catch (Exception ignored) {}
    }

    private volatile boolean idleWatching = false;

    /** Idle with the app closed and background watch on: stay connected behind a silent minimised notification. */
    void enterIdleWatch() {
        if (idleWatching && inForeground && running) return; // already showing the watch card (idle telemetry arrives every few s)
        previewForced = false;
        idleWatching = promoteForeground(buildWatchNotification());
        if (!running) startMqttBackground();
    }

    private Notification buildWatchNotification() {
        boolean pl = isPolishPref();
        boolean activePrintNow = "RUNNING".equals(gcodeState) || "PREPARE".equals(gcodeState) || "PAUSE".equals(gcodeState);
        Intent openIntent = new Intent(this, MainActivity.class);
        openIntent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent openPi = PendingIntent.getActivity(this, 1, openIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            ? new Notification.Builder(this, CHANNEL_WATCH)
            : new Notification.Builder(this);
        String title;
        String body;
        if (!printerOnline) {
            String lastTxt = lastPrinterDataMs > 0L ? PrinterAppWidget.formatClock(lastPrinterDataMs, pl) : "";
            title = "🔴 " + printerName + " — Offline";
            body = lastTxt.isEmpty()
                ? (pl ? "Drukarka offline — czuwam w tle i połączę po włączeniu." : "Printer offline — watching in background until powered on.")
                : (pl ? ("Drukarka offline (ostatnio " + lastTxt + ") — czuwam w tle.") : ("Printer offline (last seen " + lastTxt + ") — watching in background."));
        } else if (activePrintNow) {
            title = "🟢 " + printerName + (pl ? " — Online (druk)" : " — Online (printing)");
            body = pl
                ? (printerName + " drukuje w tle — powiadomię po zakończeniu wydruku.")
                : (printerName + " printing in background — you'll be notified when finished.");
        } else {
            title = "🟢 " + printerName + (pl ? " — Online" : " — Online");
            body = pl
                ? (printerName + " online i wolna — dam znać, gdy ruszy wydruk.")
                : (printerName + " online & idle — you'll be told when a print starts.");
        }
        b.setSmallIcon(android.R.drawable.stat_sys_upload_done)
            .setContentTitle(title)
            .setContentText(body)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setShowWhen(false)
            .setContentIntent(openPi);
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) b.setPriority(Notification.PRIORITY_MIN);
        return b.build();
    }

    private volatile long ccLoadedMs = 0L;
    private volatile JSONObject ccSched = null;

    /**
     * "🎨 Change in 12 min (23:04) → A2 • 5 left" from the colour-change schedule the app cached in its store
     * (store.cc_sched, written while the PC was reachable). Counted from the printer's own remaining time, so it
     * keeps working on LTE / with the PC off.
     */
    private static String ccPhysicalTrayKey(JSONObject obj) {
        if (obj == null) return "";
        if (!obj.isNull("ams_id") && !obj.isNull("slot_id")) {
            return "t:" + obj.optInt("ams_id", -1) + ":" + obj.optInt("slot_id", -1);
        }
        String lbl = MqttHelper.optStr(obj, "slot_label", "").trim().toUpperCase(Locale.ROOT);
        if (!lbl.isEmpty()) return "l:" + lbl;
        return "f:" + obj.optInt("filament", 0);
    }

    private String nextColorChangeText(boolean pl) {
        try {
            long now = System.currentTimeMillis();
            if (now - ccLoadedMs > 30_000L) {
                ccLoadedMs = now;
                JSONObject store = new JSONObject(MqttHelper.loadStoreRaw(this));
                ccSched = store.optJSONObject("cc_sched");
            }
            JSONObject sched = ccSched;
            if (sched == null || etaMin <= 0 || jobName.isEmpty()) return "";
            if (!jobName.equals(MqttHelper.optStr(sched, "job", ""))) return "";
            org.json.JSONArray arr = sched.optJSONArray("schedule");
            if (arr == null || arr.length() == 0) return "";
            String prevKey = ccPhysicalTrayKey(sched.optJSONObject("start"));
            java.util.HashSet<String> seenKeys = new java.util.HashSet<>();
            if (!prevKey.isEmpty()) seenKeys.add(prevKey);
            double tf = sched.optDouble("time_factor", 1.0);
            if (!(tf > 0.5 && tf < 2.0)) tf = 1.0;
            int totalMin = Math.max(sched.optInt("total_min", 0), etaMin);
            int slicerCur = layer <= 0 ? totalMin : Math.min(totalMin, Math.max(1, (int) Math.round(etaMin / tf)));
            JSONObject next = null;
            int totalReal = 0;
            int left = 0;
            for (int i = 0; i < arr.length(); i++) {
                JSONObject c = arr.optJSONObject(i);
                if (c == null) continue;
                String key = ccPhysicalTrayKey(c);
                if (!key.isEmpty()) seenKeys.add(key);
                if (!prevKey.isEmpty() && key.equals(prevKey)) continue;
                prevKey = key;
                totalReal++;
                int cLayer = c.optInt("layer", 0);
                if (cLayer < layer || (cLayer == layer && c.optInt("remaining_min", 0) >= slicerCur)) continue;
                left++;
                if (next == null) next = c;
            }
            if (totalReal == 0 || seenKeys.size() <= 1) return "";
            if (next == null) return pl ? "🎨 Wszystkie zmiany koloru za nami" : "🎨 All colour changes done";
            int mins;
            if (slicerCur > 0) {
                mins = (int) Math.round(etaMin * (Math.max(0, slicerCur - next.optInt("remaining_min", 0)) / (double) slicerCur));
            } else {
                mins = (int) Math.round(Math.max(0, etaMin - next.optInt("remaining_min", 0)) * tf);
            }
            String at = PrinterAppWidget.formatClock(now + mins * 60_000L, pl);
            String target = MqttHelper.optStr(next, "slot_label", "").trim();
            if (target.isEmpty()) target = "F" + next.optInt("filament", 0);
            String in = mins < 1 ? (pl ? "teraz" : "now") : (mins < 60 ? mins + " min" : (mins / 60) + " h " + (mins % 60) + " min");
            return pl
                ? ("🎨 Zmiana koloru za " + in + " (" + at + ") → " + target + " • zostało " + left)
                : ("🎨 Colour change in " + in + " (" + at + ") → " + target + " • " + left + " left");
        } catch (Exception e) {
            return "";
        }
    }

    private String nextColorChangeShort(boolean pl) {
        try {
            if (!"RUNNING".equals(gcodeState) && !"PREPARE".equals(gcodeState) && !"PAUSE".equals(gcodeState)) return "";
            long now = System.currentTimeMillis();
            if (now - ccLoadedMs > 30_000L) {
                ccLoadedMs = now;
                JSONObject store = new JSONObject(MqttHelper.loadStoreRaw(this));
                ccSched = store.optJSONObject("cc_sched");
            }
            JSONObject sched = ccSched;
            if (sched == null || etaMin <= 0 || jobName.isEmpty()) return "";
            if (!jobName.equals(MqttHelper.optStr(sched, "job", ""))) return "";
            org.json.JSONArray arr = sched.optJSONArray("schedule");
            if (arr == null || arr.length() == 0) return "";
            String prevKey = ccPhysicalTrayKey(sched.optJSONObject("start"));
            java.util.HashSet<String> seenKeys = new java.util.HashSet<>();
            if (!prevKey.isEmpty()) seenKeys.add(prevKey);
            double tf = sched.optDouble("time_factor", 1.0);
            if (!(tf > 0.5 && tf < 2.0)) tf = 1.0;
            int totalMin = Math.max(sched.optInt("total_min", 0), etaMin);
            int slicerCur = layer <= 0 ? totalMin : Math.min(totalMin, Math.max(1, (int) Math.round(etaMin / tf)));
            JSONObject next = null;
            int totalReal = 0;
            for (int i = 0; i < arr.length(); i++) {
                JSONObject c = arr.optJSONObject(i);
                if (c == null) continue;
                String key = ccPhysicalTrayKey(c);
                if (!key.isEmpty()) seenKeys.add(key);
                if (!prevKey.isEmpty() && key.equals(prevKey)) continue;
                prevKey = key;
                totalReal++;
                int cLayer = c.optInt("layer", 0);
                if (cLayer < layer || (cLayer == layer && c.optInt("remaining_min", 0) >= slicerCur)) continue;
                if (next == null) next = c;
            }
            if (totalReal == 0 || seenKeys.size() <= 1 || next == null) return "";
            int mins = slicerCur > 0
                ? (int) Math.round(etaMin * (Math.max(0, slicerCur - next.optInt("remaining_min", 0)) / (double) slicerCur))
                : (int) Math.round(Math.max(0, etaMin - next.optInt("remaining_min", 0)) * tf);
            String target = MqttHelper.optStr(next, "slot_label", "").trim();
            if (target.isEmpty()) target = "F" + next.optInt("filament", 0);
            String in = mins < 1 ? (pl ? "teraz" : "now") : (mins < 60 ? (mins + "m") : ((mins / 60) + "h" + (mins % 60) + "m"));
            return "🎨 →" + target + " " + in;
        } catch (Exception e) {
            return "";
        }
    }

    private void refreshLockScreenNotification(boolean forceNow) {
        if (idleWatching) return;
        if (lockBarSuppressed && !previewForced) {
            cancelProgressNotif();
            return;
        }
        long now = System.currentTimeMillis();
        if (!forceNow && (now - lastUiNotifMs) < 2500) return;
        lastUiNotifMs = now;
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) {
                nm.notify(NOTIF_PROGRESS_ID, buildProgressNotification());
            }
        } catch (Exception ignored) {}
    }

    private boolean isPolishPref() {
        try {
            JSONObject root = new JSONObject(MqttHelper.loadStoreRaw(this));
            JSONObject st = root.optJSONObject("settings");
            String lang = st != null ? MqttHelper.optStr(st, "language", "en") : "en";
            return lang.trim().toLowerCase(Locale.ROOT).startsWith("pl");
        } catch (Exception ignored) {
            return false;
        }
    }

    private Notification buildProgressNotification() {
        idleWatching = false; // whoever posts the progress card replaces the watch card
        boolean pl = isPolishPref();
        boolean isPrint = "RUNNING".equals(gcodeState) || "PREPARE".equals(gcodeState) || "PAUSE".equals(gcodeState);
        boolean isCooling = !isPrint && ("FINISH".equals(gcodeState) || "IDLE".equals(gcodeState)) && bedCooldownArmed && bedTemp > bedTargetCooldownC;

        String title;
        String detail;
        boolean showBar = false;
        int barMax = 100;
        int barVal = 0;

        if (isPrint) {
            showBar = true;
            barVal = Math.max(0, Math.min(100, pct));
            String endClock = etaMin > 0 ? PrinterAppWidget.formatClock(currentEtaEndMs(), pl) : "";
            String etaTxt = etaMin > 0
                ? ("~" + etaMin + " min" + (endClock.isEmpty() ? "" : (pl ? " → koniec " : " → ends ") + endClock))
                : (pl ? "liczę…" : "calc…");
            String statePrefix = "PAUSE".equals(gcodeState) ? (pl ? "⏸️ PAUZA " : "⏸️ PAUSED ") : "🖨️ ";
            title = statePrefix + pct + "% • " + etaTxt + " • " + (pl ? "Warstwa " : "Layer ") + layer + "/" + totLayers;
            if (printerDataStale) {
                String since = PrinterAppWidget.formatClock(lastPrinterDataMs, pl);
                title = (pl ? "⚠️ Brak danych z drukarki od " : "⚠️ No data from printer since ") + since
                    + (pl ? " • ostatnio " : " • last ") + pct + "%";
            }
            detail = (jobName.isEmpty() ? printerName : jobName)
                + String.format(Locale.US, pl ? " • Stół %.1f°C • Dysza %.0f°C" : " • Bed %.1f°C • Nozzle %.0f°C", bedTemp, nozzleTemp);
            String cc = nextColorChangeText(pl);
            if (!cc.isEmpty()) detail = cc + "\n" + detail;
        } else if (isCooling) {
            showBar = true;
            double startC = Math.max(bedCooldownStartC, Math.max(bedTemp, bedTargetCooldownC + 5.0));
            double span = Math.max(5.0, startC - bedTargetCooldownC);
            int coolPct = (int) Math.max(0, Math.min(99, Math.round(((startC - bedTemp) / span) * 100.0)));
            title = String.format(Locale.US, pl ? "❄️ Studzenie stołu: %.1f°C → %.0f°C (%d%%)" : "❄️ Cooling build plate: %.1f°C → %.0f°C (%d%%)", bedTemp, bedTargetCooldownC, coolPct);
            detail = pl
                ? ("Wydruk ukończony (" + (jobName.isEmpty() ? "gotowy" : jobName) + ") — zniknie po ostygnięciu")
                : ("Print finished (" + (jobName.isEmpty() ? "ready" : jobName) + ") — auto-clears once cooled");
            barVal = coolPct;
        } else if ("FINISH".equals(gcodeState) && !jobName.isEmpty()) {
            title = pl ? "🟢 Gotowa — Wydruk ukończony" : "🟢 Ready — Print completed";
            detail = jobName + String.format(Locale.US, pl ? " • Stół %.1f°C (zimny)" : " • Bed %.1f°C (cooled)", bedTemp);
            showBar = false;
        } else if (!printerOnline || "OFFLINE".equals(gcodeState)) {
            String lastTxt = lastPrinterDataMs > 0L ? PrinterAppWidget.formatClock(lastPrinterDataMs, pl) : "";
            title = "🔴 " + printerName + " — Offline";
            detail = lastTxt.isEmpty()
                ? (pl ? "Drukarka wyłączona lub brak połączenia" : "Printer powered off or unreachable")
                : (pl ? ("Ostatnio online: " + lastTxt) : ("Last seen online: " + lastTxt));
            showBar = false;
        } else {
            title = "🟢 " + printerName + (pl ? " — Online (Gotowa)" : " — Online (Ready)");
            detail = String.format(Locale.US, pl ? "Online • Stół %.1f°C • Dysza %.1f°C" : "Online • Bed %.1f°C • Nozzle %.1f°C", bedTemp, nozzleTemp);
            showBar = false;
        }

        Intent openIntent = new Intent(this, MainActivity.class);
        openIntent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent openPi = PendingIntent.getActivity(
            this, 1, openIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        Intent handyIntent = MainActivity.buildBambuHandyOrStoreIntent(this);
        PendingIntent handyPi = PendingIntent.getActivity(
            this, 2, handyIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        Intent dismissIntent = new Intent(this, NotificationActionReceiver.class);
        dismissIntent.setAction(NotificationActionReceiver.ACTION_DISMISS_BAR);
        PendingIntent dismissPi = PendingIntent.getBroadcast(
            this, 4, dismissIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            ? new Notification.Builder(this, CHANNEL_PROGRESS)
            : new Notification.Builder(this);

        b.setSmallIcon(android.R.drawable.stat_sys_upload_done)
            .setContentTitle(title)
            .setContentText(detail)
            .setStyle(new Notification.BigTextStyle().bigText(detail))
            .setProgress(showBar ? barMax : 0, showBar ? barVal : 0, false)
            .setOngoing(((isPrint && !printerDataStale) || isCooling || previewForced))
            .setOnlyAlertOnce(true)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setContentIntent(openPi);

        b.addAction(new Notification.Action.Builder(0, "↗ Bambu Handy", handyPi).build());
        b.addAction(new Notification.Action.Builder(0, pl ? "✖ Ukryj" : "✖ Dismiss", dismissPi).build());

        return b.build();
    }

    private void fireHighAlert(String title, String body) {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;
            boolean silentAlert = isQuietHoursNow() || !notifySoundPref;
            Intent openIntent = new Intent(this, MainActivity.class);
            PendingIntent openPi = PendingIntent.getActivity(
                this, 9, openIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );
            String targetChannel = silentAlert ? CHANNEL_PROGRESS : CHANNEL_ALERTS;
            Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                ? new Notification.Builder(this, targetChannel)
                : new Notification.Builder(this);
            b.setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setContentIntent(openPi)
                .setAutoCancel(true);
            if (silentAlert) {
                b.setOnlyAlertOnce(true);
            }
            nm.notify(alertSeq.getAndIncrement(), b.build());
        } catch (Exception ignored) {}
    }
}
