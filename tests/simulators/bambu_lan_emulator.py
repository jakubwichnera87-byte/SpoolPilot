"""Wire-level Bambu Lab Printer + 4-Slot AMS + External Spool + TLS MQTT + Implicit FTPS Emulator.

Zero `import *`. Provides a genuine TCP/TLS socket emulator for:
1. Bambu LAN TLS MQTT v3.1.1 broker (`:8883` ephemeral port, `bblp` + `access_code` auth, QoS 0/1,
   `device/<serial>/request` command parser, `device/<serial>/report` telemetry publisher,
   4-slot AMS + External `vt_tray` 254, multi-object print lifecycle, and `HMS_0500_0500_0001_0007`
   Authorization Control lock/unlock simulation).
2. Bambu Implicit TLS FTPS server (`:990` ephemeral port, `bblp` + `access_code` auth, `PROT P` and
   `PROT C` data channels including A1/A1 Mini `PROT P` rejection quirk simulation, `LIST`, `RETR`,
   `STOR`, `DELE`, `CWD`, `MKD`, `SIZE`).
3. Realistic multi-object, multicolor `.gcode.3mf` generator with slicer `filament_density`,
   `M983` dynamic flow calibration, per-object G-code extrusion blocks, and layer color swaps.
"""

from __future__ import annotations

import copy
import io
import json
import posixpath
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any


def generate_self_signed_cert(dest_dir: Path) -> tuple[Path, Path]:
    """Generate a temporary self-signed X.509 cert + private key via `openssl`."""
    cert_path = dest_dir / "bambu_emu_cert.pem"
    key_path = dest_dir / "bambu_emu_key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-keyout",
            str(key_path),
            "-out",
            str(cert_path),
            "-days",
            "2",
            "-nodes",
            "-subj",
            "/CN=bambu-printer.local",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return cert_path, key_path


def build_realistic_multicolor_3mf(
    dest_path: Path,
    *,
    title: str = "DualColor_Gears",
    slot1_g: float = 24.0,
    slot2_g: float = 16.0,
) -> Path:
    """Create a real Bambu Studio 02.09 style `.gcode.3mf` archive with:
    - 2 filaments (`#00AE42` PLA Basic 1.24 g/cm3, `#161616` PLA Matte 1.32 g/cm3)
    - 2 objects (`identify_id=101` Drive_Gear.stl, `identify_id=102` Idler_Gear.stl)
    - `M983.1` dynamic flow calibration at layer 0
    - 10 layers with `M73 P.. R..`, per-object extrusion mm, and 3 color swaps (`T0 -> T1 -> T0 -> T1`).
    """
    slice_info_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<config>
  <plate>
    <metadata key="index" value="1"/>
    <metadata key="prediction" value="1800"/>
    <metadata key="flush_weight" value="3.2"/>
    <object identify_id="101" name="Drive_Gear.stl" skipped="false" />
    <object identify_id="102" name="Idler_Gear.stl" skipped="false" />
    <filament id="1" type="PLA" color="#00AE42" used_m="8.05" used_g="{slot1_g:.2f}" flush_g="1.60" />
    <filament id="2" type="PLA" color="#161616" used_m="5.04" used_g="{slot2_g:.2f}" flush_g="1.60" />
  </plate>
</config>
"""
    project_settings = {
        "filament_density": ["1.24", "1.32"],
        "filament_flow_ratio": ["0.98", "0.98"],
        "pressure_advance": ["0.020", "0.024"],
        "filament_type": ["PLA", "PLA"],
        "filament_colour": ["#00AE42", "#161616"],
    }
    model_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
  <metadata name="Title">{title}</metadata>
  <resources></resources>
  <build></build>
</model>
"""

    # Build 10 layers of relative extrusion (`M83`) with 2 objects (101 = 60% mass, 102 = 40% mass)
    gcode_lines: list[str] = [
        "; BambuStudio 02.09.01.52",
        "; total layer number: 10",
        "; filament_density = 1.24,1.32",
        "; filament_type = PLA;PLA",
        "; filament_colour = #00AE42;#161616",
        "; filament_flow_ratio = 0.98,0.98",
        "; pressure_advance = 0.020,0.024",
        "G90",
        "M83",
        "T0",
        "M983.1 M0.1 ; dynamic flow calibration",
        "G1 X10 Y5 E18.0 F1200 ; purge line",
    ]
    for lay in range(1, 11):
        rem_min = max(1, int(round((11 - lay) * 3.0)))
        pct = int(lay * 10)
        active_tool = 0 if lay in (1, 2, 3, 6, 7, 8) else 1
        gcode_lines.append("; CHANGE_LAYER")
        gcode_lines.append(f"; layer num/total_layer_count: {lay}/10")
        gcode_lines.append(f"M73 L{lay}")
        gcode_lines.append(f"M73 P{pct} R{rem_min}")
        gcode_lines.append(f"T{active_tool}")
        if lay in (4, 6, 9):
            gcode_lines.append("; FLUSH_START")
            gcode_lines.append("G1 E45.0 F600")
            gcode_lines.append("; FLUSH_END")
        # Object 101: 600 mm per layer; Object 102: 400 mm per layer
        gcode_lines.append("; start printing object, unique label id: 101")
        gcode_lines.append(f"G1 X{20 + lay} Y25 E600.0 F3000")
        gcode_lines.append("; stop printing object, unique label id: 101")
        gcode_lines.append("; start printing object, unique label id: 102")
        gcode_lines.append(f"G1 X{80 + lay} Y85 E400.0 F3000")
        gcode_lines.append("; stop printing object, unique label id: 102")
    gcode_lines.append("M400")
    gcode_lines.append("; EXECUTABLE_BLOCK_END")

    # Minimal valid 1x1 PNG thumbnail
    png_1x1 = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\xf8\xcf"
        b"\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
    )

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata/slice_info.config", slice_info_xml)
        zf.writestr("Metadata/project_settings.config", json.dumps(project_settings, indent=2))
        zf.writestr("3D/3dmodel.model", model_xml)
        zf.writestr("Metadata/plate_1.gcode", "\n".join(gcode_lines) + "\n")
        zf.writestr("Metadata/plate_1.png", png_1x1)
    return dest_path


