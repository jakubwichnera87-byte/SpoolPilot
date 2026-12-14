package app.bambuspool;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.widget.RemoteViews;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * SpoolPilot v8.3 Home Screen Widget 1/4: Command Center Pro (4x2)
 * Displays large %, rounded gradient progress bar, job name, layer & ETA (+ next multi-color swap),
 * Nozzle/Bed °C, 4 colored AMS dots + active spool full label, AI Guard badge, HH:MM timestamp,
 * plus 1-tap Spools, AI Label Scanner, and live refresh.
 */
public class PrinterAppWidget extends AppWidgetProvider {

    public static final String ACTION_WIDGET_REFRESH = "app.bambuspool.WIDGET_REFRESH";

    static final class SpoolSlotSnap {
        final String label;
        final String material;
        final String subtype;
        final String colorName;
        final String colorHex;
        final int colorInt;
        final int remainingGrams;
        final int fillPct;
        final boolean low;
        boolean isActive = false;

        SpoolSlotSnap(String label, String material, String subtype, String colorName, String colorHex, int colorInt, int remainingGrams, int fillPct, boolean low) {
            this.label = label;
            this.material = material;
            this.subtype = subtype;
            this.colorName = colorName;
            this.colorHex = colorHex;
            this.colorInt = colorInt;
            this.remainingGrams = remainingGrams;
            this.fillPct = fillPct;
            this.low = low;
        }

        String shortMaterialLabel() {
            String m = material != null ? material.trim() : "PLA";
            String sub = subtype != null ? subtype.trim() : "";
            if (!sub.isEmpty() && !m.toLowerCase(Locale.ROOT).contains(sub.toLowerCase(Locale.ROOT))) {
                return m + " " + sub;
            }
            return m;
        }

        String fullSpoolLabel() {
            String base = shortMaterialLabel();
            String col = colorName != null ? colorName.trim() : "";
            if (!col.isEmpty() && !base.toLowerCase(Locale.ROOT).contains(col.toLowerCase(Locale.ROOT))) {
                return base + " " + col;
            }
            return base;
        }
    }

    static final class WidgetData {
        boolean pl;
        String printerName;
        String state;
        String stateLabel;
        int stateColor;
        String jobLabel;
        String meta;
        String etaShort;
        int pct;
        int layer;
        int totLayers;
        int barProgress;
        double noz;
        double bed;
        String aiBadge;
        int aiColor;
        String timeHHMM;
        /** True when snapshot is >10 min old during an active print state. */
        boolean isStale = false;
        /** True when the printer itself is confirmed online; false when powered off / unreachable. */
        boolean isOnline = false;
        /** Epoch ms of last confirmed telemetry packet from the printer. */
        long lastSeenMs = 0L;
        /** Wall-clock end of the running print ("21:45" / "Sat 01:10"); empty when ETA is unknown. */
        String endHHMM = "";
        /** Compact next multi-color change chip (e.g. "🎨 →A1 14m"); empty on single-color prints. */
        String nextCcShort = "";
        int lowSpoolCount = 0;
        List<SpoolSlotSnap> rackSpools = new ArrayList<>();
        SpoolSlotSnap activeSpool;
    }

    /** Formats an epoch-ms end time as "HH:mm", prefixed with a short weekday when it is not today. */
    static String formatClock(long ms, boolean pl) {
        if (ms <= 0L) return "";
        Date when = new Date(ms);
        Locale loc = pl ? new Locale("pl", "PL") : Locale.US;
        String hhmm = new SimpleDateFormat("HH:mm", loc).format(when);
        String dayNow = new SimpleDateFormat("yyyyMMdd", Locale.US).format(new Date());
        String dayEnd = new SimpleDateFormat("yyyyMMdd", Locale.US).format(when);
        return dayNow.equals(dayEnd) ? hhmm : (new SimpleDateFormat("EEE", loc).format(when) + " " + hhmm);
    }

    static int safeParseColor(String rawHex, int fallback) {
        if (rawHex == null || rawHex.trim().isEmpty()) return fallback;
        String s = rawHex.trim();
        if (!s.startsWith("#")) s = "#" + s;
        if (s.length() > 7) s = s.substring(0, 7);
        try {
            return Color.parseColor(s);
        } catch (Exception e) {
            return fallback;
        }
    }

