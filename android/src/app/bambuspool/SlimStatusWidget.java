package app.bambuspool;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.widget.RemoteViews;

import java.util.Locale;

/**
 * SpoolPilot v8.3 Home Screen Widget 3/4: Slim Status Bar (4x1)
 * Sleek telemetry bar with bottom 4dp rounded progress strip:
 * 🟢 68% · 24m → 17:55 · 220°/65° · 🛡️ OK · 🔄
 */
public class SlimStatusWidget extends AppWidgetProvider {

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
        int[] ids = mgr.getAppWidgetIds(new ComponentName(context, SlimStatusWidget.class));
        if (ids == null || ids.length == 0) return;

        PendingIntent openPi = PrinterAppWidget.makeOpenAppPendingIntent(context, 30, null);
        PendingIntent refreshPi = PrinterAppWidget.makeRefreshPendingIntent(context, 31);

        boolean activePrint = d.isOnline && ("RUNNING".equals(d.state) || "PREPARE".equals(d.state) || "PAUSE".equals(d.state));
        String summary;
        if (!d.isOnline) {
            summary = d.lastSeenMs > 0L
                ? String.format(Locale.US, "🔴 OFFLINE · %s %s", d.pl ? "ostatnio" : "last", d.timeHHMM)
                : String.format(Locale.US, "🔴 OFFLINE · %s", d.printerName);
        } else {
            String pctOrState = activePrint
                ? (d.pct + "% · " + d.etaShort + ((!d.isStale && !d.endHHMM.isEmpty()) ? " → " + d.endHHMM : ""))
                : d.stateLabel;
            String timeBit = d.isStale ? ("⏱ " + d.timeHHMM) : d.timeHHMM;
            summary = String.format(
                Locale.US,
                "%s %s · %.0f°/%.0f° · %s",
                PrinterAppWidget.stateDot(d.state),
                pctOrState,
                d.noz,
                d.bed,
                timeBit
            );
        }

        for (int id : ids) {
            RemoteViews rv = new RemoteViews(context.getPackageName(), R.layout.widget_slim);
            rv.setTextViewText(R.id.ws_summary, summary);
            rv.setTextViewText(R.id.ws_ai, d.aiBadge);
            rv.setTextColor(R.id.ws_ai, d.aiColor);
            rv.setProgressBar(R.id.ws_progress, 100, d.barProgress, false);
            rv.setOnClickPendingIntent(R.id.widget_slim_root, openPi);
            rv.setOnClickPendingIntent(R.id.ws_refresh, refreshPi);
            mgr.updateAppWidget(id, rv);
        }
    }
}