def _encode_mqtt_remaining_len(length: int) -> bytes:
    out = bytearray()
    val = length
    while True:
        digit = val % 128
        val //= 128
        if val > 0:
            digit |= 0x80
        out.append(digit)
        if val == 0:
            break
    return bytes(out)


def _recv_exact(sock: socket.socket, count: int) -> bytes:
    buf = bytearray()
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            raise ConnectionError("Socket closed during MQTT read")
        buf.extend(chunk)
    return bytes(buf)


def _read_mqtt_packet(sock: socket.socket) -> tuple[int, bytes]:
    first = _recv_exact(sock, 1)[0]
    mult = 1
    rem_len = 0
    while True:
        b = _recv_exact(sock, 1)[0]
        rem_len += (b & 0x7F) * mult
        if (b & 0x80) == 0:
            break
        mult *= 128
        if mult > 128 * 128 * 128:
            raise ValueError("Malformed MQTT remaining length")
    body = _recv_exact(sock, rem_len) if rem_len > 0 else b""
    return first, body


def _read_utf8(buf: bytes, offset: int) -> tuple[str, int]:
    slen = struct.unpack("!H", buf[offset : offset + 2])[0]
    raw = buf[offset + 2 : offset + 2 + slen]
    return raw.decode("utf-8", errors="replace"), offset + 2 + slen


