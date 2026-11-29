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
 * SpoolPilot v8.2.0 Home Screen Widget 2/4: Mini Print Tile (2x2)
 * Compact square tile showing large %, progress bar, ETA, nozzle/bed temps, active spool & HH:MM timestamp.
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

        boolean activePrint = "RUNNING".equals(d.state) || "PREPARE".equals(d.state) || "PAUSE".equals(d.state);
        String bigPct = activePrint ? (d.pct + "%") : ("FINISH".equals(d.state) ? "100%" : d.stateLabel);
        String temps = String.format(Locale.US, "🔥%.0f° 🛏️%.0f°", d.noz, d.bed);
        String spoolLine = d.activeSpool != null
            ? ("● " + d.activeSpool.material + " " + d.activeSpool.remainingGrams + "g")
            : (d.pl ? "Brak szpuli" : "No spool");

        for (int id : ids) {
            RemoteViews rv = new RemoteViews(context.getPackageName(), R.layout.widget_mini);
            rv.setTextViewText(R.id.wm_title, d.printerName);
            rv.setTextViewText(R.id.wm_pct, bigPct);
            rv.setTextColor(R.id.wm_pct, d.stateColor);
            rv.setProgressBar(R.id.wm_progress, 100, d.barProgress, false);
            rv.setTextViewText(R.id.wm_eta, (activePrint && !d.endHHMM.isEmpty())
                ? ("ETA " + d.etaShort + " → " + d.endHHMM)
                : ("ETA " + d.etaShort + " · " + d.timeHHMM));
            rv.setTextViewText(R.id.wm_temps, temps);
            rv.setTextViewText(R.id.wm_spool, spoolLine);
            if (d.activeSpool != null) {
                rv.setTextColor(R.id.wm_spool, PrinterAppWidget.safeReadableTextColor(d.activeSpool.colorInt, android.graphics.Color.parseColor("#CBD5E1")));
            } else {
                rv.setTextColor(R.id.wm_spool, android.graphics.Color.parseColor("#8B9BB0"));
            }
            rv.setOnClickPendingIntent(R.id.widget_mini_root, openPi);
            rv.setOnClickPendingIntent(R.id.wm_refresh, refreshPi);
            mgr.updateAppWidget(id, rv);
        }
    }
}
