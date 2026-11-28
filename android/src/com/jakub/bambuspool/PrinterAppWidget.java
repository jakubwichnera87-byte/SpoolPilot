package com.jakub.bambuspool;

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
 * Home Screen Widget ("BambuSpool — Drukarka 3D") showing live progress %, layer, ETA, and Nozzle/Bed °C.
 */
public class PrinterAppWidget extends AppWidgetProvider {

    public static final String ACTION_WIDGET_REFRESH = "com.jakub.bambuspool.WIDGET_REFRESH";

    @Override
    public void onUpdate(Context context, AppWidgetManager appWidgetManager, int[] appWidgetIds) {
        updateAllWidgets(context);
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        super.onReceive(context, intent);
        if (intent != null && ACTION_WIDGET_REFRESH.equals(intent.getAction())) {
            try {
                Intent svc = new Intent(context, PrintProgressService.class);
                svc.setAction(PrintProgressService.ACTION_PUSHALL);
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    context.startForegroundService(svc);
                } else {
                    context.startService(svc);
                }
            } catch (Exception ignored) {}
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
            String printerName = snap.optString("printerName", "Bambu Lab A1 Mini");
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

            boolean isActivePrint = "RUNNING".equals(state) || "PREPARE".equals(state) || "PAUSE".equals(state);

            String stateLabel;
            int stateColor = Color.parseColor("#4ADE80");
            int barProgress;
            String jobLabel;
            String meta;

            if ("RUNNING".equals(state) || "PREPARE".equals(state)) {
                stateLabel = ("PREPARE".equals(state) ? "PRZYGOT. " : "DRUK ") + pct + "%";
                stateColor = Color.parseColor("#4ADE80");
                barProgress = Math.max(0, Math.min(100, pct));
                jobLabel = job.isEmpty() ? "Trwa drukowanie…" : job;
                String etaStr = eta > 0 ? ("~" + eta + " min") : "liczę…";
                meta = "Warstwa " + layer + "/" + totLayers + " • ETA " + etaStr;
            } else if ("PAUSE".equals(state)) {
                stateLabel = "PAUZA " + pct + "%";
                stateColor = Color.parseColor("#FCD34D");
                barProgress = Math.max(0, Math.min(100, pct));
                jobLabel = job.isEmpty() ? "Wydruk wstrzymany" : job;
                String etaStr = eta > 0 ? ("~" + eta + " min") : "—";
                meta = "Warstwa " + layer + "/" + totLayers + " • ETA " + etaStr;
            } else if ("FAILED".equals(state)) {
                stateLabel = "BŁĄD";
                stateColor = Color.parseColor("#FCA5A5");
                barProgress = Math.max(0, Math.min(100, pct));
                jobLabel = job.isEmpty() ? "Wydruk zatrzymany / błąd" : job;
                meta = "Warstwa " + layer + "/" + totLayers + " • Sprawdź drukarkę";
            } else if ("FINISH".equals(state)) {
                if (bed > 38.0) {
                    stateLabel = "UKOŃCZONO ✓";
                    stateColor = Color.parseColor("#38BDF8");
                    barProgress = 100;
                    jobLabel = job.isEmpty() ? "Wydruk ukończony — studzenie stołu" : ("✅ " + job);
                    meta = String.format(Locale.US, "❄️ Studzenie PEI: %.0f°C → ≤%.0f°C", bed, coolTargetC);
                } else {
                    stateLabel = job.isEmpty() ? "GOTOWA" : "UKOŃCZONO ✓";
                    stateColor = Color.parseColor("#4ADE80");
                    barProgress = job.isEmpty() ? 0 : 100;
                    jobLabel = job.isEmpty() ? "Gotowa do pracy (bez PC)" : ("✅ " + job);
                    meta = "Stół zimny — gotowa na kolejny druk";
                }
            } else {
                // IDLE / GOTOWA / OFFLINE
                if (bed > 38.0) {
                    stateLabel = String.format(Locale.US, "STUDZENIE %.0f°C", bed);
                    stateColor = Color.parseColor("#38BDF8");
                    barProgress = 0;
                    jobLabel = job.isEmpty() ? "Studzenie stołu PEI" : job;
                    meta = "Czekam aż stół ostygnie ≤38°C";
                } else {
                    stateLabel = "GOTOWA";
                    stateColor = Color.parseColor("#4ADE80");
                    barProgress = 0;
                    jobLabel = job.isEmpty() ? "Gotowa do druku (działa bez PC)" : job;
                    meta = "Stół gotowy • Brak aktywnego wydruku";
                }
            }

            if (!isActivePrint) {
                // Never show stale ETA when not printing!
                eta = 0;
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
