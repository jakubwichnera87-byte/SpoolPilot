package app.bambuspool;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.EOFException;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URL;
import java.net.URLEncoder;
import java.net.UnknownHostException;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.security.cert.X509Certificate;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLHandshakeException;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/**
 * BambuSpool v7.1 Network, Tailscale VPN & DoH MQTT Core:
 * Supports 3 Seamless Mobile Modes:
 * 1. Home Wi-Fi LAN (192.168.x.x / 10.x.x.x / 172.16-31.x.x)
 * 2. Optional Tailscale VPN Overlay (100.64.0.0/10 & *.ts.net routed via OS tun0 over Wi-Fi or 4G/5G)
 * 3. Standalone 4G/5G LTE Cloud Mode (DoH 1.1.1.1 / 8.8.8.8 + Direct-IP SNI TLS)
 */
public final class MqttHelper {

    /** Null-safe JSONObject string extractor (Android's optString returns literal "null" when value is JSONObject.NULL). */
    public static String optStr(org.json.JSONObject o, String key, String def) {
        if (o == null || key == null || o.isNull(key)) return def;
        String val = o.optString(key, def);
        return val == null ? def : val;
    }

    private static final Map<String, CachedIp> DNS_CACHE = new ConcurrentHashMap<>();

    private static final class CachedIp {
        final String ip;
        final long expiresAtMs;
        CachedIp(String ip, long ttlMs) {
            this.ip = ip;
            this.expiresAtMs = System.currentTimeMillis() + ttlMs;
        }
    }

    private MqttHelper() {}

    public static boolean isPrivateLanHost(String host) {
        if (host == null) return false;
        String h = host.trim().toLowerCase(Locale.ROOT);
        if (h.isEmpty()) return false;
        if ("localhost".equals(h) || h.endsWith(".local") || h.endsWith(".lan") || h.startsWith("127.")) {
            return true;
        }
        if (h.startsWith("192.168.") || h.startsWith("10.")) {
            return true;
        }
        if (h.startsWith("172.")) {
            String[] parts = h.split("\\.");
            if (parts.length >= 2) {
                try {
                    int second = Integer.parseInt(parts[1]);
                    if (second >= 16 && second <= 31) return true;
                } catch (Exception ignored) {}
            }
        }
        return false;
    }

    /**
     * Recognizes Tailscale CGNAT range (100.64.0.0/10 -> 100.64.*..100.127.*) and MagicDNS (*.ts.net).
     */
    public static boolean isTailscaleOrVpnHost(String host) {
        if (host == null) return false;
        String h = host.trim().toLowerCase(Locale.ROOT);
        if (h.isEmpty()) return false;
        if (h.endsWith(".ts.net")) return true;
        if (h.startsWith("100.")) {
            String[] parts = h.split("\\.");
            if (parts.length == 4) {
                try {
                    int second = Integer.parseInt(parts[1]);
                    if (second >= 64 && second <= 127) return true;
                } catch (Exception ignored) {}
            }
        }
        return false;
    }

    public static boolean isDirectOverlayOrLanHost(String host) {
        return isPrivateLanHost(host) || isTailscaleOrVpnHost(host);
    }