    static int safeReadableTextColor(int colorInt, int darkBgFallback) {
        int r = Color.red(colorInt);
        int g = Color.green(colorInt);
        int b = Color.blue(colorInt);
        double lum = 0.299 * r + 0.587 * g + 0.114 * b;
        return lum < 75.0 ? darkBgFallback : colorInt;
    }

    static String stateDot(String state) {
        if ("OFFLINE".equals(state)) return "🔴";
        if ("FAILED".equals(state)) return "🔴";
        if ("PAUSE".equals(state)) return "🟡";
        if ("FINISH".equals(state)) return "🔵";
        return "🟢";
    }

    static WidgetData loadWidgetData(Context context) {
        WidgetData d = new WidgetData();
        JSONObject snap = MqttHelper.loadLiveSnapshot(context);
        JSONObject store = new JSONObject();
        try {
            store = new JSONObject(MqttHelper.loadStoreRaw(context));
        } catch (Exception ignored) {}

        JSONObject st = store.optJSONObject("settings");
        d.pl = st != null && MqttHelper.optStr(st, "language", "en").trim().toLowerCase(Locale.ROOT).startsWith("pl");

        JSONObject prObj = store.optJSONObject("printer");
        String prNameVal = MqttHelper.optStr(prObj, "name", "").trim();
        String fallbackName = !prNameVal.isEmpty() ? prNameVal : "SpoolPilot 3D";
        d.printerName = MqttHelper.optStr(snap, "printerName", fallbackName);
        if (d.printerName == null || d.printerName.trim().isEmpty()) d.printerName = fallbackName;

        d.state = MqttHelper.optStr(snap, "state", "OFFLINE").toUpperCase(Locale.ROOT);
        String job = MqttHelper.optStr(snap, "job", "");
        d.pct = Math.max(0, Math.min(100, snap.optInt("pct", 0)));
        d.layer = snap.optInt("layer", 0);
        d.totLayers = snap.optInt("totLayers", 0);
        int eta = snap.optInt("eta", 0);
        d.noz = snap.optDouble("noz", 0.0);
        d.bed = snap.optDouble("bed", 0.0);
        d.nextCcShort = MqttHelper.optStr(snap, "nextCcShort", "").trim();
        double settingsCoolC = st != null ? st.optDouble("bed_cooled_temp_c", 35.0) : 35.0;
        double coolTargetC = snap.optDouble("bedTargetCooldownC", settingsCoolC);
        if (coolTargetC <= 0.0) coolTargetC = 35.0;

        long telemetrySavedAtMs = snap.optLong("savedAtMs", 0L);
        d.lastSeenMs = snap.optLong("lastSeenMs", telemetrySavedAtMs);
        boolean snapHasOnline = snap.has("online");
        boolean snapOnline = snapHasOnline ? snap.optBoolean("online", false) : (!"OFFLINE".equals(d.state) && d.lastSeenMs > 0L);
        d.isOnline = snapOnline && !"OFFLINE".equals(d.state);
        if (!d.isOnline) {
            d.state = "OFFLINE";
        }
        d.timeHHMM = d.lastSeenMs > 0L
            ? new SimpleDateFormat("HH:mm", Locale.US).format(new Date(d.lastSeenMs))
            : (d.isOnline ? new SimpleDateFormat("HH:mm", Locale.US).format(new Date()) : "OFF");
        boolean activeStateNow = d.isOnline && ("RUNNING".equals(d.state) || "PREPARE".equals(d.state) || "PAUSE".equals(d.state));
        d.isStale = activeStateNow && d.lastSeenMs > 0L && (System.currentTimeMillis() - d.lastSeenMs > 10L * 60000L);
        long finishAtMs = snap.optLong("finishAtMs", 0L);
        if (!d.isStale && (finishAtMs <= 0L || "PAUSE".equals(d.state)) && eta > 0) finishAtMs = System.currentTimeMillis() + eta * 60000L;
        d.endHHMM = (!d.isStale && eta > 0 && activeStateNow)
            ? formatClock(finishAtMs, d.pl) : "";

        if (!d.isOnline || "OFFLINE".equals(d.state)) {
            d.etaShort = "—";
            d.nextCcShort = "";
            d.stateLabel = "OFFLINE";
            d.stateColor = Color.parseColor("#F87171");
            d.barProgress = 0;
            d.jobLabel = d.pl ? "Drukarka offline" : "Printer offline";
            d.meta = d.lastSeenMs > 0L
                ? ((d.pl ? "Ostatnio online " : "Last seen ") + formatClock(d.lastSeenMs, d.pl))
                : (d.pl ? "Wyłączona lub brak sieci" : "Powered off or unreachable");
        } else if ("RUNNING".equals(d.state) || "PREPARE".equals(d.state)) {
            d.stateLabel = "PREPARE".equals(d.state) ? (d.pl ? "PRZYGOT." : "PREP") : (d.pl ? "DRUK" : "PRINT");
            d.stateColor = Color.parseColor("#4ADE80");
            d.barProgress = d.pct;
            d.jobLabel = job.isEmpty() ? (d.pl ? "Trwa drukowanie…" : "Printing in progress…") : job;
            d.etaShort = eta > 0 ? (eta + "m") : "…";
            String baseMeta = (d.pl ? "W. " : "L ") + d.layer + "/" + d.totLayers + " · ETA " + d.etaShort + (d.endHHMM.isEmpty() ? "" : " → " + d.endHHMM);
            d.meta = d.nextCcShort.isEmpty() ? baseMeta : (baseMeta + " · " + d.nextCcShort);
        } else if ("PAUSE".equals(d.state)) {
            d.stateLabel = d.pl ? "PAUZA" : "PAUSED";
            d.stateColor = Color.parseColor("#FCD34D");
            d.barProgress = d.pct;
            d.jobLabel = job.isEmpty() ? (d.pl ? "Wydruk wstrzymany" : "Print paused") : job;
            d.etaShort = eta > 0 ? (eta + "m") : "—";
            d.meta = (d.pl ? "W. " : "L ") + d.layer + "/" + d.totLayers + " · ETA " + d.etaShort + (d.endHHMM.isEmpty() ? "" : " → " + d.endHHMM);
        } else if ("FAILED".equals(d.state)) {
            d.stateLabel = d.pl ? "BŁĄD" : "ERROR";
            d.stateColor = Color.parseColor("#FCA5A5");
            d.barProgress = d.pct;
            d.jobLabel = job.isEmpty() ? (d.pl ? "Wydruk zatrzymany" : "Print stopped / failed") : job;
            d.etaShort = "—";
            d.meta = (d.pl ? "Warstwa " : "Layer ") + d.layer + "/" + d.totLayers;
            d.nextCcShort = "";
        } else if ("FINISH".equals(d.state)) {
            d.etaShort = "0m";
            d.nextCcShort = "";
            if (d.bed > coolTargetC) {
                d.stateLabel = d.pl ? "STUDZENIE" : "COOLING";
                d.stateColor = Color.parseColor("#38BDF8");
                d.barProgress = 100;
                d.jobLabel = job.isEmpty() ? (d.pl ? "Ukończono — studzenie" : "Done — cooling bed") : ("✅ " + job);
                d.meta = String.format(Locale.US, "❄️ %.0f°C → ≤%.0f°C", d.bed, coolTargetC);
            } else {
                d.stateLabel = d.pl ? "GOTOWE ✓" : "DONE ✓";
                d.stateColor = Color.parseColor("#4ADE80");
                d.barProgress = 100;
                d.jobLabel = job.isEmpty() ? (d.pl ? "Gotowa do druku" : "Ready to print") : ("✅ " + job);
                d.meta = d.pl ? "Stół zimny • Gotowa" : "Bed cooled • Ready";
            }
        } else {
            d.etaShort = "—";
            d.nextCcShort = "";
            d.stateLabel = d.pl ? "ONLINE" : "ONLINE";
            d.stateColor = Color.parseColor("#4ADE80");
            d.barProgress = 0;
            d.jobLabel = job.isEmpty() ? (d.pl ? "Online • Gotowa do pracy" : "Online • Ready to print") : job;
            d.meta = d.pl ? "Brak aktywnego druku" : "No active print";
        }

        // Stale data: if Android stopped the background service, the snapshot can be hours old. Say so instead of
        // showing "PRINT 42%" as if it were live (old snapshots without savedAtMs are left as they were).
        if (d.isStale) {
            d.meta = (d.meta == null ? "" : d.meta + " · ") + (d.pl ? "⏱ dane z " : "⏱ as of ") + d.timeHHMM;
        }

        // v9.1.0: Live transport badge (LAN / Cloud / Offline) replacing removed AI Guard status
        String connMode = snap.optString("connMode", "").trim();
        if ("OFFLINE".equals(d.state)) {
            d.aiBadge = "⚫ Offline";
            d.aiColor = Color.parseColor("#8B9BB0");
        } else if (connMode.toLowerCase(Locale.ROOT).contains("cloud")) {
            d.aiBadge = "☁️ Cloud";
            d.aiColor = Color.parseColor("#60A5FA");
        } else if (connMode.toLowerCase(Locale.ROOT).contains("lan") || connMode.toLowerCase(Locale.ROOT).contains("mqtt")) {
            d.aiBadge = "📡 LAN";
            d.aiColor = Color.parseColor("#4ADE80");
        } else {
            d.aiBadge = "🟢 Online";
            d.aiColor = Color.parseColor("#4ADE80");
        }

        // Build 4 AMS slots or Top 4 active spools
        JSONArray spoolsArr = store.optJSONArray("spools");
        JSONArray slotsArr = store.optJSONArray("slots");
        List<JSONObject> activeSpools = new ArrayList<>();
        int lowThresh = st != null ? st.optInt("low_spool_threshold_g", 100) : 100;
        if (lowThresh <= 0) lowThresh = 100;

        if (spoolsArr != null) {
            for (int i = 0; i < spoolsArr.length(); i++) {
                JSONObject sp = spoolsArr.optJSONObject(i);
                if (sp != null && !sp.optBoolean("archived", false)) {
                    activeSpools.add(sp);
                    double lW = sp.optDouble("label_weight", 1000.0);
                    double uW = sp.optDouble("weight_used", 0.0);
                    int rG = sp.has("remaining_g")
                        ? (int) Math.round(sp.optDouble("remaining_g", Math.max(0.0, lW - uW)))
                        : (int) Math.round(Math.max(0.0, lW - uW));
                    if (rG <= lowThresh) d.lowSpoolCount++;
                }
            }
        }

        boolean hasAnySlotSpool = false;
        long activeMountedSpoolId = prObj != null ? prObj.optLong("mounted_spool_id", 0L) : 0L;
        if (slotsArr != null && slotsArr.length() > 0) {
            int limit = Math.min(slotsArr.length(), 4);
            for (int i = 0; i < limit; i++) {
                JSONObject sl = slotsArr.optJSONObject(i);
                long spId = sl != null ? sl.optLong("spool_id", 0L) : 0L;
                if (spId == 0L && sl != null) {
                    JSONObject nestedSp = sl.optJSONObject("spool");
                    if (nestedSp != null) spId = nestedSp.optLong("id", 0L);
                }
                JSONObject sp = spId != 0L ? findSpoolById(activeSpools, spId) : null;
                if (sp != null) {
                    String lbl = MqttHelper.optStr(sl, "slot_label", "").trim();
                    if (lbl.isEmpty()) lbl = MqttHelper.optStr(sl, "title", "A" + (i + 1)).trim();
                    if (lbl.isEmpty()) lbl = "A" + (i + 1);
                    SpoolSlotSnap slotSnap = buildSlotSnap(lbl, sp, lowThresh);
                    boolean isTrayActive = sl != null && (sl.optBoolean("is_active", false) || sl.optBoolean("active", false));
                    slotSnap.isActive = activeStateNow && (isTrayActive || (activeMountedSpoolId != 0L && spId == activeMountedSpoolId));
                    d.rackSpools.add(slotSnap);
                    hasAnySlotSpool = true;
                } else {
                    d.rackSpools.add(null);
                }
            }
            if (!hasAnySlotSpool) {
                d.rackSpools.clear();
            }
        }
        if (d.rackSpools.isEmpty()) {
            for (int i = 0; i < activeSpools.size() && d.rackSpools.size() < 4; i++) {
                JSONObject sp = activeSpools.get(i);
                long sid = sp.optLong("id", i + 1L);
                String lbl = sid > 0L ? ("#" + sid) : ("S" + (i + 1));
                d.rackSpools.add(buildSlotSnap(lbl, sp, lowThresh));
            }
        }

        long mountedId = prObj != null ? prObj.optLong("mounted_spool_id", 0L) : 0L;
        if (mountedId != 0L) {
            JSONObject ms = findSpoolById(activeSpools, mountedId);
            if (ms != null) {
                d.activeSpool = buildSlotSnap(d.pl ? "Aktywna" : "Active", ms, lowThresh);
            }
        }
        if (d.activeSpool == null) {
            for (SpoolSlotSnap cand : d.rackSpools) {
                if (cand != null) {
                    d.activeSpool = cand;
                    break;
                }
            }
        }

        return d;
    }