class BambuImplicitFtpsServer:
    """Implicit TLS FTPS server matching Bambu Lab firmware port 990 behavior."""

    def __init__(
        self,
        cert_path: Path,
        key_path: Path,
        access_code: str,
        root_dir: Path,
        *,
        reject_prot_p: bool = False,
    ) -> None:
        self.access_code = access_code
        self.root_dir = root_dir
        self.reject_prot_p = reject_prot_p
        self.ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ssl_ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
        self._srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv_sock.bind(("127.0.0.1", 0))
        self._srv_sock.listen(16)
        self.port: int = int(self._srv_sock.getsockname()[1])
        self._stop_ev = threading.Event()
        self._thread = threading.Thread(target=self._accept_loop, name="bambu-ftps-emu", daemon=True)
        self.prot_p_attempts = 0
        self.prot_c_attempts = 0
        self.uploaded_files: list[str] = []

    def start(self) -> None:
        (self.root_dir / "cache").mkdir(parents=True, exist_ok=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_ev.set()
        try:
            self._srv_sock.close()
        except OSError:
            pass

    def _resolve_fs_path(self, virt_cwd: str, arg: str = "") -> tuple[str, Path]:
        if not arg:
            vpath = virt_cwd
        elif arg.startswith("/"):
            vpath = posixpath.normpath(arg)
        else:
            vpath = posixpath.normpath(posixpath.join(virt_cwd, arg))
        if not vpath.startswith("/"):
            vpath = "/" + vpath
        rel = vpath.lstrip("/")
        fs_path = (self.root_dir / rel).resolve()
        root_res = self.root_dir.resolve()
        if fs_path != root_res and root_res not in fs_path.parents:
            raise PermissionError("Traversal blocked")
        return vpath, fs_path

    def _accept_loop(self) -> None:
        self._srv_sock.settimeout(0.3)
        while not self._stop_ev.is_set():
            try:
                raw_conn, _addr = self._srv_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(raw_conn,), daemon=True).start()

    def _handle_client(self, raw_conn: socket.socket) -> None:
        raw_conn.settimeout(8.0)
        tls_conn: ssl.SSLSocket | None = None
        pasv_srv: socket.socket | None = None
        try:
            tls_conn = self.ssl_ctx.wrap_socket(raw_conn, server_side=True)
            rfile = tls_conn.makefile("r", encoding="utf-8", errors="replace", newline="\r\n")

            def send_line(line: str) -> None:
                assert tls_conn is not None
                tls_conn.sendall((line + "\r\n").encode("utf-8"))

            send_line("220 Bambu Lab Implicit FTPS Ready")
            user = ""
            authed = False
            cwd = "/"
            use_prot_p = False

            def open_data_conn() -> socket.socket:
                nonlocal pasv_srv
                if pasv_srv is None:
                    raise RuntimeError("No PASV listener")
                pasv_srv.settimeout(6.0)
                d_raw, _ = pasv_srv.accept()
                pasv_srv.close()
                pasv_srv = None
                d_raw.settimeout(8.0)
                if use_prot_p:
                    return self.ssl_ctx.wrap_socket(d_raw, server_side=True)
                return d_raw

            while not self._stop_ev.is_set():
                raw_line = rfile.readline()
                if not raw_line:
                    break
                line = raw_line.strip("\r\n")
                if not line:
                    continue
                parts = line.split(" ", 1)
                cmd = parts[0].upper()
                arg = parts[1].strip() if len(parts) > 1 else ""

                if cmd == "USER":
                    user = arg
                    send_line("331 User name okay, need password")
                elif cmd == "PASS":
                    if user == "bblp" and arg == self.access_code:
                        authed = True
                        send_line("230 User logged in")
                    else:
                        authed = False
                        send_line("530 Login incorrect")
                elif cmd == "QUIT":
                    send_line("221 Goodbye")
                    break
                elif cmd == "SYST":
                    send_line("215 UNIX Type: L8")
                elif cmd == "FEAT":
                    send_line("211-Features:\r\n PBSZ\r\n PROT\r\n PASV\r\n SIZE\r\n UTF8\r\n211 End")
                elif cmd == "OPTS":
                    send_line("200 UTF8 set")
                elif cmd == "PBSZ":
                    send_line("200 PBSZ=0")
                elif cmd == "PROT":
                    mode = arg.upper()
                    if mode == "P":
                        self.prot_p_attempts += 1
                        if self.reject_prot_p:
                            send_line("522 SSL data channel not supported on A1 quirk mode")
                        else:
                            use_prot_p = True
                            send_line("200 Protection level set to Private")
                    else:
                        self.prot_c_attempts += 1
                        use_prot_p = False
                        send_line("200 Protection level set to Clear")
                elif not authed:
                    send_line("530 Please login with USER and PASS")
                elif cmd in ("PWD", "XPWD"):
                    send_line(f'257 "{cwd}" is current directory')
                elif cmd == "TYPE":
                    send_line("200 Type set")
                elif cmd == "CWD":
                    vpath, fs_p = self._resolve_fs_path(cwd, arg)
                    if fs_p.is_dir():
                        cwd = vpath
                        send_line("250 Directory changed")
                    else:
                        send_line("550 Directory not found")
                elif cmd in ("MKD", "XMKD"):
                    vpath, fs_p = self._resolve_fs_path(cwd, arg)
                    fs_p.mkdir(parents=True, exist_ok=True)
                    send_line(f'257 "{vpath}" created')
                elif cmd == "SIZE":
                    _, fs_p = self._resolve_fs_path(cwd, arg)
                    if fs_p.is_file():
                        send_line(f"213 {fs_p.stat().st_size}")
                    else:
                        send_line("550 File not found")
                elif cmd == "DELE":
                    _, fs_p = self._resolve_fs_path(cwd, arg)
                    if fs_p.is_file():
                        fs_p.unlink()
                        send_line("250 File deleted")
                    else:
                        send_line("550 File not found")
                elif cmd == "PASV":
                    if pasv_srv is not None:
                        try:
                            pasv_srv.close()
                        except OSError:
                            pass
                    pasv_srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    pasv_srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    pasv_srv.bind(("127.0.0.1", 0))
                    pasv_srv.listen(1)
                    dport = int(pasv_srv.getsockname()[1])
                    p1, p2 = dport // 256, dport % 256
                    send_line(f"227 Entering Passive Mode (127,0,0,1,{p1},{p2})")
                elif cmd == "LIST":
                    target_arg = "" if arg.startswith("-") else arg
                    _, fs_p = self._resolve_fs_path(cwd, target_arg)
                    if not fs_p.exists():
                        send_line("550 Directory not found")
                        continue
                    send_line("150 Opening data connection for LIST")
                    dconn = open_data_conn()
                    try:
                        entries = sorted(fs_p.iterdir(), key=lambda p: p.name) if fs_p.is_dir() else [fs_p]
                        lines_out: list[str] = []
                        for ent in entries:
                            st = ent.stat()
                            perms = "drwxr-xr-x" if ent.is_dir() else "-rw-r--r--"
                            lines_out.append(f"{perms} 1 bblp bblp {st.st_size} Dec 15 12:00 {ent.name}")
                        payload = ("\r\n".join(lines_out) + ("\r\n" if lines_out else "")).encode("utf-8")
                        dconn.sendall(payload)
                        if isinstance(dconn, ssl.SSLSocket):
                            try:
                                dconn.unwrap()
                            except Exception:
                                pass
                    finally:
                        dconn.close()
                    send_line("226 Transfer complete")
                elif cmd == "NLST":
                    _, fs_p = self._resolve_fs_path(cwd, arg)
                    send_line("150 Opening data connection for NLST")
                    dconn = open_data_conn()
                    try:
                        entries = sorted(fs_p.iterdir(), key=lambda p: p.name) if fs_p.is_dir() else []
                        payload = ("\r\n".join(e.name for e in entries) + ("\r\n" if entries else "")).encode("utf-8")
                        dconn.sendall(payload)
                    finally:
                        dconn.close()
                    send_line("226 Transfer complete")
                elif cmd == "RETR":
                    _, fs_p = self._resolve_fs_path(cwd, arg)
                    if not fs_p.is_file():
                        send_line("550 File not found")
                        continue
                    send_line("150 Opening binary data connection")
                    dconn = open_data_conn()
                    try:
                        dconn.sendall(fs_p.read_bytes())
                        if isinstance(dconn, ssl.SSLSocket):
                            try:
                                dconn.unwrap()
                            except Exception:
                                pass
                    finally:
                        dconn.close()
                    send_line("226 Transfer complete")
                elif cmd == "STOR":
                    vpath, fs_p = self._resolve_fs_path(cwd, arg)
                    fs_p.parent.mkdir(parents=True, exist_ok=True)
                    send_line("150 Opening binary data connection for STOR")
                    dconn = open_data_conn()
                    buf = io.BytesIO()
                    try:
                        while True:
                            chunk = dconn.recv(65536)
                            if not chunk:
                                break
                            buf.write(chunk)
                    finally:
                        dconn.close()
                    fs_p.write_bytes(buf.getvalue())
                    self.uploaded_files.append(vpath)
                    send_line("226 Transfer complete")
                else:
                    send_line("502 Command not implemented")
        except Exception:
            pass
        finally:
            if pasv_srv is not None:
                try:
                    pasv_srv.close()
                except OSError:
                    pass
            if tls_conn is not None:
                try:
                    tls_conn.close()
                except OSError:
                    pass
            else:
                try:
                    raw_conn.close()
                except OSError:
                    pass


