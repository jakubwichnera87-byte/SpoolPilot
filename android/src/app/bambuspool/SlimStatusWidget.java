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
 * SpoolPilot v8.2.0 Home Screen Widget 3/4: Slim Status Bar (4x1)
 * Single-row telemetry pill: 🟢 68% · 24m · 220°/65° · 🛡️ OK · 17:55 · 🔄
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

        boolean activePrint = "RUNNING".equals(d.state) || "PREPARE".equals(d.state) || "PAUSE".equals(d.state);
        String pctOrState = activePrint ? (d.pct + "% · " + d.etaShort + (d.endHHMM.isEmpty() ? "" : " → " + d.endHHMM)) : d.stateLabel;
        String summary = String.format(
            Locale.US,
            "%s %s · %.0f°/%.0f° · %s",
            PrinterAppWidget.stateDot(d.state),
            pctOrState,
            d.noz,
            d.bed,
            d.timeHHMM
        );

        for (int id : ids) {
            RemoteViews rv = new RemoteViews(context.getPackageName(), R.layout.widget_slim);
            rv.setTextViewText(R.id.ws_summary, summary);
            rv.setTextViewText(R.id.ws_ai, d.aiBadge);
            rv.setTextColor(R.id.ws_ai, d.aiColor);
            rv.setOnClickPendingIntent(R.id.widget_slim_root, openPi);
            rv.setOnClickPendingIntent(R.id.ws_refresh, refreshPi);
            mgr.updateAppWidget(id, rv);
        }
    }
}
