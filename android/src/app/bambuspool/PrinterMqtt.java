package app.bambuspool;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.util.Locale;
import javax.net.ssl.SSLSocket;

/** MQTT handshake shared by the Android service and the standalone LAN integration test. */
final class PrinterMqtt {
    final String host;
    final int port;

    static long retryDelayMs(int failures, boolean hadLanTelemetry) {
        if (failures <= 1) return 250L;
        if (hadLanTelemetry || failures == 2) return 750L;
        if (failures == 3) return 1500L;
        if (failures == 4) return 3000L;
        return 6000L;
    }

    private PrinterMqtt(String host, int port) {
        this.host = host;
        this.port = port;
    }

    static PrinterMqtt localEndpoint(String address, String code) {
        if (address == null || code == null || code.trim().isEmpty()) return null;
        String[] parts = address.trim().toLowerCase(Locale.ROOT).split(":", -1);
        String host = parts[0];
        if (parts.length > 2 || !MqttHelper.isDirectOverlayOrLanHost(host)) return null;
        if (host.endsWith(".local") || host.endsWith(".lan") || host.endsWith(".ts.net")) {
            if (!host.matches("[a-z0-9][a-z0-9.-]*")) return null;
        } else if (!"localhost".equals(host)) {
            if (!host.matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}")) return null;
            for (String octet : host.split("\\.")) if (Integer.parseInt(octet) > 255) return null;
        }
        int port = 8883;
        if (parts.length == 2) {
            if (!parts[1].matches("[0-9]{1,5}")) return null;
            port = Integer.parseInt(parts[1]);
            if (port < 1 || port > 65535) return null;
        }
        return new PrinterMqtt(host, port);
    }

    static int subscribe(SSLSocket socket, String user, String password, String serial) throws Exception {
        OutputStream out = socket.getOutputStream();
        DataInputStream in = new DataInputStream(socket.getInputStream());
        String clientId = "bambuspool_svc_" + Long.toHexString(System.nanoTime() & 0xFFFFFFFFL);
        out.write(MqttHelper.buildConnectPacket(clientId, user, password));
        out.flush();
        if (in.readUnsignedByte() != 0x20 || MqttHelper.readVarLen(in) != 2) {
            throw new IOException("Invalid MQTT CONNACK");
        }
        in.readUnsignedByte();
        int rc = in.readUnsignedByte();
        if (rc != 0) return rc;
        out.write(MqttHelper.buildSubscribePacket(1, "device/" + serial + "/report"));
        out.write(MqttHelper.buildPublishPacket("device/" + serial + "/request",
            "{\"pushing\":{\"sequence_id\":\"1\",\"command\":\"pushall\"}}"));
        out.flush();
        return 0;
    }
}