    private static JSONObject findSpoolById(List<JSONObject> spools, long id) {
        for (JSONObject sp : spools) {
            if (sp.optLong("id", 0L) == id && id != 0L) return sp;
        }
        return null;
    }

    private static SpoolSlotSnap buildSlotSnap(String label, JSONObject sp, int lowThresh) {
        String mat = !sp.isNull("material") ? sp.optString("material", "PLA") : "PLA";
        String sub = !sp.isNull("subtype") ? sp.optString("subtype", "") : "";
        String colNm = !sp.isNull("color_name") ? sp.optString("color_name", "") : "";
        String hex = !sp.isNull("hex") ? sp.optString("hex", "") : "";
        if (hex.isEmpty() || "null".equalsIgnoreCase(hex)) {
            hex = !sp.isNull("color_hex") ? sp.optString("color_hex", "#00AE42") : "#00AE42";
        }
        if (hex.isEmpty() || "null".equalsIgnoreCase(hex)) {
            hex = "#00AE42";
        }
        double labelW = Math.max(100.0, sp.optDouble("label_weight", 1000.0));
        double usedW = sp.optDouble("weight_used", 0.0);
        int remG = sp.has("remaining_g")
            ? (int) Math.round(sp.optDouble("remaining_g", Math.max(0.0, labelW - usedW)))
            : (int) Math.round(Math.max(0.0, labelW - usedW));
        int safeRem = Math.max(0, remG);
        int fillPct = Math.max(0, Math.min(100, (int) Math.round((safeRem / labelW) * 100.0)));
        return new SpoolSlotSnap(
            label,
            mat,
            sub,
            colNm,
            hex,
            safeParseColor(hex, Color.parseColor("#00AE42")),
            safeRem,
            fillPct,
            safeRem <= lowThresh
        );
    }

