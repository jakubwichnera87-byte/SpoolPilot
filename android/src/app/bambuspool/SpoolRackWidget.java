package app.bambuspool;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.widget.RemoteViews;

/**
 * SpoolPilot v8.2.0 Home Screen Widget 4/4: AMS / Filament Rack (4x2)
 * Shows live 4 AMS slots (or Top 4 active spools) with exact hex color bars,
 * material, remaining grams, <100g low warning, HH:MM timestamp, and 1-tap to Spools / AI Scanner.
 */
public class SpoolRackWidget extends AppWidgetProvider {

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
        int[] ids = mgr.getAppWidgetIds(new ComponentName(context, SpoolRackWidget.class));
        if (ids == null || ids.length == 0) return;

        PendingIntent spoolsPi = PrinterAppWidget.makeOpenAppPendingIntent(context, 40, "spoolpilot://tab/spools");
        PendingIntent scanPi = PrinterAppWidget.makeOpenAppPendingIntent(context, 41, "spoolpilot://scan");
        PendingIntent refreshPi = PrinterAppWidget.makeRefreshPendingIntent(context, 42);

        int[] barIds = new int[]{R.id.wr_bar1, R.id.wr_bar2, R.id.wr_bar3, R.id.wr_bar4};
        int[] matIds = new int[]{R.id.wr_mat1, R.id.wr_mat2, R.id.wr_mat3, R.id.wr_mat4};
        int[] gIds = new int[]{R.id.wr_g1, R.id.wr_g2, R.id.wr_g3, R.id.wr_g4};

        for (int id : ids) {
            RemoteViews rv = new RemoteViews(context.getPackageName(), R.layout.widget_spool_rack);
            rv.setTextViewText(R.id.wr_title, d.pl ? "🧵 Regał Szpul / AMS" : "🧵 AMS / Filament Rack");
            rv.setTextViewText(R.id.wr_time, d.timeHHMM);

            for (int k = 0; k < 4; k++) {
                PrinterAppWidget.SpoolSlotSnap sp = (k < d.rackSpools.size()) ? d.rackSpools.get(k) : null;
                if (sp != null) {
                    rv.setInt(
                        barIds[k],
                        "setBackgroundColor",
                        PrinterAppWidget.safeReadableTextColor(sp.colorInt, Color.parseColor("#64748B"))
                    );
                    rv.setTextViewText(matIds[k], sp.material);
                    String gTxt = (sp.low ? "⚠️ " : "") + sp.remainingGrams + "g";
                    rv.setTextViewText(gIds[k], gTxt);
                    rv.setTextColor(gIds[k], sp.low ? Color.parseColor("#F87171") : Color.parseColor("#EEF2F7"));
                } else {
                    rv.setInt(barIds[k], "setBackgroundColor", Color.parseColor("#243144"));
                    rv.setTextViewText(matIds[k], "—");
                    rv.setTextViewText(gIds[k], d.pl ? "Pusty" : "Empty");
                    rv.setTextColor(gIds[k], Color.parseColor("#64748B"));
                }
            }

            rv.setOnClickPendingIntent(R.id.widget_rack_root, spoolsPi);
            rv.setOnClickPendingIntent(R.id.wr_scan_btn, scanPi);
            rv.setOnClickPendingIntent(R.id.wr_refresh, refreshPi);
            mgr.updateAppWidget(id, rv);
        }
    }
}
