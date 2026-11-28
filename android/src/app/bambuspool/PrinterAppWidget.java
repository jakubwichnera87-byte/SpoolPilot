package app.bambuspool;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.os.Build;
import android.widget.RemoteViews;

import org.json.JSONObject;

import java.util.Locale;

/**
 * Home Screen Widget ("BambuSpool — Drukarka 3D") showing read-only live progress %, layer, ETA, and Nozzle/Bed °C.
 */
public class PrinterAppWidget extends AppWidgetProvider {

    public static final String ACTION_WIDGET_REFRESH = "app.bambuspool.WIDGET_REFRESH";

    @Override
    public void onUpdate(Context context, AppWidgetManager appWidgetManager, int[] appWidgetIds) {
        updateAllWidgets(context);
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        super.onReceive(context, intent);
        if (intent != null && ACTION_WIDGET_REFRESH.equals(intent.getAction())) {
            if (!PrintProgressService.requestPushAllStatic()) {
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
            updateAllWidgets(context);
        }
    }

    public static void updateAllWidgets(Context context) {
        try {
            AppWidgetManager mgr = AppWidgetManager.getInstance(context);
            if (mgr == null) return;
            ComponentName cn = new ComponentName(context, PrinterAppWidget.class);
            int[] ids = mgr.getAppWidgetIds(cn);
            if (ids == null || ids.length == 0) return;

            JSONObject snap = MqttHelper.loadLiveSnapshot(context);
            boolean pl = false;
            try {
                JSONObject root = new JSONObject(MqttHelper.loadStoreRaw(context));
                JSONObject st = root.optJSONObject("settings");
                if (st != null && st.optString("language", "en").trim().toLowerCase(Locale.ROOT).startsWith("pl")) {
                    pl = true;
                }
            } catch (Exception ignored) {}

            String printerName = snap.optString("printerName", "SpoolPilot 3D");
            String state = snap.optString("state", "IDLE").toUpperCase(Locale.ROOT);
            String job = snap.optString("job", "");
            int pct = snap.optInt("pct", 0);
            int layer = snap.optInt("layer", 0);
            int totLayers = snap.optInt("totLayers", 0);
            int eta = snap.optInt("eta", 0);
            double noz = snap.optDouble("noz", 0.0);
            double bed = snap.optDouble("bed", 0.0);
            double coolTargetC = snap.optDouble("bedTargetCooldownC", 38.0);
            if (coolTargetC <= 0.0) coolTargetC = 38.0;

            String stateLabel;
            int stateColor = Color.parseColor("#4ADE80");
            int barProgress;
            String jobLabel;
            String meta;

            if ("RUNNING".equals(state) || "PREPARE".equals(state)) {
                stateLabel = ("PREPARE".equals(state) ? (pl ? "PRZYGOT. " : "PREP ") : (pl ? "DRUK " : "PRINT ")) + pct + "%";
                stateColor = Color.parseColor("#4ADE80");
                barProgress = Math.max(0, Math.min(100, pct));
                jobLabel = job.isEmpty() ? (pl ? "Trwa drukowanie…" : "Printing in progress…") : job;
                String etaStr = eta > 0 ? ("~" + eta + " min") : (pl ? "liczę…" : "calc…");
                meta = (pl ? "Warstwa " : "Layer ") + layer + "/" + totLayers + " • ETA " + etaStr;
            } else if ("PAUSE".equals(state)) {
                stateLabel = (pl ? "PAUZA " : "PAUSED ") + pct + "%";
                stateColor = Color.parseColor("#FCD34D");
                barProgress = Math.max(0, Math.min(100, pct));
                jobLabel = job.isEmpty() ? (pl ? "Wydruk wstrzymany" : "Print paused") : job;
                String etaStr = eta > 0 ? ("~" + eta + " min") : "—";
                meta = (pl ? "Warstwa " : "Layer ") + layer + "/" + totLayers + " • ETA " + etaStr;
            } else if ("FAILED".equals(state)) {
                stateLabel = pl ? "BŁĄD" : "ERROR";
                stateColor = Color.parseColor("#FCA5A5");
                barProgress = Math.max(0, Math.min(100, pct));
                jobLabel = job.isEmpty() ? (pl ? "Wydruk zatrzymany / błąd" : "Print stopped / failed") : job;
                meta = (pl ? "Warstwa " : "Layer ") + layer + "/" + totLayers;
            } else if ("FINISH".equals(state)) {
                if (bed > 38.0) {
                    stateLabel = pl ? "UKOŃCZONO ✓" : "DONE ✓";
                    stateColor = Color.parseColor("#38BDF8");
                    barProgress = 100;
                    jobLabel = job.isEmpty() ? (pl ? "Wydruk ukończony — studzenie stołu" : "Print finished — cooling bed") : ("✅ " + job);
                    meta = String.format(Locale.US, pl ? "❄️ Studzenie: %.0f°C → ≤%.0f°C" : "❄️ Cooling: %.0f°C → ≤%.0f°C", bed, coolTargetC);
                } else {
                    stateLabel = job.isEmpty() ? (pl ? "GOTOWA" : "READY") : (pl ? "UKOŃCZONO ✓" : "DONE ✓");
                    stateColor = Color.parseColor("#4ADE80");
                    barProgress = job.isEmpty() ? 0 : 100;
                    jobLabel = job.isEmpty() ? (pl ? "Gotowa do pracy" : "Ready to print") : ("✅ " + job);
                    meta = pl ? "Stół zimny — gotowa na kolejny druk" : "Bed cooled — ready for next print";
                }
            } else {
                if (bed > 38.0) {
                    stateLabel = String.format(Locale.US, pl ? "STUDZENIE %.0f°C" : "COOLING %.0f°C", bed);
                    stateColor = Color.parseColor("#38BDF8");
                    barProgress = 0;
                    jobLabel = job.isEmpty() ? (pl ? "Studzenie stołu" : "Cooling build plate") : job;
                    meta = pl ? "Czekam aż stół ostygnie ≤38°C" : "Waiting for bed ≤ 38°C";
                } else {
                    stateLabel = pl ? "GOTOWA" : "READY";
                    stateColor = Color.parseColor("#4ADE80");
                    barProgress = 0;
                    jobLabel = job.isEmpty() ? (pl ? "Pilot warsztatowy (Wi-Fi / Tailscale / LTE)" : "SpoolPilot Companion (Wi-Fi / Tailscale / LTE)") : job;
                    meta = pl ? "Stół gotowy • Brak aktywnego wydruku" : "Plate ready • No active print";
                }
            }

            String temps = String.format(Locale.US, "🔥 %.0f°C  🛏️ %.0f°C", noz, bed);

            Intent openApp = new Intent(context, MainActivity.class);
            openApp.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent openPi = PendingIntent.getActivity(
                context, 10, openApp, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );

            Intent refreshIntent = new Intent(context, PrinterAppWidget.class);
            refreshIntent.setAction(ACTION_WIDGET_REFRESH);
            PendingIntent refreshPi = PendingIntent.getBroadcast(
                context, 11, refreshIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );

            for (int id : ids) {
                RemoteViews rv = new RemoteViews(context.getPackageName(), R.layout.widget_printer);
                rv.setTextViewText(R.id.w_title, "🟢 " + printerName);
                rv.setTextViewText(R.id.w_state, stateLabel);
                rv.setTextColor(R.id.w_state, stateColor);
                rv.setTextViewText(R.id.w_job, jobLabel);
                rv.setProgressBar(R.id.w_progress, 100, barProgress, false);
                rv.setTextViewText(R.id.w_meta, meta);
                rv.setTextViewText(R.id.w_temps, temps);
                rv.setOnClickPendingIntent(R.id.widget_root, openPi);
                rv.setOnClickPendingIntent(R.id.w_refresh, refreshPi);
                mgr.updateAppWidget(id, rv);
            }
        } catch (Exception ignored) {}
    }
}
