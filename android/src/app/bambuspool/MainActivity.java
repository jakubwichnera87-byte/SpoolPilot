package app.bambuspool;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ClipData;
import android.content.ComponentName;
import android.content.ContentProvider;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Matrix;
import android.media.ExifInterface;
import android.net.Uri;
import android.util.Base64;
import android.nfc.NdefMessage;
import android.nfc.NdefRecord;
import android.nfc.NfcAdapter;
import android.nfc.Tag;
import android.nfc.tech.Ndef;
import android.nfc.tech.NdefFormatable;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.ParcelFileDescriptor;
import android.os.Parcelable;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.os.VibratorManager;
import android.provider.MediaStore;
import android.speech.tts.TextToSpeech;
import android.view.Window;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.atomic.AtomicLong;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * BambuSpool Ultimate Pro v7.0.0 Android Workshop Pilot:
 * - 3 Automatic Modes: Home Wi-Fi LAN / Optional Tailscale VPN (100.x.y.z) / Standalone 4G/5G LTE
 * - 1-Tap Bambu Handy Launcher (`bbl.intl.bambulab.com`) for machine remote & live camera
 * - Read-only Live Progress Bar + PEI Cooldown Alert + Active Spool Gram Deduction
 * - Native NFC/QR Spoolman, Weighing, Drying, Quote/ROI, 200+ Recommendations & Cloud/CSV Backups
 */
public class MainActivity extends Activity implements PrintProgressService.UiTelemetryListener {

    private static final String CHANNEL_ID = "bambuspool_alerts";
    public static final String BAMBU_HANDY_PKG = "bbl.intl.bambulab.com";
    private static final String BAMBU_HANDY_ALT_PKG = "com.bambulab.bambuhandy";
    private static final int REQ_NOTIF_PERM = 101;
    private static final int REQ_SAF_CREATE_DOC = 201;
    private static final int REQ_SAF_OPEN_BACKUP = 202;
    private static final int REQ_CAMERA_PERM = 203;
    private static final int REQ_WEB_FILE_CHOOSER = 204;
    private static final int REQ_LABEL_CAMERA = 205;
    private static final int REQ_LABEL_GALLERY = 206;
    private static final int REQ_LABEL_CAMERA_PERM = 207;

    private WebView webView;
    private volatile boolean pageLoaded = false;
    private volatile boolean launchingChildActivity = false;
    private volatile boolean pendingLockBarPreview = false;
    private volatile int pendingSpoolDeepLinkId = -1;
    private volatile String pendingPairUri = null;
    private volatile String pendingTabShortcut = null;
    private volatile String pendingActionShortcut = null;
    private volatile String pendingSharedUrl = null;
    private volatile int pendingNfcWriteSpoolId = -1;
    private volatile PermissionRequest pendingWebCameraReq = null;
    private ValueCallback<Uri[]> pendingFileChooserCallback = null;
    private Uri pendingCameraCaptureUri = null;
    private volatile String pendingSafWriteContent = null;
    private volatile String pendingSafWriteFileName = null;
    private volatile String pendingSafWriteTempName = null;
    private NfcAdapter nfcAdapter;
    private TextToSpeech tts;
    private volatile boolean ttsReady = false;
    private int notifCounter = 100;
    private final ExecutorService httpPool = Executors.newFixedThreadPool(6);
    private final ExecutorService ioPool = Executors.newSingleThreadExecutor();
    private final AtomicLong saveStateSeq = new AtomicLong(0L);
    private final Object saveStateLock = new Object();
    private long lastSavedStateSeq = 0L;

    private static final class SavedFileResult {
        final boolean ok;
        final String displayPath;
        final Uri uri;
        final String error;

        SavedFileResult(boolean ok, String displayPath, Uri uri, String error) {
            this.ok = ok;
            this.displayPath = displayPath;
            this.uri = uri;
            this.error = error;
        }
    }

    private static Intent resolveBambuHandyLaunchIntent(PackageManager pm) {
        if (pm == null) return null;
        String[] pkgs = new String[]{BAMBU_HANDY_PKG, BAMBU_HANDY_ALT_PKG};
        for (String pkg : pkgs) {
            try {
                Intent direct = pm.getLaunchIntentForPackage(pkg);
                if (direct != null) {
                    direct.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    return direct;
                }
                Intent probe = new Intent(Intent.ACTION_MAIN);
                probe.addCategory(Intent.CATEGORY_LAUNCHER);
                probe.setPackage(pkg);
                java.util.List<ResolveInfo> acts = pm.queryIntentActivities(probe, 0);
                if (acts != null && !acts.isEmpty() && acts.get(0).activityInfo != null) {
                    Intent explicit = new Intent(Intent.ACTION_MAIN);
                    explicit.addCategory(Intent.CATEGORY_LAUNCHER);
                    explicit.setComponent(new ComponentName(pkg, acts.get(0).activityInfo.name));
                    explicit.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    return explicit;
                }
            } catch (Exception ignored) {}
        }
        return null;
    }

    /**
     * Builds an Intent that launches official Bambu Handy (`bbl.intl.bambulab.com`),
     * or falls back to Google Play Store if not installed.
     */
    public static Intent buildBambuHandyOrStoreIntent(Context ctx) {
        if (ctx != null) {
            Intent launch = resolveBambuHandyLaunchIntent(ctx.getPackageManager());
            if (launch != null) {
                return launch;
            }
        }
        Intent webFallback = new Intent(
            Intent.ACTION_VIEW,
            Uri.parse("https://play.google.com/store/apps/details?id=" + BAMBU_HANDY_PKG)
        );
        webFallback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return webFallback;
    }

