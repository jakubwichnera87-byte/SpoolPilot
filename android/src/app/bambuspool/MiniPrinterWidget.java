package app.bambuspool;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.widget.RemoteViews;

import java.util.Locale;

/**
 * SpoolPilot v8.3 Home Screen Widget 2/4: Mini Print Tile (2x2)
 * Compact glass tile showing large %, rounded progress bar, layer/ETA + finish clock,
 * nozzle/bed temps, active spool (or next multi-color swap) & 1-tap refresh.
 */
public class MiniPrinterWidget extends AppWidgetProvider {

    @Override
    public void onUpdate(Context context, AppWidgetManager appWidgetManager, int[] appWidgetIds) {
        PrinterAppWidget.updateAllWidgets(context);
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        super.onReceive(context, intent);
        if (intent != null && PrinterAppWidget.ACTION_WIDGET_REFRESH.equals(intent.getAction())) {
            PrinterAppWidget.triggerWidgetRefresh(context);
        }
    }

    static void updateWidgets(Context context, PrinterAppWidget.WidgetData d) {
        AppWidgetManager mgr = AppWidgetManager.getInstance(context);
        if (mgr == null) return;
        int[] ids = mgr.getAppWidgetIds(new ComponentName(context, MiniPrinterWidget.class));
        if (ids == null || ids.length == 0) return;

        PendingIntent openPi = PrinterAppWidget.makeOpenAppPendingIntent(context, 20, null);
        PendingIntent refreshPi = PrinterAppWidget.makeRefreshPendingIntent(context, 21);

        boolean activePrint = d.isOnline && ("RUNNING".equals(d.state) || "PREPARE".equals(d.state) || "PAUSE".equals(d.state));
        String bigPct = !d.isOnline ? "OFF" : (activePrint ? (d.pct + "%") : ("FINISH".equals(d.state) ? "100%" : d.stateLabel));
        String temps = d.isOnline ? String.format(Locale.US, "🔥%.0f°  🛏️%.0f°", d.noz, d.bed) : "🔥 —   🛏️ —";
        String spoolLine;
        int spoolColor;
        if (activePrint && d.nextCcShort != null && !d.nextCcShort.isEmpty()) {
            spoolLine = d.nextCcShort;
            spoolColor = Color.parseColor("#7DD3FC");
        } else if (d.activeSpool != null) {
            spoolLine = "● " + d.activeSpool.shortMaterialLabel() + " · " + d.activeSpool.remainingGrams + "g";
            spoolColor = PrinterAppWidget.safeReadableTextColor(d.activeSpool.colorInt, Color.parseColor("#CBD5E1"));
        } else {
            spoolLine = d.pl ? "Brak szpuli" : "No spool";
            spoolColor = Color.parseColor("#8B9BB0");
        }

        String etaLine;
        if (!d.isOnline) {
            etaLine = d.lastSeenMs > 0L
                ? ((d.pl ? "Offline · " : "Offline · ") + d.timeHHMM)
                : (d.pl ? "Drukarka offline" : "Printer offline");
        } else if (d.isStale) {
            etaLine = "⏱ " + d.timeHHMM + " · " + d.etaShort;
        } else if (activePrint && !d.endHHMM.isEmpty()) {
            String lTag = d.totLayers > 0 ? ((d.pl ? "W." : "L") + d.layer + "/" + d.totLayers + " · ") : "";
            etaLine = lTag + d.etaShort + " → " + d.endHHMM;
        } else {
            etaLine = "ETA " + d.etaShort + " · " + d.timeHHMM;
        }

        for (int id : ids) {
            RemoteViews rv = new RemoteViews(context.getPackageName(), R.layout.widget_mini);
            rv.setTextViewText(R.id.wm_title, PrinterAppWidget.stateDot(d.state) + " " + d.printerName);
            rv.setTextViewText(R.id.wm_pct, bigPct);
            rv.setTextColor(R.id.wm_pct, d.stateColor);
            rv.setProgressBar(R.id.wm_progress, 100, d.barProgress, false);
            rv.setTextViewText(R.id.wm_eta, etaLine);
            rv.setTextViewText(R.id.wm_temps, temps);
            rv.setTextViewText(R.id.wm_spool, spoolLine);
            rv.setTextColor(R.id.wm_spool, spoolColor);
            rv.setOnClickPendingIntent(R.id.widget_mini_root, openPi);
            rv.setOnClickPendingIntent(R.id.wm_refresh, refreshPi);
            mgr.updateAppWidget(id, rv);
        }
    }
}
