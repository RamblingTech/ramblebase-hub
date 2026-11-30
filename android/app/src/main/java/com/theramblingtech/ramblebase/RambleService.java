package com.theramblingtech.ramblebase;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.AccessibilityServiceInfo;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.AudioManager;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Runs in the background on the stick.
 *  1. When Amazon's home screen comes to the front (Home button, boot, leaving an app), open RambleBase instead.
 *  2. Watch for idle time (no remote presses + nothing playing) and switch to the camera standby view.
 */
public class RambleService extends AccessibilityService {

    private static final String AMAZON_LAUNCHER = "com.amazon.tv.launcher";
    private static final long CHECK_EVERY_MS = 30_000L;
    private static final long CONFIG_EVERY_MS = 10 * 60_000L;
    private static final long CONFIG_RETRY_MS = 30_000L;
    private static final long ALERT_POLL_MS = 3_000L;
    private static final long ALERT_SHOW_MS = 12_000L;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private volatile long lastInput = SystemClock.elapsedRealtime();
    private volatile long idleMs = 10 * 60_000L;
    private volatile boolean standbyShown = false;
    private long lastRedirect = 0;
    private volatile boolean inSettings = false;
    private volatile double alertSince = 0;
    private View alertView;
    private final Runnable hideAlert = new Runnable() {
        @Override
        public void run() {
            removeAlert();
        }
    };

    /** Every few seconds, ask the server whether Frigate has spotted someone. */
    private final Runnable alertPoll = new Runnable() {
        @Override
        public void run() {
            final Runnable self = this;
            new Thread(new Runnable() {
                @Override
                public void run() {
                    pollAlerts();
                    handler.postDelayed(self, ALERT_POLL_MS);
                }
            }).start();
        }
    };

    private final Runnable idleCheck = new Runnable() {
        @Override
        public void run() {
            long idle = SystemClock.elapsedRealtime() - lastInput;
            if (!standbyShown && idle >= idleMs && !somethingPlaying()) {
                standbyShown = true;
                openRambleBase(true);
            }
            handler.postDelayed(this, CHECK_EVERY_MS);
        }
    };

    private final Runnable configRefresh = new Runnable() {
        @Override
        public void run() {
            final Runnable self = this;
            new Thread(new Runnable() {
                @Override
                public void run() {
                    // Right after boot Wi-Fi may not be up yet: retry every 30s until it works.
                    boolean ok = fetchConfig();
                    handler.postDelayed(self, ok ? CONFIG_EVERY_MS : CONFIG_RETRY_MS);
                }
            }).start();
        }
    };

    @Override
    protected void onServiceConnected() {
        AccessibilityServiceInfo info = getServiceInfo();
        if (info != null) {
            info.flags |= AccessibilityServiceInfo.FLAG_REQUEST_FILTER_KEY_EVENTS;
            setServiceInfo(info);
        }
        lastInput = SystemClock.elapsedRealtime();
        handler.removeCallbacks(idleCheck);
        handler.removeCallbacks(configRefresh);
        handler.removeCallbacks(alertPoll);
        handler.postDelayed(idleCheck, CHECK_EVERY_MS);
        handler.post(configRefresh);
        handler.postDelayed(alertPoll, ALERT_POLL_MS);
    }

    @Override
    protected boolean onKeyEvent(KeyEvent event) {
        lastInput = SystemClock.elapsedRealtime();
        standbyShown = false;
        // Pressing Home always ends "Settings is open" mode.
        if (event.getKeyCode() == KeyEvent.KEYCODE_HOME) inSettings = false;
        return false; // never swallow keys; Home etc. still work normally
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event.getEventType() != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return;
        CharSequence pkg = event.getPackageName();
        if (pkg == null) return;
        if (!AMAZON_LAUNCHER.contentEquals(pkg)) {
            // Some other app (or RambleBase) is in front: Settings is no longer open.
            if (!getPackageName().contentEquals(pkg)) inSettings = false;
            return;
        }
        // Amazon's Settings screen and its search/keyboard screen (used by the Appstore's search box)
        // live in the same app as its home screen. Let those (and anything opened from them) stay;
        // bounce everything else.
        CharSequence cls = event.getClassName();
        String c = cls == null ? "" : cls.toString();
        if (c.contains("Settings") || c.toLowerCase().contains("search")) {
            inSettings = true;
            return;
        }
        if (inSettings && !c.contains("HomeActivity")) return;
        inSettings = false;
        long now = SystemClock.elapsedRealtime();
        if (now - lastRedirect < 1000) return;
        lastRedirect = now;
        openRambleBase(false);
    }

    @Override
    public void onInterrupt() {
    }

