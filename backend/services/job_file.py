"""Transient Bambu project_file hints. Never put signed requests in the dashboard or DB."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
from http.client import HTTPSConnection
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import parse_qs, unquote, urlsplit
import zipfile

from .studio_plan import plate_number

# Only Bambu's known upload bucket. Do not follow redirects, use a session
# cookie, or send any account credentials when retrieving a signed object.
HOSTS = {"or-cloud-upload-prod.s3-accelerate.amazonaws.com",
         "or-cloud-upload-prod.s3.amazonaws.com",
         "or-cloud-upload-prod.s3.us-west-2.amazonaws.com"}
LIMIT = 256 * 1024 * 1024


def _id(value):
    return str(value or "").strip() if str(value or "").strip() not in ("0", "-1") else ""


@dataclass(frozen=True, repr=False)
class JobFile:
    serial: str
    printer: int
    title: str
    task: str
    subtask: str
    plate: int
    digest: str
    local: str
    mapping: tuple
    host: str
    target: str = field(repr=False)
    expires: float = 0
    received: float = field(default_factory=time.monotonic)

    def matches(self, state, session):
        if (session.finalized or session.driver_type != "bambu" or self.serial != state.get("serial_number")
                or self.printer != session.printer_id or self.printer != state.get("printer_id")):
            return False
        if self.title != session.subtask_name.strip():
            return False
        actual = plate_number({"gcode_file": session.gcode_file, "plate_idx": session.plate_idx})
        if actual and self.plate and int(actual) != self.plate:
            return False
        for hint, live in ((self.task, session.task_id), (self.subtask, session.subtask_id)):
            if hint and _id(live) and hint != _id(live):
                return False
        return True

    def can_attach(self, state, session):
        if not self.matches(state, session) or time.monotonic() - self.received > 180:
            return False
        if (self.subtask and self.subtask == _id(session.subtask_id)) or (self.task and self.task == _id(session.task_id)):
            return True
        # Some firmware announces only title, MD5 and plate immediately before PREPARE.
        # Never attach such an echo to an arbitrary mid-print job of the same name.
        return bool(self.plate and self.digest and session.max_layer <= 1
                    and (not session.started_monotonic or abs(session.started_monotonic - self.received) <= 180))


def announcement(state, command):
    if (command.get("command") != "project_file" or not state.get("serial_number")
            or not state.get("printer_id") or str(command.get("result", "")).lower() in ("fail","failed","error")):
        return None
    title = str(command.get("subtask_name") or "").strip()
    raw = command.get("url")
    if not title or not isinstance(raw, str) or len(raw)>8192 or re.search(r"[\x00-\x20\\#]",raw):
        return None
    digest = str(command.get("md5") or "").lower()
    if not re.fullmatch(r"[a-f0-9]{32}",digest) or digest == "0"*32:
        return None
    try:
        plate = int(command.get("plate_idx") or plate_number({"gcode_file":command.get("param")}) or 0)
        url = urlsplit(raw)
        if plate < 0 or plate > 9999 or not url.path.lower().endswith(".3mf"):
            return None
        host = target = local = ""
        expires = 0
        if url.scheme == "https":
            if (state.get("lan_only") or url.netloc not in HOSTS or not raw.isascii()
                    or not re.fullmatch(r"/users/[0-9]+/[a-zA-Z0-9_%.+~-]+\.3mf",url.path,re.I)):
                return None
            query = parse_qs(url.query, max_num_fields=24)
            stamp, = query["X-Amz-Date"]
            lifetime, = query["X-Amz-Expires"]
            signature, = query["X-Amz-Signature"]
            if not re.fullmatch("[0-9a-fA-F]{64}",signature) or not 1 <= int(lifetime) <= 86400:
                return None
            issued = datetime.strptime(stamp,"%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
            expires = issued + int(lifetime)
            if not issued-120 <= time.time() < expires:
                return None
            host, target = url.netloc, url.path + "?" + url.query
        elif url.scheme in ("ftp","ftps","file"):
            # Never connect to the advertised host. Use only the filename on the configured printer.
            local = unquote(url.path).split("/")[-1]
            if len(local)>220 or re.search(r"[\x00-\x1f\\:]",local):
                return None
        else:
            return None
        slots = command.get("ams_mapping")
        if (not isinstance(slots,list) or not 1 <= len(slots) <= 64 or
                any(type(v) is not int or v not in (*range(-1,16),254,255) for v in slots)):
            slots = []
        return JobFile(state["serial_number"],state["printer_id"],title,_id(command.get("task_id")),
                       _id(command.get("subtask_id")),plate,digest,local,
                       tuple(254 if v == 255 else v for v in slots),host,target,expires)
    except (ValueError, KeyError, TypeError, OverflowError):
        return None


def verified(path, digest):
    try:
        if not 0 < path.stat().st_size <= LIMIT:
            return False
        with path.open("rb") as src:
            # Bambu supplies MD5 as a file identifier, not as a trust anchor.
            checksum = hashlib.file_digest(src,lambda:hashlib.md5(usedforsecurity=False))
        if checksum.hexdigest() != digest:
            return False
        with zipfile.ZipFile(path) as z:
            items=z.infolist()
            return (len(items) <= 4096 and len({i.filename for i in items}) == len(items)
                    and sum(i.file_size for i in items) <= 768*1024*1024)
    except (OSError, ValueError, zipfile.BadZipFile):
        return False


def retrieve(hint, folder):
    if hint.host not in HOSTS or time.time() >= hint.expires:
        return None
    connection = HTTPSConnection(hint.host,timeout=10)
    path = None
    try:
        deadline=time.monotonic()+40
        connection.request("GET",hint.target)
        with connection.getresponse() as response:
            if response.status != 200 or (response.length is not None and not 0 < response.length <= LIMIT):
                return None
            with tempfile.NamedTemporaryFile(dir=folder, prefix="studio_", suffix=".gcode.3mf", delete=False) as out:
                path=Path(out.name)
                while block:=response.read(128*1024):
                    if out.tell()+len(block)>LIMIT or time.monotonic()>deadline:
                        return None
                    out.write(block)
        if verified(path,hint.digest):
            result,path=path,None
            return result
    except Exception:
        # Network exceptions can contain signed query parameters.
        return None
    finally:
        connection.close()
        if path:
            path.unlink(missing_ok=True)
