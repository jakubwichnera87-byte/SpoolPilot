package com.jakub.bambuspool;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

/**
 * Handles Lock-Screen live notification action buttons (Pause/Resume, LED Light, Dismiss).
 */
public class NotificationActionReceiver extends BroadcastReceiver {

    public static final String ACTION_PAUSE_RESUME = "com.jakub.bambuspool.ACTION_PAUSE_RESUME";
    public static final String ACTION_TOGGLE_LED = "com.jakub.bambuspool.ACTION_TOGGLE_LED";
    public static final String ACTION_DISMISS_BAR = "com.jakub.bambuspool.ACTION_DISMISS_BAR";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null || intent.getAction() == null) return;
        String act = intent.getAction();
        Intent svc = new Intent(context, PrintProgressService.class);
        svc.setAction(act);
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(svc);
            } else {
                context.startService(svc);
            }
        } catch (Exception ignored) {}
    }
}