    public static Network findBestValidatedInternetNetwork(Context ctx) {
        if (ctx == null) return null;
        try {
            ConnectivityManager cm = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return null;
            Network active = cm.getActiveNetwork();
            if (active != null) {
                NetworkCapabilities ac = cm.getNetworkCapabilities(active);
                if (ac != null && ac.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                        && ac.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)) {
                    return active;
                }
            }
            for (Network n : cm.getAllNetworks()) {
                NetworkCapabilities nc = cm.getNetworkCapabilities(n);
                if (nc != null && nc.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                        && nc.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)) {
                    return n;
                }
            }
            return active;
        } catch (Exception e) {
            return null;
        }
    }

    public static Network findWifiOrEthernetNetwork(Context ctx) {
        if (ctx == null) return null;
        try {
            ConnectivityManager cm = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return null;
            Network active = cm.getActiveNetwork();
            if (active != null) {
                NetworkCapabilities ac = cm.getNetworkCapabilities(active);
                if (ac != null && !ac.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
                        && (ac.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                            || ac.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))) {
                    return active;
                }
            }
            for (Network n : cm.getAllNetworks()) {
                NetworkCapabilities nc = cm.getNetworkCapabilities(n);
                if (nc != null && !nc.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
                        && (nc.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                            || nc.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))) {
                    return n;
                }
            }
            return null;
        } catch (Exception e) {
            return null;
        }
    }

    public static boolean isOnWifiOrVpn(Context ctx) {
        if (ctx == null) return true;
        try {
            ConnectivityManager cm = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return true;
            Network net = cm.getActiveNetwork();
            if (net != null) {
                NetworkCapabilities caps = cm.getNetworkCapabilities(net);
                if (caps != null && (caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                        || caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
                        || caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN))) {
                    return true;
                }
            }
            for (Network n : cm.getAllNetworks()) {
                NetworkCapabilities nc = cm.getNetworkCapabilities(n);
                if (nc != null && (nc.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                        || nc.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
                        || nc.hasTransport(NetworkCapabilities.TRANSPORT_VPN))) {
                    return true;
                }
            }
            return false;
        } catch (Exception e) {
            return true;
        }
    }

    public static String getNetworkTransportName(Context ctx) {
        if (ctx == null) return "online";
        try {
            ConnectivityManager cm = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return "unknown";
            Network active = cm.getActiveNetwork();
            if (active != null) {
                NetworkCapabilities ac = cm.getNetworkCapabilities(active);
                if (ac != null && ac.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) {
                    return "vpn";
                }
            }
            Network net = findBestValidatedInternetNetwork(ctx);
            if (net == null) return "offline";
            NetworkCapabilities caps = cm.getNetworkCapabilities(net);
            if (caps == null) return "offline";
            if (caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) return "vpn";
            if (caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) return "wifi";
            if (caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)) return "cellular";
            return "online";
        } catch (Exception e) {
            return "online";
        }
    }

    public static boolean canAttemptHost(Context ctx, String host) {
        if (isTailscaleOrVpnHost(host)) return true;
        if (!isPrivateLanHost(host)) return true;
        return isOnWifiOrVpn(ctx);
    }

    public static String resolveHostSmart(Context ctx, String host, boolean forceDoh) throws Exception {
        String h = host.trim();
        if (h.matches("^\\d+\\.\\d+\\.\\d+\\.\\d+$")) return h;

        CachedIp cached = DNS_CACHE.get(h.toLowerCase(Locale.ROOT));
        if (!forceDoh && cached != null && cached.expiresAtMs > System.currentTimeMillis()) {
            return cached.ip;
        }

        if (!forceDoh) {
            try {
                boolean useOsRoute = isDirectOverlayOrLanHost(h);
                Network bestNet = useOsRoute ? null : findBestValidatedInternetNetwork(ctx);
                InetAddress[] addrs = (bestNet != null) ? bestNet.getAllByName(h) : InetAddress.getAllByName(h);
                for (InetAddress a : addrs) {
                    if (a instanceof Inet4Address) {
                        String ip = a.getHostAddress();
                        DNS_CACHE.put(h.toLowerCase(Locale.ROOT), new CachedIp(ip, 600_000));
                        return ip;
                    }
                }
                if (addrs.length > 0) {
                    String ip = addrs[0].getHostAddress();
                    DNS_CACHE.put(h.toLowerCase(Locale.ROOT), new CachedIp(ip, 600_000));
                    return ip;
                }
            } catch (UnknownHostException ignored) {
                // Fall through to DNS-over-HTTPS!
            }
        }

        String[] dohServers = new String[]{
            "https://1.1.1.1/dns-query?name=" + URLEncoder.encode(h, "UTF-8") + "&type=A",
            "https://8.8.8.8/resolve?name=" + URLEncoder.encode(h, "UTF-8") + "&type=A"
        };
        for (String dohUrl : dohServers) {
            HttpURLConnection c = null;
            try {
                URL u = new URL(dohUrl);
                Network bestNet = findBestValidatedInternetNetwork(ctx);
                c = (HttpURLConnection) (bestNet != null ? bestNet.openConnection(u) : u.openConnection());
                c.setConnectTimeout(4000);
                c.setReadTimeout(4000);
                c.setRequestProperty("Accept", "application/dns-json");
                if (c.getResponseCode() == 200) {
                    String body = readStreamUtf8(c.getInputStream());
                    java.util.regex.Matcher m1 = java.util.regex.Pattern
                        .compile("\"type\"\\s*:\\s*1\\b[^}]*?\"data\"\\s*:\\s*\"(\\d+\\.\\d+\\.\\d+\\.\\d+)\"")
                        .matcher(body);
                    if (m1.find()) {
                        String ip = m1.group(1);
                        DNS_CACHE.put(h.toLowerCase(Locale.ROOT), new CachedIp(ip, 900_000));
                        return ip;
                    }
                    java.util.regex.Matcher m2 = java.util.regex.Pattern
                        .compile("\"data\"\\s*:\\s*\"(\\d+\\.\\d+\\.\\d+\\.\\d+)\"")
                        .matcher(body);
                    if (m2.find()) {
                        String ip = m2.group(1);
                        DNS_CACHE.put(h.toLowerCase(Locale.ROOT), new CachedIp(ip, 900_000));
                        return ip;
                    }
                }
            } catch (Exception ignored) {
            } finally {
                if (c != null) c.disconnect();
            }
        }

        if ("api.bambulab.com".equalsIgnoreCase(h)) return "104.18.35.41";
        if ("us.mqtt.bambulab.com".equalsIgnoreCase(h)) return "166.117.187.107";
        throw new UnknownHostException("No internet connection (could not resolve host " + h + ")");
    }

    public static SSLSocket connectTlsWithSni(Context ctx, String host, int port, int timeoutMs) throws Exception {
        String cleanHost = host == null ? "" : host.trim();
        if (cleanHost.isEmpty()) {
            throw new UnknownHostException("Empty host");
        }
        boolean isPrivateLan = isPrivateLanHost(cleanHost);
        boolean isLocalOrVpn = isDirectOverlayOrLanHost(cleanHost);
        // Printers on the LAN / Tailscale use self-signed certificates, so only they get the permissive factory.
        // Bambu Cloud (MQTT with the account token as password) has a publicly trusted certificate: validate the
        // chain AND the host name, otherwise anyone on a public Wi-Fi could intercept the cloud token.
        // Only known Bambu cloud hosts are validated, so a printer reached by a bare host name (e.g. "a1mini")
        // keeps working exactly as before.
        String hl = cleanHost.toLowerCase(Locale.ROOT);
        boolean validate = !isLocalOrVpn && (hl.endsWith(".bambulab.com") || hl.endsWith(".bambulab.cn"));
        SSLSocketFactory factory = validate ? (SSLSocketFactory) SSLSocketFactory.getDefault() : buildPermissiveSslFactory();
        boolean isIpLiteral = cleanHost.matches("^\\d+\\.\\d+\\.\\d+\\.\\d+$");
        String targetIp = isIpLiteral ? cleanHost : resolveHostSmart(ctx, cleanHost, false);
        Network wifiNet = isPrivateLan ? findWifiOrEthernetNetwork(ctx) : null;
        Network bestNet = isLocalOrVpn ? wifiNet : findBestValidatedInternetNetwork(ctx);
        Socket raw = null;
        SSLSocket ssl = null;
        try {
            if (bestNet != null) {
                try {
                    raw = bestNet.getSocketFactory().createSocket();
                    raw.connect(new InetSocketAddress(targetIp, port), timeoutMs);
                } catch (Exception netBindErr) {
                    if (raw != null) {
                        try { raw.close(); } catch (Exception ignored) {}
                        raw = null;
                    }
                    if (isPrivateLan) {
                        // Fallback to OS default routing (e.g. Tailscale VPN subnet router reaching 192.168.x.x)
                        raw = new Socket();
                        raw.connect(new InetSocketAddress(targetIp, port), timeoutMs);
                    } else {
                        throw netBindErr;
                    }
                }
            } else {
                raw = new Socket();
                raw.connect(new InetSocketAddress(targetIp, port), timeoutMs);
            }
            ssl = (SSLSocket) factory.createSocket(raw, cleanHost, port, true);
            ssl.setSoTimeout(Math.max(timeoutMs, 10000));
            ssl.startHandshake();
            ssl.setSoTimeout(40000);
            if (validate && !javax.net.ssl.HttpsURLConnection.getDefaultHostnameVerifier().verify(cleanHost, ssl.getSession())) {
                throw new javax.net.ssl.SSLPeerUnverifiedException("Certificate does not match host " + cleanHost);
            }
            return ssl;
        } catch (Exception e) {
            if (!isIpLiteral) {
                DNS_CACHE.remove(hl);
            }
            if (ssl != null) {
                try { ssl.close(); } catch (Exception ignored) {}
            }
            if (raw != null) {
                try { raw.close(); } catch (Exception ignored) {}
            }
            throw e;
        }
    }

    public static SSLSocket connectTlsWithSni(String host, int port, int timeoutMs) throws Exception {
        return connectTlsWithSni(null, host, port, timeoutMs);
    }

    public static HttpsRawResult httpsViaDirectIpSni(
        Context ctx,
        String method,
        URL url,
        String bodyJson,
        String bearerToken,
        boolean forceDoh
    ) throws Exception {
        String host = url.getHost() == null ? "" : url.getHost().trim();
        int port = url.getPort() > 0 ? url.getPort() : 443;
        String resolvedIp = resolveHostSmart(ctx, host, forceDoh);

        SSLSocketFactory factory = (SSLSocketFactory) SSLSocketFactory.getDefault();
        Network bestNet = findBestValidatedInternetNetwork(ctx);
        Socket raw = null;
        SSLSocket ssl = null;
        try {
            raw = (bestNet != null) ? bestNet.getSocketFactory().createSocket() : new Socket();
            raw.connect(new InetSocketAddress(resolvedIp, port), 8000);
            ssl = (SSLSocket) factory.createSocket(raw, host, port, true);
            ssl.setSoTimeout(16000);
            ssl.startHandshake();
            if (!HttpsURLConnection.getDefaultHostnameVerifier().verify(host, ssl.getSession())) {
                throw new SSLHandshakeException("Hostname verification failed for " + host);
            }

            String pathAndQuery = url.getFile();
            if (pathAndQuery == null || pathAndQuery.isEmpty()) pathAndQuery = "/";
            byte[] bodyBytes = (bodyJson != null && !bodyJson.isEmpty())
                ? bodyJson.getBytes(StandardCharsets.UTF_8)
                : new byte[0];

            StringBuilder req = new StringBuilder();
            req.append(method).append(' ').append(pathAndQuery).append(" HTTP/1.1\r\n");
            req.append("Host: ").append(port == 443 ? host : (host + ":" + port)).append("\r\n");
            req.append("User-Agent: SpoolPilot-Android/9.5.7\r\n");
            req.append("Accept: application/json\r\n");
            req.append("Accept-Encoding: identity\r\n");
            req.append("Connection: close\r\n");
            if (bearerToken != null && !bearerToken.isEmpty()) {
                if (bearerToken.regionMatches(true, 0, "X-Api-Key:", 0, 10)) {
                    String apiKeyVal = bearerToken.substring(10).trim();
                    if (!apiKeyVal.isEmpty()) {
                        req.append("X-Api-Key: ").append(apiKeyVal).append("\r\n");
                    }
                } else {
                    req.append("Authorization: Bearer ").append(bearerToken).append("\r\n");
                }
            }
            if (bodyBytes.length > 0) {
                req.append("Content-Type: application/json; charset=utf-8\r\n");
                req.append("Content-Length: ").append(bodyBytes.length).append("\r\n");
            } else if ("POST".equalsIgnoreCase(method) || "PUT".equalsIgnoreCase(method) || "PATCH".equalsIgnoreCase(method)) {
                req.append("Content-Length: 0\r\n");
            }
            req.append("\r\n");

            OutputStream out = ssl.getOutputStream();
            out.write(req.toString().getBytes(StandardCharsets.UTF_8));
            if (bodyBytes.length > 0) out.write(bodyBytes);
            out.flush();

            InputStream in = ssl.getInputStream();
            String statusLine = readAsciiLine(in);
            if (statusLine == null) statusLine = "";
            int statusCode = 0;
            String[] sParts = statusLine.split(" ");
            if (sParts.length >= 2) {
                try { statusCode = Integer.parseInt(sParts[1].trim()); } catch (Exception ignored) {}
            }

            int contentLength = -1;
            boolean chunked = false;
            String hdr;
            while ((hdr = readAsciiLine(in)) != null && !hdr.isEmpty()) {
                int colon = hdr.indexOf(':');
                if (colon > 0) {
                    String k = hdr.substring(0, colon).trim().toLowerCase(Locale.ROOT);
                    String v = hdr.substring(colon + 1).trim().toLowerCase(Locale.ROOT);
                    if ("content-length".equals(k)) {
                        try { contentLength = Integer.parseInt(v); } catch (Exception ignored) {}
                    } else if ("transfer-encoding".equals(k) && v.contains("chunked")) {
                        chunked = true;
                    }
                }
            }

            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            boolean noBody = "HEAD".equalsIgnoreCase(method)
                || statusCode == 204
                || statusCode == 304
                || (statusCode >= 100 && statusCode < 200);
            if (noBody) {
                // RFC 9112 §6.3: HEAD / 1xx / 204 / 304 responses carry no message body
            } else if (chunked) {
                while (true) {
                    String rawSzLine = readAsciiLine(in);
                    if (rawSzLine == null) break;
                    String szLine = rawSzLine.trim();
                    int semi = szLine.indexOf(';');
                    if (semi > 0) szLine = szLine.substring(0, semi).trim();
                    if (szLine.isEmpty()) continue;
                    int chunkLen = Integer.parseInt(szLine, 16);
                    if (chunkLen <= 0) break;
                    readExact(in, bos, chunkLen);
                    if (readAsciiLine(in) == null) break;
                }
            } else if (contentLength >= 0) {
                readExact(in, bos, contentLength);
            } else {
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
            }
            return new HttpsRawResult(statusCode, new String(bos.toByteArray(), StandardCharsets.UTF_8));
        } catch (Exception e) {
            if (!host.isEmpty() && !host.matches("^\\d+\\.\\d+\\.\\d+\\.\\d+$")) {
                DNS_CACHE.remove(host.toLowerCase(Locale.ROOT));
            }
            throw e;
        } finally {
            if (ssl != null) {
                try { ssl.close(); } catch (Exception ignored) {}
            }
            if (raw != null) {
                try { raw.close(); } catch (Exception ignored) {}
            }
        }
    }

    public static final class HttpsRawResult {
        public final int status;
        public final String body;
        public HttpsRawResult(int status, String body) {
            this.status = status;
            this.body = body;
        }
    }

    private static String readAsciiLine(InputStream in) throws Exception {
        ByteArrayOutputStream bos = new ByteArrayOutputStream(128);
        int b;
        while ((b = in.read()) != -1) {
            if (b == '\n') break;
            if (b != '\r') bos.write(b);
        }
        if (b == -1 && bos.size() == 0) return null;
        return new String(bos.toByteArray(), StandardCharsets.UTF_8);
    }

    private static void readExact(InputStream in, ByteArrayOutputStream out, int len) throws Exception {
        byte[] buf = new byte[Math.min(8192, Math.max(1, len))];
        int rem = len;
        while (rem > 0) {
            int r = in.read(buf, 0, Math.min(buf.length, rem));
            if (r < 0) throw new EOFException("Unexpected EOF");
            out.write(buf, 0, r);
            rem -= r;
        }
    }

    public static String readStreamUtf8(InputStream is) throws Exception {
        if (is == null) return "";
        try (InputStream in = is) {
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n;
            while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
            return new String(bos.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    public static void writeVarLen(ByteArrayOutputStream out, int len) {
        do {
            int digit = len % 128;
            len /= 128;
            if (len > 0) digit |= 0x80;
            out.write(digit);
        } while (len > 0);
    }

    public static int readVarLen(DataInputStream in) throws Exception {
        int multiplier = 1;
        int value = 0;
        int encodedByte;
        do {
            encodedByte = in.readUnsignedByte();
            value += (encodedByte & 127) * multiplier;
            if ((encodedByte & 128) != 0) {
                if (multiplier > 128 * 128) throw new Exception("Malformed MQTT length");
                multiplier *= 128;
            }
        } while ((encodedByte & 128) != 0);
        return value;
    }

    public static void writeUtf8(ByteArrayOutputStream out, String s) throws Exception {
        byte[] b = s.getBytes(StandardCharsets.UTF_8);
        out.write((b.length >> 8) & 0xFF);
        out.write(b.length & 0xFF);
        out.write(b);
    }

    public static byte[] buildConnectPacket(String clientId, String user, String pass) throws Exception {
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        writeUtf8(body, "MQTT");
        body.write(4);
        body.write(0xC2);
        body.write(0);
        body.write(30);
        writeUtf8(body, clientId);
        writeUtf8(body, user);
        writeUtf8(body, pass);

        byte[] bodyBytes = body.toByteArray();
        ByteArrayOutputStream pkt = new ByteArrayOutputStream();
        pkt.write(0x10);
        writeVarLen(pkt, bodyBytes.length);
        pkt.write(bodyBytes);
        return pkt.toByteArray();
    }

    public static byte[] buildSubscribePacket(int pktId, String topic) throws Exception {
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        body.write((pktId >> 8) & 0xFF);
        body.write(pktId & 0xFF);
        writeUtf8(body, topic);
        body.write(0);
        byte[] bodyBytes = body.toByteArray();
        ByteArrayOutputStream pkt = new ByteArrayOutputStream();
        pkt.write(0x82);
        writeVarLen(pkt, bodyBytes.length);
        pkt.write(bodyBytes);
        return pkt.toByteArray();
    }

    public static byte[] buildPublishPacket(String topic, String payload) throws Exception {
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        writeUtf8(body, topic);
        body.write(payload.getBytes(StandardCharsets.UTF_8));
        byte[] bodyBytes = body.toByteArray();
        ByteArrayOutputStream pkt = new ByteArrayOutputStream();
        pkt.write(0x30);
        writeVarLen(pkt, bodyBytes.length);
        pkt.write(bodyBytes);
        return pkt.toByteArray();
    }

    public static SSLSocketFactory buildPermissiveSslFactory() throws Exception {
        TrustManager[] trustAll = new TrustManager[]{
            new X509TrustManager() {
                public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
                public void checkClientTrusted(X509Certificate[] c, String a) {}
                public void checkServerTrusted(X509Certificate[] c, String a) {}
            }
        };
        SSLContext sc = SSLContext.getInstance("TLS");
        sc.init(null, trustAll, new SecureRandom());
        return sc.getSocketFactory();
    }

    private static final Object STORE_LOCK = new Object();

    public static String loadStoreRaw(Context ctx) {
        synchronized (STORE_LOCK) {
            try {
                File f = new File(ctx.getFilesDir(), "bambuspool_mobile_store.json");
                if (f.exists() && f.length() > 10) {
                    try (FileInputStream fis = new FileInputStream(f)) {
                        String content = readStreamUtf8(fis);
                        if (!content.isEmpty()) {
                            return content;
                        }
                    }
                }
                try (InputStream is = ctx.getAssets().open("www/seed_bundle.json")) {
                    return readStreamUtf8(is);
                }
            } catch (Exception e) {
                return "{}";
            }
        }
    }

    /** Reads the APK's bundled www/seed_bundle.json directly even when a saved user store already exists. */
    public static String loadBundledSeedRaw(Context ctx) {
        if (ctx == null) return "{}";
        try (InputStream is = ctx.getAssets().open("www/seed_bundle.json")) {
            String content = readStreamUtf8(is);
            return content != null && !content.isEmpty() ? content : "{}";
        } catch (Exception e) {
            return "{}";
        }
    }

    /** Extracts the bundled catalog_colors JSON array from assets/www/seed_bundle.json for 100% offline mobile color selection. */
    public static String loadBundledColorCatalogRaw(Context ctx) {
        try {
            JSONObject seed = new JSONObject(loadBundledSeedRaw(ctx));
            org.json.JSONArray arr = seed.optJSONArray("catalog_colors");
            if (arr != null && arr.length() > 0) {
                return arr.toString();
            }
        } catch (Exception ignored) {}
        return "[]";
    }

    public static boolean saveStoreRaw(Context ctx, String json) {
        synchronized (STORE_LOCK) {
            try {
                File tmp = new File(ctx.getFilesDir(), "bambuspool_mobile_store.tmp");
                File dst = new File(ctx.getFilesDir(), "bambuspool_mobile_store.json");
                byte[] bytes = json.getBytes(StandardCharsets.UTF_8);
                try (FileOutputStream fos = new FileOutputStream(tmp)) {
                    fos.write(bytes);
                    fos.flush();
                }
                if (tmp.renameTo(dst)) {
                    return true;
                }
                try (FileOutputStream fos2 = new FileOutputStream(dst)) {
                    fos2.write(bytes);
                    fos2.flush();
                }
                try { tmp.delete(); } catch (Exception ignored) {}
                return true;
            } catch (Exception e) {
                return false;
            }
        }
    }

    private static final Object LIVE_LOCK = new Object();

    public static void saveLiveSnapshot(Context ctx, JSONObject snap) {
        if (ctx == null || snap == null) return;
        synchronized (LIVE_LOCK) {
            try {
                File tmp = new File(ctx.getFilesDir(), "bambuspool_live_cache.tmp");
                File dst = new File(ctx.getFilesDir(), "bambuspool_live_cache.json");
                byte[] bytes = snap.toString().getBytes(StandardCharsets.UTF_8);
                try (FileOutputStream fos = new FileOutputStream(tmp)) {
                    fos.write(bytes);
                    fos.flush();
                }
                if (!tmp.renameTo(dst)) {
                    try (FileOutputStream fos2 = new FileOutputStream(dst)) {
                        fos2.write(bytes);
                        fos2.flush();
                    }
                    tmp.delete();
                }
            } catch (Exception ignored) {}
        }
    }

    public static JSONObject loadLiveSnapshot(Context ctx) {
        if (ctx == null) return new JSONObject();
        synchronized (LIVE_LOCK) {
            try {
                File dst = new File(ctx.getFilesDir(), "bambuspool_live_cache.json");
                if (dst.exists() && dst.length() > 2) {
                    try (FileInputStream fis = new FileInputStream(dst)) {
                        String content = readStreamUtf8(fis);
                        if (!content.isEmpty()) {
                            return new JSONObject(content);
                        }
                    }
                }
            } catch (Exception ignored) {}
            return new JSONObject();
        }
    }

    /** Fast TCP reachability probe on private LAN/VPN to detect a printer running in LAN-Only mode. */
    public static boolean isTcpReachable(Context ctx, String host, int port, int timeoutMs) {
        if (host == null) return false;
        String cleanHost = host.trim();
        if (cleanHost.isEmpty()) return false;
        Socket raw = null;
        try {
            boolean isPrivateLan = isPrivateLanHost(cleanHost);
            Network wifiNet = isPrivateLan ? findWifiOrEthernetNetwork(ctx) : null;
            if (wifiNet != null) {
                try {
                    raw = wifiNet.getSocketFactory().createSocket();
                    raw.connect(new InetSocketAddress(cleanHost, port), timeoutMs);
                    return true;
                } catch (Exception ignored) {
                    if (raw != null) {
                        try { raw.close(); } catch (Exception ignored2) {}
                        raw = null;
                    }
                }
            }
            raw = new Socket();
            raw.connect(new InetSocketAddress(cleanHost, port), timeoutMs);
            return true;
        } catch (Exception ignored) {
            return false;
        } finally {
            if (raw != null) {
                try { raw.close(); } catch (Exception ignored) {}
            }
        }
    }

    /** Recover numeric Bambu Cloud UID from a JWT access token when store.cloud.uid is missing. */
    public static String extractUidFromJwt(String token) {
        if (token == null) return "";
        String raw = token.trim();
        int dot1 = raw.indexOf('.');
        if (dot1 < 0) return "";
        int dot2 = raw.indexOf('.', dot1 + 1);
        if (dot2 <= dot1 + 1) return "";
        try {
            String b64 = raw.substring(dot1 + 1, dot2).replace('-', '+').replace('_', '/');
            int pad = (4 - (b64.length() % 4)) % 4;
            for (int i = 0; i < pad; i++) b64 += "=";
            byte[] decoded = android.util.Base64.decode(b64, android.util.Base64.DEFAULT);
            JSONObject obj = new JSONObject(new String(decoded, StandardCharsets.UTF_8));
            String[] keys = new String[]{"username", "uid", "user_id", "sub"};
            for (String k : keys) {
                String v = optStr(obj, k, "").trim();
                if (v.toLowerCase(Locale.ROOT).startsWith("u_")) v = v.substring(2).trim();
                if (!v.isEmpty() && v.matches("^\\d+$")) return v;
            }
        } catch (Exception ignored) {}
        return "";
    }
}
