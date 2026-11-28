package com.jakub.bambuspool;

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
import android.os.Build;
import android.os.IBinder;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.DataInputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

import javax.net.ssl.SSLSocket;

/**
 * Foreground Service keeping live MQTT telemetry (LAN or Bambu Cloud with PC OFF)
 * and rendering the Android Lock-Screen Live Progress Notification:
 *  - Shows %, Layer X/Y, ETA minutes, Nozzle & PEI Bed °C, Pause/Resume + LED action buttons
 *  - Immediately zeroes ETA on FINISH / IDLE / FAILED
 *  - Automatically transitions to PEI Bed Cooldown tracking after print completion
 *  - Properly handles Android 8-14 foreground notification lifecycle whether UI is open or in background!
 *  - Pushes real-time updates to PrinterAppWidget and MainActivity WebView.
 */
public class PrintProgressService extends Service {

    public static final String CHANNEL_PROGRESS = "bambuspool_live_progress";
    public static final String CHANNEL_ALERTS = "bambuspool_alerts";
    public static final int NOTIF_PROGRESS_ID = 8090;

    public static final String ACTION_START_OR_RECONNECT = "com.jakub.bambuspool.START_OR_RECONNECT";
    public static final String ACTION_PREVIEW_LOCKSCREEN = "com.jakub.bambuspool.PREVIEW_LOCKSCREEN";
    public static final String ACTION_PUSHALL = "com.jakub.bambuspool.PUSHALL";
    public static final String ACTION_CLEAR_FINISHED = "com.jakub.bambuspool.CLEAR_FINISHED";
    public static final String ACTION_STOP = "com.jakub.bambuspool.STOP_SERVICE";

    public interface UiTelemetryListener {
        void onStatus(String status, String modeLabel);
        void onMqttPayload(String rawJson);
    }

    private static volatile UiTelemetryListener uiListener;
    private static volatile PrintProgressService instance;

    private volatile SSLSocket mqttSocket;
    private volatile Thread workerThread;
    private volatile boolean running = false;
    private volatile boolean previewForced = false;
    private ConnectivityManager.NetworkCallback netCallback;
    private volatile String lastTransport = "";

    private String printerName = "Bambu Lab A1 Mini";
    private String serial = "";
    private String gcodeState = "IDLE";
    private String jobName = "";
    private int pct = 0;
    private int layer = 0;
    private int totLayers = 0;
    private int etaMin = 0;
    private double nozzleTemp = 0.0;
    private double bedTemp = 0.0;
    private double bedTargetCooldownC = 35.0;
    private boolean chamberLight = false;
    private boolean bedCooldownArmed = false;
    private String lastState = "IDLE";
    private int alertSeq = 2000;
    private long lastUiNotifMs = 0;

    public static void setUiListener(UiTelemetryListener l) {
        uiListener = l;
    }

