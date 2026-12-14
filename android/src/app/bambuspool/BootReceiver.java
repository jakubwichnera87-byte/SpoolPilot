package app.bambuspool;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

/**
 * Restarts the print-progress service after a phone reboot or an app update (installing a new APK kills the
 * running service). Without it a print that was already running, or one started later, had no live bar and no
 * finish alert until the user opened the app again. Both broadcasts are exempt from the background
 * foreground-service start restrictions. The service itself stops again right away when there is nothing to
 * watch and background watch is off.
 */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context ctx, Intent intent) {
        String act = intent != null ? intent.getAction() : null;
        if (!Intent.ACTION_BOOT_COMPLETED.equals(act) && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(act)) return;
        try {
            if (!PrintProgressService.isBambuConfigured(ctx) || !PrintProgressService.hasPrinterSerial(ctx)) return;
            if (!PrintProgressService.isBgWatchEnabled(ctx)) return;
            Intent svc = new Intent(ctx, PrintProgressService.class);
            svc.setAction(PrintProgressService.ACTION_START_OR_RECONNECT);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                ctx.startForegroundService(svc);
            } else {
                ctx.startService(svc);
            }
        } catch (Exception ignored) {}
    }
}
