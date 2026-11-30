package com.theramblingtech.ramblebase;

import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.IntentFilter;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.drawable.Drawable;
import android.os.Bundle;
import android.provider.Settings;
import android.util.Base64;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

/** The home screen: a full-screen WebView showing the RambleBase dashboard from the server. */
public class MainActivity extends Activity {

    static final String PREFS = "ramblebase";
    static final String KEY_SERVER = "server";
    // No built-in server: the installer (scripts/install-on-sticks.sh) tells each stick where its server is.
    static final String DEFAULT_SERVER = "";

    private WebView web;
    private boolean pageReady = false;
    private boolean offline = false;
    private boolean pendingStandby = false;
    private volatile boolean awake = false;
    private final Map<String, String> iconCache = new HashMap<>();

    /**
     * Android tells us whenever an app is installed or removed (Appstore installs finish in the
     * background, often after you've already pressed Home). Tell the page so the Watch row updates.
     */
    private final BroadcastReceiver appsChanged = new BroadcastReceiver() {
        @Override
        public void onReceive(Context ctx, Intent i) {
            if (i.getData() != null) {
                synchronized (iconCache) {
                    iconCache.remove(i.getData().getSchemeSpecificPart());
                }
            }
            if (pageReady) js("window.rbResume && rbResume()");
        }
    };

    static String serverUrl(Context c) {
        return c.getSharedPreferences(PREFS, MODE_PRIVATE).getString(KEY_SERVER, DEFAULT_SERVER);
    }

    /** This stick's permanent ID (Android's device ID), so the server can give each TV its own settings. */
    static String stickId(Context c) {
        String id = Settings.Secure.getString(c.getContentResolver(), Settings.Secure.ANDROID_ID);
        return id == null ? "" : id;
    }

    /** The stick's name from Fire TV settings (My Fire TV > About), e.g. "Living Room Fire TV". */
    static String stickName(Context c) {
        String n = Settings.Global.getString(c.getContentResolver(), "device_name");
        return n == null || n.isEmpty() ? android.os.Build.MODEL : n;
    }

    /** "stick=ID&name=NAME", added to the server addresses the stick asks for. */
    static String stickQuery(Context c) {
        return "stick=" + android.net.Uri.encode(stickId(c)) + "&name=" + android.net.Uri.encode(stickName(c));
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        saveServerFromIntent(getIntent());
        // Make sure the Home button takeover is on, and keep checking (see BootReceiver).
        BootReceiver.ensureService(this);
        BootReceiver.schedule(this);

        web = new WebView(this);
        web.setBackgroundColor(0xFF0B1410);
        setContentView(web);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);