    /**
     * Called from MainActivity.onStop() when user leaves or locks the phone.
     * If no print or PEI cooldown or lockscreen preview is active, cleanly stop foreground service
     * so no idle notification remains stuck on the lock screen!
     */
    public static void onUiDetached() {
        PrintProgressService svc = instance;
        if (svc == null) return;
        boolean isActivePrint = "RUNNING".equals(svc.gcodeState) || "PREPARE".equals(svc.gcodeState) || "PAUSE".equals(svc.gcodeState);
        boolean isCoolingAfterPrint = ("FINISH".equals(svc.gcodeState) || "IDLE".equals(svc.gcodeState))
            && svc.bedCooldownArmed && svc.bedTemp > svc.bedTargetCooldownC;
        if (!isActivePrint && !isCoolingAfterPrint && !svc.previewForced) {
            svc.stopMqttLoop();
            try { svc.stopForeground(true); } catch (Exception ignored) {}
            try { svc.stopSelf(); } catch (Exception ignored) {}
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

    private void applyClearFinishedInternal() {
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
        if (uiListener == null) {
            stopMqttLoop();
            try { stopForeground(true); } catch (Exception ignored) {}
            try { stopSelf(); } catch (Exception ignored) {}
        } else {
            refreshLockScreenNotification(true);
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        instance = this;
        ensureChannels();
        registerNetworkHandoff();
    }

    private void registerNetworkHandoff() {
        try {
            ConnectivityManager cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return;
            lastTransport = MqttHelper.getNetworkTransportName(this);
            netCallback = new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(Network network) {
                    String cur = MqttHelper.getNetworkTransportName(PrintProgressService.this);
                    if (running && !cur.equals(lastTransport)) {
                        lastTransport = cur;
                        SSLSocket s = mqttSocket;
                        if (s != null) {
                            try { s.close(); } catch (Exception ignored) {}
                        }
                    }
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

        // Always satisfy Android 8-14 startForegroundService contract within 5s before any early return/stopSelf!
        promoteForeground(buildProgressNotification());

        if (NotificationActionReceiver.ACTION_DISMISS_BAR.equals(act) || ACTION_STOP.equals(act)) {
            previewForced = false;
            bedCooldownArmed = false;
            if (uiListener == null) {
                stopMqttLoop();
                stopForeground(true);
                stopSelf();
                return START_NOT_STICKY;
            } else {
                refreshLockScreenNotification(true);
                return START_STICKY;
            }
        }

        if (ACTION_CLEAR_FINISHED.equals(act)) {
            applyClearFinishedInternal();
            return uiListener == null ? START_NOT_STICKY : START_STICKY;
        }

        if (NotificationActionReceiver.ACTION_PAUSE_RESUME.equals(act)) {
            if (!serial.isEmpty()) {
                String cmd = "PAUSE".equals(gcodeState) ? "resume" : "pause";
                publishRequest(serial, "{\"print\":{\"sequence_id\":\"55\",\"command\":\"" + cmd + "\",\"param\":\"\"}}");
            }
            return START_STICKY;
        }

        if (NotificationActionReceiver.ACTION_TOGGLE_LED.equals(act)) {
            if (!serial.isEmpty()) {
                chamberLight = !chamberLight;
                String mode = chamberLight ? "on" : "off";
                publishRequest(serial, "{\"system\":{\"sequence_id\":\"56\",\"command\":\"ledctrl\",\"led_node\":\"chamber_light\",\"led_mode\":\"" + mode + "\",\"led_on_time\":500,\"led_off_time\":500,\"loop_times\":0,\"interval_time\":0}}");
                refreshLockScreenNotification(true);
            }
            return START_STICKY;
        }

        if (ACTION_PREVIEW_LOCKSCREEN.equals(act)) {
            previewForced = true;
            refreshLockScreenNotification(true);
            if (!running) startMqttBackground();
            return START_STICKY;
        }

        if (ACTION_PUSHALL.equals(act)) {
            if (running && !serial.isEmpty()) {
                publishRequest(serial, "{\"pushing\":{\"sequence_id\":\"9\",\"command\":\"pushall\"}}");
            } else {
                startMqttBackground();
            }
            return START_STICKY;
        }

        // Default start / reconnect
        if (!running) {
            startMqttBackground();
        } else if (!serial.isEmpty()) {
            publishRequest(serial, "{\"pushing\":{\"sequence_id\":\"2\",\"command\":\"pushall\"}}");
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        unregisterNetworkHandoff();
        stopMqttLoop();
        if (instance == this) instance = null;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private void promoteForeground(Notification notif) {
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(NOTIF_PROGRESS_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
            } else {
                startForeground(NOTIF_PROGRESS_ID, notif);
            }
        } catch (Exception ignored) {}
    }

    private void ensureChannels() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;

            NotificationChannel prog = new NotificationChannel(
                CHANNEL_PROGRESS,
                "BambuSpool — Żywy pasek postępu druku",
                NotificationManager.IMPORTANCE_LOW
            );
            prog.setDescription("Pasek postępu wydruku i studzenia stołu na ekranie blokady");
            prog.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
            prog.setShowBadge(false);
            nm.createNotificationChannel(prog);

            NotificationChannel alerts = new NotificationChannel(
                CHANNEL_ALERTS,
                "BambuSpool — Pilne alerty drukarki",
                NotificationManager.IMPORTANCE_HIGH
            );
            alerts.setDescription("Powiadomienia o końcu wydruku, wystygnięciu stołu i suszeniu");
            alerts.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
            nm.createNotificationChannel(alerts);
        }
    }

    private synchronized void stopMqttLoop() {
        running = false;
        if (mqttSocket != null) {
            try { mqttSocket.close(); } catch (Exception ignored) {}
            mqttSocket = null;
        }
        if (workerThread != null) {
            workerThread.interrupt();
            workerThread = null;
        }
    }

    private synchronized void startMqttBackground() {
        stopMqttLoop();
        running = true;
        workerThread = new Thread(new Runnable() {
            @Override
            public void run() {
                runPersistentLoop();
            }
        }, "bambuspool-fg-mqtt");
        workerThread.setDaemon(true);
        workerThread.start();
    }

    private void persistSnapshotAndUpdateWidget() {
        try {
            JSONObject snap = new JSONObject();
            snap.put("printerName", printerName);
            snap.put("state", gcodeState);
            snap.put("job", jobName);
            snap.put("pct", pct);
            snap.put("layer", layer);
            snap.put("totLayers", totLayers);
            snap.put("eta", etaMin);
            snap.put("noz", nozzleTemp);
            snap.put("bed", bedTemp);
            snap.put("bedTargetCooldownC", bedTargetCooldownC);
            MqttHelper.saveLiveSnapshot(this, snap);
            PrinterAppWidget.updateAllWidgets(this);
        } catch (Exception ignored) {}
    }

    private void runPersistentLoop() {
        while (running) {
            try {
                JSONObject store = new JSONObject(MqttHelper.loadStoreRaw(this));
                JSONObject pr = store.optJSONObject("printer");
                JSONObject cl = store.optJSONObject("cloud");
                JSONObject st = store.optJSONObject("settings");

                if (st != null) {
                    bedTargetCooldownC = st.optDouble("bed_cooled_temp_c", 35.0);
                }
                String ip = pr != null ? pr.optString("ip_address", "").trim() : "";
                String code = pr != null ? pr.optString("access_code", "").trim() : "";
                String nextSerial = pr != null ? pr.optString("serial_number", "").trim() : "";
                printerName = pr != null ? pr.optString("name", "Bambu Lab 3D") : "Bambu Lab 3D";
                if (!nextSerial.equals(serial)) {
                    serial = nextSerial;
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
                    persistSnapshotAndUpdateWidget();
                }

                String token = cl != null ? cl.optString("token", "").trim() : "";
                String uid = cl != null ? cl.optString("uid", "").trim() : "";
                String region = cl != null ? cl.optString("region", "global") : "global";

                if (serial.isEmpty()) {
                    notifyUiStatus("disconnected", "Brak numeru seryjnego");
                    Thread.sleep(10000);
                    continue;
                }

                boolean connectedOk = false;
                if (!ip.isEmpty() && !code.isEmpty() && MqttHelper.canAttemptHost(this, ip)) {
                    connectedOk = connectAndReadOnce(ip, 8883, "bblp", code, serial, "Domowe Wi-Fi (LAN)", 1800);
                }
                if (!connectedOk && running && !token.isEmpty() && !uid.isEmpty()) {
                    String cloudHost = "china".equalsIgnoreCase(region) ? "cn.mqtt.bambulab.com" : "us.mqtt.bambulab.com";
                    String label = MqttHelper.isOnWifiOrVpn(this) ? "Bambu Cloud MQTT" : "Chmura LTE/5G (poza domem)";
                    connectAndReadOnce(cloudHost, 8883, "u_" + uid, token, serial, label, 7000);
                }
            } catch (Exception ignored) {}

            if (running) {
                try { Thread.sleep(4500); } catch (InterruptedException ie) { break; }
            }
        }
    }

    private boolean connectAndReadOnce(String host, int port, String user, String pass, String sn, String modeLabel, int timeoutMs) {
        SSLSocket sock = null;
        try {
            sock = MqttHelper.connectTlsWithSni(this, host, port, timeoutMs);
            mqttSocket = sock;

            final OutputStream out = sock.getOutputStream();
            DataInputStream in = new DataInputStream(sock.getInputStream());

            String cid = "bambuspool_svc_" + (System.currentTimeMillis() % 100000);
            out.write(MqttHelper.buildConnectPacket(cid, user, pass));
            out.flush();

            int h1 = in.readUnsignedByte();
            int rem1 = MqttHelper.readVarLen(in);
            byte[] connack = new byte[rem1];
            in.readFully(connack);
            if ((h1 & 0xF0) != 0x20 || rem1 < 2 || connack[1] != 0) {
                notifyUiStatus("auth_failed", modeLabel);
                return false;
            }

            out.write(MqttHelper.buildSubscribePacket(1, "device/" + sn + "/report"));
            out.write(MqttHelper.buildPublishPacket("device/" + sn + "/request", "{\"pushing\":{\"sequence_id\":\"1\",\"command\":\"pushall\"}}"));
            out.flush();

            notifyUiStatus("connected", modeLabel);

            final SSLSocket activeSock = sock;
            Thread pinger = new Thread(new Runnable() {
                @Override
                public void run() {
                    while (running && mqttSocket == activeSock && !activeSock.isClosed()) {
                        try {
                            Thread.sleep(18000);
                            synchronized (out) {
                                out.write(new byte[]{(byte) 0xC0, 0x00});
                                out.flush();
                            }
                        } catch (Exception e) {
                            break;
                        }
                    }
                }
            });
            pinger.setDaemon(true);
            pinger.start();

            while (running && !sock.isClosed()) {
                int hdr = in.readUnsignedByte();
                int rlen = MqttHelper.readVarLen(in);
                byte[] payload = new byte[rlen];
                in.readFully(payload);

                int packetType = (hdr >> 4) & 0x0F;
                if (packetType == 3 && rlen > 2) {
                    int tlen = ((payload[0] & 0xFF) << 8) | (payload[1] & 0xFF);
                    int offset = 2 + tlen;
                    int qos = (hdr >> 1) & 0x03;
                    if (qos > 0) offset += 2;
                    if (offset < rlen) {
                        String jsonMsg = new String(payload, offset, rlen - offset, StandardCharsets.UTF_8);
                        handleIncomingTelemetry(jsonMsg);
                    }
                }
            }
            return true;
        } catch (Exception e) {
            notifyUiStatus("disconnected", modeLabel);
            return false;
        } finally {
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

    public boolean publishRequest(String sn, String commandJson) {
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

    private void handleIncomingTelemetry(String jsonStr) {
        UiTelemetryListener l = uiListener;
        if (l != null) {
            try { l.onMqttPayload(jsonStr); } catch (Exception ignored) {}
        }

        try {
            JSONObject root = new JSONObject(jsonStr);
            JSONObject pr = root.optJSONObject("print");
            if (pr == null) return;

            boolean changed = false;
            boolean stateJustChanged = false;
            if (pr.has("nozzle_temper")) { nozzleTemp = pr.optDouble("nozzle_temper", nozzleTemp); changed = true; }
            if (pr.has("bed_temper")) { bedTemp = pr.optDouble("bed_temper", bedTemp); changed = true; }
            if (pr.has("mc_percent")) { pct = pr.optInt("mc_percent", pct); changed = true; }
            if (pr.has("mc_remaining_time")) { etaMin = pr.optInt("mc_remaining_time", etaMin); changed = true; }
            if (pr.has("layer_num")) { layer = pr.optInt("layer_num", layer); changed = true; }
            if (pr.optInt("total_layer_num", 0) > 0) { totLayers = pr.optInt("total_layer_num", totLayers); changed = true; }
            if (!pr.optString("subtask_name", "").isEmpty()) { jobName = pr.optString("subtask_name"); changed = true; }

            JSONArray lights = pr.optJSONArray("lights_report");
            if (lights != null) {
                for (int i = 0; i < lights.length(); i++) {
                    JSONObject item = lights.optJSONObject(i);
                    if (item != null && "chamber_light".equals(item.optString("node"))) {
                        chamberLight = "on".equalsIgnoreCase(item.optString("mode"));
                    }
                }
            }

            if (pr.has("gcode_state")) {
                String ns = pr.optString("gcode_state", gcodeState).toUpperCase(Locale.ROOT);
                if (!ns.isEmpty()) {
                    if (!ns.equals(lastState)) {
                        stateJustChanged = true;
                    }
                    gcodeState = ns;
                    if ("RUNNING".equals(ns) || "PREPARE".equals(ns)) {
                        bedCooldownArmed = true;
                    }
                    if (("RUNNING".equals(lastState) || "PREPARE".equals(lastState) || "PAUSE".equals(lastState)) && "FINISH".equals(ns)) {
                        pct = 100;
                        etaMin = 0;
                        bedCooldownArmed = true;
                        fireHighAlert(
                            "✅ Wydruk zakończony!",
                            (jobName.isEmpty() ? "Model" : jobName) + " gotowy. Czekam aż stół PEI ostygnie poniżej " + Math.round(bedTargetCooldownC) + "°C."
                        );
                    } else if (("RUNNING".equals(lastState) || "PREPARE".equals(lastState)) && "FAILED".equals(ns)) {
                        etaMin = 0;
                        fireHighAlert("⚠️ Wydruk zatrzymany / błąd!", "Sprawdź drukarkę " + printerName + " (" + jobName + ").");
                    }
                    lastState = ns;
                    changed = true;
                }
            }

            // Always zero ETA when print is finished, idle or failed (prevents stale firmware mc_remaining_time)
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

            // Check if PEI bed just finished cooling down!
            if (!isActivePrint && bedCooldownArmed && bedTemp > 1.0 && bedTemp <= bedTargetCooldownC) {
                bedCooldownArmed = false;
                previewForced = false;
                etaMin = 0;
                fireHighAlert(
                    String.format(Locale.US, "❄️ Stół PEI wystygł (%.1f°C)!", bedTemp),
                    "Możesz bezpiecznie zdjąć wydruk ze stołu — drukarka gotowa na kolejny druk."
                );
                if (uiListener == null) {
                    stopMqttLoop();
                    stopForeground(true);
                    stopSelf();
                } else {
                    refreshLockScreenNotification(true);
                }
                return;
            }

            if (isActivePrint || isCoolingAfterPrint || previewForced) {
                refreshLockScreenNotification(stateJustChanged);
            } else {
                // Print finished & bed already cool (<= target) and no preview forced:
                if (uiListener == null) {
                    stopMqttLoop();
                    stopForeground(true);
                    stopSelf();
                } else {
                    // User has the app open on screen: immediately replace any frozen 99% bar with clean Ready status!
                    refreshLockScreenNotification(true);
                }
            }
        } catch (Exception ignored) {}
    }

    private void refreshLockScreenNotification(boolean forceNow) {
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

    private Notification buildProgressNotification() {
        boolean isPrint = "RUNNING".equals(gcodeState) || "PREPARE".equals(gcodeState) || "PAUSE".equals(gcodeState);
        boolean isCooling = !isPrint && ("FINISH".equals(gcodeState) || bedCooldownArmed) && bedTemp > bedTargetCooldownC;

        String title;
        String detail;
        boolean showBar = false;
        int barMax = 100;
        int barVal = 0;

        if (isPrint) {
            showBar = true;
            barVal = Math.max(0, Math.min(100, pct));
            String etaTxt = etaMin > 0 ? ("~" + etaMin + " min") : "liczę…";
            String statePrefix = "PAUSE".equals(gcodeState) ? "⏸️ PAUZA " : "🖨️ ";
            title = statePrefix + pct + "% • " + etaTxt + " • Warstwa " + layer + "/" + totLayers;
            detail = (jobName.isEmpty() ? printerName : jobName) + String.format(Locale.US, " • Stół %.1f°C • Dysza %.0f°C", bedTemp, nozzleTemp);
        } else if (isCooling) {
            showBar = true;
            title = String.format(Locale.US, "❄️ Studzenie stołu PEI: %.1f°C → %.0f°C", bedTemp, bedTargetCooldownC);
            detail = "Wydruk ukończony (" + (jobName.isEmpty() ? "gotowy" : jobName) + ") — zniknie automatycznie po ostygnięciu";
            int coolPct = (int) Math.max(5, Math.min(99, Math.round(((65.0 - bedTemp) / Math.max(5.0, 65.0 - bedTargetCooldownC)) * 100.0)));
            barVal = coolPct;
        } else if ("FINISH".equals(gcodeState) && !jobName.isEmpty()) {
            title = "🟢 Gotowa — Wydruk ukończony";
            detail = jobName + String.format(Locale.US, " • Stół %.1f°C (zimny)", bedTemp);
            showBar = false;
        } else {
            title = "🟢 " + printerName + " — Gotowa";
            detail = String.format(Locale.US, " Połączono • Stół %.1f°C • Dysza %.1f°C", bedTemp, nozzleTemp).trim();
            showBar = false;
        }

        Intent openIntent = new Intent(this, MainActivity.class);
        openIntent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent openPi = PendingIntent.getActivity(
            this, 1, openIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        Intent pauseIntent = new Intent(this, NotificationActionReceiver.class);
        pauseIntent.setAction(NotificationActionReceiver.ACTION_PAUSE_RESUME);
        PendingIntent pausePi = PendingIntent.getBroadcast(
            this, 2, pauseIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        Intent ledIntent = new Intent(this, NotificationActionReceiver.class);
        ledIntent.setAction(NotificationActionReceiver.ACTION_TOGGLE_LED);
        PendingIntent ledPi = PendingIntent.getBroadcast(
            this, 3, ledIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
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
            .setOngoing(isPrint || isCooling || previewForced)
            .setOnlyAlertOnce(true)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setContentIntent(openPi);

        if (isPrint) {
            String pauseLbl = "PAUSE".equals(gcodeState) ? "▶️ Wznów" : "⏸️ Wstrzymaj";
            b.addAction(new Notification.Action.Builder(0, pauseLbl, pausePi).build());
        }
        b.addAction(new Notification.Action.Builder(0, chamberLight ? "💡 Zgaś LED" : "💡 Włącz LED", ledPi).build());
        b.addAction(new Notification.Action.Builder(0, "✖ Ukryj", dismissPi).build());

        return b.build();
    }

    private void fireHighAlert(String title, String body) {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;
            Intent openIntent = new Intent(this, MainActivity.class);
            PendingIntent openPi = PendingIntent.getActivity(
                this, 9, openIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );
            Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                ? new Notification.Builder(this, CHANNEL_ALERTS)
                : new Notification.Builder(this);
            b.setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setContentIntent(openPi)
                .setAutoCancel(true);
            nm.notify(alertSeq++, b.build());
        } catch (Exception ignored) {}
    }
}
