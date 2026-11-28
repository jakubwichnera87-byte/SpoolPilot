package app.bambuspool;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

/**
 * Handles Lock-Screen live notification Dismiss action.
 */
public class NotificationActionReceiver extends BroadcastReceiver {

    public static final String ACTION_DISMISS_BAR = "app.bambuspool.ACTION_DISMISS_BAR";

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