        web.addJavascriptInterface(new Bridge(), "RambleBase");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                if (offline) return;
                pageReady = true;
                if (pendingStandby) {
                    pendingStandby = false;
                    js("window.rbStandby && rbStandby()");
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) showOffline();
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                // The page crashed (usually out of memory on a 1 GB stick).
                // Restart the screen instead of sitting on a black page; go back to cameras if they were up.
                Intent i = new Intent(MainActivity.this, MainActivity.class);
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
                i.putExtra("standby", awake);
                startActivity(i);
                finish();
                return true;
            }
        });

        if (getIntent().getBooleanExtra("standby", false)) pendingStandby = true;
        IntentFilter f = new IntentFilter();
        f.addAction(Intent.ACTION_PACKAGE_ADDED);
        f.addAction(Intent.ACTION_PACKAGE_REMOVED);
        f.addAction(Intent.ACTION_PACKAGE_CHANGED);
        f.addDataScheme("package");
        registerReceiver(appsChanged, f);
        loadDashboard();
    }

    @Override
    protected void onDestroy() {
        try {
            unregisterReceiver(appsChanged);
        } catch (Exception ignored) {
        }
        super.onDestroy();
    }

    private void saveServerFromIntent(Intent i) {
        // Change the server with:
        // adb shell am start -n com.theramblingtech.ramblebase/.MainActivity --es server http://IP:8088/
        String server = i.getStringExtra("server");
        if (server != null && server.startsWith("http")) {
            if (!server.endsWith("/")) server += "/";
            SharedPreferences.Editor e = getSharedPreferences(PREFS, MODE_PRIVATE).edit();
            e.putString(KEY_SERVER, server).apply();
        }
    }

    private void loadDashboard() {
        offline = false;
        pageReady = false;
        if (serverUrl(this).isEmpty()) {
            showOffline();
            return;
        }
        web.loadUrl(serverUrl(this));
    }

    private void showOffline() {
        offline = true;
        pageReady = false;
        boolean noServer = serverUrl(this).isEmpty();
        String html = "<html><body style='margin:0;background:#0b1410;color:#eef5f1;font-family:sans-serif;"
                + "display:flex;align-items:center;justify-content:center;height:100vh;text-align:center'>"
                + "<div><h1 style='font-size:44px'>"
                + (noServer ? "RambleBase doesn't know where its server is yet" : "RambleBase can't reach the server")
                + "</h1><p style='font-size:26px;color:#8fa89b'>"
                + (noServer ? "On the server, run: docker compose --profile build run --rm stickupdate" : serverUrl(this))
                + "</p>"
                + "<button id='r' style='font-size:30px;padding:16px 40px;margin:20px;border-radius:12px;border:0;"
                + "background:#2fbf71' onclick='RambleBase.retry()'>Try again</button>"
                + "<button style='font-size:30px;padding:16px 40px;margin:20px;border-radius:12px;border:0;"
                + "background:#22362c;color:#eef5f1' onclick='RambleBase.openSettings()'>Fire TV settings</button>"
                + "</div><script>document.getElementById('r').focus()</script></body></html>";
        web.loadDataWithBaseURL(null, html, "text/html", "utf-8", null);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        saveServerFromIntent(intent);
        if (intent.getStringExtra("server") != null || offline) {
            pendingStandby = intent.getBooleanExtra("standby", false);
            loadDashboard();
            return;
        }
        if (intent.getBooleanExtra("standby", false)) {
            if (pageReady) js("window.rbStandby && rbStandby()");
            else pendingStandby = true;
        } else if (pageReady) {
            js("window.rbHome && rbHome()");
        }
    }

    @Override
    public void onBackPressed() {
        // We are the home screen: never close. Let the dashboard decide what Back does.
        if (pageReady) js("window.rbBack && rbBack()");
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
        BootReceiver.ensureService(this);
        if (offline) loadDashboard();
        // Back from another app (maybe the Appstore): let the page check for newly installed apps.
        else if (pageReady) js("window.rbResume && rbResume()");
    }

    @Override
    protected void onPause() {
        super.onPause();
        web.onPause();
    }

    private void js(String code) {
        web.evaluateJavascript(code, null);
    }

    /** Methods the dashboard can call as window.RambleBase.* */
    private class Bridge {

        @JavascriptInterface
        public boolean launch(String pkg) {
            PackageManager pm = getPackageManager();
            Intent i = pm.getLeanbackLaunchIntentForPackage(pkg);
            if (i == null) i = pm.getLaunchIntentForPackage(pkg);
            if (i == null) return false;
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            try {
                startActivity(i);
                return true;
            } catch (Exception e) {
                return false;
            }
        }

        /**
         * Amazon's Appstore, where you install apps. With a name it opens the search for it.
         * Tries the Appstore app itself first, then Amazon's amzn:// store link.
         */
        @JavascriptInterface
        public boolean openAppStore(String query) {
            String q = query == null ? "" : query.trim();
            if (q.isEmpty() && launch("com.amazon.venezia")) return true;
            try {
                Intent i = new Intent(Intent.ACTION_VIEW, android.net.Uri.parse("amzn://apps/android?s=" + android.net.Uri.encode(q)));
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(i);
                return true;
            } catch (Exception ignored) {
            }
            return launch("com.amazon.venezia");
        }

        /** Open a plex:// link in the Plex app; falls back to just opening Plex. */
        @JavascriptInterface
        public boolean openPlex(String uri) {
            if (uri != null && !uri.isEmpty()) {
                try {
                    Intent i = new Intent(Intent.ACTION_VIEW, android.net.Uri.parse(uri));
                    i.setPackage("com.plexapp.android");
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(i);
                    return true;
                } catch (Exception ignored) {
                }
            }
            return launch("com.plexapp.android");
        }

        @JavascriptInterface
        public boolean isInstalled(String pkg) {
            try {
                ApplicationInfo ai = getPackageManager().getApplicationInfo(pkg, 0);
                return ai.enabled;
            } catch (PackageManager.NameNotFoundException e) {
                return false;
            }
        }

        /**
         * Every app you can open on this stick (the ones that show on a TV home screen), as JSON:
         * [{"package": "com.netflix.ninja", "label": "Netflix", "system": false}, ...]
         * The page sends this to the server, so the settings page can offer them for the Watch row.
         */
        @JavascriptInterface
        public String listApps() {
            PackageManager pm = getPackageManager();
            JSONArray out = new JSONArray();
            Set<String> seen = new HashSet<>();
            String[] kinds = {Intent.CATEGORY_LEANBACK_LAUNCHER, Intent.CATEGORY_LAUNCHER};
            for (String kind : kinds) {
                Intent main = new Intent(Intent.ACTION_MAIN);
                main.addCategory(kind);
                for (ResolveInfo ri : pm.queryIntentActivities(main, 0)) {
                    String pkg = ri.activityInfo.packageName;
                    if (pkg.equals(getPackageName()) || !seen.add(pkg)) continue;
                    try {
                        JSONObject o = new JSONObject();
                        o.put("package", pkg);
                        o.put("label", String.valueOf(ri.loadLabel(pm)));
                        o.put("system", (ri.activityInfo.applicationInfo.flags & ApplicationInfo.FLAG_SYSTEM) != 0);
                        out.put(o);
                    } catch (Exception ignored) {
                    }
                }
            }
            return out.toString();
        }

        @JavascriptInterface
        public String getIcon(String pkg) {
            synchronized (iconCache) {
                if (iconCache.containsKey(pkg)) return iconCache.get(pkg);
            }
            String out = "";
            try {
                PackageManager pm = getPackageManager();
                Drawable d = null;
                boolean banner = true;
                Intent li = pm.getLeanbackLaunchIntentForPackage(pkg);
                if (li != null) d = pm.getActivityBanner(li);
                if (d == null) d = pm.getApplicationBanner(pkg);
                if (d == null) {
                    d = pm.getApplicationIcon(pkg);
                    banner = false;
                }
                out = toDataUrl(d, banner);
            } catch (Exception ignored) {
            }
            synchronized (iconCache) {
                iconCache.put(pkg, out);
            }
            return out;
        }

        @JavascriptInterface
        public void setKeepAwake(final boolean on) {
            awake = on;
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                    else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                }
            });
        }

        /**
         * Fire TV's own sleep timer (secure "sleep_timeout") ignores FLAG_KEEP_SCREEN_ON.
         * never = cameras up in the daytime, soon = quiet hours (sleep in ~1 min), normal = Amazon's 20 min.
         * Needs WRITE_SECURE_SETTINGS, granted over adb; silently does nothing without it.
         */
        @JavascriptInterface
        public void setSleepMode(String mode) {
            int ms = "never".equals(mode) ? 0 : "soon".equals(mode) ? 60_000 : 20 * 60_000;
            try {
                Settings.Secure.putInt(getContentResolver(), "sleep_timeout", ms);
            } catch (Exception ignored) {
            }
        }

        @JavascriptInterface
        public void openSettings() {
            // Fire TV's real Settings screen is inside Amazon's launcher app.
            Intent i = new Intent();
            i.setClassName("com.amazon.tv.launcher", "com.amazon.tv.launcher.ui.SettingsActivity");
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            try {
                startActivity(i);
                return;
            } catch (Exception ignored) {
            }
            Intent fallback = new Intent(Settings.ACTION_SETTINGS);
            fallback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            try {
                startActivity(fallback);
            } catch (Exception ignored) {
            }
        }

        @JavascriptInterface
        public void retry() {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    loadDashboard();
                }
            });
        }

        @JavascriptInterface
        public String stickQuery() {
            return MainActivity.stickQuery(MainActivity.this);
        }

        @JavascriptInterface
        public String serverUrl() {
            return MainActivity.serverUrl(MainActivity.this);
        }
    }

    private static String toDataUrl(Drawable d, boolean banner) {
        int w = 320, h = 180;
        Bitmap bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(bmp);
        if (banner) {
            d.setBounds(0, 0, w, h);
        } else {
            // Plain app icon: center it on a dark tile.
            c.drawColor(0xFF13221B);
            int size = 110;
            int left = (w - size) / 2, top = (h - size) / 2;
            d.setBounds(left, top, left + size, top + size);
        }
        d.draw(c);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        bmp.compress(Bitmap.CompressFormat.PNG, 100, out);
        bmp.recycle();
        return "data:image/png;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP);
    }
}
