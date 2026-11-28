package app.bambuspool;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/**
 * Handles Lock-Screen live notification Dismiss action without starting FGS in background (Android 14-17 safe).
 */
public class NotificationActionReceiver extends BroadcastReceiver {

    public static final String ACTION_DISMISS_BAR = "app.bambuspool.ACTION_DISMISS_BAR";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null || intent.getAction() == null) return;
        if (ACTION_DISMISS_BAR.equals(intent.getAction())) {
            PrintProgressService.dismissFromNotificationStatic(context);
        }
    }
}
