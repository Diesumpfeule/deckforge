package local.deckforge;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/**
 * Shows the deckforge page fullscreen. The PC starts it over adb with the device's serial (its layout),
 * the orientation and the port; started by hand it uses the last ones. The page decides when the screen
 * stays on (only while the PC answers).
 */
public class MainActivity extends Activity {
    private WebView web;
    private String url;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().getAttributes().layoutInDisplayCutoutMode =
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setMediaPlaybackRequiresUserGesture(false);
        web.addJavascriptInterface(this, "deck");
        setContentView(web);
        open(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        open(intent);
    }

    /** Device, orientation and port from the PC (adb am start --es device … --es orientation … --ei port …). */
    private void open(Intent intent) {
        SharedPreferences p = getSharedPreferences("deckforge", MODE_PRIVATE);
        String device = intent.getStringExtra("device");
        String orientation = intent.getStringExtra("orientation");
        int port = intent.getIntExtra("port", 0);
        SharedPreferences.Editor e = p.edit();
        if (device != null) e.putString("device", device);
        if (orientation != null) e.putString("orientation", orientation);
        if (port > 0) e.putInt("port", port);
        e.apply();
        device = p.getString("device", "*");
        orientation = p.getString("orientation", "landscape");
        port = p.getInt("port", 8765);
        if ("portrait".equals(orientation)) setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT);
        else if ("auto".equals(orientation)) setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_FULL_USER);
        else setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
        String base = "http://localhost:" + port + "/";
        url = base + "?device=" + Uri.encode(device);
        web.setWebViewClient(new Client(base, url));
        web.loadUrl(url);
    }

    // named, not anonymous: old d8 versions crash on anonymous classes from newer javac
    private static class Client extends WebViewClient {
        private final String base;
        private final String url;

        Client(String base, String url) {
            this.base = base;
            this.url = url;
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            return !request.getUrl().toString().startsWith(base);
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) {
                view.loadData("<body style='background:#000;color:#777;font:16px monospace;display:flex;"
                        + "align-items:center;justify-content:center;height:100vh;margin:0'>PC not reachable</body>",
                        "text/html", "utf-8");
                view.postDelayed(() -> view.loadUrl(url), 3000);
            }
        }
    }

    @JavascriptInterface
    public void awake(boolean on) {
        runOnUiThread(() -> {
            if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        });
    }

    @Override
    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    @Override
    public void onBackPressed() {
        // a deck has nowhere to go back to
    }
}
