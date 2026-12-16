package app.bambuspool;

import java.io.BufferedReader;
import java.io.DataInputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.SSLSocket;

/** JVM host for the application's network code. Only allow the loopback printer simulator. */
public final class StandaloneMqttProbe {
    public static void main(String[] args) throws Exception {
        if (PrinterMqtt.retryDelayMs(1, true) != 250L ||
            PrinterMqtt.retryDelayMs(5, true) != 750L ||
            PrinterMqtt.retryDelayMs(5, false) != 6000L) throw new AssertionError();
        BufferedReader commands = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String code = commands.readLine();
        PrinterMqtt endpoint = PrinterMqtt.localEndpoint(args[0], code);
        if (endpoint == null || !"127.0.0.1".equals(endpoint.host)) throw new IllegalArgumentException();
        if (PrinterMqtt.localEndpoint("us.mqtt.bambulab.com", code) != null ||
            PrinterMqtt.localEndpoint("192.168.1.1:65536", code) != null ||
            PrinterMqtt.localEndpoint("192.168.1.1", "") != null) throw new AssertionError();
        String serial = args[1];
        try (SSLSocket socket = MqttHelper.connectTlsWithSni(null, endpoint.host, endpoint.port, 4000)) {
            socket.setSoTimeout(5000);
            int rc = PrinterMqtt.subscribe(socket, "bblp", code, serial);
            System.out.println(rc);
            if (rc != 0) return;
            DataInputStream in = new DataInputStream(socket.getInputStream());
            String command;
            while ((command = commands.readLine()) != null) {
                if (!command.isEmpty()) {
                    socket.getOutputStream().write(MqttHelper.buildPublishPacket("device/" + serial + "/request", command));
                    socket.getOutputStream().flush();
                }
                while (true) {
                    int hdr = in.readUnsignedByte();
                    int len = MqttHelper.readVarLen(in);
                    if (len < 0 || len > 4 * 1024 * 1024) throw new IllegalArgumentException();
                    byte[] data = new byte[len];
                    in.readFully(data);
                    if ((hdr >> 4) != 3) continue;
                    int topicLen = ((data[0] & 255) << 8) | (data[1] & 255);
                    String topic = new String(data, 2, topicLen, StandardCharsets.UTF_8);
                    if (!topic.equals("device/" + serial + "/report")) continue;
                    int offset = 2 + topicLen + ((hdr & 6) != 0 ? 2 : 0);
                    System.out.println(topic + "\t" + new String(data, offset, len - offset, StandardCharsets.UTF_8));
                    break;
                }
            }
        }
    }
}
