"""Read the last saved Bambu selection and patch a single account's preset."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

from fastapi import HTTPException

from . import engine as eng

KINDS = {"machine": "printer_settings_id", "process": "print_settings_id", "filament": "filament_settings_id"}
LOCKED = eng._PROTECTED_PARAM_KEYS | {
    "include", "setting_id", "filament_id", "user_id", "base_id", "printer_model", "printer_variant",
    "compatible_prints", "compatible_printers_condition", "compatible_prints_condition",
}
MAX_SIZE = 2 * 1024 * 1024
_lock = threading.Lock()


def _selection():
    section = (eng._read_bambu_conf() or {}).get("presets", {})
    result = {k: [] for k in KINDS}
    if isinstance(section, dict):
        for key, value in section.items():
            kind = {"printer": "machine", "print": "process"}.get(key, key)
            if re.fullmatch(r"filament_?\d+", kind):
                kind = "filament"
            if kind in result:
                for name in value if isinstance(value, list) else [value]:
                    if isinstance(name, str) and name and name not in result[kind]:
                        result[kind].append(name)
    return result


def _read(p):
    if p.is_symlink() or p.stat().st_size > MAX_SIZE:
        raise ValueError("Invalid preset file")
    return p.read_bytes()


def _json(raw):
    obj = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj, dict):
        raise ValueError("Invalid preset")
    return obj


def _system_dirs(kind):
    root = eng._get_bambu_studio_root()
    if root:
        yield root / "system" / "BBL" / kind
    exe = eng._get_bambu_exe()
    if exe:
        yield exe.parent / "resources" / "profiles" / "BBL" / kind


def _system(kind, name):
    if not isinstance(name, str) or not name or re.search(r'[\\/:\x00]', name) or name.startswith("."):
        return None
    for folder in _system_dirs(kind):
        path = folder / (name + ".json")
        if path.is_file() and not path.is_symlink() and path.resolve().parent == folder.resolve():
            return path
    return None


def _entries(active):
    for account, _ in eng._get_all_bambu_user_dirs():
        if account.is_symlink() or account.parent.is_symlink() or not (account.name == "default" or account.name.isdigit()):
            continue
        for kind in KINDS:
            folder = account / kind
            if folder.is_symlink() or folder.resolve() != folder.absolute():
                continue
            names = set()
            for p in sorted(folder.glob("*.json")):
                try:
                    info = p.with_suffix(".info")
                    if p.is_symlink() or info.is_symlink() or p.resolve().parent != folder.resolve():
                        continue
                    data = _json(_read(p))
                    name = data.get("name", p.stem)
                    if not isinstance(name, str) or data.get("from", "user").lower() != "user":
                        continue
                    if info.exists() and eng._parse_info_file(info).get("sync_info") == "delete":
                        continue
                except (ValueError, AttributeError, OSError):
                    continue
                names.add(name)
                yield folder, name, p, False
            for name in active[kind]:
                if name not in names and (p := _system(kind, name)):
                    yield folder, name, p, True


def catalog(target=None):
    active = _selection()
    items = []
    for folder, name, path, factory in _entries(active):
        kind = folder.name
        key = hashlib.sha256(f"{folder}\n{path}".encode()).hexdigest()
        if target == key:
            return folder, name, path, factory
        items.append(dict(key=key, account=folder.parent.name, kind=kind, name=name,
                          factory=factory, current=name in active[kind], filename=path.name))
    if target is not None:
        raise HTTPException(404, "Profile not available")
    return dict(items=sorted(items, key=lambda x: (not x["current"], x["factory"])), active=active)


def _snapshot(key):
    folder, name, path, factory = catalog(key)
    raw = _read(path)
    data = _json(raw)
    info = path.with_suffix(".info")
    meta = _read(info) if not factory and info.exists() else None
    digest = hashlib.sha256(raw + b"\x00" + (meta or b""))
    # Resolve exact parent and include files only. A 0.4 preset is never a substitute for 0.8.
    effective = {}
    seen = set()

    def inherit(parent):
        source = _system(folder.name, parent)
        if not source or source in seen or len(seen) >= 48:
            return
        seen.add(source)
        payload = _read(source)
        digest.update(hashlib.sha256(payload).digest())
        expand(_json(payload))

    def expand(obj):
        inherit(obj.get("inherits"))
        includes = obj.get("include", [])
        if isinstance(includes, list):
            for inc in includes:
                inherit(inc)
        effective.update(obj)

    expand(data)
    fields = {k: v for k, v in effective.items() if k not in LOCKED and (
        isinstance(v, (str, float, int)) or
        (isinstance(v, list) and v and all(isinstance(x, (str, float, int)) for x in v)))}
    if factory:
        title = name + " - SpoolPilot"
        data = {"name": title, "from": "User", "inherits": name, "is_custom_defined": "0",
                "version": eng._detect_bambu_preset_version(),
                KINDS[folder.name]: [title] if folder.name == "filament" else title}
    result = dict(key=key, data=data, fields=fields, revision=digest.hexdigest(), factory=factory)
    return result, folder, path, raw, meta


def read(key):
    return _snapshot(key)[0]


def _atomic(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(content)
            out.close()
            os.replace(temp, path)
        finally:
            out.close()
            temp.unlink(missing_ok=True)


def _metadata(meta, folder, base_id):
    text = (meta or b"").decode("utf-8-sig")
    old = dict(re.findall(r"^([\w]+)[ \t]*=[ \t]*(.*)$", text, re.M))
    uid = folder.parent.name if folder.parent.name.isdigit() else ""
    stamp = max(int(time.time()), int(old.get("updated_time", "0").strip() or "0") + 1)
    updates = {"sync_info": "update" if old.get("setting_id", "").strip() else "create",
               "updated_time": str(stamp)}
    for k, v in {"user_id": uid, "base_id": base_id, "setting_id": ""}.items():
        if k not in old:
            updates[k] = v
    for k, v in updates.items():
        line = f"{k} = {v}"
        if k in old:
            text = re.sub(rf"^{k}[ \t]*=.*$", lambda _: line, text, flags=re.M)
        else:
            text = text.rstrip("\r\n") + ("\n" if text else "") + line + "\n"
    return text.encode()


def _same_shape(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_same_shape(x, y) for x, y in zip(a, b))
    return not isinstance(b, str) or "\0" not in b


def save(key, revision, changes):
    with _lock:
        if eng.is_bambu_studio_running():
            raise HTTPException(409, "studio_open")
        doc, folder, path, raw, meta = _snapshot(key)
        if revision != doc["revision"]:
            raise HTTPException(409, "profile_changed")
        data = doc["data"]
        for k, v in changes.items():
            if k not in doc["fields"] or not _same_shape(doc["fields"][k], v):
                raise HTTPException(422, "Invalid profile field")
            data[k] = v
        content = json.dumps(data, ensure_ascii=False, indent=4, allow_nan=False).encode()
        if not changes or len(content) > MAX_SIZE:
            raise HTTPException(422, "Invalid preset size or empty patch")
        base_id = ""
        if doc["factory"]:
            base_id = _json(raw).get("setting_id", "")
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (eng._sanitize_profile_filename(data["name"]) + ".json")
            if path.exists() or path.is_symlink() or path.with_suffix(".info").exists() or path.with_suffix(".info").is_symlink():
                raise HTTPException(409, "profile_changed")
        info = path.with_suffix(".info")
        new_info = _metadata(meta, folder, base_id)
        backup = None
        if not doc["factory"]:
            backup = path.with_name(path.name + f".{time.time_ns()}.bak")
            with backup.open("xb") as out:
                out.write(raw)
            if meta is not None:
                with backup.with_suffix(".info.bak").open("xb") as out:
                    out.write(meta)
            if _read(path) != raw or (info.exists() and _read(info) != meta) or (meta is not None and not info.exists()):
                raise HTTPException(409, "profile_changed")
        _atomic(path, content)
        try:
            _atomic(info, new_info)
        except OSError:
            if doc["factory"]:
                path.unlink()
            else:
                _atomic(path, raw)
            raise
        return dict(saved=path.name, backup=backup.name if backup else None)
