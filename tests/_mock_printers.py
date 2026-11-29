"""Threaded mock of Moonraker / OctoPrint / PrusaLink / webcam with scriptable scenarios."""
import hashlib, io, json, threading, time, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image


def jpeg_bytes():
    b = io.BytesIO(); Image.new("RGB", (64, 48), (200, 30, 30)).save(b, "JPEG"); return b.getvalue()


class Mock:
    """mode: moonraker|octoprint|prusalink. `scn` is a dict mutated by tests."""
    def __init__(self, mode):
        self.mode = mode
        self.scn = dict(status=200, body=None, hang=0, malformed=False, require_key=None, digest=False,
                        raw=None, calls=[], job_status=200)
        self.state = {}
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def _send(self, code, body=b"", ctype="application/json", headers=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in (headers or {}).items(): self.send_header(k, v)
                self.end_headers(); self.wfile.write(body)
            def _auth_ok(self):
                s = outer.scn
                if s["digest"]:
                    a = self.headers.get("Authorization", "")
                    if not a.startswith("Digest"):
                        self._send(401, b"{}", headers={"WWW-Authenticate": 'Digest realm="Printer API", nonce="abc123", qop="auth", algorithm=MD5'})
                        return False
                    return True
                if s["require_key"] and self.headers.get("X-Api-Key") != s["require_key"]:
                    self._send(401, b'{"error":"unauthorized"}'); return False
                return True
            def _handle(self, method):
                s = outer.scn
                path = self.path
                s["calls"].append((method, path))
                if s["hang"]: time.sleep(s["hang"])
                if path.startswith(("/webcam", "/api/v1/cameras", "/snap")):
                    return self._send(200, outer.state.get("jpeg", jpeg_bytes()), "image/jpeg")
                if not self._auth_ok(): return
                n = int(self.headers.get("Content-Length") or 0)
                if n: self.rfile.read(n)
                if s["status"] != 200 and not method in ("POST", "PUT", "DELETE"):
                    return self._send(s["status"], b"err")
                if s["raw"] is not None:
                    return self._send(200, s["raw"] if isinstance(s["raw"], bytes) else s["raw"].encode())
                if method in ("POST", "PUT", "DELETE"):
                    outer.state.setdefault("actions", []).append((method, path))
                    return self._send(s.get("action_status", 204))
                body = outer.respond(path)
                if body is None: return self._send(404, b"{}")
                if isinstance(body, tuple): return self._send(body[0], body[1])
                self._send(200, json.dumps(body, allow_nan=True).encode())
            def do_GET(self): self._handle("GET")
            def do_POST(self): self._handle("POST")
            def do_PUT(self): self._handle("PUT")
            def do_DELETE(self): self._handle("DELETE")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self): self.srv.shutdown()

    def respond(self, path):
        d = self.state
        if self.mode == "moonraker":
            if path.startswith("/printer/objects/query"):
                return {"result": {"status": d.get("status", {})}}
            if path.startswith("/printer/info"): return {"result": {"software_version": "v0.12-test"}}
        if self.mode == "octoprint":
            if path == "/api/printer": return d.get("printer")
            if path == "/api/job": return d.get("job", {})
        if self.mode == "prusalink":
            if path == "/api/v1/status": return d.get("status")
            if path == "/api/v1/job":
                return d.get("job", (204, b"")) if self.scn["job_status"] == 200 else (self.scn["job_status"], b"")
            if path == "/api/v1/info": return {"firmware": "6.1.0"}
        return None
