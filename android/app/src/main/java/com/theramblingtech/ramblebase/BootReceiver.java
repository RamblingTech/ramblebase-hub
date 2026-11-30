package com.theramblingtech.ramblebase;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.SystemClock;
import android.provider.Settings;

/**
 * Keeps RambleBase in charge of the Home button.
 *
 * The Home button takeover is RambleService, an Android "accessibility service". Fire OS sometimes
 * switches those off by itself (seen after a restart), and then Amazon's home screen stays. This
 * switches it straight back on:
 *   - when the stick finishes starting up (and opens RambleBase),
 *   - when RambleBase itself is updated,
 *   - every 5 minutes, as a safety net (and opens RambleBase if it had to fix it).
 * It needs WRITE_SECURE_SETTINGS, which stickupdate grants over adb. Without it, it quietly does nothing.
 */
public class BootReceiver extends BroadcastReceiver {
    static final String ACTION_CHECK = "com.theramblingtech.ramblebase.CHECK";
    private static final long EVERY_MS = 5 * 60_000L;

    @Override
    public void onReceive(Context context, Intent intent) {
        String a = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(a)) {
            ensureService(context);
            schedule(context);
            openRambleBase(context);
        } else if (Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)) {
            ensureService(context);
            schedule(context);
        } else if (ACTION_CHECK.equals(a)) {
            if (ensureService(context)) openRambleBase(context);   // it was off: Amazon's screen is probably up
        }
    }

    /** Switch RambleService on if it's off. Returns true if it had to. */
    static boolean ensureService(Context c) {
        String me = new ComponentName(c, RambleService.class).flattenToString();
        try {
            String list = Settings.Secure.getString(c.getContentResolver(), Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
            boolean listed = list != null && (":" + list + ":").contains(":" + me + ":");
            boolean on = Settings.Secure.getInt(c.getContentResolver(), Settings.Secure.ACCESSIBILITY_ENABLED, 0) == 1;
            if (listed && on) return false;
            if (!listed) {
                String next = (list == null || list.isEmpty() || "null".equals(list)) ? me : list + ":" + me;
                Settings.Secure.putString(c.getContentResolver(), Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES, next);
            }
            Settings.Secure.putInt(c.getContentResolver(), Settings.Secure.ACCESSIBILITY_ENABLED, 1);
            return true;
        } catch (Exception e) {
            return false;   // no WRITE_SECURE_SETTINGS: run stickupdate once
        }
    }

    /** The 5-minute safety net. Calling it again just replaces the same alarm. */
    static void schedule(Context c) {
        AlarmManager am = (AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
        if (am == null) return;
        Intent i = new Intent(c, BootReceiver.class).setAction(ACTION_CHECK);
        PendingIntent pi = PendingIntent.getBroadcast(c, 0, i,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        am.setInexactRepeating(AlarmManager.ELAPSED_REALTIME, SystemClock.elapsedRealtime() + EVERY_MS, EVERY_MS, pi);
    }

    private static void openRambleBase(Context c) {
        Intent i = new Intent(c, MainActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            c.startActivity(i);
        } catch (Exception ignored) {
        }
    }
}
