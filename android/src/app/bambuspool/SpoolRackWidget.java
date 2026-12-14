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
 * SpoolPilot v8.3 Home Screen Widget 4/4: AMS / Filament Rack (4x2)
 * Shows 4 elevated glass slot cards with slot labels (A1–A4), rounded hex color swatch pills,
 * material + subtype, remaining grams, individual fill-level progress bars, low-spool alert pill,
 * HH:MM timestamp, and 1-tap to Spools / AI Scanner / Refresh.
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
        PendingIntent livePi = PrinterAppWidget.makeOpenAppPendingIntent(context, 41, "spoolpilot://tab/live");
        PendingIntent refreshPi = PrinterAppWidget.makeRefreshPendingIntent(context, 42);

        int[] slotIds = new int[]{R.id.wr_slot1, R.id.wr_slot2, R.id.wr_slot3, R.id.wr_slot4};
        int[] barIds = new int[]{R.id.wr_bar1, R.id.wr_bar2, R.id.wr_bar3, R.id.wr_bar4};
        int[] matIds = new int[]{R.id.wr_mat1, R.id.wr_mat2, R.id.wr_mat3, R.id.wr_mat4};
        int[] gIds = new int[]{R.id.wr_g1, R.id.wr_g2, R.id.wr_g3, R.id.wr_g4};
        int[] fillIds = new int[]{R.id.wr_fill1, R.id.wr_fill2, R.id.wr_fill3, R.id.wr_fill4};

        int lowInRack = 0;
        for (int k = 0; k < 4; k++) {
            PrinterAppWidget.SpoolSlotSnap sp = (k < d.rackSpools.size()) ? d.rackSpools.get(k) : null;
            if (sp != null && sp.low) lowInRack++;
        }
        int totalLow = Math.max(lowInRack, d.lowSpoolCount);
        String lowBadgeTxt = totalLow > 0
            ? ("⚠️ " + totalLow + (d.pl ? " nisk." : " low"))
            : "☁️ AMS";
        int lowBadgeCol = totalLow > 0 ? Color.parseColor("#FBBF24") : Color.parseColor("#4ADE80");

        for (int id : ids) {
            RemoteViews rv = new RemoteViews(context.getPackageName(), R.layout.widget_spool_rack);
            rv.setTextViewText(R.id.wr_title, d.pl ? "🧵 AMS Live (4 sloty)" : "🧵 AMS Live (4 Slots)");
            rv.setTextViewText(R.id.wr_low_badge, lowBadgeTxt);
            rv.setTextColor(R.id.wr_low_badge, lowBadgeCol);
            rv.setTextViewText(R.id.wr_time, d.timeHHMM);

            for (int k = 0; k < 4; k++) {
                PrinterAppWidget.SpoolSlotSnap sp = (k < d.rackSpools.size()) ? d.rackSpools.get(k) : null;
                if (sp != null) {
                    String sLbl = (sp.label != null && !sp.label.trim().isEmpty()) ? sp.label.trim() : ("A" + (k + 1));
                    rv.setTextViewText(slotIds[k], sp.isActive ? ("▶ " + sLbl) : sLbl);
                    rv.setTextColor(
                        slotIds[k],
                        sp.isActive
                            ? Color.parseColor("#00D97E")
                            : (sp.low ? Color.parseColor("#FBBF24") : Color.parseColor("#94A3B8"))
                    );
                    rv.setInt(
                        barIds[k],
                        "setColorFilter",
                        PrinterAppWidget.safeReadableTextColor(sp.colorInt, Color.parseColor("#475569"))
                    );
                    rv.setTextViewText(matIds[k], sp.shortMaterialLabel());
                    String gTxt = (sp.low ? "⚠️" : "") + sp.fillPct + "% · " + sp.remainingGrams + "g";
                    rv.setTextViewText(gIds[k], gTxt);
                    rv.setTextColor(gIds[k], sp.low ? Color.parseColor("#F87171") : Color.parseColor("#F1F5F9"));
                    rv.setProgressBar(fillIds[k], 100, sp.fillPct, false);
                } else {
                    rv.setTextViewText(slotIds[k], "A" + (k + 1));
                    rv.setTextColor(slotIds[k], Color.parseColor("#475569"));
                    rv.setInt(barIds[k], "setColorFilter", Color.parseColor("#243144"));
                    rv.setTextViewText(matIds[k], "—");
                    rv.setTextViewText(gIds[k], d.pl ? "Pusty" : "Empty");
                    rv.setTextColor(gIds[k], Color.parseColor("#64748B"));
                    rv.setProgressBar(fillIds[k], 100, 0, false);
                }
            }

            rv.setOnClickPendingIntent(R.id.widget_rack_root, spoolsPi);
            rv.setOnClickPendingIntent(R.id.wr_scan_btn, livePi);
            rv.setOnClickPendingIntent(R.id.wr_refresh, refreshPi);
            mgr.updateAppWidget(id, rv);
        }
    }
}