class BambuLanPrinterEmulator:
    """Full Bambu Lab Printer + 4-Slot AMS + External Spool + TLS MQTT + Implicit FTPS Hardware Emulator."""

    def __init__(
        self,
        *,
        serial_number: str = "0309CA471800745",
        access_code: str = "87654321",
        mqtt_username: str = "bblp",
        model: str = "A1 Mini",
        reject_ftps_prot_p: bool = False,
    ) -> None:
        self.serial_number = serial_number
        self.access_code = access_code
        self.model = model
        self.mqtt_username = mqtt_username
        self._tmp_dir_obj = tempfile.TemporaryDirectory(prefix="bambu_lan_emu_")
        self.root_dir = Path(self._tmp_dir_obj.name)
        self.sd_dir = self.root_dir / "sdcard"
        (self.sd_dir / "cache").mkdir(parents=True, exist_ok=True)
        self.cert_path, self.key_path = generate_self_signed_cert(self.root_dir)

        # Seed realistic multi-object multicolor .gcode.3mf on emulated printer SD card
        self.default_3mf_path = build_realistic_multicolor_3mf(
            self.sd_dir / "cache" / "DualColor_Gears.gcode.3mf",
            title="DualColor_Gears",
            slot1_g=24.0,
            slot2_g=16.0,
        )

        # Start Implicit FTPS server
        self.ftps = BambuImplicitFtpsServer(
            self.cert_path,
            self.key_path,
            self.access_code,
            self.sd_dir,
            reject_prot_p=reject_ftps_prot_p,
        )

        # Start TLS MQTT v3.1.1 broker
        self.ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ssl_ctx.load_cert_chain(certfile=str(self.cert_path), keyfile=str(self.key_path))
        self._mqtt_srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._mqtt_srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._mqtt_srv.bind(("127.0.0.1", 0))
        self._mqtt_srv.listen(16)
        self.mqtt_port: int = int(self._mqtt_srv.getsockname()[1])
        self.ftps_port: int = self.ftps.port

        self._lock = threading.Lock()
        self._clients: list[ssl.SSLSocket] = []
        self._stop_ev = threading.Event()
        self._accept_thread = threading.Thread(target=self._mqtt_accept_loop, name="bambu-mqtt-emu", daemon=True)

        self.authorization_control_locked: bool = False
        self.received_commands: list[dict[str, Any]] = []

        # Initial 4-slot AMS + External vt_tray state
        self.state: dict[str, Any] = {
            "gcode_state": "IDLE",
            "subtask_name": "",
            "gcode_file": "",
            "mc_percent": 0,
            "layer_num": 0,
            "total_layer_num": 0,
            "mc_remaining_time": 0,
            "nozzle_temper": 25.0,
            "nozzle_target_temper": 0.0,
            "bed_temper": 24.0,
            "bed_target_temper": 0.0,
            "cooling_fan_speed": "0",
            "big_fan1_speed": "0",
            "big_fan2_speed": "0",
            "spd_lvl": 2,
            "print_error": 0,
            "ams_rfid_status": 0,
            "auto_switch_filament": True,
            "s_obj": [],
            "hms": [],
            "lights_report": [{"node": "chamber_light", "mode": "on"}],
            "upgrade_state": {"ahb_new_version_number": "01.04.00.00", "ota_new_version_number": "01.04.00.00"},
            "ams": {
                "ams_exist_bits": "1",
                "tray_exist_bits": "f",
                "tray_is_bbl_bits": "5",
                "tray_now": "0",
                "tray_read_option": True,
                "calibrate_remain_flag": True,
                "power_on_flag": True,
                "ams": [
                    {
                        "id": "0",
                        "humidity": "4",
                        "temp": "24.8",
                        "tray": [
                            {
                                "id": "0",
                                "tray_info_idx": "GFL00",
                                "tray_type": "PLA",
                                "tray_sub_brands": "PLA Basic",
                                "tray_color": "00AE42FF",
                                "tray_weight": "1000",
                                "tray_uuid": "A1B2C3D4E5F60718293A4B5C6D7E8F90",
                                "tag_uid": "E004010011223344",
                                "nozzle_temp_min": "190",
                                "nozzle_temp_max": "230",
                                "k": 0.02,
                                "remain": 82,
                            },
                            {
                                "id": "1",
                                "tray_info_idx": "GFL99",
                                "tray_type": "PLA",
                                "tray_sub_brands": "",
                                "tray_color": "161616FF",
                                "tray_weight": "1000",
                                "tray_uuid": "",
                                "tag_uid": "",
                                "nozzle_temp_min": "190",
                                "nozzle_temp_max": "230",
                                "k": 0.024,
                                "remain": -1,
                            },
                            {
                                "id": "2",
                                "tray_info_idx": "GFL00",
                                "tray_type": "PLA",
                                "tray_sub_brands": "PLA Basic",
                                "tray_color": "F4EE2AFF",
                                "tray_weight": "1000",
                                "tray_uuid": "FFEEDDCCBBAA99887766554433221100",
                                "tag_uid": "E004010099887766",
                                "nozzle_temp_min": "190",
                                "nozzle_temp_max": "230",
                                "k": 0.02,
                                "remain": 64,
                            },
                            {
                                "id": "3",
                                "tray_info_idx": "",
                                "tray_type": "",
                                "tray_sub_brands": "",
                                "tray_color": "",
                            },
                        ],
                    }
                ],
            },
            "vt_tray": {
                "id": "254",
                "tray_info_idx": "GFG99",
                "tray_type": "PETG",
                "tray_sub_brands": "PETG Basic",
                "tray_color": "FF6A13FF",
                "nozzle_temp_min": "230",
                "nozzle_temp_max": "260",
                "k": 0.035,
            },
        }

    @property
    def ip_with_mqtt_port(self) -> str:
        return f"127.0.0.1:{self.mqtt_port}"

    def build_ssdp_packet(self, *, lan_only: bool = True) -> str:
        mode = "lan" if lan_only else "cloud"
        return (
            "NOTIFY * HTTP/1.1\r\n"
            "HOST: 239.255.255.250:1990\r\n"
            "Server: UPnP/1.0\r\n"
            "Location: 127.0.0.1\r\n"
            "NT: urn:bambulab-com:device:3dprinter:1\r\n"
            "NTS: ssdp:alive\r\n"
            f"USN: {self.serial_number}\r\n"
            "DevModel.bambu.com: N1\r\n"
            f"DevName.bambu.com: Bambu Lab {self.model}\r\n"
            f"DevConnect.bambu.com: {mode}\r\n"
            "DevBind.bambu.com: free\r\n"
            "Devseclink.bambu.com: secure\r\n"
            "DevVersion.bambu.com: 01.04.00.00\r\n"
            "\r\n"
        )

    def start(self) -> None:
        self.ftps.start()
        self._accept_thread.start()

    def stop(self) -> None:
        self._stop_ev.set()
        self.ftps.stop()
        try:
            self._mqtt_srv.close()
        except OSError:
            pass
        with self._lock:
            for cli in list(self._clients):
                try:
                    cli.close()
                except OSError:
                    pass
            self._clients.clear()
        self._tmp_dir_obj.cleanup()

    def disconnect_clients(self) -> None:
        """Drop established transports without stopping the listener or the print."""
        with self._lock:
            clients = list(self._clients)
        for client in clients:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def silence_clients(self) -> None:
        """Stop all traffic on existing connections without sending a TCP close.

        Reader threads still own their sockets. A fresh subscription can receive
        reports normally, but the old sockets no longer get frames or PINGRESP.
        """
        with self._lock:
            self._clients.clear()

    def set_authorization_lock(self, locked: bool) -> None:
        with self._lock:
            self.authorization_control_locked = locked
            if locked:
                self.state["hms"] = [{"attr": 0x05000500, "code": 0x00010007}]
            else:
                self.state["hms"] = []
        self.publish_report()

    def insert_unknown_rfid_spool(
        self,
        slot_id: int = 3,
        *,
        tray_type: str = "PLA",
        sub_brand: str = "PLA Matte",
        color_rgba: str = "9B9EA0FF",
        tray_uuid: str = "1234567890ABCDEF1234567890ABCDEF",
        tag_uid: str = "E0040100AABBCCDD",
    ) -> None:
        with self._lock:
            trays = self.state["ams"]["ams"][0]["tray"]
            trays[slot_id] = {
                "id": str(slot_id),
                "tray_info_idx": "GFL01",
                "tray_type": tray_type,
                "tray_sub_brands": sub_brand,
                "tray_color": color_rgba,
                "tray_weight": "1000",
                "tray_uuid": tray_uuid,
                "tag_uid": tag_uid,
                "nozzle_temp_min": "190",
                "nozzle_temp_max": "230",
                "k": 0.022,
                "remain": 100,
            }
        self.publish_report()

    def simulate_print_progress(
        self,
        *,
        percent: int,
        layer: int,
        remaining_min: int,
        tray_now: str = "0",
        nozzle_c: float = 220.0,
        bed_c: float = 60.0,
    ) -> None:
        with self._lock:
            self.state["gcode_state"] = "RUNNING"
            self.state["mc_percent"] = percent
            self.state["layer_num"] = layer
            self.state["mc_remaining_time"] = remaining_min
            self.state["ams"]["tray_now"] = str(tray_now)
            self.state["nozzle_temper"] = nozzle_c
            self.state["nozzle_target_temper"] = nozzle_c
            self.state["bed_temper"] = bed_c
            self.state["bed_target_temper"] = bed_c
        self.publish_report()

    def simulate_print_finish(self, *, bed_temp_c: float = 54.0) -> None:
        with self._lock:
            self.state["gcode_state"] = "FINISH"
            self.state["mc_percent"] = 100
            self.state["layer_num"] = int(self.state.get("total_layer_num") or 10)
            self.state["mc_remaining_time"] = 0
            self.state["nozzle_temper"] = 38.0
            self.state["nozzle_target_temper"] = 0.0
            self.state["bed_temper"] = bed_temp_c
            self.state["bed_target_temper"] = 0.0
        self.publish_report()

    def publish_report(self, extra_print: dict[str, Any] | None = None) -> None:
        with self._lock:
            snap = copy.deepcopy(self.state)
        if extra_print:
            snap.update(extra_print)
        self.publish_frame({"print": snap})

    def publish_frame(self, frame: dict[str, Any], serial: str | None = None) -> None:
        """Publish an exact MQTT frame without merging the normal printer snapshot."""
        topic = f"device/{serial or self.serial_number}/report".encode("utf-8")
        payload_bytes = json.dumps(frame, separators=(",", ":")).encode("utf-8")
        with self._lock:
            var_hdr = struct.pack("!H", len(topic)) + topic
            pkt = bytes([0x30]) + _encode_mqtt_remaining_len(len(var_hdr) + len(payload_bytes)) + var_hdr + payload_bytes
            dead: list[ssl.SSLSocket] = []
            for cli in self._clients:
                try:
                    cli.sendall(pkt)
                except OSError:
                    dead.append(cli)
            for d in dead:
                if d in self._clients:
                    self._clients.remove(d)

    def _mqtt_accept_loop(self) -> None:
        self._mqtt_srv.settimeout(0.3)
        while not self._stop_ev.is_set():
            try:
                raw_sock, _addr = self._mqtt_srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_mqtt_client, args=(raw_sock,), daemon=True).start()

    def _handle_mqtt_client(self, raw_sock: socket.socket) -> None:
        raw_sock.settimeout(15.0)
        tls_sock: ssl.SSLSocket | None = None
        try:
            tls_sock = self.ssl_ctx.wrap_socket(raw_sock, server_side=True)
            first, body = _read_mqtt_packet(tls_sock)
            if (first >> 4) != 1:
                return
            # Parse MQTT 3.1.1 CONNECT
            proto_name, idx = _read_utf8(body, 0)
            _ = proto_name
            _proto_lvl = body[idx]
            conn_flags = body[idx + 1]
            idx += 4  # level(1) + flags(1) + keepalive(2)
            _client_id, idx = _read_utf8(body, idx)
            if conn_flags & 0x04:  # will flag
                _wt, idx = _read_utf8(body, idx)
                wlen = struct.unpack("!H", body[idx : idx + 2])[0]
                idx += 2 + wlen
            username = ""
            password = ""
            if conn_flags & 0x80:
                username, idx = _read_utf8(body, idx)
            if conn_flags & 0x40:
                plen = struct.unpack("!H", body[idx : idx + 2])[0]
                password = body[idx + 2 : idx + 2 + plen].decode("utf-8", errors="replace")

            if username != self.mqtt_username or password != self.access_code:
                # 0x05 = Connection Refused, not authorized
                tls_sock.sendall(bytes([0x20, 0x02, 0x00, 0x05]))
                return

            # 0x00 = Connection Accepted
            tls_sock.sendall(bytes([0x20, 0x02, 0x00, 0x00]))
            with self._lock:
                self._clients.append(tls_sock)

            # Immediately push initial report on connect (matches real Bambu broker behavior)
            self.publish_report()

            tls_sock.settimeout(30.0)
            while not self._stop_ev.is_set():
                p_first, p_body = _read_mqtt_packet(tls_sock)
                with self._lock:
                    if tls_sock not in self._clients:
                        continue
                ptype = p_first >> 4
                if ptype == 8:  # SUBSCRIBE
                    pkt_id = p_body[:2]
                    # Count topics for SUBACK return codes
                    pos = 2
                    rc_list = bytearray()
                    while pos < len(p_body):
                        _sub_topic, pos = _read_utf8(p_body, pos)
                        _qos = p_body[pos]
                        pos += 1
                        rc_list.append(0x00)
                    suback = bytes([0x90]) + _encode_mqtt_remaining_len(2 + len(rc_list)) + pkt_id + bytes(rc_list)
                    # The test thread can publish a delayed frame while the
                    # broker is sending a reply. Serialize writes to one TLS stream.
                    with self._lock:
                        tls_sock.sendall(suback)
                elif ptype == 3:  # PUBLISH
                    qos = (p_first >> 1) & 0x03
                    topic_str, pos = _read_utf8(p_body, 0)
                    if qos > 0:
                        pkt_id = p_body[pos : pos + 2]
                        pos += 2
                        with self._lock:
                            tls_sock.sendall(bytes([0x40, 0x02]) + pkt_id)  # PUBACK
                    msg_bytes = p_body[pos:]
                    self._process_request_message(topic_str, msg_bytes)
                elif ptype == 12:  # PINGREQ
                    with self._lock:
                        tls_sock.sendall(bytes([0xD0, 0x00]))  # PINGRESP
                elif ptype == 14:  # DISCONNECT
                    break
        except Exception:
            pass
        finally:
            if tls_sock is not None:
                with self._lock:
                    if tls_sock in self._clients:
                        self._clients.remove(tls_sock)
                try:
                    tls_sock.close()
                except OSError:
                    pass
            else:
                try:
                    raw_sock.close()
                except OSError:
                    pass

    def _process_request_message(self, topic: str, msg_bytes: bytes) -> None:
        if not topic.endswith("/request"):
            return
        try:
            payload = json.loads(msg_bytes.decode("utf-8", errors="replace"))
        except Exception:
            return
        if not isinstance(payload, dict):
            return

        with self._lock:
            self.received_commands.append(copy.deepcopy(payload))

        if "pushing" in payload and isinstance(payload["pushing"], dict):
            cmd = str(payload["pushing"].get("command") or "")
            if cmd == "pushall":
                self.publish_report()
            return

        if "system" in payload and isinstance(payload["system"], dict):
            syscmd = payload["system"]
            if syscmd.get("command") == "ledctrl":
                mode = str(syscmd.get("led_mode") or "on")
                with self._lock:
                    self.state["lights_report"] = [{"node": str(syscmd.get("led_node") or "chamber_light"), "mode": mode}]
                self.publish_report()
            return

        pr = payload.get("print")
        if not isinstance(pr, dict):
            return
        cmd = str(pr.get("command") or "")

        # Simulate Bambu Firmware 01.08+ Authorization Control lock on restricted commands
        if self.authorization_control_locked and cmd in (
            "gcode_line",
            "ams_filament_setting",
            "extrusion_cali_set",
            "ams_user_setting",
            "ams_control",
            "ams_change_filament",
            "project_file",
            "skip_objects",
            "print_speed",
            "pause",
            "resume",
            "stop",
        ):
            with self._lock:
                self.state["hms"] = [{"attr": 0x05000500, "code": 0x00010007}]
            self.publish_report({"command": cmd, "result": "fail", "reason": "HMS_0500_0500_0001_0007"})
            return

        with self._lock:
            if cmd == "ams_filament_setting":
                ams_id = int(pr.get("ams_id", 0))
                tray_id = int(pr.get("tray_id", 0))
                if ams_id == 254 or tray_id == 254:
                    vt = self.state["vt_tray"]
                    vt["tray_info_idx"] = str(pr.get("tray_info_idx") or vt.get("tray_info_idx") or "GFL99")
                    vt["tray_type"] = str(pr.get("tray_type") or vt.get("tray_type") or "PLA")
                    vt["tray_color"] = str(pr.get("tray_color") or vt.get("tray_color") or "FFFFFFFF")
                    vt["nozzle_temp_min"] = str(pr.get("nozzle_temp_min") or 190)
                    vt["nozzle_temp_max"] = str(pr.get("nozzle_temp_max") or 230)
                else:
                    trays = self.state["ams"]["ams"][0]["tray"]
                    if 0 <= tray_id < len(trays):
                        t = trays[tray_id]
                        t["tray_info_idx"] = str(pr.get("tray_info_idx") or "GFL99")
                        t["tray_type"] = str(pr.get("tray_type") or "PLA")
                        t["tray_color"] = str(pr.get("tray_color") or "FFFFFFFF")
                        t["nozzle_temp_min"] = str(pr.get("nozzle_temp_min") or 190)
                        t["nozzle_temp_max"] = str(pr.get("nozzle_temp_max") or 230)
            elif cmd == "extrusion_cali_set":
                tray_id = int(pr.get("tray_id", 0))
                k_val = float(pr.get("k_value", 0.02))
                if tray_id == 254:
                    self.state["vt_tray"]["k"] = k_val
                else:
                    trays = self.state["ams"]["ams"][0]["tray"]
                    if 0 <= tray_id < len(trays):
                        trays[tray_id]["k"] = k_val
            elif cmd == "ams_user_setting":
                if "tray_read_option" in pr:
                    self.state["ams"]["tray_read_option"] = bool(pr["tray_read_option"])
                if "startup_read_option" in pr:
                    self.state["ams"]["startup_read_option"] = bool(pr["startup_read_option"])
                if "calibrate_remain_flag" in pr:
                    self.state["ams"]["calibrate_remain_flag"] = bool(pr["calibrate_remain_flag"])
            elif cmd == "print_option":
                if "auto_switch_filament" in pr:
                    self.state["auto_switch_filament"] = bool(pr["auto_switch_filament"])
            elif cmd == "ams_change_filament":
                self.state["ams"]["tray_now"] = str(pr.get("target", 0))
            elif cmd == "unload_filament":
                self.state["ams"]["tray_now"] = "255"
            elif cmd == "ams_control":
                self.state["ams_rfid_status"] = 1 if pr.get("param") == "reset" else 0
            elif cmd == "project_file":
                url = str(pr.get("url") or "")
                fname = posixpath.basename(url.replace("file:///sdcard", "").replace("ftp://", ""))
                self.state["gcode_state"] = "RUNNING"
                self.state["subtask_name"] = str(pr.get("subtask_name") or fname.replace(".gcode.3mf", "").replace(".3mf", ""))
                self.state["gcode_file"] = f"/data/Metadata/{pr.get('param') or 'Metadata/plate_1.gcode'}".replace(
                    "/Metadata/Metadata/", "/Metadata/"
                )
                self.state["mc_percent"] = 10
                self.state["layer_num"] = 1
                self.state["total_layer_num"] = 10
                self.state["mc_remaining_time"] = 27
                self.state["nozzle_temper"] = 220.0
                self.state["nozzle_target_temper"] = 220.0
                self.state["bed_temper"] = 60.0
                self.state["bed_target_temper"] = 60.0
                self.state["s_obj"] = []
                self.state["use_ams"] = bool(pr.get("use_ams", True))
                mapping = pr.get("ams_mapping")
                if isinstance(mapping, list) and mapping:
                    self.state["ams_mapping"] = list(mapping)
                    self.state["ams"]["tray_now"] = str(mapping[0])
            elif cmd == "skip_objects":
                objs = pr.get("obj_list") or []
                cur_s = set(int(x) for x in (self.state.get("s_obj") or []))
                for oid in objs:
                    cur_s.add(int(oid))
                self.state["s_obj"] = sorted(cur_s)
            elif cmd == "gcode_line":
                gline = str(pr.get("param") or "")
                for raw_ln in gline.splitlines():
                    ln = raw_ln.strip().upper()
                    if ln.startswith(("M104 ", "M109 ")) and "S" in ln:
                        val = float(ln.split("S", 1)[1].split()[0])
                        self.state["nozzle_target_temper"] = val
                        if val > 0:
                            self.state["nozzle_temper"] = val
                    elif ln.startswith(("M140 ", "M190 ")) and "S" in ln:
                        val = float(ln.split("S", 1)[1].split()[0])
                        self.state["bed_target_temper"] = val
                        if val > 0:
                            self.state["bed_temper"] = val
                    elif ln.startswith("M106 ") and "S" in ln:
                        s_val = int(float(ln.split("S", 1)[1].split()[0]))
                        pct_str = str(max(0, min(15, round((s_val / 255.0) * 15))))
                        if "P2" in ln:
                            self.state["big_fan1_speed"] = pct_str
                        elif "P3" in ln:
                            self.state["big_fan2_speed"] = pct_str
                        else:
                            self.state["cooling_fan_speed"] = pct_str
            elif cmd == "print_speed":
                self.state["spd_lvl"] = int(pr.get("param") or 2)
            elif cmd == "pause":
                self.state["gcode_state"] = "PAUSE"
            elif cmd == "resume":
                self.state["gcode_state"] = "RUNNING"
            elif cmd == "stop":
                self.state["gcode_state"] = "FAILED"
                self.state["mc_remaining_time"] = 0
            elif cmd == "clean_print_error":
                self.state["print_error"] = 0
                if not self.authorization_control_locked:
                    self.state["hms"] = []

        time.sleep(0.01)
        self.publish_report()