    @Override
    public void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        removeAlert();
        super.onDestroy();
    }

    // ---------------- person alerts ----------------

    private void pollAlerts() {
        try {
            JSONObject res = new JSONObject(httpGetString(
                    MainActivity.serverUrl(this) + "api/alerts?since=" + alertSince
                    + "&" + MainActivity.stickQuery(this)));
            double now = res.optDouble("now", 0);
            JSONArray list = res.optJSONArray("alerts");
            boolean first = alertSince <= 0;
            alertSince = now;
            if (first || list == null || list.length() == 0) return;
            JSONObject a = list.getJSONObject(list.length() - 1); // newest
            String kind = a.optString("kind", "camera");
            if ("homelab".equals(kind)) {
                // Homelab news (server down, UPS on battery...) shows even over the cameras.
                final String text = a.optString("text", "");
                final int color = "good".equals(a.optString("level", "")) ? 0xFF2FBF71 : 0xFFE5484D;
                handler.post(new Runnable() {
                    @Override
                    public void run() {
                        showAlert(text, null, color);
                    }
                });
                return;
            }
            if (standbyShown) return; // the cameras are already on screen
            final String camera = a.optString("camera", "");
            String label = a.optString("label", "person");
            String nice = label.isEmpty() ? "Person" : label.substring(0, 1).toUpperCase() + label.substring(1);
            final String title = nice + " \u2014 " + camera.replace('_', ' ');
            byte[] img = httpGetBytes(MainActivity.serverUrl(this) + "api/frigate/"
                    + java.net.URLEncoder.encode(camera, "UTF-8").replace("+", "%20")
                    + "/latest.jpg?bbox=1&h=360");
            final Bitmap bmp = img == null ? null : BitmapFactory.decodeByteArray(img, 0, img.length);
            handler.post(new Runnable() {
                @Override
                public void run() {
                    showAlert(title, bmp, 0xFF2FBF71);
                }
            });
        } catch (Exception ignored) {
            // server unreachable: try again next round
        }
    }

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private void showAlert(String text, Bitmap bmp, int accent) {
        removeAlert();
        WindowManager wm = (WindowManager) getSystemService(WINDOW_SERVICE);
        if (wm == null) return;

        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(12), dp(10), dp(12), dp(12));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(0xEE0B1410);
        bg.setCornerRadius(dp(14));
        bg.setStroke(dp(3), accent);
        box.setBackground(bg);

        TextView title = new TextView(this);
        title.setText(text);
        title.setTextColor(0xFFEEF5F1);
        title.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 18);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setPadding(0, 0, 0, bmp != null ? dp(8) : 0);
        box.addView(title);

        if (bmp != null) {
            ImageView iv = new ImageView(this);
            iv.setImageBitmap(bmp);
            iv.setAdjustViewBounds(true);
            box.addView(iv, new LinearLayout.LayoutParams(dp(320), dp(180)));
        }

        WindowManager.LayoutParams lp = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.TOP | Gravity.END;
        lp.x = dp(24);
        lp.y = dp(24);
        try {
            wm.addView(box, lp);
            alertView = box;
            handler.removeCallbacks(hideAlert);
            handler.postDelayed(hideAlert, ALERT_SHOW_MS);
        } catch (Exception ignored) {
        }
    }

    private void removeAlert() {
        if (alertView == null) return;
        try {
            ((WindowManager) getSystemService(WINDOW_SERVICE)).removeView(alertView);
        } catch (Exception ignored) {
        }
        alertView = null;
    }

    private static String httpGetString(String url) throws Exception {
        byte[] b = httpGetBytes(url);
        return b == null ? "" : new String(b, "UTF-8");
    }

    private static byte[] httpGetBytes(String url) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(url).openConnection();
        conn.setConnectTimeout(4000);
        conn.setReadTimeout(6000);
        try {
            if (conn.getResponseCode() != 200) return null;
            InputStream in = conn.getInputStream();
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            in.close();
            return out.toByteArray();
        } finally {
            conn.disconnect();
        }
    }

    private boolean somethingPlaying() {
        AudioManager am = (AudioManager) getSystemService(AUDIO_SERVICE);
        return am != null && am.isMusicActive();
    }

    private void openRambleBase(boolean standby) {
        Intent i = new Intent(this, MainActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        i.putExtra("standby", standby);
        try {
            startActivity(i);
        } catch (Exception ignored) {
        }
    }

    private boolean fetchConfig() {
        HttpURLConnection conn = null;
        try {
            URL url = new URL(MainActivity.serverUrl(this) + "api/config?" + MainActivity.stickQuery(this));
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(5000);
            conn.setReadTimeout(5000);
            BufferedReader r = new BufferedReader(new InputStreamReader(conn.getInputStream(), "UTF-8"));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = r.readLine()) != null) sb.append(line);
            r.close();
            JSONObject cfg = new JSONObject(sb.toString());
            double minutes = cfg.optDouble("idle_minutes", 10);
            // 0 = standby is switched off for this TV on the settings page.
            if (minutes >= 1) idleMs = (long) (minutes * 60_000L);
            else if (cfg.has("idle_minutes")) idleMs = Long.MAX_VALUE / 2;
            return true;
        } catch (Exception ignored) {
            return false; // keep the last known value
        } finally {
            if (conn != null) conn.disconnect();
        }
    }
}