    public static boolean launchBambuHandyApp(final Context ctx) {
        if (ctx == null) return false;
        try {
            final Intent launch = resolveBambuHandyLaunchIntent(ctx.getPackageManager());
            if (launch != null) {
                if (ctx instanceof Activity) {
                    ((Activity) ctx).runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            try { ctx.startActivity(launch); } catch (Exception ignored) {}
                        }
                    });
                } else {
                    ctx.startActivity(launch);
                }
                return true;
            }
            Runnable fallbackRunner = new Runnable() {
                @Override
                public void run() {
                    try {
                        Intent market = new Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=" + BAMBU_HANDY_PKG));
                        market.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                        ctx.startActivity(market);
                    } catch (Exception e) {
                        try {
                            Intent web = new Intent(
                                Intent.ACTION_VIEW,
                                Uri.parse("https://play.google.com/store/apps/details?id=" + BAMBU_HANDY_PKG)
                            );
                            web.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                            ctx.startActivity(web);
                        } catch (Exception ignored) {}
                    }
                }
            };
            if (ctx instanceof Activity) {
                ((Activity) ctx).runOnUiThread(fallbackRunner);
            } else {
                fallbackRunner.run();
            }
        } catch (Exception ignored) {}
        return false;
    }

    private final java.util.List<String> pendingJsCalls = new java.util.ArrayList<String>();
    private final Object pendingJsLock = new Object();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (savedInstanceState != null) {
            String savedCam = savedInstanceState.getString("pendingCameraCaptureUri", null);
            if (savedCam != null && !savedCam.isEmpty()) {
                try { pendingCameraCaptureUri = Uri.parse(savedCam); } catch (Exception ignored) {}
            }
            pendingSafWriteFileName = savedInstanceState.getString("pendingSafWriteFileName", null);
            pendingSafWriteTempName = savedInstanceState.getString("pendingSafWriteTempName", null);
        }
        Window w = getWindow();
        if (w != null) {
            w.setStatusBarColor(Color.parseColor("#0A0E13"));
            w.setNavigationBarColor(Color.parseColor("#0A0E13"));
        }

        createNotificationChannel();
        requestNotifPermissionIfNeeded();
        nfcAdapter = NfcAdapter.getDefaultAdapter(this);
        initPolishTts();

        extractIncomingIntent(getIntent());

        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#0A0E13"));
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setAllowFileAccess(true);
        ws.setAllowContentAccess(true);
        ws.setAllowUniversalAccessFromFileURLs(true);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                pageLoaded = true;
                flushPendingJsCalls();
                flushPendingDeepLinks();
            }

            // The NativeBridge (loadState = full store incl. cloud token & printer access codes) is exposed to
            // whatever page the WebView shows. Never navigate the WebView itself away from the bundled UI:
            // open every other link in the system browser instead.
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, android.webkit.WebResourceRequest request) {
                Uri u = request != null ? request.getUrl() : null;
                return handleExternalNavigation(u != null ? u.toString() : null);
            }

            @Override
            @SuppressWarnings("deprecation")
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return handleExternalNavigation(url);
            }
        });
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(final PermissionRequest request) {
                if (request == null) return;
                boolean wantsVideo = false;
                for (String res : request.getResources()) {
                    if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(res)) {
                        wantsVideo = true;
                        break;
                    }
                }
                if (!wantsVideo) {
                    request.deny();
                    return;
                }
                if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                    try {
                        request.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
                    } catch (IllegalStateException ignored) {}
                } else {
                    if (pendingWebCameraReq != null && pendingWebCameraReq != request) {
                        try { pendingWebCameraReq.deny(); } catch (IllegalStateException ignored) {}
                    }
                    pendingWebCameraReq = request;
                    requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_CAMERA_PERM);
                }
            }

            @Override
            public void onPermissionRequestCanceled(PermissionRequest request) {
                if (pendingWebCameraReq == request) {
                    pendingWebCameraReq = null;
                }
            }

            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> filePathCallback, FileChooserParams fileChooserParams) {
                if (pendingFileChooserCallback != null) {
                    try { pendingFileChooserCallback.onReceiveValue(null); } catch (Exception ignored) {}
                    pendingFileChooserCallback = null;
                }
                pendingFileChooserCallback = filePathCallback;
                pendingCameraCaptureUri = null;
                try {
                    String[] acceptTypes = (fileChooserParams != null) ? fileChooserParams.getAcceptTypes() : null;
                    boolean wantsImage = false;
                    if (acceptTypes != null) {
                        for (String t : acceptTypes) {
                            if (t != null && t.toLowerCase(Locale.ROOT).contains("image")) {
                                wantsImage = true;
                                break;
                            }
                        }
                    }
                    Intent contentIntent = new Intent(Intent.ACTION_GET_CONTENT);
                    contentIntent.addCategory(Intent.CATEGORY_OPENABLE);
                    contentIntent.setType(wantsImage ? "image/*" : "*/*");

                    Intent chooser = Intent.createChooser(contentIntent, wantsImage ? "Select or Capture Photo" : "Choose File");
                    if (wantsImage && checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                        Uri camUri = createTempMediaImageUri();
                        if (camUri != null) {
                            pendingCameraCaptureUri = camUri;
                            Intent camIntent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                            camIntent.putExtra(MediaStore.EXTRA_OUTPUT, camUri);
                            camIntent.setClipData(android.content.ClipData.newRawUri("camera_capture", camUri));
                            camIntent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                            chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{camIntent});
                        }
                    }
                    launchChildForResult(chooser, REQ_WEB_FILE_CHOOSER);
                    return true;
                } catch (Exception e) {
                    if (pendingFileChooserCallback != null) {
                        try { pendingFileChooserCallback.onReceiveValue(null); } catch (Exception ignored) {}
                        pendingFileChooserCallback = null;
                    }
                    return false;
                }
            }
        });
        webView.addJavascriptInterface(new NativeBridge(), "NativeBridge");

        setContentView(webView);
        PrintProgressService.setUiListener(this);
        webView.loadUrl("file:///android_asset/www/index.html");
    }

    /** Returns true (navigation handled/blocked) for anything outside the bundled file:///android_asset UI. */
    private boolean handleExternalNavigation(String url) {
        if (url == null) return true;
        String low = url.trim().toLowerCase(Locale.ROOT);
        if (low.startsWith("file:///android_asset/")) return false;
        if (low.startsWith("https://") || low.startsWith("http://") || low.startsWith("market://")) {
            try {
                Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url.trim()));
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(i);
            } catch (Exception ignored) {}
        }
        return true;
    }

    private void initPolishTts() {
        try {
            tts = new TextToSpeech(this, new TextToSpeech.OnInitListener() {
                @Override
                public void onInit(int status) {
                    if (status == TextToSpeech.SUCCESS && tts != null) {
                        String initTag = "en-US";
                        try {
                            JSONObject root = new JSONObject(MqttHelper.loadStoreRaw(MainActivity.this));
                            JSONObject st = root.optJSONObject("settings");
                            if (st != null) {
                                initTag = normalizeLangTag(st.optString("language", "en-US"));
                            }
                        } catch (Exception ignored) {}
                        tts.setLanguage(Locale.forLanguageTag(initTag));
                        ttsReady = true;
                    }
                }
            });
        } catch (Exception ignored) {}
    }

    private static String normalizeLangTag(String raw) {
        if (raw == null || raw.trim().isEmpty()) return "en-US";
        String s = raw.trim();
        if (s.contains("-")) return s;
        String low = s.toLowerCase(Locale.ROOT);
        switch (low) {
            case "pl": return "pl-PL";
            case "de": return "de-DE";
            case "es": return "es-ES";
            case "fr": return "fr-FR";
            case "cs": return "cs-CZ";
            case "en":
            default: return "en-US";
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        extractIncomingIntent(intent);
        flushPendingDeepLinks();
    }

    @Override
    protected void onStart() {
        super.onStart();
        PrintProgressService.setUiListener(this);
        PrintProgressService.onUiAttached();
        if (pageLoaded && PrintProgressService.isBambuConfigured(this) && PrintProgressService.hasPrinterSerial(this)) {
            if (!PrintProgressService.isServiceRunning()) {
                startProgressServiceInternal(PrintProgressService.ACTION_START_OR_RECONNECT);
            } else {
                PrintProgressService.wakeOrRetryIfOfflineStatic();
            }
        }
    }

    private void launchChildForResult(Intent intent, int requestCode) {
        launchingChildActivity = true;
        try {
            startActivityForResult(intent, requestCode);
        } catch (RuntimeException e) {
            launchingChildActivity = false;
            throw e;
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        launchingChildActivity = false;
        if (pendingUpdateInstall) {
            if (Build.VERSION.SDK_INT < 26 || getPackageManager().canRequestPackageInstalls()) {
                launchUpdateInstaller(); // back from the "install unknown apps" screen with the permission granted
            } else {
                pendingUpdateInstall = false;
                updateProgressToJs("permission_denied", 0, "Install unknown apps permission was not granted.");
            }
        }
        PrintProgressService.setUiListener(this);
        PrintProgressService.onUiAttached();
        enableNfcReader();
    }

    @Override
    protected void onUserLeaveHint() {
        super.onUserLeaveHint();
        if (launchingChildActivity) {
            // In-app Camera / Gallery / SAF picker launched — keep live UI listener attached cleanly.
            return;
        }
        // Promote background idle-watch while Activity is still foreground-eligible (Android 12-15 FGS rule).
        PrintProgressService.clearUiListener(this, true);
    }

    @Override
    protected void onPause() {
        disableNfcReader();
        if (webView != null) {
            try {
                webView.evaluateJavascript("if(typeof flushPersistNow==='function')flushPersistNow();", null);
            } catch (Exception ignored) {}
        }
        super.onPause();
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (pendingCameraCaptureUri != null) {
            outState.putString("pendingCameraCaptureUri", pendingCameraCaptureUri.toString());
        }
        if (pendingSafWriteFileName != null) {
            outState.putString("pendingSafWriteFileName", pendingSafWriteFileName);
        }
        if (pendingSafWriteTempName != null) {
            outState.putString("pendingSafWriteTempName", pendingSafWriteTempName);
        }
    }

    @Override
    protected void onStop() {
        if (!launchingChildActivity) {
            PrintProgressService.clearUiListener(this, true);
        }
        super.onStop();
    }

    private void runOnIoPool(Runnable task) {
        if (task == null || ioPool.isShutdown()) return;
        try {
            ioPool.execute(task);
        } catch (RejectedExecutionException ignored) {}
    }

    private boolean runOnHttpPool(Runnable task) {
        if (task == null || httpPool.isShutdown()) return false;
        try {
            httpPool.execute(task);
            return true;
        } catch (RejectedExecutionException ignored) {
            return false;
        }
    }

    @Override
    protected void onDestroy() {
        PrintProgressService.clearUiListener(this, false);
        if (webView != null) {
            try { webView.removeJavascriptInterface("NativeBridge"); } catch (Exception ignored) {}
            try { webView.stopLoading(); } catch (Exception ignored) {}
            try { webView.destroy(); } catch (Exception ignored) {}
            webView = null;
        }
        try { httpPool.shutdownNow(); } catch (Exception ignored) {}
        try { ioPool.shutdown(); } catch (Exception ignored) {}
        if (tts != null) {
            try { tts.shutdown(); } catch (Exception ignored) {}
            tts = null;
        }
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        if (webView != null && pageLoaded) {
            webView.evaluateJavascript("(window.handleAndroidBack ? window.handleAndroidBack() : false)", new ValueCallback<String>() {
                @Override
                public void onReceiveValue(String value) {
                    if ("true".equals(value) || "\"true\"".equals(value)) {
                        return;
                    }
                    if (webView != null && webView.canGoBack()) {
                        webView.goBack();
                    } else {
                        PrintProgressService.clearUiListener(MainActivity.this, true);
                        finish();
                    }
                }
            });
        } else {
            PrintProgressService.clearUiListener(MainActivity.this, true);
            super.onBackPressed();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        launchingChildActivity = false;
        if (requestCode == REQ_SAF_CREATE_DOC) {
            String content = pendingSafWriteContent;
            final String fname = pendingSafWriteFileName;
            final String tmpName = pendingSafWriteTempName;
            pendingSafWriteContent = null;
            pendingSafWriteFileName = null;
            pendingSafWriteTempName = null;
            File tmpSafFile = (tmpName != null && tmpName.matches("^spoolpilot_saf_[0-9]+\\.tmp$"))
                ? new File(getCacheDir(), tmpName)
                : null;
            try {
                if (content == null && tmpSafFile != null && tmpSafFile.isFile()) {
                    try (InputStream fis = new java.io.FileInputStream(tmpSafFile)) {
                        content = MqttHelper.readStreamUtf8(fis);
                    } catch (Exception ignored) {}
                }
                if (resultCode == RESULT_OK && data != null && data.getData() != null && content != null) {
                    Uri uri = data.getData();
                    try {
                        OutputStream rawOs = null;
                        try {
                            rawOs = getContentResolver().openOutputStream(uri, "wt");
                        } catch (Exception ignored) {}
                        if (rawOs == null) rawOs = getContentResolver().openOutputStream(uri);
                        if (rawOs != null) {
                            try (OutputStream os = rawOs) {
                                os.write(content.getBytes(StandardCharsets.UTF_8));
                                os.flush();
                            }
                            triggerShortVibration();
                            String msg = (fname != null ? fname + " -> " : "") + uri.toString();
                            sendToJs("window.onNativeExportResult && window.onNativeExportResult(true, " + jsQuote(msg) + ")");
                            return;
                        }
                    } catch (Exception e) {
                        sendToJs("window.onNativeExportResult && window.onNativeExportResult(false, " + jsQuote("SAF write error: " + e.getMessage()) + ")");
                        return;
                    }
                }
                sendToJs("window.onNativeExportResult && window.onNativeExportResult(false, " + jsQuote("File save cancelled") + ")");
            } finally {
                if (tmpSafFile != null && tmpSafFile.exists()) {
                    try { tmpSafFile.delete(); } catch (Exception ignored) {}
                }
            }
        } else if (requestCode == REQ_SAF_OPEN_BACKUP) {
            if (resultCode == RESULT_OK && data != null && data.getData() != null) {
                Uri uri = data.getData();
                try {
                    InputStream is = getContentResolver().openInputStream(uri);
                    if (is != null) {
                        String raw = MqttHelper.readStreamUtf8(is);
                        if (raw.startsWith("\uFEFF")) raw = raw.substring(1);
                        triggerShortVibration();
                        sendToJs("window.onNativeBackupRestored && window.onNativeBackupRestored(" + jsQuote(raw) + ")");
                        return;
                    }
                } catch (Exception e) {
                    sendToJs("window.onNativeExportResult && window.onNativeExportResult(false, " + jsQuote("Backup read error: " + e.getMessage()) + ")");
                }
            }
        } else if (requestCode == REQ_WEB_FILE_CHOOSER) {
            ValueCallback<Uri[]> cb = pendingFileChooserCallback;
            pendingFileChooserCallback = null;
            Uri camUri = pendingCameraCaptureUri;
            pendingCameraCaptureUri = null;
            if (cb != null) {
                Uri[] results = null;
                if (resultCode == RESULT_OK) {
                    if (data != null && data.getData() != null) {
                        results = new Uri[]{data.getData()};
                        cleanupTempMediaUri(camUri);
                    } else if (data != null && data.getClipData() != null && data.getClipData().getItemCount() > 0) {
                        results = new Uri[]{data.getClipData().getItemAt(0).getUri()};
                        cleanupTempMediaUri(camUri);
                    } else if (camUri != null) {
                        results = new Uri[]{camUri};
                    }
                } else {
                    cleanupTempMediaUri(camUri);
                }
                try { cb.onReceiveValue(results); } catch (Exception ignored) {}
            }
        } else if (requestCode == REQ_LABEL_CAMERA) {
            final Uri camUri = pendingCameraCaptureUri;
            pendingCameraCaptureUri = null;
            if (resultCode == RESULT_OK) {
                if (camUri != null) {
                    processLabelImageUriAsync(camUri, true);
                } else if (data != null && data.getExtras() != null && data.getExtras().get("data") instanceof Bitmap) {
                    final Bitmap thumb = (Bitmap) data.getExtras().get("data");
                    processLabelBitmapAsync(thumb);
                } else {
                    sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', 'No image captured')");
                }
            } else {
                cleanupTempMediaUri(camUri);
                sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', 'cancelled')");
            }
        } else if (requestCode == REQ_LABEL_GALLERY) {
            if (resultCode == RESULT_OK && data != null && data.getData() != null) {
                processLabelImageUriAsync(data.getData(), false);
            } else {
                sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', 'cancelled')");
            }
        }
    }

    static final String UPDATE_APK_NAME = "spoolpilot_update.apk";
    private volatile boolean pendingUpdateInstall = false;

    /** Signing certificates (SHA-256 hex) of the installed app or of an APK file; empty set when unreadable. */
    private java.util.Set<String> signingDigests(String apkPathOrNull) {
        java.util.Set<String> out = new java.util.HashSet<>();
        try {
            PackageManager pm = getPackageManager();
            android.content.pm.PackageInfo pi;
            android.content.pm.Signature[] sigs = null;
            if (Build.VERSION.SDK_INT >= 28) {
                int fl = PackageManager.GET_SIGNING_CERTIFICATES;
                pi = apkPathOrNull == null ? pm.getPackageInfo(getPackageName(), fl) : pm.getPackageArchiveInfo(apkPathOrNull, fl);
                if (pi != null && pi.signingInfo != null) {
                    sigs = pi.signingInfo.hasMultipleSigners() ? pi.signingInfo.getApkContentsSigners() : pi.signingInfo.getSigningCertificateHistory();
                }
            } else {
                int fl = PackageManager.GET_SIGNATURES;
                pi = apkPathOrNull == null ? pm.getPackageInfo(getPackageName(), fl) : pm.getPackageArchiveInfo(apkPathOrNull, fl);
                if (pi != null) sigs = pi.signatures;
            }
            if (sigs != null) {
                java.security.MessageDigest md = java.security.MessageDigest.getInstance("SHA-256");
                for (android.content.pm.Signature sg : sigs) {
                    byte[] d = md.digest(sg.toByteArray());
                    StringBuilder sb = new StringBuilder();
                    for (byte b : d) sb.append(String.format(Locale.US, "%02x", b));
                    out.add(sb.toString());
                }
            }
        } catch (Exception ignored) {}
        return out;
    }

    private static byte[] readAllBytes(File f) throws java.io.IOException {
        try (FileInputStream fis = new FileInputStream(f); ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[32768];
            int n;
            while ((n = fis.read(buf)) > 0) bos.write(buf, 0, n);
            return bos.toByteArray();
        }
    }

    private void updateProgressToJs(String stage, int pct, String msg) {
        sendToJs("window.onNativeUpdateProgress && window.onNativeUpdateProgress(" + jsQuote(stage) + ", " + pct + ", " + jsQuote(msg == null ? "" : msg) + ")");
    }

    /** Opens the system installer for the downloaded update (asks for "install unknown apps" first if needed). */
    private void launchUpdateInstaller() {
        final File apk = new File(getCacheDir(), UPDATE_APK_NAME);
        if (!apk.exists()) {
            updateProgressToJs("error", 0, "update file missing");
            return;
        }
        if (Build.VERSION.SDK_INT >= 26 && !getPackageManager().canRequestPackageInstalls()) {
            pendingUpdateInstall = true;
            updateProgressToJs("need_permission", 100, "");
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        Intent i = new Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName()));
                        startActivity(i);
                    } catch (Exception e) {
                        updateProgressToJs("error", 0, "settings: " + e.getMessage());
                    }
                }
            });
            return;
        }
        pendingUpdateInstall = false;
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    Uri uri = Uri.parse("content://" + CacheFileProvider.AUTHORITY + "/" + UPDATE_APK_NAME);
                    Intent i = new Intent(Intent.ACTION_VIEW);
                    i.setDataAndType(uri, "application/vnd.android.package-archive");
                    i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(i);
                    updateProgressToJs("installing", 100, "");
                } catch (Exception e) {
                    updateProgressToJs("error", 0, "installer: " + e.getMessage());
                }
            }
        });
    }

    public static final class CacheFileProvider extends ContentProvider {
        public static final String AUTHORITY = "app.bambuspool.cacheprovider";

        private File resolveSafeCacheFile(Uri uri) {
            Context ctx = getContext();
            if (ctx == null || uri == null) return null;
            String seg = uri.getLastPathSegment();
            if (seg == null) return null;
            if (seg.equals(UPDATE_APK_NAME)) return new File(ctx.getCacheDir(), seg);
            if (seg.matches("^spoolpilot_scan_[0-9]+\\.jpg$")) return new File(ctx.getCacheDir(), seg);
            if (seg.matches("^spoolpilot_share_[A-Za-z0-9._-]{1,120}$") && !seg.contains("..")) {
                return new File(ctx.getCacheDir(), seg);
            }
            return null;
        }

        @Override
        public boolean onCreate() {
            return true;
        }

        @Override
        public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
            File f = resolveSafeCacheFile(uri);
            if (f == null || !f.exists()) return null;
            String[] cols = (projection != null && projection.length > 0)
                ? projection
                : new String[]{MediaStore.MediaColumns.DISPLAY_NAME, MediaStore.MediaColumns.SIZE};
            MatrixCursor mc = new MatrixCursor(cols, 1);
            Object[] row = new Object[cols.length];
            for (int i = 0; i < cols.length; i++) {
                if (MediaStore.MediaColumns.DISPLAY_NAME.equals(cols[i])) row[i] = f.getName();
                else if (MediaStore.MediaColumns.SIZE.equals(cols[i])) row[i] = f.length();
                else row[i] = null;
            }
            mc.addRow(row);
            return mc;
        }

        @Override
        public String getType(Uri uri) {
            String seg = uri != null ? uri.getLastPathSegment() : null;
            if (UPDATE_APK_NAME.equals(seg)) return "application/vnd.android.package-archive";
            if (seg != null && seg.startsWith("spoolpilot_share_")) {
                String low = seg.toLowerCase(Locale.ROOT);
                if (low.endsWith(".json")) return "application/json";
                if (low.endsWith(".csv")) return "text/csv";
                if (low.endsWith(".txt") || low.endsWith(".gcode")) return "text/plain";
                return "application/octet-stream";
            }
            return "image/jpeg";
        }

        @Override
        public Uri insert(Uri uri, ContentValues values) {
            return null;
        }

        @Override
        public int delete(Uri uri, String selection, String[] selectionArgs) {
            File f = resolveSafeCacheFile(uri);
            return (f != null && f.exists() && f.delete()) ? 1 : 0;
        }

        @Override
        public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
            return 0;
        }

        @Override
        public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
            File f = resolveSafeCacheFile(uri);
            if (f == null) throw new FileNotFoundException("Invalid cache URI");
            return ParcelFileDescriptor.open(f, ParcelFileDescriptor.parseMode(mode));
        }
    }

    private Uri createTempMediaImageUri() {
        String fname = "spoolpilot_scan_" + System.currentTimeMillis() + ".jpg";
        try {
            File cacheFile = new File(getCacheDir(), fname);
            if (!cacheFile.exists()) cacheFile.createNewFile();
            return Uri.parse("content://" + CacheFileProvider.AUTHORITY + "/" + cacheFile.getName());
        } catch (Exception ignored) {}
        try {
            ContentValues cv = new ContentValues();
            cv.put(MediaStore.Images.Media.DISPLAY_NAME, fname);
            cv.put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg");
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                cv.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/SpoolPilotTemp");
            }
            Uri mediaUri = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, cv);
            if (mediaUri != null) return mediaUri;
        } catch (Exception ignored) {}
        return null;
    }

    private InputStream openImageUriStream(Uri uri) throws Exception {
        if (uri == null) return null;
        if ("file".equalsIgnoreCase(uri.getScheme()) && uri.getPath() != null) {
            return new FileInputStream(new File(uri.getPath()));
        }
        return getContentResolver().openInputStream(uri);
    }

    private void cleanupTempMediaUri(Uri uri) {
        if (uri == null) return;
        try {
            if ("file".equalsIgnoreCase(uri.getScheme()) && uri.getPath() != null) {
                new File(uri.getPath()).delete();
                return;
            }
            getContentResolver().delete(uri, null, null);
        } catch (Exception ignored) {}
    }

    private static int parseJpegExifTag0112(byte[] data, int length) {
        if (data == null || length < 14 || (data[0] & 0xFF) != 0xFF || (data[1] & 0xFF) != 0xD8) {
            return ExifInterface.ORIENTATION_NORMAL;
        }
        int pos = 2;
        while (pos + 4 < length && (data[pos] & 0xFF) == 0xFF) {
            int marker = data[pos + 1] & 0xFF;
            if (marker == 0xDA || marker == 0xD9) break;
            int segLen = ((data[pos + 2] & 0xFF) << 8) | (data[pos + 3] & 0xFF);
            if (segLen < 2 || pos + 2 + segLen > length) break;
            if (marker == 0xE1 && segLen >= 16
                && data[pos + 4] == 'E' && data[pos + 5] == 'x'
                && data[pos + 6] == 'i' && data[pos + 7] == 'f'
                && data[pos + 8] == 0 && data[pos + 9] == 0) {
                int tiff = pos + 10;
                boolean little = (data[tiff] == 'I' && data[tiff + 1] == 'I');
                int ifdOff = readExifInt32(data, tiff + 4, little);
                int ifd = tiff + ifdOff;
                if (ifd >= tiff && ifd + 2 <= pos + 2 + segLen) {
                    int count = readExifUint16(data, ifd, little);
                    int entry = ifd + 2;
                    for (int i = 0; i < count && entry + 12 <= pos + 2 + segLen; i++, entry += 12) {
                        int tag = readExifUint16(data, entry, little);
                        if (tag == 0x0112) {
                            return readExifUint16(data, entry + 8, little);
                        }
                    }
                }
                break;
            }
            pos += 2 + segLen;
        }
        return ExifInterface.ORIENTATION_NORMAL;
    }

    private static int readExifUint16(byte[] b, int off, boolean little) {
        return little
            ? ((b[off] & 0xFF) | ((b[off + 1] & 0xFF) << 8))
            : (((b[off] & 0xFF) << 8) | (b[off + 1] & 0xFF));
    }

    private static int readExifInt32(byte[] b, int off, boolean little) {
        return little
            ? ((b[off] & 0xFF) | ((b[off + 1] & 0xFF) << 8) | ((b[off + 2] & 0xFF) << 16) | ((b[off + 3] & 0xFF) << 24))
            : (((b[off] & 0xFF) << 24) | ((b[off + 1] & 0xFF) << 16) | ((b[off + 2] & 0xFF) << 8) | (b[off + 3] & 0xFF));
    }

    private int readJpegExifOrientation(Uri uri) {
        try (InputStream is = openImageUriStream(uri)) {
            if (is != null) {
                ExifInterface exif = new ExifInterface(is);
                int ori = exif.getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_UNDEFINED);
                if (ori != ExifInterface.ORIENTATION_UNDEFINED) return ori;
            }
        } catch (Exception ignored) {}
        try (InputStream is = openImageUriStream(uri)) {
            if (is != null) {
                byte[] hdr = new byte[65536];
                int total = 0;
                while (total < hdr.length) {
                    int n = is.read(hdr, total, hdr.length - total);
                    if (n <= 0) break;
                    total += n;
                }
                return parseJpegExifTag0112(hdr, total);
            }
        } catch (Exception ignored) {}
        return ExifInterface.ORIENTATION_NORMAL;
    }

    private static Bitmap applyExifOrientation(Bitmap bmp, int orientation) {
        if (bmp == null || orientation <= ExifInterface.ORIENTATION_NORMAL) return bmp;
        Matrix m = new Matrix();
        switch (orientation) {
            case ExifInterface.ORIENTATION_FLIP_HORIZONTAL:
                m.setScale(-1f, 1f);
                break;
            case ExifInterface.ORIENTATION_ROTATE_180:
                m.setRotate(180f);
                break;
            case ExifInterface.ORIENTATION_FLIP_VERTICAL:
                m.setRotate(180f);
                m.postScale(-1f, 1f);
                break;
            case ExifInterface.ORIENTATION_TRANSPOSE:
                m.setRotate(90f);
                m.postScale(-1f, 1f);
                break;
            case ExifInterface.ORIENTATION_ROTATE_90:
                m.setRotate(90f);
                break;
            case ExifInterface.ORIENTATION_TRANSVERSE:
                m.setRotate(-90f);
                m.postScale(-1f, 1f);
                break;
            case ExifInterface.ORIENTATION_ROTATE_270:
                m.setRotate(270f);
                break;
            default:
                return bmp;
        }
        try {
            Bitmap rotated = Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(), bmp.getHeight(), m, true);
            if (rotated != null && rotated != bmp) {
                bmp.recycle();
                return rotated;
            }
        } catch (OutOfMemoryError | Exception ignored) {}
        return bmp;
    }

    private void launchNativeLabelCamera() {
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_LABEL_CAMERA_PERM);
            return;
        }
        try {
            Intent camIntent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            Uri camUri = createTempMediaImageUri();
            pendingCameraCaptureUri = camUri;
            if (camUri != null) {
                camIntent.putExtra(MediaStore.EXTRA_OUTPUT, camUri);
                camIntent.setClipData(ClipData.newRawUri("camera_capture", camUri));
                camIntent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            }
            launchChildForResult(camIntent, REQ_LABEL_CAMERA);
        } catch (Exception e) {
            cleanupTempMediaUri(pendingCameraCaptureUri);
            pendingCameraCaptureUri = null;
            sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', " + jsQuote("Camera error: " + e.getMessage()) + ")");
        }
    }

    private void launchNativeLabelGallery() {
        try {
            Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
            pick.addCategory(Intent.CATEGORY_OPENABLE);
            pick.setType("image/*");
            launchChildForResult(Intent.createChooser(pick, "Choose Spool Photo"), REQ_LABEL_GALLERY);
        } catch (Exception e) {
            sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', " + jsQuote("Gallery error: " + e.getMessage()) + ")");
        }
    }

    private void processLabelImageUriAsync(final Uri uri, final boolean deleteAfter) {
        runOnIoPool(new Runnable() {
            @Override
            public void run() {
                try {
                    int exifOrient = readJpegExifOrientation(uri);
                    BitmapFactory.Options bounds = new BitmapFactory.Options();
                    bounds.inJustDecodeBounds = true;
                    try (InputStream is1 = openImageUriStream(uri)) {
                        if (is1 != null) BitmapFactory.decodeStream(is1, null, bounds);
                    }
                    int maxOrig = Math.max(bounds.outWidth, bounds.outHeight);
                    int sample = 1;
                    while (maxOrig / sample > 1400) sample *= 2;
                    BitmapFactory.Options opts = new BitmapFactory.Options();
                    opts.inSampleSize = sample;
                    Bitmap bmp = null;
                    try (InputStream is2 = openImageUriStream(uri)) {
                        if (is2 != null) bmp = BitmapFactory.decodeStream(is2, null, opts);
                    }
                    if (deleteAfter) cleanupTempMediaUri(uri);
                    if (bmp == null) {
                        sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', 'Could not decode image')");
                        return;
                    }
                    bmp = applyExifOrientation(bmp, exifOrient);
                    processLabelBitmapNow(bmp);
                } catch (Exception e) {
                    if (deleteAfter) cleanupTempMediaUri(uri);
                    sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', " + jsQuote("Image read error: " + e.getMessage()) + ")");
                }
            }
        });
    }

    private void processLabelBitmapAsync(final Bitmap bmp) {
        runOnIoPool(new Runnable() {
            @Override
            public void run() {
                processLabelBitmapNow(bmp);
            }
        });
    }

    private void processLabelBitmapNow(Bitmap bmp) {
        try {
            int w = bmp.getWidth();
            int h = bmp.getHeight();
            int maxDim = 1024;
            Bitmap scaled = bmp;
            if (w > maxDim || h > maxDim) {
                float ratio = Math.min((float) maxDim / Math.max(1, w), (float) maxDim / Math.max(1, h));
                scaled = Bitmap.createScaledBitmap(bmp, Math.max(1, Math.round(w * ratio)), Math.max(1, Math.round(h * ratio)), true);
            }
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            scaled.compress(Bitmap.CompressFormat.JPEG, 85, baos);
            String b64 = Base64.encodeToString(baos.toByteArray(), Base64.NO_WRAP);
            if (scaled != bmp) scaled.recycle();
            bmp.recycle();
            sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto(" + jsQuote(b64) + ", '')");
        } catch (Exception e) {
            sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', " + jsQuote("Compression error: " + e.getMessage()) + ")");
        }
    }

    private void startProgressServiceInternal(String action) {
        Intent svc = new Intent(MainActivity.this, PrintProgressService.class);
        svc.setAction(action);
        startProgressServiceIntent(svc);
    }

    private void startProgressServiceIntent(Intent svc) {
        if (svc == null) return;
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(svc);
            } else {
                startService(svc);
            }
        } catch (Exception fgsErr) {
            // Android 12-15 FGS quota / OEM fallback: when Activity is open, startService() still runs live MQTT!
            try {
                startService(svc);
            } catch (Exception ignored) {}
        }
    }

    private void triggerShortVibration() {
        try {
            try {
                org.json.JSONObject root = new org.json.JSONObject(MqttHelper.loadStoreRaw(this));
                org.json.JSONObject st = root.optJSONObject("settings");
                if (st != null && !st.optBoolean("haptic_enabled", true)) {
                    return;
                }
            } catch (Exception ignored) {}
            Vibrator vib = null;
            if (Build.VERSION.SDK_INT >= 31) {
                VibratorManager vm = (VibratorManager) getSystemService(Context.VIBRATOR_MANAGER_SERVICE);
                if (vm != null) vib = vm.getDefaultVibrator();
            } else {
                vib = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
            }
            if (vib != null && vib.hasVibrator()) {
                vib.vibrate(VibrationEffect.createOneShot(35, VibrationEffect.DEFAULT_AMPLITUDE));
            }
        } catch (Exception ignored) {}
    }

    private static String sanitizeFileName(String raw, String fallback) {
        if (raw == null || raw.trim().isEmpty()) return fallback;
        String clean = raw.trim().replaceAll("[\\\\/:*?\"<>|]", "_");
        return clean.isEmpty() ? fallback : clean;
    }

    private SavedFileResult writeBytesToPublicDownloads(String fileName, String mimeType, byte[] dataBytes) {
        return writeStreamToPublicDownloads(fileName, mimeType, new java.io.ByteArrayInputStream(dataBytes != null ? dataBytes : new byte[0]));
    }

    private SavedFileResult writeStreamToPublicDownloads(String fileName, String mimeType, InputStream inStream) {
        String cleanName = sanitizeFileName(fileName, "spoolpilot_export.json");
        String safeMime = (mimeType == null || mimeType.trim().isEmpty()) ? "application/octet-stream" : mimeType.trim();
        String publicDisplayPath = "/storage/emulated/0/Download/SpoolPilot/" + cleanName;
        Uri pendingMediaUri = null;
        File legacyDst = null;

        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                ContentResolver resolver = getContentResolver();
                String relPath = Environment.DIRECTORY_DOWNLOADS + "/SpoolPilot/";
                try {
                    resolver.delete(
                        MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                        MediaStore.MediaColumns.DISPLAY_NAME + "=? AND " + MediaStore.MediaColumns.RELATIVE_PATH + "=?",
                        new String[]{cleanName, relPath}
                    );
                } catch (Exception ignored) {}

                ContentValues cv = new ContentValues();
                cv.put(MediaStore.MediaColumns.DISPLAY_NAME, cleanName);
                cv.put(MediaStore.MediaColumns.MIME_TYPE, safeMime);
                cv.put(MediaStore.MediaColumns.RELATIVE_PATH, relPath);
                cv.put(MediaStore.MediaColumns.IS_PENDING, 1);

                Uri uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                if (uri == null) {
                    return new SavedFileResult(false, publicDisplayPath, null, "MediaStore could not create file in Downloads/SpoolPilot");
                }
                pendingMediaUri = uri;
                OutputStream os = resolver.openOutputStream(uri);
                if (os == null) {
                    try { resolver.delete(uri, null, null); } catch (Exception ignored) {}
                    return new SavedFileResult(false, publicDisplayPath, null, "Failed to open output stream");
                }
                try {
                    byte[] buf = new byte[16384];
                    int n;
                    while ((n = inStream.read(buf)) > 0) {
                        os.write(buf, 0, n);
                    }
                    os.flush();
                } finally {
                    try { os.close(); } catch (Exception ignored) {}
                }

                ContentValues done = new ContentValues();
                done.put(MediaStore.MediaColumns.IS_PENDING, 0);
                resolver.update(uri, done, null, null);
                pendingMediaUri = null;
                return new SavedFileResult(true, publicDisplayPath, uri, null);
            } else {
                boolean hasLegacyWritePerm =
                    checkSelfPermission("android.permission.WRITE_EXTERNAL_STORAGE") == PackageManager.PERMISSION_GRANTED;
                File baseDir;
                if (hasLegacyWritePerm) {
                    baseDir = new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "SpoolPilot");
                    if (!baseDir.exists() && !baseDir.mkdirs()) {
                        baseDir = new File(getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "SpoolPilot");
                        baseDir.mkdirs();
                    }
                } else {
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            try {
                                requestPermissions(new String[]{"android.permission.WRITE_EXTERNAL_STORAGE"}, 102);
                            } catch (Exception ignored) {}
                        }
                    });
                    baseDir = new File(getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "SpoolPilot");
                    baseDir.mkdirs();
                }
                File dst = new File(baseDir, cleanName);
                legacyDst = dst;
                FileOutputStream fos = new FileOutputStream(dst, false);
                try {
                    byte[] buf = new byte[16384];
                    int n;
                    while ((n = inStream.read(buf)) > 0) {
                        fos.write(buf, 0, n);
                    }
                    fos.flush();
                } finally {
                    try { fos.close(); } catch (Exception ignored) {}
                }
                legacyDst = null;

                Uri contentUri = null;
                try {
                    ContentValues values = new ContentValues();
                    values.put(MediaStore.MediaColumns.DATA, dst.getAbsolutePath());
                    values.put(MediaStore.MediaColumns.DISPLAY_NAME, cleanName);
                    values.put(MediaStore.MediaColumns.MIME_TYPE, safeMime);
                    contentUri = getContentResolver().insert(MediaStore.Files.getContentUri("external"), values);
                } catch (Exception ignored) {}
                if (contentUri == null && dst.isFile()) {
                    // Android 8-9 fallback when WRITE_EXTERNAL_STORAGE isn't granted: serve via CacheFileProvider for sharing
                    try {
                        String safeShareSeg = "spoolpilot_share_" + cleanName.replaceAll("[^A-Za-z0-9._-]", "_");
                        if (safeShareSeg.length() > 135) safeShareSeg = safeShareSeg.substring(0, 135);
                        File shareCache = new File(getCacheDir(), safeShareSeg);
                        try (InputStream fis = new java.io.FileInputStream(dst);
                             FileOutputStream sfos = new FileOutputStream(shareCache, false)) {
                            byte[] cbuf = new byte[16384];
                            int cn;
                            while ((cn = fis.read(cbuf)) > 0) sfos.write(cbuf, 0, cn);
                            sfos.flush();
                        }
                        contentUri = Uri.parse("content://" + CacheFileProvider.AUTHORITY + "/" + shareCache.getName());
                    } catch (Exception ignored) {}
                }
                return new SavedFileResult(true, dst.getAbsolutePath(), contentUri, null);
            }
        } catch (Exception e) {
            if (pendingMediaUri != null) {
                try { getContentResolver().delete(pendingMediaUri, null, null); } catch (Exception ignored) {}
            }
            if (legacyDst != null && legacyDst.exists()) {
                try { legacyDst.delete(); } catch (Exception ignored) {}
            }
            return new SavedFileResult(false, publicDisplayPath, null, e.getMessage());
        }
    }

    private void openSystemShareChooser(final Uri contentUri, final String fileName, final String mimeType) {
        if (contentUri == null) return;
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    String safeMime = (mimeType == null || mimeType.trim().isEmpty()) ? "*/*" : mimeType.trim();
                    Intent send = new Intent(Intent.ACTION_SEND);
                    send.setType(safeMime);
                    send.putExtra(Intent.EXTRA_STREAM, contentUri);
                    send.putExtra(Intent.EXTRA_SUBJECT, fileName);
                    send.setClipData(ClipData.newRawUri(fileName, contentUri));
                    send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    Intent chooser = Intent.createChooser(send, "Save to Cloud (Google Drive / Dropbox) or Share");
                    chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(chooser);
                } catch (Exception ignored) {}
            }
        });
    }

    // --- NFC Reader & Tag Writer ---

    private void enableNfcReader() {
        if (nfcAdapter == null || !nfcAdapter.isEnabled()) return;
        try {
            int flags = NfcAdapter.FLAG_READER_NFC_A
                | NfcAdapter.FLAG_READER_NFC_B
                | NfcAdapter.FLAG_READER_NFC_F
                | NfcAdapter.FLAG_READER_NFC_V;
            nfcAdapter.enableReaderMode(this, new NfcAdapter.ReaderCallback() {
                @Override
                public void onTagDiscovered(Tag tag) {
                    handleDiscoveredTag(tag);
                }
            }, flags, null);
        } catch (Exception ignored) {}
    }

    private void disableNfcReader() {
        if (nfcAdapter == null) return;
        try { nfcAdapter.disableReaderMode(this); } catch (Exception ignored) {}
    }

    private void handleDiscoveredTag(Tag tag) {
        if (tag == null) return;
        triggerShortVibration();
        int writeId = pendingNfcWriteSpoolId;
        if (writeId > 0) {
            boolean ok = writeSpoolNdefToTag(tag, writeId);
            pendingNfcWriteSpoolId = -1;
            sendToJs("window.onNativeNfcWriteResult && window.onNativeNfcWriteResult(" + ok + ", " + writeId + ")");
            return;
        }
        Ndef ndef = null;
        try {
            ndef = Ndef.get(tag);
            if (ndef != null) {
                ndef.connect();
                NdefMessage msg = ndef.getNdefMessage();
                if (msg != null) {
                    int sid = parseSpoolIdFromNdef(msg);
                    if (sid > 0) {
                        pendingSpoolDeepLinkId = sid;
                        flushPendingDeepLinks();
                    } else {
                        for (NdefRecord r : msg.getRecords()) {
                            String full = extractNdefRecordPayload(r);
                            if (full != null) {
                                full = full.trim();
                                if (full.startsWith("spoolpilot://pair") || full.startsWith("bambuspool://pair") || full.contains("/pair?") || full.endsWith("/pair")) {
                                    pendingPairUri = full;
                                    flushPendingDeepLinks();
                                    break;
                                } else if (full.startsWith("spoolpilot://scan") || full.startsWith("bambuspool://scan")) {
                                    pendingActionShortcut = "scan_label";
                                    flushPendingDeepLinks();
                                    break;
                                } else if (full.startsWith("spoolpilot://tab/") || full.startsWith("bambuspool://tab/")) {
                                    String rawTab = full.substring(full.indexOf("://tab/") + 7).replaceAll("[?#].*$", "").toLowerCase(Locale.ROOT).replaceAll("[^a-z]", "");
                                    if (!rawTab.isEmpty()) {
                                        pendingTabShortcut = rawTab;
                                        flushPendingDeepLinks();
                                        break;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (ndef != null) {
                try { ndef.close(); } catch (Exception ignored) {}
            }
        }
    }

    private boolean writeSpoolNdefToTag(Tag tag, int spoolId) {
        Ndef ndef = null;
        NdefFormatable fmt = null;
        try {
            NdefRecord uriRec = NdefRecord.createUri("spoolpilot://spool/" + spoolId);
            NdefRecord aarRec = NdefRecord.createApplicationRecord(getPackageName());
            NdefMessage msg = new NdefMessage(new NdefRecord[]{uriRec, aarRec});

            ndef = Ndef.get(tag);
            if (ndef != null) {
                ndef.connect();
                if (!ndef.isWritable() || ndef.getMaxSize() < msg.toByteArray().length) {
                    return false;
                }
                ndef.writeNdefMessage(msg);
                return true;
            } else {
                fmt = NdefFormatable.get(tag);
                if (fmt != null) {
                    fmt.connect();
                    fmt.format(msg);
                    return true;
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (ndef != null) {
                try { ndef.close(); } catch (Exception ignored) {}
            }
            if (fmt != null) {
                try { fmt.close(); } catch (Exception ignored) {}
            }
        }
        return false;
    }

    private void extractIncomingIntent(Intent intent) {
        if (intent == null) return;

        if (Intent.ACTION_SEND.equals(intent.getAction())) {
            String sharedTxt = intent.getStringExtra(Intent.EXTRA_TEXT);
            if (sharedTxt != null && !sharedTxt.trim().isEmpty()) {
                Matcher m = Pattern.compile("https?://[^\\s\"<>]+").matcher(sharedTxt);
                if (m.find()) {
                    pendingSharedUrl = m.group(0).replaceAll("[.,;:!?\\)\\]]+$", "");
                } else {
                    pendingSharedUrl = sharedTxt.trim();
                }
                return;
            }
        }

        Uri data = intent.getData();
        if (data != null && dispatchIncomingUri(data.toString())) {
            return;
        }

        @SuppressWarnings("deprecation")
        Parcelable[] rawMsgs = (Build.VERSION.SDK_INT >= 33)
            ? intent.getParcelableArrayExtra(NfcAdapter.EXTRA_NDEF_MESSAGES, Parcelable.class)
            : intent.getParcelableArrayExtra(NfcAdapter.EXTRA_NDEF_MESSAGES);
        if (rawMsgs != null) {
            for (Parcelable p : rawMsgs) {
                if (p instanceof NdefMessage) {
                    for (NdefRecord r : ((NdefMessage) p).getRecords()) {
                        String recStr = extractNdefRecordPayload(r);
                        if (recStr != null && dispatchIncomingUri(recStr)) {
                            return;
                        }
                    }
                    int sid = parseSpoolIdFromNdef((NdefMessage) p);
                    if (sid > 0) {
                        pendingSpoolDeepLinkId = sid;
                        return;
                    }
                }
            }
        }
    }

    private String extractNdefRecordPayload(NdefRecord r) {
        if (r == null) return null;
        Uri u = r.toUri();
        if (u != null) return u.toString();
        try {
            if (r.getTnf() == NdefRecord.TNF_WELL_KNOWN && Arrays.equals(r.getType(), NdefRecord.RTD_TEXT)) {
                byte[] payload = r.getPayload();
                if (payload != null && payload.length > 1) {
                    int status = payload[0] & 0xFF;
                    boolean isUtf16 = (status & 0x80) != 0;
                    int langLen = status & 0x3F;
                    if (1 + langLen < payload.length) {
                        return new String(
                            payload,
                            1 + langLen,
                            payload.length - 1 - langLen,
                            isUtf16 ? StandardCharsets.UTF_16 : StandardCharsets.UTF_8
                        ).trim();
                    }
                }
            }
        } catch (Exception ignored) {}
        return null;
    }

    private boolean dispatchIncomingUri(String full) {
        if (full == null || full.isEmpty()) return false;
        if (full.startsWith("spoolpilot://pair") || full.startsWith("bambuspool://pair") || full.contains("/pair?") || full.endsWith("/pair")) {
            pendingPairUri = full;
            return true;
        }
        if (full.startsWith("spoolpilot://scan") || full.startsWith("bambuspool://scan")) {
            pendingActionShortcut = "scan_label";
            return true;
        }
        if (full.startsWith("spoolpilot://tab/")) {
            pendingTabShortcut = full.substring("spoolpilot://tab/".length()).replaceAll("[?#].*$", "").toLowerCase(Locale.ROOT).replaceAll("[^a-z]", "");
            return true;
        }
        if (full.startsWith("bambuspool://tab/")) {
            pendingTabShortcut = full.substring("bambuspool://tab/".length()).replaceAll("[?#].*$", "").toLowerCase(Locale.ROOT).replaceAll("[^a-z]", "");
            return true;
        }
        int sid = parseSpoolIdFromUri(full);
        if (sid > 0) {
            pendingSpoolDeepLinkId = sid;
            return true;
        }
        return false;
    }

    private int parseSpoolIdFromNdef(NdefMessage msg) {
        if (msg == null) return -1;
        for (NdefRecord r : msg.getRecords()) {
            String recStr = extractNdefRecordPayload(r);
            if (recStr != null) {
                int sid = parseSpoolIdFromUri(recStr);
                if (sid > 0) return sid;
            }
        }
        return -1;
    }

    private int parseSpoolIdFromUri(String raw) {
        if (raw == null) return -1;
        try {
            Matcher m1 = Pattern.compile("(?:://|/)spool/([0-9]+)(?:[/?#]|$)").matcher(raw);
            if (m1.find()) {
                return Integer.parseInt(m1.group(1));
            }
            Matcher m2 = Pattern.compile("/s/([0-9]+)(?:[/?#]|$)").matcher(raw);
            if (m2.find()) {
                return Integer.parseInt(m2.group(1));
            }
        } catch (Exception ignored) {}
        return -1;
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_CAMERA_PERM) {
            final PermissionRequest req = pendingWebCameraReq;
            pendingWebCameraReq = null;
            if (req != null) {
                try {
                    if (grantResults != null && grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                        req.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
                    } else {
                        req.deny();
                    }
                } catch (IllegalStateException ignored) {}
            }
        } else if (requestCode == REQ_LABEL_CAMERA_PERM) {
            if (grantResults != null && grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                launchNativeLabelCamera();
            } else {
                sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', 'Camera permission denied')");
            }
        } else if (requestCode == REQ_NOTIF_PERM) {
            boolean granted = grantResults != null && grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED;
            if (pendingLockBarPreview) {
                pendingLockBarPreview = false;
                if (granted) {
                    triggerShortVibration();
                    startProgressServiceInternal(PrintProgressService.ACTION_PREVIEW_LOCKSCREEN);
                    sendToJs("window.onNativeLockBarStatus && window.onNativeLockBarStatus(true, 'shown')");
                } else {
                    sendToJs("window.onNativeLockBarStatus && window.onNativeLockBarStatus(false, 'perm_denied')");
                }
            }
        }
    }

    private void flushPendingDeepLinks() {
        if (!pageLoaded) return;
        final String pairUri = pendingPairUri;
        if (pairUri != null && !pairUri.isEmpty()) {
            pendingPairUri = null;
            sendToJs("window.onNativeQrScanned && window.onNativeQrScanned(" + jsQuote(pairUri) + ")");
        }
        final int sid = pendingSpoolDeepLinkId;
        if (sid > 0) {
            pendingSpoolDeepLinkId = -1;
            sendToJs("window.onNativeSpoolScanned && window.onNativeSpoolScanned(" + sid + ")");
        }
        final String tab = pendingTabShortcut;
        if (tab != null && !tab.isEmpty()) {
            pendingTabShortcut = null;
            sendToJs("window.mobTab && window.mobTab(" + jsQuote(tab) + ")");
        }
        final String act = pendingActionShortcut;
        if (act != null && !act.isEmpty()) {
            pendingActionShortcut = null;
            if ("scan_label".equals(act)) {
                sendToJs("window.openMobileLabelScanner && window.openMobileLabelScanner()");
            }
        }
        final String shared = pendingSharedUrl;
        if (shared != null && !shared.isEmpty()) {
            pendingSharedUrl = null;
            sendToJs("window.onNativeSharedUrl && window.onNativeSharedUrl(" + jsQuote(shared) + ")");
        }
    }

    @Override
    public void onStatus(String status, String modeLabel) {
        sendToJs("window.onNativeMqttStatus && window.onNativeMqttStatus(" + jsQuote(status) + ", " + jsQuote(modeLabel) + ")");
    }

    @Override
    public void onMqttPayload(String rawJson) {
        sendToJs("window.onNativeMqttMessage && window.onNativeMqttMessage(" + jsQuote(rawJson) + ")");
    }

    @Override
    public void onAccessCodeRefreshed(String serial, String newAccessCode) {
        sendToJs("window.onNativeAccessCodeRefreshed && window.onNativeAccessCodeRefreshed(" + jsQuote(serial) + ", " + jsQuote(newAccessCode) + ")");
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(
                CHANNEL_ID,
                "SpoolPilot — Printer Alerts",
                NotificationManager.IMPORTANCE_HIGH
            );
            ch.setDescription("Print completion, bed cool-down, and filament drying alerts");
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) nm.createNotificationChannel(ch);
        }
    }

    private void requestNotifPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission("android.permission.POST_NOTIFICATIONS") != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 101);
            }
        }
    }

    private void postLocalNotification(String title, String body) {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;
            Intent openIntent = new Intent(MainActivity.this, MainActivity.class);
            openIntent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent openPi = PendingIntent.getActivity(
                MainActivity.this,
                220,
                openIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );
            Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                ? new Notification.Builder(MainActivity.this, CHANNEL_ID)
                : new Notification.Builder(MainActivity.this);
            b.setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setContentIntent(openPi)
                .setAutoCancel(true);
            nm.notify(notifCounter++, b.build());
        } catch (Exception ignored) {}
    }

    private void flushPendingJsCalls() {
        final java.util.List<String> batch;
        synchronized (pendingJsLock) {
            if (pendingJsCalls.isEmpty()) return;
            batch = new java.util.ArrayList<String>(pendingJsCalls);
            pendingJsCalls.clear();
        }
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (webView == null || !pageLoaded) return;
                for (String call : batch) {
                    try { webView.evaluateJavascript(call, null); } catch (Exception ignored) {}
                }
            }
        });
    }

    private void sendToJs(final String fnCall) {
        if (fnCall == null || fnCall.isEmpty()) return;
        if (!pageLoaded || webView == null) {
            synchronized (pendingJsLock) {
                if (pendingJsCalls.size() >= 32) pendingJsCalls.remove(0);
                pendingJsCalls.add(fnCall);
            }
            return;
        }
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (webView != null && pageLoaded) {
                    webView.evaluateJavascript(fnCall, null);
                } else {
                    synchronized (pendingJsLock) {
                        if (pendingJsCalls.size() >= 32) pendingJsCalls.remove(0);
                        pendingJsCalls.add(fnCall);
                    }
                }
            }
        });
    }

    private static String jsQuote(String raw) {
        if (raw == null) return "\"\"";
        StringBuilder sb = new StringBuilder(raw.length() + 16);
        sb.append('"');
        for (int i = 0; i < raw.length(); i++) {
            char c = raw.charAt(i);
            switch (c) {
                case '\\': sb.append("\\\\"); break;
                case '"': sb.append("\\\""); break;
                case '\n': sb.append("\\n"); break;
                case '\r': sb.append("\\r"); break;
                case '\t': sb.append("\\t"); break;
                case '\u2028': sb.append("\\u2028"); break;
                case '\u2029': sb.append("\\u2029"); break;
                default:
                    if (c < 0x20) sb.append(String.format(Locale.US, "\\u%04x", (int) c));
                    else sb.append(c);
            }
        }
        sb.append('"');
        return sb.toString();
    }

    public class NativeBridge {

        @JavascriptInterface
        public String getAppVersion() {
            try {
                String vn = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
                if (vn != null && !vn.trim().isEmpty()) return vn.trim();
            } catch (Exception ignored) {}
            return "8.3.95";
        }

        @JavascriptInterface
        public String loadState() {
            return MqttHelper.loadStoreRaw(MainActivity.this);
        }

        @JavascriptInterface
        public String loadBundledColorCatalog() {
            return MqttHelper.loadBundledColorCatalogRaw(MainActivity.this);
        }

        @JavascriptInterface
        public boolean saveState(String json) {
            if (json == null) return false;
            final long seq = saveStateSeq.incrementAndGet();
            boolean ok;
            synchronized (saveStateLock) {
                if (seq < lastSavedStateSeq) {
                    return true;
                }
                ok = MqttHelper.saveStoreRaw(MainActivity.this, json);
                if (ok) {
                    lastSavedStateSeq = seq;
                }
            }
            runOnIoPool(new Runnable() {
                @Override
                public void run() {
                    PrinterAppWidget.updateAllWidgets(MainActivity.this);
                }
            });
            return ok;
        }

        @JavascriptInterface
        public void saveStateAsync(final String json) {
            if (json == null) return;
            final long seq = saveStateSeq.incrementAndGet();
            runOnIoPool(new Runnable() {
                @Override
                public void run() {
                    synchronized (saveStateLock) {
                        if (seq < lastSavedStateSeq) {
                            return;
                        }
                        if (MqttHelper.saveStoreRaw(MainActivity.this, json)) {
                            lastSavedStateSeq = seq;
                        }
                    }
                    PrinterAppWidget.updateAllWidgets(MainActivity.this);
                }
            });
        }

        @JavascriptInterface
        public void updateLiveWidgetSnapshot(final String snapJson) {
            if (snapJson == null || snapJson.isEmpty()) return;
            runOnIoPool(new Runnable() {
                @Override
                public void run() {
                    try {
                        JSONObject snap = new JSONObject(snapJson);
                        MqttHelper.saveLiveSnapshot(MainActivity.this, snap);
                        PrinterAppWidget.updateAllWidgets(MainActivity.this);
                    } catch (Exception ignored) {}
                }
            });
        }

        @JavascriptInterface
        public String getNetworkMode() {
            return MqttHelper.getNetworkTransportName(MainActivity.this);
        }

        @JavascriptInterface
        public String httpRequest(String method, String urlStr, String bodyJson, String bearerToken) {
            HttpURLConnection conn = null;
            URL parsedUrl = null;
            boolean isLocalOrVpn = false;
            try {
                parsedUrl = new URL(urlStr);
                String host = parsedUrl.getHost();
                if (!MqttHelper.canAttemptHost(MainActivity.this, host)) {
                    return "{\"ok\":false,\"status\":0,\"away_from_lan\":true,\"error\":\"Away from home Wi-Fi — LTE/5G Cloud mode\"}";
                }
                boolean isLan = MqttHelper.isPrivateLanHost(host);
                boolean isTailscale = MqttHelper.isTailscaleOrVpnHost(host);
                isLocalOrVpn = isLan || isTailscale;
                // Prefer Wi-Fi/Ethernet for private LAN hosts (192.168.x.x) when VPN/Cellular is also active;
                // keep default OS routing for Tailscale (100.x / *.ts.net) and fallback if LAN is routed via VPN!
                android.net.Network wifiNet = isLan ? MqttHelper.findWifiOrEthernetNetwork(MainActivity.this) : null;
                android.net.Network bestNet = isLocalOrVpn ? wifiNet : MqttHelper.findBestValidatedInternetNetwork(MainActivity.this);
                int cTimeout = isLan ? 2200 : (isTailscale ? 4500 : 8000);
                int code;
                try {
                    conn = (HttpURLConnection) (bestNet != null ? bestNet.openConnection(parsedUrl) : parsedUrl.openConnection());
                    conn.setRequestMethod(method);
                    conn.setConnectTimeout(cTimeout);
                    conn.setReadTimeout(18000);
                    conn.setRequestProperty("User-Agent", "SpoolPilot-Android/" + getAppVersion());
                    conn.setRequestProperty("Accept", "application/json");
                    if (bearerToken != null && !bearerToken.isEmpty()) {
                        if (bearerToken.regionMatches(true, 0, "X-Api-Key:", 0, 10)) {
                            String apiKeyVal = bearerToken.substring(10).trim();
                            if (!apiKeyVal.isEmpty()) {
                                conn.setRequestProperty("X-Api-Key", apiKeyVal);
                            }
                        } else {
                            conn.setRequestProperty("Authorization", "Bearer " + bearerToken);
                        }
                    }
                    if (bodyJson != null && !bodyJson.isEmpty()) {
                        conn.setDoOutput(true);
                        conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                        try (OutputStream os = conn.getOutputStream()) {
                            os.write(bodyJson.getBytes(StandardCharsets.UTF_8));
                            os.flush();
                        }
                    }
                    code = conn.getResponseCode();
                } catch (Exception lanBindErr) {
                    if (isLan && wifiNet != null) {
                        if (conn != null) { try { conn.disconnect(); } catch (Exception ignored) {} }
                        conn = (HttpURLConnection) parsedUrl.openConnection();
                        conn.setRequestMethod(method);
                        conn.setConnectTimeout(cTimeout);
                        conn.setReadTimeout(18000);
                        conn.setRequestProperty("User-Agent", "SpoolPilot-Android/" + getAppVersion());
                        conn.setRequestProperty("Accept", "application/json");
                        if (bearerToken != null && !bearerToken.isEmpty()) {
                            if (bearerToken.regionMatches(true, 0, "X-Api-Key:", 0, 10)) {
                                String apiKeyVal = bearerToken.substring(10).trim();
                                if (!apiKeyVal.isEmpty()) {
                                    conn.setRequestProperty("X-Api-Key", apiKeyVal);
                                }
                            } else {
                                conn.setRequestProperty("Authorization", "Bearer " + bearerToken);
                            }
                        }
                        if (bodyJson != null && !bodyJson.isEmpty()) {
                            conn.setDoOutput(true);
                            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                            try (OutputStream os = conn.getOutputStream()) {
                                os.write(bodyJson.getBytes(StandardCharsets.UTF_8));
                                os.flush();
                            }
                        }
                        code = conn.getResponseCode();
                    } else {
                        throw lanBindErr;
                    }
                }
                InputStream is = (code >= 200 && code < 400) ? conn.getInputStream() : conn.getErrorStream();
                StringBuilder sb = new StringBuilder();
                if (is != null) {
                    try (BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
                        String line;
                        while ((line = br.readLine()) != null) sb.append(line).append('\n');
                    }
                }
                return "{\"ok\":" + (code >= 200 && code < 300) + ",\"status\":" + code + ",\"body\":" + jsQuote(sb.toString().trim()) + "}";
            } catch (Exception primaryErr) {
                if (primaryErr instanceof java.net.UnknownHostException
                        && !isLocalOrVpn
                        && parsedUrl != null
                        && "https".equalsIgnoreCase(parsedUrl.getProtocol())) {
                    try {
                        MqttHelper.HttpsRawResult rescued = MqttHelper.httpsViaDirectIpSni(
                            MainActivity.this, method, parsedUrl, bodyJson, bearerToken, true
                        );
                        boolean ok = rescued.status >= 200 && rescued.status < 300;
                        return "{\"ok\":" + ok + ",\"status\":" + rescued.status + ",\"doh_rescued\":true,\"body\":" + jsQuote(rescued.body.trim()) + "}";
                    } catch (Exception dohErr) {
                        return "{\"ok\":false,\"status\":0,\"dns_offline\":true,\"error\":" + jsQuote("No internet access on phone (check Wi-Fi / mobile data or SpoolPilot network permissions).") + "}";
                    }
                }
                return "{\"ok\":false,\"status\":0,\"error\":" + jsQuote(primaryErr.getMessage()) + "}";
            } finally {
                if (conn != null) conn.disconnect();
            }
        }

        @JavascriptInterface
        public void httpRequestAsync(final String cbId, final String method, final String urlStr, final String bodyJson, final String bearerToken) {
            boolean scheduled = runOnHttpPool(new Runnable() {
                @Override
                public void run() {
                    String res = httpRequest(method, urlStr, bodyJson, bearerToken);
                    sendToJs("window.__onNativeHttpAsync && window.__onNativeHttpAsync(" + jsQuote(cbId) + "," + jsQuote(res) + ");");
                }
            });
            if (!scheduled) {
                sendToJs("window.__onNativeHttpAsync && window.__onNativeHttpAsync(" + jsQuote(cbId) + "," + jsQuote("{\"ok\":false,\"status\":0,\"error\":\"Activity shutting down\"}") + ");");
            }
        }

        @JavascriptInterface
        public String saveExportToDownloads(String fileName, String mimeType, String utf8Content) {
            byte[] data = (utf8Content != null ? utf8Content : "").getBytes(StandardCharsets.UTF_8);
            SavedFileResult res = writeBytesToPublicDownloads(fileName, mimeType, data);
            if (res.ok) {
                triggerShortVibration();
                String uriStr = res.uri != null ? res.uri.toString() : "";
                return "{\"ok\":true,\"path\":" + jsQuote(res.displayPath) + ",\"uri\":" + jsQuote(uriStr) + "}";
            }
            return "{\"ok\":false,\"error\":" + jsQuote(res.error != null ? res.error : "Failed to save to Downloads/SpoolPilot") + "}";
        }

        @JavascriptInterface
        public String shareExportFile(String fileName, String mimeType, String utf8Content) {
            byte[] data = (utf8Content != null ? utf8Content : "").getBytes(StandardCharsets.UTF_8);
            String cleanName = sanitizeFileName(fileName, "spoolpilot_export.json");
            SavedFileResult res = writeBytesToPublicDownloads(cleanName, mimeType, data);
            if (res.ok && res.uri != null) {
                triggerShortVibration();
                openSystemShareChooser(res.uri, cleanName, mimeType);
                return "{\"ok\":true,\"path\":" + jsQuote(res.displayPath) + ",\"uri\":" + jsQuote(res.uri.toString()) + "}";
            }
            return "{\"ok\":false,\"error\":" + jsQuote(res.error != null ? res.error : "Failed to share file") + "}";
        }

        @JavascriptInterface
        public void saveExportViaSafPicker(final String fileName, final String mimeType, final String utf8Content) {
            final String cleanName = sanitizeFileName(fileName, "bambuspool_backup.json");
            final String safeMime = (mimeType == null || mimeType.trim().isEmpty()) ? "application/octet-stream" : mimeType.trim();
            final String safeContent = utf8Content != null ? utf8Content : "";
            pendingSafWriteContent = safeContent;
            pendingSafWriteFileName = cleanName;
            String tmpName = "spoolpilot_saf_" + System.currentTimeMillis() + ".tmp";
            pendingSafWriteTempName = null;
            try {
                File tmpSaf = new File(getCacheDir(), tmpName);
                try (FileOutputStream fos = new FileOutputStream(tmpSaf, false)) {
                    fos.write(safeContent.getBytes(StandardCharsets.UTF_8));
                    fos.flush();
                }
                pendingSafWriteTempName = tmpName;
            } catch (Exception ignored) {}
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
                        intent.addCategory(Intent.CATEGORY_OPENABLE);
                        intent.setType(safeMime);
                        intent.putExtra(Intent.EXTRA_TITLE, cleanName);
                        launchChildForResult(intent, REQ_SAF_CREATE_DOC);
                    } catch (Exception e) {
                        sendToJs("window.onNativeExportResult && window.onNativeExportResult(false, " + jsQuote("System file manager (SAF) unavailable: " + e.getMessage()) + ")");
                    }
                }
            });
        }

        @JavascriptInterface
        public void openBackupViaSafPicker() {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                        intent.addCategory(Intent.CATEGORY_OPENABLE);
                        intent.setType("*/*");
                        intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/json", "text/json", "text/plain", "application/octet-stream"});
                        launchChildForResult(intent, REQ_SAF_OPEN_BACKUP);
                    } catch (Exception e) {
                        sendToJs("window.onNativeExportResult && window.onNativeExportResult(false, " + jsQuote("Could not open file picker: " + e.getMessage()) + ")");
                    }
                }
            });
        }

        @JavascriptInterface
        public void downloadBinaryToDownloads(final String urlStr, final String fileName, final String mimeType, final boolean shareAfter) {
            new Thread(new Runnable() {
                @Override
                public void run() {
                    HttpURLConnection conn = null;
                    try {
                        URL parsedUrl = new URL(urlStr);
                        String host = parsedUrl.getHost();
                        if (!MqttHelper.canAttemptHost(MainActivity.this, host)) {
                            sendToJs("window.onNativeExportResult && window.onNativeExportResult(false, " + jsQuote("Home PC server unreachable on the current network.") + ")");
                            return;
                        }
                        boolean isLan = MqttHelper.isPrivateLanHost(host);
                        boolean isLocalOrVpn = MqttHelper.isDirectOverlayOrLanHost(host);
                        android.net.Network wifiNet = isLan ? MqttHelper.findWifiOrEthernetNetwork(MainActivity.this) : null;
                        android.net.Network bestNet = isLocalOrVpn ? wifiNet : MqttHelper.findBestValidatedInternetNetwork(MainActivity.this);
                        String pairTok = "";
                        if (isLocalOrVpn) {
                            try {
                                JSONObject stJson = new JSONObject(MqttHelper.loadStoreRaw(MainActivity.this));
                                pairTok = MqttHelper.optStr(stJson, "pc_pair_token", "").trim();
                            } catch (Exception ignored) {}
                        }
                        int code;
                        try {
                            conn = (HttpURLConnection) (bestNet != null ? bestNet.openConnection(parsedUrl) : parsedUrl.openConnection());
                            conn.setRequestMethod("GET");
                            conn.setConnectTimeout(isLan ? 3000 : 10000);
                            conn.setReadTimeout(isLan ? 30000 : 45000);
                            conn.setRequestProperty("User-Agent", "SpoolPilot-Android/" + getAppVersion());
                            if (!pairTok.isEmpty()) {
                                conn.setRequestProperty("Authorization", "Bearer " + pairTok);
                            }
                            code = conn.getResponseCode();
                        } catch (Exception lanBindErr) {
                            if (isLan && wifiNet != null) {
                                if (conn != null) { try { conn.disconnect(); } catch (Exception ignored) {} }
                                conn = (HttpURLConnection) parsedUrl.openConnection();
                                conn.setRequestMethod("GET");
                                conn.setConnectTimeout(3000);
                                conn.setReadTimeout(30000);
                                conn.setRequestProperty("User-Agent", "SpoolPilot-Android/" + getAppVersion());
                                if (!pairTok.isEmpty()) {
                                    conn.setRequestProperty("Authorization", "Bearer " + pairTok);
                                }
                                code = conn.getResponseCode();
                            } else {
                                throw lanBindErr;
                            }
                        }
                        if (code < 200 || code >= 300) {
                            String errMsg = "HTTP " + code + " while downloading " + fileName;
                            postLocalNotification("Download error", errMsg);
                            sendToJs("window.onNativeExportResult && window.onNativeExportResult(false, " + jsQuote(errMsg) + ")");
                            return;
                        }

                        String cleanName = sanitizeFileName(fileName, "spoolpilot_download.bin");
                        SavedFileResult res;
                        try (InputStream is = conn.getInputStream()) {
                            res = writeStreamToPublicDownloads(cleanName, mimeType, is);
                        }
                        if (res.ok) {
                            triggerShortVibration();
                            postLocalNotification("Saved to Downloads/SpoolPilot", res.displayPath);
                            sendToJs("window.onNativeExportResult && window.onNativeExportResult(true, " + jsQuote(res.displayPath) + ")");
                            if (shareAfter && res.uri != null) {
                                openSystemShareChooser(res.uri, cleanName, mimeType);
                            }
                        } else {
                            String err = res.error != null ? res.error : "Failed to save binary file";
                            postLocalNotification("Save error", err);
                            sendToJs("window.onNativeExportResult && window.onNativeExportResult(false, " + jsQuote(err) + ")");
                        }
                    } catch (Exception e) {
                        String msg = "Download error: " + e.getMessage();
                        postLocalNotification("Download error", msg);
                        sendToJs("window.onNativeExportResult && window.onNativeExportResult(false, " + jsQuote(msg) + ")");
                    } finally {
                        if (conn != null) conn.disconnect();
                    }
                }
            }, "bambuspool-bin-dl").start();
        }

        /**
         * In-app updater: downloads the APK into the app cache, checks it is SpoolPilot and signed with the same key
         * as the installed app, then opens the system installer (update in place, data kept). Progress goes to
         * window.onNativeUpdateProgress(stage, pct, msg): download | verifying | need_permission | installing |
         * signature_mismatch (copy saved to Downloads, a one-time reinstall is needed) | error.
         */
        private final java.util.concurrent.atomic.AtomicBoolean updateDownloadInFlight = new java.util.concurrent.atomic.AtomicBoolean(false);

        @JavascriptInterface
        public void downloadAndInstallUpdate(final String urlStr) {
            if (!updateDownloadInFlight.compareAndSet(false, true)) {
                updateProgressToJs("download", 0, "already downloading");
                return;
            }
            new Thread(new Runnable() {
                @Override
                public void run() {
                    HttpURLConnection conn = null;
                    File out = new File(getCacheDir(), UPDATE_APK_NAME);
                    File tmpOut = new File(getCacheDir(), UPDATE_APK_NAME + ".tmp");
                    try {
                        URL u = new URL(urlStr);
                        int code = 0;
                        updateProgressToJs("download", 0, "");
                        for (int hops = 0; hops < 6; hops++) {
                            String host = u.getHost().toLowerCase(Locale.ROOT);
                            boolean okHost = ("https".equals(u.getProtocol()) && (host.equals("github.com") || host.endsWith(".githubusercontent.com")))
                                || MqttHelper.isPrivateLanHost(host) || MqttHelper.isDirectOverlayOrLanHost(host);
                            if (!okHost) {
                                updateProgressToJs("error", 0, "untrusted host " + host);
                                return;
                            }
                            boolean isLanHost = MqttHelper.isPrivateLanHost(host);
                            boolean isLocalOrVpn = MqttHelper.isDirectOverlayOrLanHost(host);
                            android.net.Network wifiNet = isLanHost ? MqttHelper.findWifiOrEthernetNetwork(MainActivity.this) : null;
                            android.net.Network bestNet = isLocalOrVpn ? wifiNet : MqttHelper.findBestValidatedInternetNetwork(MainActivity.this);
                            String pairTokUpd = "";
                            if (isLocalOrVpn) {
                                try {
                                    JSONObject stJson = new JSONObject(MqttHelper.loadStoreRaw(MainActivity.this));
                                    pairTokUpd = MqttHelper.optStr(stJson, "pc_pair_token", "").trim();
                                } catch (Exception ignored) {}
                            }
                            if (conn != null) {
                                try { conn.disconnect(); } catch (Exception ignored) {}
                            }
                            try {
                                conn = (HttpURLConnection) (bestNet != null ? bestNet.openConnection(u) : u.openConnection());
                                conn.setInstanceFollowRedirects(false);
                                conn.setConnectTimeout(15000);
                                conn.setReadTimeout(60000);
                                conn.setRequestProperty("User-Agent", "SpoolPilot-Android/" + getAppVersion());
                                if (!pairTokUpd.isEmpty()) {
                                    conn.setRequestProperty("Authorization", "Bearer " + pairTokUpd);
                                }
                                code = conn.getResponseCode();
                            } catch (Exception lanUpdErr) {
                                if (isLanHost && wifiNet != null) {
                                    if (conn != null) { try { conn.disconnect(); } catch (Exception ignored) {} }
                                    conn = (HttpURLConnection) u.openConnection();
                                    conn.setInstanceFollowRedirects(false);
                                    conn.setConnectTimeout(15000);
                                    conn.setReadTimeout(60000);
                                    conn.setRequestProperty("User-Agent", "SpoolPilot-Android/" + getAppVersion());
                                    if (!pairTokUpd.isEmpty()) {
                                        conn.setRequestProperty("Authorization", "Bearer " + pairTokUpd);
                                    }
                                    code = conn.getResponseCode();
                                } else {
                                    throw lanUpdErr;
                                }
                            }
                            if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                                String loc = conn.getHeaderField("Location");
                                if (loc == null || loc.trim().isEmpty()) break;
                                u = new URL(u, loc.trim());
                                continue;
                            }
                            break;
                        }
                        if (code < 200 || code >= 300) {
                            updateProgressToJs("error", 0, "HTTP " + code);
                            return;
                        }
                        long total = conn.getContentLengthLong();
                        long got = 0;
                        int lastPct = -1;
                        try (InputStream is = conn.getInputStream(); FileOutputStream fos = new FileOutputStream(tmpOut)) {
                            byte[] buf = new byte[32768];
                            int n;
                            while ((n = is.read(buf)) > 0) {
                                fos.write(buf, 0, n);
                                got += n;
                                if (total > 0) {
                                    int pct = (int) Math.min(99, (got * 100) / total);
                                    if (pct != lastPct) {
                                        lastPct = pct;
                                        updateProgressToJs("download", pct, "");
                                    }
                                }
                            }
                        }
                        if (got < 50_000) {
                            tmpOut.delete();
                            updateProgressToJs("error", 0, "download too small (" + got + " B)");
                            return;
                        }
                        if (out.exists()) out.delete();
                        if (!tmpOut.renameTo(out)) {
                            tmpOut.delete();
                            updateProgressToJs("error", 0, "failed to stage APK");
                            return;
                        }
                        updateProgressToJs("verifying", 100, "");
                        android.content.pm.PackageInfo ai = getPackageManager().getPackageArchiveInfo(out.getAbsolutePath(), 0);
                        if (ai == null || !getPackageName().equals(ai.packageName)) {
                            out.delete();
                            updateProgressToJs("error", 0, "not a SpoolPilot APK");
                            return;
                        }
                        java.util.Set<String> mine = signingDigests(null);
                        java.util.Set<String> theirs = signingDigests(out.getAbsolutePath());
                        if (!mine.isEmpty() && !theirs.isEmpty() && java.util.Collections.disjoint(mine, theirs)) {
                            // Android refuses to update an app signed with another key. Stream a copy to Downloads so it
                            // can be installed right after uninstalling without loading the full APK into Java heap.
                            String nm = "SpoolPilot-" + (ai.versionName != null ? ai.versionName : "update") + ".apk";
                            SavedFileResult res;
                            try (java.io.FileInputStream fis = new java.io.FileInputStream(out)) {
                                res = writeStreamToPublicDownloads(nm, "application/vnd.android.package-archive", fis);
                            }
                            updateProgressToJs("signature_mismatch", 100, res.ok ? res.displayPath : "");
                            return;
                        }
                        launchUpdateInstaller();
                    } catch (Exception e) {
                        updateProgressToJs("error", 0, String.valueOf(e.getMessage()));
                    } finally {
                        updateDownloadInFlight.set(false);
                        if (tmpOut.exists()) tmpOut.delete();
                        if (conn != null) conn.disconnect();
                    }
                }
            }, "spoolpilot-updater").start();
        }

        /** Android share sheet with plain text (shopping list -> Messenger, notes, e-mail…). */
        @JavascriptInterface
        public void shareText(final String subject, final String text) {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        Intent i = new Intent(Intent.ACTION_SEND);
                        i.setType("text/plain");
                        i.putExtra(Intent.EXTRA_SUBJECT, subject == null ? "" : subject);
                        i.putExtra(Intent.EXTRA_TEXT, text == null ? "" : text);
                        startActivity(Intent.createChooser(i, subject == null ? "" : subject));
                    } catch (Exception ignored) {}
                }
            });
        }

        /** System "uninstall SpoolPilot" dialog (only for the one-time signing-key change). */
        @JavascriptInterface
        public void uninstallSelf() {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        Intent i = new Intent(Intent.ACTION_DELETE, Uri.parse("package:" + getPackageName()));
                        startActivity(i);
                    } catch (Exception ignored) {}
                }
            });
        }

        @JavascriptInterface
        public void clearFinishedPrintState() {
            PrintProgressService.clearFinishedStateStatic(MainActivity.this);
        }

        @JavascriptInterface
        public void vibrateShort() {
            triggerShortVibration();
        }

        @JavascriptInterface
        public void notifyUser(String title, String body) {
            postLocalNotification(title, body);
        }

        @JavascriptInterface
        public void speakPolish(String text) {
            speakText(text, "pl-PL");
        }

        @JavascriptInterface
        public void speakText(String text, String langTag) {
            if (tts != null && ttsReady && text != null && !text.isEmpty()) {
                try {
                    String tag = normalizeLangTag(langTag);
                    tts.setLanguage(Locale.forLanguageTag(tag));
                    tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, "bs_tts");
                } catch (Exception ignored) {}
            }
        }

        @JavascriptInterface
        public void startMqtt(String host, int port, String user, String pass, String serial, String modeLabel) {
            if (!PrintProgressService.isBambuConfigured(MainActivity.this)) {
                stopMqtt();
                return;
            }
            Intent svc = new Intent(MainActivity.this, PrintProgressService.class);
            svc.setAction(PrintProgressService.ACTION_START_OR_RECONNECT);
            if (host != null && !host.trim().isEmpty()) svc.putExtra(PrintProgressService.EXTRA_HOST, host.trim());
            if (port > 0) svc.putExtra(PrintProgressService.EXTRA_PORT, port);
            if (pass != null && !pass.trim().isEmpty()) svc.putExtra(PrintProgressService.EXTRA_PASS, pass.trim());
            if (serial != null && !serial.trim().isEmpty()) svc.putExtra(PrintProgressService.EXTRA_SERIAL, serial.trim());
            startProgressServiceIntent(svc);
        }

        @JavascriptInterface
        public String getMqttDiagnostic() {
            return PrintProgressService.getLastConnDiagStatic();
        }

        @JavascriptInterface
        public void stopMqtt() {
            if (PrintProgressService.isServiceRunning()) {
                startProgressServiceInternal(PrintProgressService.ACTION_STOP);
            }
        }

        @JavascriptInterface
        public void previewLockScreenBar() {
            triggerShortVibration();
            if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission("android.permission.POST_NOTIFICATIONS") != PackageManager.PERMISSION_GRANTED) {
                pendingLockBarPreview = true;
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, REQ_NOTIF_PERM);
                    }
                });
                sendToJs("window.onNativeLockBarStatus && window.onNativeLockBarStatus(false, 'perm_request')");
                return;
            }
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null && !nm.areNotificationsEnabled()) {
                sendToJs("window.onNativeLockBarStatus && window.onNativeLockBarStatus(false, 'notifs_disabled')");
                return;
            }
            startProgressServiceInternal(PrintProgressService.ACTION_PREVIEW_LOCKSCREEN);
            sendToJs("window.onNativeLockBarStatus && window.onNativeLockBarStatus(true, 'shown')");
        }

        @JavascriptInterface
        public void stopLockScreenBar() {
            PrintProgressService.dismissFromNotificationStatic(MainActivity.this);
        }

        @JavascriptInterface
        public boolean sendMqttCommand(String serial, String commandJson) {
            return PrintProgressService.sendMqttFromApp(serial, commandJson);
        }

        @JavascriptInterface
        public boolean isNfcSupported() {
            return nfcAdapter != null && nfcAdapter.isEnabled();
        }

        @JavascriptInterface
        public void armNfcWrite(int spoolId) {
            pendingNfcWriteSpoolId = spoolId;
        }

        @JavascriptInterface
        public void cancelNfcWrite() {
            pendingNfcWriteSpoolId = -1;
        }

        @JavascriptInterface
        public void openExternalUrl(final String url) {
            if (url == null) return;
            final String trimmed = url.trim();
            String low = trimmed.toLowerCase(Locale.ROOT);
            if (!low.startsWith("https://") && !low.startsWith("http://") && !low.startsWith("market://")) {
                return;
            }
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(trimmed));
                        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                        startActivity(i);
                    } catch (Exception ignored) {}
                }
            });
        }

        @JavascriptInterface
        public boolean openBambuHandy() {
            triggerShortVibration();
            return launchBambuHandyApp(MainActivity.this);
        }

        @JavascriptInterface
        public void captureSpoolLabelPhoto() {
            triggerShortVibration();
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        boolean pl = false;
                        try {
                            JSONObject root = new JSONObject(MqttHelper.loadStoreRaw(MainActivity.this));
                            JSONObject st = root.optJSONObject("settings");
                            if (st != null && st.optString("language", "en").trim().toLowerCase(Locale.ROOT).startsWith("pl")) {
                                pl = true;
                            }
                        } catch (Exception ignored) {}
                        String title = pl ? "📷 Skaner Etykiety Szpuli (AI)" : "📷 AI Spool Label Scanner";
                        String[] items = pl
                            ? new String[]{"📸 Zrób zdjęcie aparatem", "🖼️ Wybierz zdjęcie z galerii"}
                            : new String[]{"📸 Take Photo with Camera", "🖼️ Choose Photo from Gallery"};
                        new AlertDialog.Builder(MainActivity.this)
                            .setTitle(title)
                            .setItems(items, new DialogInterface.OnClickListener() {
                                @Override
                                public void onClick(DialogInterface dialog, int which) {
                                    if (which == 0) {
                                        launchNativeLabelCamera();
                                    } else {
                                        launchNativeLabelGallery();
                                    }
                                }
                            })
                            .setNegativeButton(pl ? "Anuluj" : "Cancel", new DialogInterface.OnClickListener() {
                                @Override
                                public void onClick(DialogInterface dialog, int which) {
                                    sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', 'cancelled')");
                                }
                            })
                            .setOnCancelListener(new DialogInterface.OnCancelListener() {
                                @Override
                                public void onCancel(DialogInterface dialog) {
                                    sendToJs("window.onNativeLabelPhoto && window.onNativeLabelPhoto('', 'cancelled')");
                                }
                            })
                            .show();
                    } catch (Exception e) {
                        launchNativeLabelGallery();
                    }
                }
            });
        }
    }
}