    static PendingIntent makeOpenAppPendingIntent(Context ctx, int reqCode, String deepLinkUri) {
        Intent i;
        if (deepLinkUri != null && !deepLinkUri.isEmpty()) {
            i = new Intent(Intent.ACTION_VIEW, Uri.parse(deepLinkUri), ctx, MainActivity.class);
        } else {
            i = new Intent(ctx, MainActivity.class);
        }
        i.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        return PendingIntent.getActivity(ctx, reqCode, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static PendingIntent makeRefreshPendingIntent(Context ctx, int reqCode) {
        // On Android 12+ (targetSdk 34), starting a ForegroundService from a BroadcastReceiver throws
        // ForegroundServiceStartNotAllowedException. Direct user-tap PendingIntent.getForegroundService is allowed.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                && PrintProgressService.isBambuConfigured(ctx)
                && PrintProgressService.hasPrinterSerial(ctx)) {
            Intent svc = new Intent(ctx, PrintProgressService.class);
            svc.setAction(PrintProgressService.ACTION_PUSHALL);
            return PendingIntent.getForegroundService(ctx, reqCode, svc, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        }
        Intent refreshIntent = new Intent(ctx, PrinterAppWidget.class);
        refreshIntent.setAction(ACTION_WIDGET_REFRESH);
        return PendingIntent.getBroadcast(ctx, reqCode, refreshIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    @Override
    public void onUpdate(Context context, AppWidgetManager appWidgetManager, int[] appWidgetIds) {
        updateAllWidgets(context);
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        super.onReceive(context, intent);
        if (intent != null && ACTION_WIDGET_REFRESH.equals(intent.getAction())) {
            triggerWidgetRefresh(context);
        }
    }

    public static void triggerWidgetRefresh(Context context) {
        if (!PrintProgressService.requestPushAllStatic()) {
            boolean hasPrinter = false;
            try {
                JSONObject store = new JSONObject(MqttHelper.loadStoreRaw(context));
                JSONObject pr = store.optJSONObject("printer");
                hasPrinter = pr != null
                    && "bambu".equalsIgnoreCase(MqttHelper.optStr(pr, "driver_type", "bambu"))
                    && !MqttHelper.optStr(pr, "serial_number", "").trim().isEmpty();
            } catch (Exception ignored) {}
            // On Android 12+ (API 31+), starting a ForegroundService from a BroadcastReceiver throws
            // ForegroundServiceStartNotAllowedException. Direct user taps already use PendingIntent.getForegroundService().
            if (hasPrinter && Build.VERSION.SDK_INT < Build.VERSION_CODES.S) {
                try {
                    Intent svc = new Intent(context, PrintProgressService.class);
                    svc.setAction(PrintProgressService.ACTION_PUSHALL);
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                        context.startForegroundService(svc);
                    } else {
                        context.startService(svc);
                    }
                } catch (Exception ignored) {}
            }
        }
        updateAllWidgets(context);
    }

    public static void updateAllWidgets(Context context) {
        WidgetData d;
        try {
            d = loadWidgetData(context);
        } catch (Exception ignored) {
            return;
        }
        try { updateCommandCenterWidgets(context, d); } catch (Exception ignored) {}
        try { MiniPrinterWidget.updateWidgets(context, d); } catch (Exception ignored) {}
        try { SlimStatusWidget.updateWidgets(context, d); } catch (Exception ignored) {}
        try { SpoolRackWidget.updateWidgets(context, d); } catch (Exception ignored) {}
    }

    private static void updateCommandCenterWidgets(Context context, WidgetData d) {
        AppWidgetManager mgr = AppWidgetManager.getInstance(context);
        if (mgr == null) return;
        int[] ids = mgr.getAppWidgetIds(new ComponentName(context, PrinterAppWidget.class));
        if (ids == null || ids.length == 0) return;

        PendingIntent openPi = makeOpenAppPendingIntent(context, 10, null);
        PendingIntent refreshPi = makeRefreshPendingIntent(context, 11);
        PendingIntent scanPi = makeOpenAppPendingIntent(context, 12, "spoolpilot://scan");
        PendingIntent spoolsPi = makeOpenAppPendingIntent(context, 13, "spoolpilot://tab/spools");

        boolean activePrint = d.isOnline && ("RUNNING".equals(d.state) || "PREPARE".equals(d.state) || "PAUSE".equals(d.state));
        String pctBig = !d.isOnline ? "OFF" : (activePrint ? (d.pct + "%") : ("FINISH".equals(d.state) ? "100%" : "—"));
        String temps = d.isOnline ? String.format(Locale.US, "🔥 %.0f°  🛏️ %.0f°", d.noz, d.bed) : "🔥 —  🛏️ —";
        String activeSpoolTxt = d.activeSpool != null
            ? (d.activeSpool.fullSpoolLabel() + " · " + d.activeSpool.remainingGrams + "g")
            : (d.pl ? "Brak szpuli" : "No spool");

        int[] dotIds = new int[]{R.id.w_ams_dot1, R.id.w_ams_dot2, R.id.w_ams_dot3, R.id.w_ams_dot4};

        for (int id : ids) {
            RemoteViews rv = new RemoteViews(context.getPackageName(), R.layout.widget_printer);
            rv.setTextViewText(R.id.w_title, stateDot(d.state) + " " + d.printerName);
            rv.setTextViewText(R.id.w_state, d.stateLabel);
            rv.setTextColor(R.id.w_state, d.stateColor);
            rv.setTextViewText(R.id.w_job, d.jobLabel);
            rv.setTextViewText(R.id.w_pct_big, pctBig);
            rv.setTextColor(R.id.w_pct_big, d.stateColor);
            rv.setProgressBar(R.id.w_progress, 100, d.barProgress, false);
            rv.setTextViewText(R.id.w_meta, d.meta);
            rv.setTextViewText(R.id.w_temps, temps);
            rv.setTextViewText(R.id.w_ai_badge, d.aiBadge);
            rv.setTextColor(R.id.w_ai_badge, d.aiColor);
            rv.setTextViewText(R.id.w_active_spool, activeSpoolTxt);
            rv.setTextViewText(R.id.w_time, d.timeHHMM);

            for (int k = 0; k < 4; k++) {
                SpoolSlotSnap slotInfo = (d.rackSpools != null && k < d.rackSpools.size()) ? d.rackSpools.get(k) : null;
                if (slotInfo != null) {
                    rv.setTextColor(
                        dotIds[k],
                        PrinterAppWidget.safeReadableTextColor(slotInfo.colorInt, Color.parseColor("#64748B"))
                    );
                    rv.setTextViewText(dotIds[k], "●");
                } else {
                    rv.setTextColor(dotIds[k], Color.parseColor("#334155"));
                    rv.setTextViewText(dotIds[k], "○");
                }
            }

            rv.setOnClickPendingIntent(R.id.widget_root, openPi);
            rv.setOnClickPendingIntent(R.id.w_spools_btn, spoolsPi);
            rv.setOnClickPendingIntent(R.id.w_refresh, refreshPi);
            rv.setOnClickPendingIntent(R.id.w_scan_btn, scanPi);
            mgr.updateAppWidget(id, rv);
        }
    }
}
