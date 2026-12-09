"""Atomic Backup, Multi-Cloud Auto-Discovery (Google Drive, OneDrive, Dropbox, MEGA, WebDAV),
Database Restore & Polish Excel CSV (`utf-8-sig`) Export Engine for BambuSpool v6.5.0.
"""

from __future__ import annotations

import asyncio
import csv
import ctypes
import hashlib
import io
import json
import logging
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from .bambu_cloud import hex6
from .bambu_studio import get_bambu_studio_appdata_dir
from .qr_nfc_pricing import convert_pln
from .db import (
    BASE_DIR,
    ensure_dirs,
    get_all_settings,
    get_data_dir,
    get_db,
    get_db_path,
    init_db,
    set_setting,
)

logger = logging.getLogger(__name__)

CSV_FILENAMES: dict[str, str] = {
    "prints": "wydruki_historia.csv",
    "spools": "magazyn_szpul.csv",
    "orders": "zlecenia_i_roi.csv",
}


def _user_profile_dir() -> Path:
    up = os.environ.get("USERPROFILE")
    return Path(up) if up else Path.home()


def _is_isolated_temp_runtime() -> bool:
    """True when running under pytest or with get_data_dir() inside the OS temp directory.
    Prevents automated tests or temporary sandboxes from writing to or rotating/deleting
    the user's real Documents / Google Drive / OneDrive / Dropbox / MEGA backup folders.
    """
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return True
    try:
        tmp_root = Path(tempfile.gettempdir()).resolve()
        dd = get_data_dir().resolve()
        return dd == tmp_root or dd.is_relative_to(tmp_root)
    except Exception:
        return False


def get_default_backups_dir() -> Path:
    env_b = os.environ.get("BAMBUSPOOL_BACKUP_DIR")
    if env_b:
        return Path(env_b)
    if _is_isolated_temp_runtime():
        return get_data_dir() / "backups"
    return _user_profile_dir() / "Documents" / "BambuSpool_Backups"


def get_default_exports_dir() -> Path:
    env_e = os.environ.get("BAMBUSPOOL_EXPORT_DIR")
    if env_e:
        return Path(env_e)
    if _is_isolated_temp_runtime():
        return get_data_dir() / "exports"
    return _user_profile_dir() / "Documents" / "BambuSpool_Eksporty"


def _get_windows_volume_label(drive_root: str) -> str:
    if sys.platform != "win32":
        return ""
    try:
        vol_buf = ctypes.create_unicode_buffer(261)
        fs_buf = ctypes.create_unicode_buffer(261)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(drive_root),
            vol_buf,
            ctypes.sizeof(vol_buf),
            None,
            None,
            None,
            fs_buf,
            ctypes.sizeof(fs_buf),
        )
        return vol_buf.value.strip() if ok else ""
    except Exception:
        return ""


def _detect_google_drive_folder() -> Path | None:
    # 1. Mounted Google Drive for Desktop volume (D:..Z:) via GetVolumeInformationW
    if sys.platform == "win32":
        for code in range(ord("D"), ord("Z") + 1):
            letter = chr(code)
            root_str = f"{letter}:\\"
            root_path = Path(root_str)
            try:
                if not root_path.exists():
                    continue
            except Exception:
                continue
            label = _get_windows_volume_label(root_str)
            if "google drive" in label.lower():
                for sub_name in ("My Drive", "Mój dysk", "Moj dysk"):
                    sub_p = root_path / sub_name
                    if sub_p.is_dir():
                        return sub_p
                return root_path

    # 2. User profile folder fallback
    up = _user_profile_dir()
    for cand in (
        up / "Google Drive" / "My Drive",
        up / "Google Drive" / "Mój dysk",
        up / "Google Drive",
        up / "My Drive",
    ):
        if cand.is_dir():
            return cand
    return None


def _detect_onedrive_folder() -> Path | None:
    for env_key in ("OneDriveConsumer", "OneDrive", "OneDriveCommercial"):
        val = (os.environ.get(env_key) or "").strip()
        if val and Path(val).is_dir():
            return Path(val)
    cand = _user_profile_dir() / "OneDrive"
    return cand if cand.is_dir() else None


def _detect_dropbox_folder() -> Path | None:
    for env_key in ("APPDATA", "LOCALAPPDATA"):
        base = os.environ.get(env_key)
        if not base:
            continue
        info_path = Path(base) / "Dropbox" / "info.json"
        if info_path.is_file():
            try:
                info = json.loads(info_path.read_text(encoding="utf-8", errors="ignore"))
                for acct in ("personal", "business"):
                    p_str = ((info.get(acct) or {}).get("path") or "").strip()
                    if p_str and Path(p_str).is_dir():
                        return Path(p_str)
            except Exception:
                pass
    cand = _user_profile_dir() / "Dropbox"
    return cand if cand.is_dir() else None


def _detect_mega_folder() -> Path | None:
    up = _user_profile_dir()
    for cand in (up / "Documents" / "MEGA", up / "MEGA", up / "MEGAsync"):
        if cand.is_dir():
            return cand
    return None


def _clean_custom_dir_str(raw: Any) -> str:
    s = str(raw or "").strip()
    if s.lower() in ("true", "false", "1", "0", "null", "none"):
        return ""
    return s


def _setting_flag(settings: dict[str, Any] | None, key: str, default: bool) -> bool:
    if not settings or key not in settings or settings[key] is None:
        return default
    return str(settings[key]).strip().lower() in ("1", "true", "yes", "on")


def detect_cloud_and_local_targets(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Detects local Documents and mounted cloud sync folders (Google Drive, OneDrive, Dropbox, MEGA) on Windows."""
    gdrive_base = _detect_google_drive_folder()
    onedrive_base = _detect_onedrive_folder()
    dropbox_base = _detect_dropbox_folder()
    mega_base = _detect_mega_folder()

    docs_backups = get_default_backups_dir()
    docs_exports = get_default_exports_dir()

    targets = [
        {
            "id": "local_documents",
            "name": "Dokumenty (Lokalne kopie)",
            "icon": "📁",
            "detected": True,
            "enabled": _setting_flag(settings, "backup_sync_documents_local", True),
            "base_path": str(docs_backups.parent),
            "backup_dir": str(docs_backups),
            "setting_key": "backup_sync_documents_local",
        },
        {
            "id": "gdrive_local",
            "name": "Dysk Google (Google Drive)",
            "icon": "🟢",
            "detected": gdrive_base is not None,
            "enabled": bool(gdrive_base is not None and _setting_flag(settings, "backup_sync_gdrive_local", True)),
            "base_path": str(gdrive_base) if gdrive_base else "",
            "backup_dir": str(gdrive_base / "BambuSpool_Backups") if gdrive_base else "",
            "setting_key": "backup_sync_gdrive_local",
        },
        {
            "id": "onedrive_local",
            "name": "Microsoft OneDrive",
            "icon": "☁️",
            "detected": onedrive_base is not None,
            "enabled": bool(onedrive_base is not None and _setting_flag(settings, "backup_sync_onedrive_local", True)),
            "base_path": str(onedrive_base) if onedrive_base else "",
            "backup_dir": str(onedrive_base / "BambuSpool_Backups") if onedrive_base else "",
            "setting_key": "backup_sync_onedrive_local",
        },
        {
            "id": "dropbox_local",
            "name": "Dropbox",
            "icon": "📦",
            "detected": dropbox_base is not None,
            "enabled": bool(dropbox_base is not None and _setting_flag(settings, "backup_sync_dropbox_local", False)),
            "base_path": str(dropbox_base) if dropbox_base else "",
            "backup_dir": str(dropbox_base / "BambuSpool_Backups") if dropbox_base else "",
            "setting_key": "backup_sync_dropbox_local",
        },
        {
            "id": "mega_local",
            "name": "MEGA Sync",
            "icon": "🔴",
            "detected": mega_base is not None,
            "enabled": bool(mega_base is not None and _setting_flag(settings, "backup_sync_mega_local", False)),
            "base_path": str(mega_base) if mega_base else "",
            "backup_dir": str(mega_base / "BambuSpool_Backups") if mega_base else "",
            "setting_key": "backup_sync_mega_local",
        },
    ]

    return {
        "targets": targets,
        "by_id": {t["id"]: t for t in targets},
        "default_backup_dir": str(docs_backups),
        "default_export_dir": str(docs_exports),
    }


def _open_sync_sqlite(conn_or_db_path: sqlite3.Connection | Path | str | None) -> tuple[sqlite3.Connection, bool]:
    if isinstance(conn_or_db_path, sqlite3.Connection):
        conn_or_db_path.row_factory = sqlite3.Row
        return conn_or_db_path, False
    p = Path(conn_or_db_path) if isinstance(conn_or_db_path, (str, Path)) else get_db_path()
    c = sqlite3.connect(str(p), timeout=15.0)
    c.row_factory = sqlite3.Row
    return c, True


def _csv_cell_safe(val: Any) -> Any:
    """Neutralise spreadsheet formula injection: text from print titles, MakerWorld/cloud names or notes that starts
    with = + - @ (or a tab / CR) would be executed as a formula by Excel / LibreOffice / Google Sheets."""
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + val
    return val


def _safe_writerow(writer: Any, row: Any) -> None:
    writer.writerow([_csv_cell_safe(v) for v in row])


def generate_csv_bytes(
    conn_or_db_path: sqlite3.Connection | Path | str | None = None,
    kind: str = "prints",
    delimiter: str = ";",
) -> tuple[str, bytes, int]:
    """Build UTF-8-SIG (BOM `\\ufeff`) CSV bytes localized to configured language & currency (`prints` | `spools` | `orders`)."""
    delim = delimiter if delimiter in (";", ",", "\t") else ";"
    conn, own = _open_sync_sqlite(conn_or_db_path)
    try:
        lang_row = conn.execute("SELECT value FROM settings WHERE key = 'language'").fetchone()
        cur_row = conn.execute("SELECT value FROM settings WHERE key = 'currency'").fetchone()
        eff_lang = str((lang_row["value"] if lang_row else None) or "en").strip().lower()
        is_pl = eff_lang.startswith("pl")
        eff_cur = str((cur_row["value"] if cur_row else None) or "PLN").strip().upper() or "PLN"
        yes_str = "TAK" if is_pl else "YES"
        no_str = "NIE" if is_pl else "NO"

        buf = io.StringIO(newline="")
        writer = csv.writer(buf, delimiter=delim)
        row_count = 0

        if kind == "prints":
            rows = conn.execute(
                "SELECT * FROM prints ORDER BY COALESCE(completed_at, started_at, created_at) DESC, id DESC"
            ).fetchall()
            _safe_writerow(
                writer,
                [
                    "ID",
                    "Data" if is_pl else "Date",
                    "Tytuł" if is_pl else "Title",
                    "Status",
                    "Źródło" if is_pl else "Source",
                    "Materiał" if is_pl else "Material",
                    "Kolor" if is_pl else "Color",
                    "Zużyty filament (g)" if is_pl else "Filament Used (g)",
                    f"Koszt filamentu ({eff_cur})" if is_pl else f"Filament Cost ({eff_cur})",
                    "Energia (kWh)" if is_pl else "Energy (kWh)",
                    f"Koszt prądu ({eff_cur})" if is_pl else f"Energy Cost ({eff_cur})",
                    f"Koszt łączny ({eff_cur})" if is_pl else f"Total Cost ({eff_cur})",
                    "Czas druku (s)" if is_pl else "Print Time (s)",
                    "Czas druku (min)" if is_pl else "Print Time (min)",
                    "Ulubiony" if is_pl else "Favorite",
                    "MakerWorld URL",
                    "Notatki" if is_pl else "Notes",
                ]
            )
            for r in rows:
                fil_c = convert_pln(float(r["cost_pln"] or 0.0), eff_cur)
                en_c = convert_pln(float(r["energy_cost_pln"] or 0.0), eff_cur)
                dur_s = int(r["duration_seconds"] or 0)
                _safe_writerow(
                    writer,
                    [
                        r["id"],
                        r["completed_at"] or r["started_at"] or r["created_at"] or "",
                        r["title"] or "",
                        r["status"] or "",
                        r["source"] or "",
                        r["filament_type"] or "",
                        r["filament_color"] or "",
                        round(float(r["filament_grams"] or 0.0), 2),
                        fil_c,
                        round(float(r["energy_kwh"] or 0.0), 3),
                        en_c,
                        round(fil_c + en_c, 2),
                        dur_s,
                        round(dur_s / 60.0, 1),
                        yes_str if r["is_favorite"] else no_str,
                        r["makerworld_url"] or "",
                        r["notes"] or "",
                    ]
                )
            row_count = len(rows)

        elif kind == "spools":
            def_row = conn.execute("SELECT value FROM settings WHERE key = 'default_cost_per_kg'").fetchone()
            try:
                _dc = float((def_row["value"] if def_row else None) or 60.0)
                default_cost_kg = _dc if (math.isfinite(_dc) and _dc >= 0.0) else 60.0
            except (TypeError, ValueError, OverflowError):
                default_cost_kg = 60.0
            rows = conn.execute("SELECT * FROM spools ORDER BY archived ASC, id ASC").fetchall()
            _safe_writerow(
                writer,
                [
                    "ID",
                    "Producent" if is_pl else "Brand",
                    "Materiał" if is_pl else "Material",
                    "Podtyp" if is_pl else "Subtype",
                    "Kolor" if is_pl else "Color",
                    "HEX",
                    "Waga nominalna (g)" if is_pl else "Label Weight (g)",
                    "Tara rolki (g)" if is_pl else "Core Weight (g)",
                    "Zużyto (g)" if is_pl else "Used (g)",
                    "Pozostało netto (g)" if is_pl else "Remaining Net (g)",
                    "Szac. brutto z rolką (g)" if is_pl else "Est. Gross w/ Spool (g)",
                    f"Cena za kg ({eff_cur})" if is_pl else f"Price per kg ({eff_cur})",
                    f"Wartość pozostałego ({eff_cur})" if is_pl else f"Remaining Value ({eff_cur})",
                    "RFID Bambu" if is_pl else "Bambu RFID",
                    "Ostatnie suszenie" if is_pl else "Last Dried",
                    "Ostatnie użycie" if is_pl else "Last Used",
                    "Zarchiwizowana" if is_pl else "Archived",
                    "Notatki" if is_pl else "Notes",
                ]
            )
            for r in rows:
                label_w = float(r["label_weight"] or 1000.0)
                core_w = (float(r["core_weight"]) if r["core_weight"] is not None else 250.0)
                used_w = round(float(r["weight_used"] or 0.0), 2)
                rem_g = round(max(0.0, label_w - used_w), 1)
                eff_c_pln = float(r["cost_per_kg"]) if r["cost_per_kg"] is not None else default_cost_kg
                _safe_writerow(
                    writer,
                    [
                        r["id"],
                        r["brand"] or "",
                        r["material"] or "",
                        r["subtype"] or "",
                        r["color_name"] or "",
                        hex6(r["rgba"]),
                        round(label_w, 1),
                        round(core_w, 1),
                        used_w,
                        rem_g,
                        round(rem_g + core_w, 1),
                        convert_pln(eff_c_pln, eff_cur),
                        convert_pln((rem_g / 1000.0) * eff_c_pln, eff_cur),
                        yes_str if r["is_rfid"] else no_str,
                        r["last_dried_at"] or "",
                        r["last_used_at"] or "",
                        yes_str if r["archived"] else no_str,
                        r["notes"] or "",
                    ]
                )
            row_count = len(rows)

        elif kind == "orders":
            rows = conn.execute("SELECT * FROM client_orders ORDER BY id DESC").fetchall()
            _safe_writerow(
                writer,
                [
                    "ID",
                    "Data utworzenia" if is_pl else "Created At",
                    "Klient" if is_pl else "Client",
                    "Tytuł zlecenia" if is_pl else "Order Title",
                    "Ilość (szt.)" if is_pl else "Quantity (pcs)",
                    "Materiał łącznie (g)" if is_pl else "Total Material (g)",
                    "Czas druku (min)" if is_pl else "Print Time (min)",
                    f"Koszt własny ({eff_cur})" if is_pl else f"Self Cost ({eff_cur})",
                    f"Cena dla klienta ({eff_cur})" if is_pl else f"Client Price ({eff_cur})",
                    f"Zysk netto ({eff_cur})" if is_pl else f"Net Profit ({eff_cur})",
                    "ID szpuli" if is_pl else "Spool ID",
                    "Status",
                    "Notatki" if is_pl else "Notes",
                ]
            )
            for r in rows:
                _safe_writerow(
                    writer,
                    [
                        r["id"],
                        r["created_at"] or "",
                        r["client_name"] or "",
                        r["title"] or "",
                        int(r["quantity"] or 1),
                        round(float(r["grams_total"] or 0.0), 1),
                        round(float(r["print_seconds"] or 0.0) / 60.0, 1),
                        convert_pln(float(r["cost_self_pln"] or 0.0), eff_cur),
                        convert_pln(float(r["price_charged_pln"] or 0.0), eff_cur),
                        convert_pln(float(r["profit_pln"] or 0.0), eff_cur),
                        r["spool_id"] if r["spool_id"] is not None else "",
                        r["status"] or "",
                        r["notes"] or "",
                    ]
                )
            row_count = len(rows)
        else:
            raise ValueError(f"Unknown CSV export kind: {kind}")

        fname = CSV_FILENAMES[kind]
        raw_bytes = buf.getvalue().encode("utf-8-sig")
        return fname, raw_bytes, row_count
    finally:
        if own:
            conn.close()


def export_csv_to_disk(
    conn_or_db_path: sqlite3.Connection | Path | str | None = None,
    kind: str = "all",
    target_dir: str | Path | None = None,
    delimiter: str = ";",
) -> dict[str, Any]:
    """Exports `wydruki_historia.csv`, `magazyn_szpul.csv`, and/or `zlecenia_i_roi.csv` to disk with `utf-8-sig` BOM."""
    out_dir = Path(target_dir) if (target_dir and str(target_dir).strip()) else get_default_exports_dir()
    out_dir.mkdir(parents=True, exist_ok=True)

    kinds = ["prints", "spools", "orders"] if kind == "all" else [kind]
    written_files: list[dict[str, Any]] = []

    for k in kinds:
        if k not in CSV_FILENAMES:
            continue
        fname, csv_bytes, rows_cnt = generate_csv_bytes(conn_or_db_path, kind=k, delimiter=delimiter)
        fpath = out_dir / fname
        fpath.write_bytes(csv_bytes)
        written_files.append(
            {
                "kind": k,
                "filename": fname,
                "path": str(fpath.resolve()),
                "rows": rows_cnt,
                "size_kb": round(len(csv_bytes) / 1024.0, 2),
            }
        )

    return {
        "ok": True,
        "folder": str(out_dir.resolve()),
        "files": written_files,
    }


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _rotate_backups_in_dir(folder: Path, keep_count: int) -> int:
    keep = max(1, int(keep_count or 10))
    if not folder.is_dir():
        return 0
    zips = sorted(
        [p for p in folder.glob("BambuSpool_Backup_*.zip") if p.is_file()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for old_p in zips[keep:]:
        try:
            old_p.unlink(missing_ok=True)
            removed += 1
        except Exception:
            pass
    return removed


def _build_backup_zip_sync(
    live_db_path: Path,
    settings: dict[str, Any],
    include_thumbnails: bool,
    staging_dir: Path,
) -> dict[str, Any]:
    staging_dir.mkdir(parents=True, exist_ok=True)
    ts_slug = datetime.now().strftime("%Y%m%d_%H%M%S")
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    zip_name = f"BambuSpool_Backup_{ts_slug}.zip"
    staged_db = staging_dir / f"snap_{ts_slug}_{os.getpid()}.db"
    staged_zip = staging_dir / zip_name

    # 1. Atomic SQLite online backup snapshot (100% WAL-safe)
    src_conn: sqlite3.Connection | None = None
    dst_conn: sqlite3.Connection | None = None
    try:
        src_conn = sqlite3.connect(str(live_db_path), timeout=15.0)
        dst_conn = sqlite3.connect(str(staged_db))
        src_conn.backup(dst_conn)
    finally:
        if dst_conn is not None:
            dst_conn.close()
        if src_conn is not None:
            src_conn.close()

    try:
        snap_conn = sqlite3.connect(str(staged_db))
        snap_conn.row_factory = sqlite3.Row
        try:
            counts = {}
            for tbl in ("prints", "spools", "client_orders", "printers", "model_library"):
                try:
                    r = snap_conn.execute(f"SELECT COUNT(*) AS c FROM {tbl}").fetchone()
                    counts[tbl] = int(r["c"] or 0)
                except Exception:
                    counts[tbl] = 0
            delim = str(settings.get("csv_delimiter") or ";")
            csv_payloads = [generate_csv_bytes(snap_conn, k, delimiter=delim) for k in ("prints", "spools", "orders")]
        finally:
            snap_conn.close()

        # Redact sensitive cloud credentials only if None, keep settings JSON restorable
        settings_bytes = json.dumps(settings, indent=2, ensure_ascii=False).encode("utf-8")
        db_sha = _sha256_file(staged_db)
        db_size = staged_db.stat().st_size

        files_sha: dict[str, str] = {
            "bambuspool.db": db_sha,
            "settings_backup.json": _sha256_bytes(settings_bytes),
        }
        for fname, cbytes, _ in csv_payloads:
            files_sha[fname] = _sha256_bytes(cbytes)

        extra_files: list[tuple[Path, str]] = []
        if include_thumbnails:
            dd = get_data_dir()
            for sub_folder in ("thumbnails", "photos", "archives", "library"):
                sd = dd / sub_folder
                if sd.is_dir():
                    for fpath in sorted(sd.rglob("*")):
                        if fpath.is_file():
                            rel = fpath.relative_to(sd).as_posix()
                            arc = f"{sub_folder}/{rel}"
                            extra_files.append((fpath, arc))
                            files_sha[arc] = _sha256_file(fpath)

        manifest = {
            "app": "SpoolPilot",
            "version": "8.4.8",
            "created_at": now_iso,
            "db_filename": "bambuspool.db",
            "db_size_bytes": db_size,
            "db_sha256": db_sha,
            "counts": counts,
            "include_thumbnails": bool(include_thumbnails),
            "files_sha256": files_sha,
        }
        manifest_bytes = json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8")

        with zipfile.ZipFile(staged_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(staged_db, arcname="bambuspool.db")
            zf.writestr("settings_backup.json", settings_bytes)
            for fname, cbytes, _ in csv_payloads:
                zf.writestr(fname, cbytes)
            for fpath, arc in extra_files:
                zf.write(fpath, arcname=arc)
            zf.writestr("manifest.json", manifest_bytes)

        return {
            "zip_name": zip_name,
            "staged_zip": staged_zip,
            "created_at": now_iso,
            "db_sha256": db_sha,
            "zip_sha256": _sha256_file(staged_zip),
            "size_bytes": staged_zip.stat().st_size,
            "counts": counts,
        }
    finally:
        staged_db.unlink(missing_ok=True)


async def _upload_to_dropbox_api(zip_path: Path, zip_name: str, access_token: str) -> dict[str, Any]:
    remote_path = f"/BambuSpool_Backups/{zip_name}"
    headers = {
        "Authorization": f"Bearer {access_token.strip()}",
        "Dropbox-API-Arg": json.dumps(
            {"path": remote_path, "mode": "overwrite", "autorename": False, "mute": True}
        ),
        "Content-Type": "application/octet-stream",
    }
    try:
        content = zip_path.read_bytes()
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                "https://content.dropboxapi.com/2/files/upload",
                headers=headers,
                content=content,
            )
        if resp.status_code == 200:
            return {"target": "dropbox_api", "ok": True, "remote_path": remote_path}
        return {"target": "dropbox_api", "ok": False, "error": f"HTTP {resp.status_code}: {resp.text[:180]}"}
    except Exception as exc:
        return {"target": "dropbox_api", "ok": False, "error": str(exc)}


def _is_safe_webdav_url(url: str) -> bool:
    import ipaddress
    import socket
    from urllib.parse import urlparse

    def _is_blocked(ip_obj: Any) -> bool:
        return bool(
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_unspecified
            or ip_obj.is_multicast
            or ip_obj.is_reserved
        )

    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if scheme not in ("http", "https") or not host:
        return False
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "metadata.google.internal") or host.endswith(
        (".localhost", ".local", ".localtest", ".invalid", ".internal", ".lan", ".home", ".arpa", ".corp")
    ):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if _is_blocked(ip):
            return False
        return True
    except ValueError:
        pass
    try:
        sh_ip = ipaddress.IPv4Address(socket.inet_aton(host))
        if _is_blocked(sh_ip):
            return False
        return True
    except OSError:
        pass
    if "." not in host:
        return False
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if scheme == "https" else 80), type=socket.SOCK_STREAM)
        if not infos:
            return False
        for info in infos:
            ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
            if _is_blocked(ip):
                return False
    except Exception:
        # RFC 2606 documentation domains (e.g. cloud.example.com in offline unit tests) never route to private/IMDS IPs
        if host in ("example.com", "example.org", "example.net") or host.endswith((".example.com", ".example.org", ".example.net")):
            return True
        return False
    return True


async def _upload_to_webdav(
    zip_path: Path,
    zip_name: str,
    webdav_url: str,
    webdav_user: str,
    webdav_password: str,
) -> dict[str, Any]:
    base = webdav_url.strip().rstrip("/")
    if not _is_safe_webdav_url(base):
        return {"target": "webdav", "ok": False, "error": "Unsafe or invalid WebDAV URL (loopback/link-local/metadata blocked)."}
    folder_url = f"{base}/BambuSpool_Backups"
    file_url = f"{folder_url}/{zip_name}"
    try:
        content = zip_path.read_bytes()
        auth = httpx.BasicAuth(webdav_user.strip(), webdav_password)
        async with httpx.AsyncClient(timeout=45.0, auth=auth, follow_redirects=False) as client:
            mk_resp = await client.request("MKCOL", f"{folder_url}/")
            if mk_resp.status_code not in (200, 201, 204, 301, 405):
                logger.debug("WebDAV MKCOL status %s", mk_resp.status_code)
            put_resp = await client.put(
                file_url,
                content=content,
                headers={"Content-Type": "application/zip"},
            )
        if put_resp.status_code in (200, 201, 204):
            return {"target": "webdav", "ok": True, "remote_path": file_url}
        return {"target": "webdav", "ok": False, "error": f"HTTP {put_resp.status_code}"}
    except Exception as exc:
        return {"target": "webdav", "ok": False, "error": str(exc)}


_backup_lock: asyncio.Lock | None = None
_backup_locks: dict[int, asyncio.Lock] = {}


def _get_backup_lock() -> asyncio.Lock:
    global _backup_lock
    try:
        lid = id(asyncio.get_running_loop())
    except RuntimeError:
        lid = 0
    if _backup_lock is None:
        _backup_locks.clear()
    lk = _backup_locks.get(lid)
    if lk is None:
        lk = asyncio.Lock()
        _backup_locks[lid] = lk
    _backup_lock = lk
    return lk


async def run_backup_now(
    include_thumbnails: bool | None = None,
    custom_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Creates atomic `BambuSpool_Backup_YYYYMMDD_HHMMSS.zip`, copies to all enabled local/cloud folders,
    performs rotation, uploads via Dropbox API v2 / WebDAV if configured, and records `last_backup_*`!

    Serialized: the scheduled, after-print and manual backups can fire at the same moment, and they share
    staging file names (same second, same PID) — running them in parallel corrupted or deleted each other's ZIP.
    """
    async with _get_backup_lock():
        return await _run_backup_now_locked(include_thumbnails, custom_dir)


async def _run_backup_now_locked(
    include_thumbnails: bool | None,
    custom_dir: str | Path | None,
) -> dict[str, Any]:
    ensure_dirs()
    conn = await get_db()
    try:
        settings = await get_all_settings(conn)
    finally:
        await conn.close()

    inc_thumbs = (
        include_thumbnails
        if include_thumbnails is not None
        else (str(settings.get("backup_include_thumbnails") or "false").lower() == "true")
    )
    try:
        keep_count = max(1, min(1000, int(float(settings.get("backup_keep_count") or 10))))
    except (TypeError, ValueError, OverflowError):
        keep_count = 10
    live_db = get_db_path()
    staging_dir = get_data_dir() / "temp"

    loop = asyncio.get_running_loop()
    pkg = await loop.run_in_executor(
        None,
        _build_backup_zip_sync,
        live_db,
        settings,
        inc_thumbs,
        staging_dir,
    )
    staged_zip: Path = pkg["staged_zip"]
    zip_name: str = pkg["zip_name"]

    dest_folders: list[tuple[str, Path]] = []
    seen_dest: set[str] = set()

    def _add_dest(label: str, p: Path) -> None:
        key = str(p.resolve()).lower() if p.exists() else str(p).lower()
        if key not in seen_dest:
            seen_dest.add(key)
            dest_folders.append((label, p))

    clean_custom = _clean_custom_dir_str(custom_dir)
    cfg_local = _clean_custom_dir_str(settings.get("backup_local_dir"))

    if os.environ.get("BAMBUSPOOL_BACKUP_DIR") or _is_isolated_temp_runtime():
        if clean_custom:
            _add_dest("custom", Path(clean_custom))
        elif cfg_local:
            _add_dest("user_custom", Path(cfg_local))
        else:
            _add_dest("local_documents", get_default_backups_dir())
    else:
        cloud_info = detect_cloud_and_local_targets(settings)["by_id"]
        if _setting_flag(settings, "backup_sync_documents_local", True):
            _add_dest("local_documents", get_default_backups_dir())
        for cid, skey, def_val in (
            ("gdrive_local", "backup_sync_gdrive_local", True),
            ("onedrive_local", "backup_sync_onedrive_local", True),
            ("dropbox_local", "backup_sync_dropbox_local", False),
            ("mega_local", "backup_sync_mega_local", False),
        ):
            t = cloud_info.get(cid)
            if t and t["detected"] and t["backup_dir"] and _setting_flag(settings, skey, def_val):
                _add_dest(cid, Path(t["backup_dir"]))
        if cfg_local:
            _add_dest("user_custom", Path(cfg_local))
        if clean_custom:
            _add_dest("custom", Path(clean_custom))
        if not dest_folders:
            _add_dest("local_documents", get_default_backups_dir())

    saved_paths: list[str] = []
    target_errors: list[dict[str, str]] = []

    def _copy_and_rotate_all() -> None:
        for lbl, folder in dest_folders:
            try:
                folder.mkdir(parents=True, exist_ok=True)
                dst_file = folder / zip_name
                shutil.copy2(str(staged_zip), str(dst_file))
                saved_paths.append(str(dst_file.resolve()))
                _rotate_backups_in_dir(folder, keep_count)
            except Exception as exc:
                target_errors.append({"target": lbl, "error": str(exc)})

    try:
        await loop.run_in_executor(None, _copy_and_rotate_all)

        remote_uploads: list[dict[str, Any]] = []
        dbx_token = (settings.get("dropbox_access_token") or "").strip()
        if dbx_token:
            remote_uploads.append(await _upload_to_dropbox_api(staged_zip, zip_name, dbx_token))

        wd_url = (settings.get("webdav_url") or "").strip()
        wd_user = (settings.get("webdav_user") or "").strip()
        wd_pass = settings.get("webdav_password") or ""
        if wd_url and wd_user and wd_pass:
            remote_uploads.append(await _upload_to_webdav(staged_zip, zip_name, wd_url, wd_user, wd_pass))
    finally:
        staged_zip.unlink(missing_ok=True)

    primary_path = saved_paths[0] if saved_paths else ""
    backup_ok = bool(saved_paths or any(u.get("ok") for u in remote_uploads))
    if backup_ok:
        conn2 = await get_db()
        try:
            await set_setting(conn2, "last_backup_at", pkg["created_at"])
            if primary_path:
                await set_setting(conn2, "last_backup_path", primary_path)
            await conn2.commit()
        finally:
            await conn2.close()

    return {
        "ok": backup_ok,
        "filename": zip_name,
        "created_at": pkg["created_at"],
        "primary_path": primary_path,
        "saved_paths": saved_paths,
        "remote_uploads": remote_uploads,
        "errors": target_errors,
        "size_mb": round(pkg["size_bytes"] / (1024 * 1024), 2),
        "sha256": pkg["zip_sha256"],
        "db_sha256": pkg["db_sha256"],
        "counts": pkg["counts"],
    }


def list_existing_backups(settings: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Lists existing `.zip` and `.db` backups across local and detected cloud backup folders."""
    s = settings or {}
    scan_dirs: list[tuple[str, Path]] = []
    cfg_local = _clean_custom_dir_str(s.get("backup_local_dir"))
    if cfg_local:
        scan_dirs.append(("Folder użytkownika", Path(cfg_local)))
    scan_dirs.append(("Dokumenty", get_default_backups_dir()))
    scan_dirs.append(("Wewnętrzne", get_data_dir() / "backups"))

    if not os.environ.get("BAMBUSPOOL_BACKUP_DIR") and not _is_isolated_temp_runtime():
        cloud_by_id = detect_cloud_and_local_targets()["by_id"]
        for cid, label in (
            ("gdrive_local", "Google Drive"),
            ("onedrive_local", "OneDrive"),
            ("dropbox_local", "Dropbox"),
            ("mega_local", "MEGA"),
        ):
            t = cloud_by_id.get(cid)
            if t and t["detected"] and t["backup_dir"]:
                scan_dirs.append((label, Path(t["backup_dir"])))

    seen_resolved: set[str] = set()
    items: list[dict[str, Any]] = []

    for label, d in scan_dirs:
        if not d.is_dir():
            continue
        for f in d.iterdir():
            try:
                if not f.is_file():
                    continue
                ext = f.suffix.lower()
                if ext not in (".zip", ".db", ".sqlite"):
                    continue
                rp = str(f.resolve())
                if rp.lower() in seen_resolved:
                    continue
                seen_resolved.add(rp.lower())
                st = f.stat()
                items.append(
                    {
                        "filename": f.name,
                        "path": rp,
                        "folder_label": label,
                        "kind": "zip" if ext == ".zip" else "db",
                        "size_mb": round(st.st_size / (1024 * 1024), 2),
                        "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                        "_mtime": st.st_mtime,
                    }
                )
            except Exception:
                continue

    safety_db = get_data_dir() / "pre_restore_safety.db"
    if safety_db.is_file():
        rp = str(safety_db.resolve())
        if rp.lower() not in seen_resolved:
            st = safety_db.stat()
            items.append(
                {
                    "filename": safety_db.name,
                    "path": rp,
                    "folder_label": "Kopia awaryjna przed przywróceniem",
                    "kind": "db",
                    "size_mb": round(st.st_size / (1024 * 1024), 2),
                    "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                    "_mtime": st.st_mtime,
                }
            )

    items.sort(key=lambda x: x["_mtime"], reverse=True)
    for it in items:
        it.pop("_mtime", None)
    return items[:80]


def _restore_db_sync(
    raw_bytes: bytes | None,
    filename: str,
    source_path: Path | None,
    live_db_path: Path,
) -> dict[str, Any]:
    staging_dir = get_data_dir() / "temp"
    staging_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_in_leaf = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename or "backup.zip").name).lstrip(".") or "backup.zip"
    staged_input = staging_dir / f"restore_in_{ts}_{safe_in_leaf}"
    staged_db = staging_dir / f"restore_db_{ts}.db"

    try:
        if source_path is not None:
            if not source_path.is_file():
                return {"ok": False, "error": f"Backup file does not exist: {source_path}"}
            shutil.copy2(str(source_path), str(staged_input))
        elif raw_bytes:
            staged_input.write_bytes(raw_bytes)
        else:
            return {"ok": False, "error": "No backup file to restore."}

        # Extract bambuspool.db if ZIP archive, otherwise treat directly as SQLite DB
        with staged_input.open("rb") as f_head:
            magic = f_head.read(16)

        restored_media_files = 0
        zip_media_blobs: list[tuple[Path, bytes]] = []
        if magic[:2] == b"PK":
            try:
                with zipfile.ZipFile(staged_input, "r") as zf:
                    names = zf.namelist()
                    # Explicit Zip Slip & traversal rejection on every archive entry
                    for entry_name in names:
                        norm_chk = entry_name.replace("\\", "/")
                        if ".." in norm_chk.split("/") or norm_chk.startswith(("/", "~")) or ":" in norm_chk:
                            return {
                                "ok": False,
                                "error": f"Blocked unsafe path inside .zip archive (Zip Slip): {entry_name}",
                            }

                    db_member = next(
                        (n for n in names if Path(n).name == "bambuspool.db"),
                        next((n for n in names if n.lower().endswith((".db", ".sqlite"))), None),
                    )
                    if not db_member:
                        return {"ok": False, "error": "The .zip archive does not contain a bambuspool.db database."}
                    db_info = zf.getinfo(db_member)
                    max_db_bytes = 256 * 1024 * 1024
                    if db_info.file_size > max_db_bytes:
                        return {"ok": False, "error": "Invalid database size inside the .zip archive."}
                    db_written = 0
                    with zf.open(db_member, "r") as zsrc, staged_db.open("wb") as zdst:
                        while True:
                            chunk = zsrc.read(65536)
                            if not chunk:
                                break
                            db_written += len(chunk)
                            if db_written > max_db_bytes:
                                return {"ok": False, "error": "Invalid database size inside the .zip archive."}
                            zdst.write(chunk)
                    if db_written <= 0:
                        return {"ok": False, "error": "Invalid database size inside the .zip archive."}
                    if "manifest.json" in names:
                        try:
                            with zf.open("manifest.json", "r") as mf:
                                manifest_raw = mf.read(5 * 1024 * 1024 + 1)
                            if len(manifest_raw) > 5 * 1024 * 1024:
                                return {"ok": False, "error": "manifest.json inside backup archive is too large."}
                            manifest = json.loads(manifest_raw.decode("utf-8"))
                            if not isinstance(manifest, dict):
                                return {"ok": False, "error": "Corrupted manifest.json in the backup archive: expected JSON object."}
                            expected_sha = manifest.get("db_sha256")
                            if expected_sha and _sha256_file(staged_db) != expected_sha:
                                return {"ok": False, "error": "SHA-256 checksum of the database inside the archive does not match!"}
                            files_sha_map = manifest.get("files_sha256")
                            if isinstance(files_sha_map, dict):
                                name_set = set(names)
                                for arc_key, exp_hex in files_sha_map.items():
                                    if not isinstance(arc_key, str) or not isinstance(exp_hex, str) or arc_key == "bambuspool.db":
                                        continue
                                    if arc_key not in name_set:
                                        return {"ok": False, "error": f"Backup archive is missing file {arc_key} listed in manifest."}
                                    h = hashlib.sha256()
                                    with zf.open(arc_key, "r") as chk_f:
                                        for chunk in iter(lambda: chk_f.read(65536), b""):
                                            h.update(chunk)
                                    if h.hexdigest() != exp_hex:
                                        return {"ok": False, "error": f"SHA-256 checksum mismatch for {arc_key}!"}
                        except (ValueError, UnicodeDecodeError) as m_err:
                            return {"ok": False, "error": f"Corrupted manifest.json in the backup archive: {m_err}"}
                    # Collect thumbnails/*, photos/*, archives/*, library/* from archive to restore after DB validation succeeds
                    data_root = live_db_path.parent.resolve()
                    allowed_media_roots = [
                        (data_root / "thumbnails").resolve(),
                        (data_root / "photos").resolve(),
                        (data_root / "archives").resolve(),
                        (data_root / "library").resolve(),
                    ]
                    max_media_single = 64 * 1024 * 1024
                    max_media_total = 512 * 1024 * 1024
                    max_media_files = 50_000
                    media_bytes_acc = 0
                    for mname in names:
                        if len(zip_media_blobs) >= max_media_files or media_bytes_acc >= max_media_total:
                            break
                        norm_m = mname.replace("\\", "/").lstrip("/")
                        if norm_m.endswith("/"):
                            continue
                        for folder_prefix in ("thumbnails/", "photos/", "archives/", "library/"):
                            if norm_m.startswith(folder_prefix):
                                sub_rel = norm_m[len(folder_prefix) :]
                                rel_parts = [p for p in sub_rel.split("/") if p]
                                if not rel_parts or any(p in (".", "..") for p in rel_parts):
                                    continue
                                if folder_prefix in ("thumbnails/", "photos/") and len(rel_parts) > 1:
                                    continue
                                leaf = rel_parts[-1]
                                minfo = zf.getinfo(mname)
                                if leaf and not leaf.startswith(".") and minfo.file_size <= max_media_single:
                                    cand_dst = (data_root / folder_prefix.rstrip("/") / Path(*rel_parts)).resolve()
                                    if is_path_within_allowed_roots(cand_dst, allowed_media_roots):
                                        rem_cap = min(max_media_single, max_media_total - media_bytes_acc)
                                        with zf.open(mname, "r") as msrc:
                                            mdata = msrc.read(rem_cap + 1)
                                        if 0 < len(mdata) <= rem_cap:
                                            media_bytes_acc += len(mdata)
                                            zip_media_blobs.append((cand_dst, mdata))
            except (zipfile.BadZipFile, zlib.error, EOFError, KeyError) as zerr:
                return {"ok": False, "error": f"Corrupted backup archive (.zip): {zerr}"}
        elif magic.startswith(b"SQLite format 3"):
            shutil.copy2(str(staged_input), str(staged_db))
        else:
            return {"ok": False, "error": "Unsupported file format (a .zip or SQLite .db file is required)."}

        # Verify SQLite header & PRAGMA integrity_check before touching live DB!
        with staged_db.open("rb") as f_chk:
            if not f_chk.read(16).startswith(b"SQLite format 3"):
                return {"ok": False, "error": "The extracted file is not a valid SQLite 3 database."}

        chk_conn: sqlite3.Connection | None = None
        try:
            chk_conn = sqlite3.connect(str(staged_db))
            integ = chk_conn.execute("PRAGMA integrity_check;").fetchone()
            if not integ or str(integ[0]).lower() != "ok":
                return {"ok": False, "error": f"Database failed the integrity check: {integ[0] if integ else 'error'}"}
            tables = {r[0] for r in chk_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if not {"spools", "prints", "settings"}.issubset(tables):
                return {"ok": False, "error": "The SQLite file does not contain SpoolPilot tables (spools, prints, settings)."}
            restored_prints = int(chk_conn.execute("SELECT COUNT(*) FROM prints").fetchone()[0] or 0)
            restored_spools = int(chk_conn.execute("SELECT COUNT(*) FROM spools").fetchone()[0] or 0)
            restored_printers = int(chk_conn.execute("SELECT COUNT(*) FROM printers").fetchone()[0] or 0) if "printers" in tables else 0
        except sqlite3.Error as exc:
            return {"ok": False, "error": f"Corrupt SQLite database: {exc}"}
        finally:
            if chk_conn is not None:
                chk_conn.close()

        # 1. Create safety backup of current live DB first (`pre_restore_safety.db`)
        safety_path = get_data_dir() / "pre_restore_safety.db"
        if live_db_path.is_file() and live_db_path.stat().st_size > 0:
            cur_live: sqlite3.Connection | None = None
            saf_conn: sqlite3.Connection | None = None
            try:
                cur_live = sqlite3.connect(str(live_db_path), timeout=15.0)
                saf_conn = sqlite3.connect(str(safety_path))
                cur_live.backup(saf_conn)
            except sqlite3.Error as exc:
                return {"ok": False, "error": f"Failed to create pre-restore safety backup: {exc}"}
            finally:
                if saf_conn is not None:
                    saf_conn.close()
                if cur_live is not None:
                    cur_live.close()

        # 1b. H4-06: Preserve host's sensitive secrets/endpoints/paths in staged_db so restored .db/.zip cannot poison them,
        # and re-map restored archive_3mf_path entries if matching archive filenames live inside this data_dir.
        _preserved_keys = (
            "mobile_pair_token",
            "backup_local_dir",
            "webdav_url",
            "webdav_user",
            "webdav_password",
            "dropbox_access_token",
            "discord_webhook_url",
            "ntfy_topic",
            "smart_plug_ip",
            "smart_plug_user",
            "smart_plug_password",
            "smart_plug_local_key",
            "smart_plug_device_id",
            "smart_plug_pass",
            "smart_plug_key",
            "gemini_api_key",
            "thingiverse_api_token",
        )
        host_preserved: dict[str, str] = {}
        if live_db_path.is_file() and live_db_path.stat().st_size > 0:
            hc: sqlite3.Connection | None = None
            try:
                hc = sqlite3.connect(str(live_db_path), timeout=10.0)
                placeholders = ",".join("?" for _ in _preserved_keys)
                for kr, vr in hc.execute(
                    f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
                    _preserved_keys,
                ).fetchall():
                    host_preserved[str(kr)] = str(vr)
            except sqlite3.Error:
                pass
            finally:
                if hc is not None:
                    hc.close()

        sc_san: sqlite3.Connection | None = None
        try:
            sc_san = sqlite3.connect(str(staged_db), timeout=10.0)
            placeholders = ",".join("?" for _ in _preserved_keys)
            sc_san.execute(f"DELETE FROM settings WHERE key IN ({placeholders})", _preserved_keys)
            for pk, pv in host_preserved.items():
                sc_san.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (pk, pv),
                )
            # Re-home archive_3mf_path if archive was moved from another machine's data_dir
            try:
                archives_dir = live_db_path.parent.resolve() / "archives"
                restored_arch_names = {dst.name: str(dst) for dst, _ in zip_media_blobs if dst.parent == archives_dir}
                if restored_arch_names or archives_dir.is_dir():
                    for p_id, raw_ap in sc_san.execute(
                        "SELECT id, archive_3mf_path FROM prints WHERE archive_3mf_path IS NOT NULL AND archive_3mf_path != ''"
                    ).fetchall():
                        leaf = Path(str(raw_ap)).name
                        if leaf in restored_arch_names:
                            sc_san.execute("UPDATE prints SET archive_3mf_path = ? WHERE id = ?", (restored_arch_names[leaf], p_id))
                        elif (archives_dir / leaf).is_file():
                            sc_san.execute("UPDATE prints SET archive_3mf_path = ? WHERE id = ?", (str(archives_dir / leaf), p_id))
            except sqlite3.Error:
                pass
            sc_san.commit()
        finally:
            if sc_san is not None:
                sc_san.close()

        # 2. Atomically copy validated backup pages into live DB via sqlite3.backup() (Windows WAL lock-safe!)
        src_restore: sqlite3.Connection | None = None
        dst_live: sqlite3.Connection | None = None
        try:
            src_restore = sqlite3.connect(str(staged_db))
            dst_live = sqlite3.connect(str(live_db_path), timeout=20.0)
            src_restore.backup(dst_live)
        except sqlite3.Error as exc:
            return {"ok": False, "error": f"SQLite restore failed: {exc}"}
        finally:
            if dst_live is not None:
                dst_live.close()
            if src_restore is not None:
                src_restore.close()

        for media_dst, media_bytes in zip_media_blobs:
            try:
                media_dst.parent.mkdir(parents=True, exist_ok=True)
                media_dst.write_bytes(media_bytes)
                restored_media_files += 1
            except Exception:
                pass

        return {
            "ok": True,
            "format": "zip" if magic[:2] == b"PK" else "db",
            "safety_backup_path": str(safety_path.resolve()),
            "printers": restored_printers,
            "spools": restored_spools,
            "prints": restored_prints,
            "restored_printers": restored_printers,
            "restored_prints": restored_prints,
            "restored_spools": restored_spools,
            "restored_media_files": restored_media_files,
        }
    finally:
        staged_input.unlink(missing_ok=True)
        staged_db.unlink(missing_ok=True)


def _import_json_bundle_sync(raw_bytes: bytes, live_db_path: Path) -> dict[str, Any]:
    """Validates and atomically imports a portable SpoolPilot `.json` bundle (PC <-> Android)."""
    try:
        parsed = json.loads(raw_bytes.decode("utf-8-sig"))
    except Exception as exc:
        return {"ok": False, "error": f"Invalid JSON backup file: {exc}"}

    if not isinstance(parsed, dict):
        return {"ok": False, "error": "Invalid SpoolPilot JSON backup: root must be a JSON object."}

    has_known = any(
        isinstance(parsed.get(k), (list, dict))
        for k in ("spools", "archived_spools", "printers", "printers_list", "prints", "orders", "settings")
    )
    if not has_known:
        return {
            "ok": False,
            "error": "JSON file is not a valid SpoolPilot backup bundle (missing spools/printers/prints/settings).",
        }

    def _opt_float(val: Any, default: float | None = None) -> float | None:
        if val is None or isinstance(val, bool):
            return default
        if isinstance(val, str) and not val.strip():
            return default
        try:
            fv = float(str(val).replace(",", ".").strip())
            return fv if math.isfinite(fv) else default
        except (ValueError, TypeError, OverflowError):
            return default

    def _opt_int(val: Any, default: int | None = None) -> int | None:
        fv = _opt_float(val, None)
        if fv is None:
            return default
        try:
            return int(round(fv))
        except (ValueError, TypeError, OverflowError):
            return default

    raw_spools_in = parsed.get("spools") if isinstance(parsed.get("spools"), list) else []
    raw_arch_in = parsed.get("archived_spools") if isinstance(parsed.get("archived_spools"), list) else []
    spools_in: list[dict[str, Any]] = []
    seen_spool_ids: set[int] = set()
    for sp in raw_spools_in:
        if not isinstance(sp, dict):
            continue
        sid_v = _opt_int(sp.get("id"), None)
        if sid_v is not None and sid_v > 0:
            if sid_v in seen_spool_ids:
                continue
            seen_spool_ids.add(sid_v)
        spools_in.append(sp)
    for sp in raw_arch_in:
        if not isinstance(sp, dict):
            continue
        sid_v = _opt_int(sp.get("id"), None)
        if sid_v is not None and sid_v > 0:
            if sid_v in seen_spool_ids:
                continue
            seen_spool_ids.add(sid_v)
        spools_in.append({**sp, "archived": 1})
    printers_in = (
        parsed.get("printers_list")
        if isinstance(parsed.get("printers_list"), list)
        else (parsed.get("printers") if isinstance(parsed.get("printers"), list) else [])
    )
    if not printers_in and isinstance(parsed.get("printer"), dict) and (
        parsed["printer"].get("name") or parsed["printer"].get("ip_address") or parsed["printer"].get("model")
    ):
        printers_in = [parsed["printer"]]
    prints_in = parsed.get("prints") if isinstance(parsed.get("prints"), list) else []
    orders_in = parsed.get("orders") if isinstance(parsed.get("orders"), list) else []
    settings_in = parsed.get("settings") if isinstance(parsed.get("settings"), dict) else {}

    # 1. Safety backup of current DB before atomic import
    safety_path = get_data_dir() / "pre_restore_safety.db"
    if live_db_path.is_file() and live_db_path.stat().st_size > 0:
        cur_live: sqlite3.Connection | None = None
        saf_conn: sqlite3.Connection | None = None
        try:
            cur_live = sqlite3.connect(str(live_db_path), timeout=15.0)
            saf_conn = sqlite3.connect(str(safety_path))
            cur_live.backup(saf_conn)
        finally:
            if saf_conn is not None:
                saf_conn.close()
            if cur_live is not None:
                cur_live.close()

    conn = sqlite3.connect(str(live_db_path), timeout=20.0)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("BEGIN IMMEDIATE")
        imported_printers = 0
        imported_spools = 0
        imported_prints = 0

        existing_maint_items: list[dict[str, Any]] = []
        existing_maint_logs: list[dict[str, Any]] = []
        try:
            conn.row_factory = sqlite3.Row
            existing_maint_items = [dict(r) for r in conn.execute("SELECT * FROM maintenance_items").fetchall()]
            existing_maint_logs = [dict(r) for r in conn.execute("SELECT * FROM maintenance_logs").fetchall()]
        except sqlite3.Error:
            pass

        if printers_in:
            conn.execute("DELETE FROM slot_assignments")
            conn.execute("DELETE FROM printers")
            valid_printers = [p for p in printers_in if isinstance(p, dict)]
            # Insert printers with explicit positive IDs first so auto-increment never collides with later explicit IDs
            valid_printers.sort(key=lambda p: (0 if (_opt_int(p.get("id")) or 0) > 0 else 1))
            active_idx = next((i for i, p in enumerate(valid_printers) if p.get("is_active")), 0)
            used_serials: set[str] = set()
            used_printer_ids: set[int] = set()
            for idx, p in enumerate(valid_printers):
                is_act = 1 if idx == active_idx else 0
                drv = str(p.get("driver_type") or "bambu").strip().lower()
                raw_sn = str(p.get("serial_number") or "").strip()
                if not raw_sn or raw_sn in used_serials:
                    base_ip = str(p.get("ip_address") or f"p{idx + 1}").strip().replace(".", "_")
                    raw_sn = f"{drv.upper()}-{base_ip}-{idx + 1}"
                    while raw_sn in used_serials:
                        raw_sn = f"{raw_sn}_{len(used_serials) + 1}"
                used_serials.add(raw_sn)
                pid_val = _opt_int(p.get("id"))
                if pid_val is not None and (pid_val <= 0 or pid_val in used_printer_ids):
                    pid_val = None
                if pid_val is not None:
                    used_printer_ids.add(pid_val)
                conn.execute(
                    """
                    INSERT INTO printers (
                        id, name, serial_number, ip_address, access_code, model, brand, driver_type, port, api_key, camera_url,
                        bed_x, bed_y, bed_z, avg_watts, mounted_spool_id, ams_type, ams_count, ht_count, is_active,
                        print_hours_offset, runtime_seconds
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pid_val,
                        str(p.get("name") or p.get("model") or f"Printer {idx + 1}"),
                        raw_sn,
                        str(p.get("ip_address") or ""),
                        str(p.get("access_code") or ""),
                        str(p.get("model") or "A1 Mini"),
                        str(p.get("brand") or ("Bambu Lab" if drv == "bambu" else "")),
                        drv,
                        _opt_int(p.get("port"), 8883 if drv == "bambu" else (7125 if drv == "moonraker" else 80)),
                        str(p.get("api_key") or ""),
                        str(p.get("camera_url") or ""),
                        _opt_int(p.get("bed_x"), 220),
                        _opt_int(p.get("bed_y"), 220),
                        _opt_int(p.get("bed_z"), 250),
                        _opt_float(p.get("avg_watts"), 110.0),
                        _opt_int(p.get("mounted_spool_id")),
                        str(p.get("ams_type") or ("ams_lite" if drv == "bambu" else "none")),
                        _opt_int(p.get("ams_count"), 0),
                        _opt_int(p.get("ht_count") if p.get("ht_count") is not None else p.get("ams_ht_count"), 0),
                        is_act,
                        _opt_float(p.get("print_hours_offset"), 0.0),
                        _opt_int(p.get("runtime_seconds"), 0),
                    ),
                )
                imported_printers += 1

        if spools_in:
            if not printers_in:
                conn.execute("DELETE FROM slot_assignments")
                conn.execute("UPDATE printers SET mounted_spool_id = NULL")
            try:
                conn.execute("DELETE FROM spool_usage_logs")
            except Exception:
                pass
            conn.execute("DELETE FROM spools")
            pending_slot_assigns: list[tuple[int, int, int, int, int]] = []
            ordered_spools = [s for s in spools_in if isinstance(s, dict)]
            # Insert spools with explicit positive IDs first so auto-increment never collides with later explicit IDs
            ordered_spools.sort(key=lambda s: (0 if (_opt_int(s.get("id")) or 0) > 0 else 1))
            used_spool_ids: set[int] = set()
            for sp in ordered_spools:
                raw_rgba = str(sp.get("rgba") or sp.get("color_hex") or sp.get("hex") or "00AE42FF").lstrip("#").upper()
                if len(raw_rgba) == 6:
                    raw_rgba += "FF"
                raw_lw = _opt_float(sp.get("label_weight"), 1000.0)
                lw = raw_lw if (raw_lw is not None and raw_lw > 0) else 1000.0
                if sp.get("weight_used") not in (None, ""):
                    raw_wu = _opt_float(sp.get("weight_used"), 0.0)
                    wu = max(0.0, raw_wu) if raw_wu is not None else 0.0
                elif sp.get("remaining_g") not in (None, ""):
                    raw_rem = _opt_float(sp.get("remaining_g"), None)
                    wu = max(0.0, lw - raw_rem) if raw_rem is not None else 0.0
                else:
                    wu = 0.0
                dry_obj = sp.get("drying") if isinstance(sp.get("drying"), dict) else {}
                last_dried = sp.get("last_dried_at") or dry_obj.get("last_dried_at")
                last_dried_h = sp.get("last_dried_hours") if sp.get("last_dried_hours") is not None else dry_obj.get("last_dried_hours")
                last_dried_t = sp.get("last_dried_temp") if sp.get("last_dried_temp") is not None else dry_obj.get("last_dried_temp")
                dry_int_days = sp.get("dry_interval_days") if sp.get("dry_interval_days") is not None else dry_obj.get("dry_interval_days")
                dry_snooze = sp.get("drying_snoozed_until") or dry_obj.get("drying_snoozed_until")
                dry_started = sp.get("drying_started_at") or dry_obj.get("drying_started_at")
                dry_until = sp.get("drying_until") or dry_obj.get("drying_until")
                dry_target_t = sp.get("drying_target_temp") if sp.get("drying_target_temp") is not None else dry_obj.get("drying_target_temp")
                sp_id_val = _opt_int(sp.get("id"))
                if sp_id_val is not None and (sp_id_val <= 0 or sp_id_val in used_spool_ids):
                    sp_id_val = None
                if sp_id_val is not None:
                    used_spool_ids.add(sp_id_val)
                cur_sp = conn.execute(
                    """
                    INSERT INTO spools (
                        id, brand, material, subtype, color_name, rgba, label_weight, core_weight, weight_used,
                        grams_used_since_last_weigh, last_weighed_at,
                        cost_per_kg, is_rfid, tag_uid, tray_uuid, client_uuid, ean_barcode, is_refill,
                        nozzle_temp_min, nozzle_temp_max, nozzle_temp, bed_temp, flow_ratio, pa_k, diameter_mm,
                        notes, archived, last_used_at, last_dried_at, last_dried_hours, last_dried_temp, dry_interval_days,
                        drying_snoozed_until, drying_started_at, drying_until, drying_target_temp,
                        cloud_spool_id, spoolman_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, datetime('now')))
                    """,
                    (
                        sp_id_val,
                        str(sp.get("brand") or "Generic"),
                        str(sp.get("material") or "PLA"),
                        str(sp.get("subtype") or ""),
                        str(sp.get("color_name") or ""),
                        raw_rgba[:8],
                        lw,
                        _opt_float(sp.get("core_weight"), 250.0),
                        wu,
                        max(0.0, _opt_float(sp.get("grams_used_since_last_weigh"), 0.0) or 0.0),
                        sp.get("last_weighed_at"),
                        _opt_float(sp.get("cost_per_kg")),
                        1 if sp.get("is_rfid") else 0,
                        str(sp.get("tag_uid") or "") or None,
                        str(sp.get("tray_uuid") or "") or None,
                        str(sp.get("client_uuid") or "") or None,
                        str(sp.get("ean_barcode") or "") or None,
                        1 if sp.get("is_refill") else 0,
                        _opt_int(sp.get("nozzle_temp_min")),
                        _opt_int(sp.get("nozzle_temp_max")),
                        _opt_int(sp.get("nozzle_temp")),
                        _opt_int(sp.get("bed_temp")),
                        _opt_float(sp.get("flow_ratio")),
                        _opt_float(sp.get("pa_k")),
                        _opt_float(sp.get("diameter_mm"), 1.75),
                        str(sp.get("notes") or ""),
                        1 if sp.get("archived") else 0,
                        sp.get("last_used_at"),
                        last_dried,
                        _opt_float(last_dried_h),
                        _opt_int(last_dried_t),
                        _opt_int(dry_int_days),
                        dry_snooze,
                        dry_started,
                        dry_until,
                        _opt_int(dry_target_t),
                        _opt_int(sp.get("cloud_spool_id")),
                        _opt_int(sp.get("spoolman_id")),
                        sp.get("created_at"),
                    ),
                )
                real_sid = sp_id_val if sp_id_val else int(cur_sp.lastrowid or 0)
                if real_sid > 0 and isinstance(sp.get("assigned_slots"), list):
                    for asl in sp["assigned_slots"]:
                        if isinstance(asl, dict) and asl.get("printer_id") is not None:
                            p_asl = _opt_int(asl.get("printer_id"))
                            if p_asl is not None:
                                pending_slot_assigns.append(
                                    (
                                        p_asl,
                                        _opt_int(asl.get("ams_id"), 0) or 0,
                                        _opt_int(asl.get("slot_id"), 0) or 0,
                                        real_sid,
                                        1 if asl.get("manual_lock") else 0,
                                    )
                                )
                imported_spools += 1

            # Restore multi-printer slot assignments (explicit slot_assignments takes priority over active-only slots)
            top_sa = parsed.get("slot_assignments")
            if isinstance(top_sa, list) and top_sa:
                pending_slot_assigns = []
                for sa in top_sa:
                    if not isinstance(sa, dict):
                        continue
                    sa_pid = _opt_int(sa.get("printer_id"))
                    sa_sid = _opt_int(sa.get("spool_id"))
                    if sa_pid and sa_sid and sa_pid > 0 and sa_sid > 0:
                        pending_slot_assigns.append(
                            (
                                sa_pid,
                                _opt_int(sa.get("ams_id"), 0) or 0,
                                _opt_int(sa.get("slot_id"), 0) or 0,
                                sa_sid,
                                1 if sa.get("manual_lock") else 0,
                            )
                        )
            elif not pending_slot_assigns and isinstance(parsed.get("slots"), list):
                cur_ap = conn.execute("SELECT id FROM printers WHERE is_active = 1 LIMIT 1").fetchone()
                act_pid = int(cur_ap[0]) if cur_ap else None
                if act_pid is not None:
                    for sl in parsed["slots"]:
                        if isinstance(sl, dict) and sl.get("spool_id"):
                            sl_sid = _opt_int(sl.get("spool_id"))
                            if sl_sid and sl_sid > 0:
                                pending_slot_assigns.append(
                                    (
                                        _opt_int(sl.get("printer_id"), act_pid) or act_pid,
                                        _opt_int(sl.get("ams_id"), 0) or 0,
                                        _opt_int(sl.get("slot_id"), 0) or 0,
                                        sl_sid,
                                        1 if sl.get("manual_lock") else 0,
                                    )
                                )
            for pid_a, ams_a, slot_a, sid_a, lock_a in pending_slot_assigns:
                try:
                    conn.execute(
                        "INSERT OR REPLACE INTO slot_assignments (printer_id, ams_id, slot_id, spool_id, manual_lock) VALUES (?, ?, ?, ?, ?)",
                        (pid_a, ams_a, slot_a, sid_a, lock_a),
                    )
                except Exception:
                    pass

        existing_spool_ids = {int(r[0]) for r in conn.execute("SELECT id FROM spools").fetchall()}

        drying_logs_in = parsed.get("drying_logs") or parsed.get("spool_drying_logs") or []
        if isinstance(drying_logs_in, list) and drying_logs_in:
            if not spools_in:
                try:
                    conn.execute("DELETE FROM spool_drying_logs")
                except Exception:
                    pass
            for dl in drying_logs_in:
                if not isinstance(dl, dict):
                    continue
                dl_sid = _opt_int(dl.get("spool_id"))
                dl_at = str(dl.get("dried_at") or "").strip()
                dl_hrs = _opt_float(dl.get("duration_hours"), None)
                if dl_sid and dl_sid in existing_spool_ids and dl_at and dl_hrs is not None and dl_hrs > 0:
                    try:
                        conn.execute(
                            """
                            INSERT INTO spool_drying_logs (spool_id, dried_at, duration_hours, temp_c, notes, created_at)
                            VALUES (?, ?, ?, ?, ?, COALESCE(?, datetime('now')))
                            """,
                            (
                                dl_sid,
                                dl_at,
                                dl_hrs,
                                _opt_int(dl.get("temp_c")),
                                str(dl.get("notes") or "") or None,
                                dl.get("created_at"),
                            ),
                        )
                    except Exception:
                        pass

        print_id_map: dict[int, int] = {}
        synthesized_print_ids: set[int] = set()
        if prints_in:
            if not spools_in:
                try:
                    conn.execute("DELETE FROM spool_usage_logs")
                except Exception:
                    pass
            conn.execute("DELETE FROM prints")
            seen_cloud_task_ids: set[str] = set()
            for pr in prints_in:
                if not isinstance(pr, dict):
                    continue
                ctid = str(pr["cloud_task_id"]).strip() if pr.get("cloud_task_id") else None
                if ctid:
                    if ctid in seen_cloud_task_ids:
                        continue
                    seen_cloud_task_ids.add(ctid)
                st_str = str(pr.get("status") or "completed")
                # Default grams_deducted=1 for restored completed prints so next Cloud sync never double-deducts
                if pr.get("grams_deducted") is not None:
                    gd_val = 1 if pr.get("grams_deducted") else 0
                else:
                    gd_val = 1 if st_str == "completed" else 0
                sb_raw = pr.get("slot_breakdown_json")
                if sb_raw is None and isinstance(pr.get("slot_breakdown"), list):
                    sb_raw = json.dumps(pr["slot_breakdown"], ensure_ascii=False)
                cur_pr = conn.execute(
                    """
                    INSERT INTO prints (
                        printer_id, cloud_task_id, subtask_id, title, filename, plate_index, designer,
                        status, source, filament_grams, planned_grams, purge_grams, filament_type, filament_color,
                        cost_pln, duration_seconds, layer_height, total_layers, energy_kwh, energy_cost_pln,
                        thumbnail_file, photo_file, started_at, completed_at, notes, is_favorite,
                        grams_deducted, slot_breakdown_json, makerworld_url, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, datetime('now')))
                    """,
                    (
                        _opt_int(pr.get("printer_id")),
                        ctid,
                        str(pr["subtask_id"]) if pr.get("subtask_id") else None,
                        str(pr.get("title") or "3D Print"),
                        str(pr.get("filename") or ""),
                        _opt_int(pr.get("plate_index")),
                        str(pr.get("designer") or "") or None,
                        st_str,
                        str(pr.get("source") or "import"),
                        _opt_float(pr.get("filament_grams"), 0.0) or 0.0,
                        _opt_float(pr.get("planned_grams")),
                        _opt_float(pr.get("purge_grams"), 0.0) or 0.0,
                        str(pr.get("filament_type") or ""),
                        str(pr.get("filament_color") or ""),
                        _opt_float(pr.get("cost_pln"), 0.0) or 0.0,
                        _opt_int(pr.get("duration_seconds"), 0) or 0,
                        _opt_float(pr.get("layer_height")),
                        _opt_int(pr.get("total_layers")),
                        _opt_float(pr.get("energy_kwh"), 0.0) or 0.0,
                        _opt_float(pr.get("energy_cost_pln"), 0.0) or 0.0,
                        str(pr.get("thumbnail_file") or "") or None,
                        str(pr.get("photo_file") or "") or None,
                        pr.get("started_at"),
                        pr.get("completed_at"),
                        str(pr.get("notes") or ""),
                        1 if pr.get("is_favorite") else 0,
                        gd_val,
                        str(sb_raw) if sb_raw is not None else None,
                        str(pr.get("makerworld_url") or "") or None,
                        pr.get("created_at"),
                    ),
                )
                new_print_id = int(cur_pr.lastrowid or 0)
                old_print_id = _opt_int(pr.get("id"))
                if old_print_id is not None and new_print_id > 0:
                    print_id_map[old_print_id] = new_print_id
                if gd_val == 1 and new_print_id > 0 and sb_raw:
                    try:
                        bd_list = json.loads(str(sb_raw)) if isinstance(sb_raw, str) else sb_raw
                    except Exception:
                        bd_list = []
                    log_ts = pr.get("completed_at") or pr.get("started_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                    if isinstance(bd_list, list):
                        synth_any = False
                        for b_item in bd_list:
                            if not isinstance(b_item, dict):
                                continue
                            b_sid = _opt_int(b_item.get("spool_id"))
                            b_g = _opt_float(b_item.get("grams"), 0.0) or 0.0
                            if b_sid and b_sid in existing_spool_ids and b_g > 0:
                                synth_any = True
                                conn.execute(
                                    """
                                    INSERT INTO spool_usage_logs (
                                        spool_id, print_id, printer_id, print_title, grams_used, cost_pln, status, source, created_at
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'import', ?)
                                    """,
                                    (
                                        b_sid,
                                        new_print_id,
                                        _opt_int(pr.get("printer_id")),
                                        str(pr.get("title") or "3D Print"),
                                        round(b_g, 2),
                                        round(_opt_float(b_item.get("cost_pln"), 0.0) or 0.0, 2),
                                        st_str,
                                        log_ts,
                                    ),
                                )
                        if synth_any and old_print_id is not None:
                            synthesized_print_ids.add(old_print_id)
                imported_prints += 1

        # Restore explicit spool_usage_logs (both standalone & print-linked rows not already synthesized above)
        usage_logs_in = parsed.get("spool_usage_logs")
        if isinstance(usage_logs_in, list) and usage_logs_in:
            valid_sp_ids = {int(r[0]) for r in conn.execute("SELECT id FROM spools").fetchall()}
            for ul in usage_logs_in:
                if not isinstance(ul, dict):
                    continue
                ul_sid = _opt_int(ul.get("spool_id"))
                ul_g = _opt_float(ul.get("grams_used"), 0.0) or 0.0
                if not ul_sid or ul_sid not in valid_sp_ids or ul_g <= 0:
                    continue
                old_ul_pid = _opt_int(ul.get("print_id"))
                if old_ul_pid is not None and old_ul_pid in synthesized_print_ids:
                    continue
                mapped_pid = print_id_map.get(old_ul_pid) if old_ul_pid is not None else None
                conn.execute(
                    """
                    INSERT INTO spool_usage_logs (
                        spool_id, print_id, printer_id, print_title, grams_used, cost_pln, status, source, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, datetime('now')))
                    """,
                    (
                        ul_sid,
                        mapped_pid,
                        _opt_int(ul.get("printer_id")),
                        str(ul.get("print_title") or "Manual deduction"),
                        round(ul_g, 2),
                        round(_opt_float(ul.get("cost_pln"), 0.0) or 0.0, 2),
                        str(ul.get("status") or "completed"),
                        str(ul.get("source") or "import"),
                        ul.get("created_at"),
                    ),
                )

        # Clean any dangling mounted_spool_id referencing a spool that does not exist after restore
        conn.execute(
            "UPDATE printers SET mounted_spool_id = NULL WHERE mounted_spool_id IS NOT NULL AND mounted_spool_id NOT IN (SELECT id FROM spools)"
        )

        del_tasks_in = parsed.get("deleted_cloud_task_ids") or parsed.get("deleted_cloud_tasks") or []
        if isinstance(del_tasks_in, list) and del_tasks_in:
            for tid in del_tasks_in:
                tid_s = str(tid.get("cloud_task_id") if isinstance(tid, dict) else tid).strip()
                if tid_s:
                    try:
                        conn.execute("INSERT OR IGNORE INTO deleted_cloud_tasks (cloud_task_id) VALUES (?)", (tid_s,))
                    except Exception:
                        pass

        del_spools_in = parsed.get("deleted_cloud_spool_ids") or parsed.get("deleted_cloud_spools") or []
        if isinstance(del_spools_in, list) and del_spools_in:
            for csid in del_spools_in:
                try:
                    val = int(csid.get("cloud_spool_id") if isinstance(csid, dict) else csid)
                    conn.execute("INSERT OR IGNORE INTO deleted_cloud_spools (cloud_spool_id) VALUES (?)", (val,))
                except Exception:
                    pass

        if orders_in:
            conn.execute("DELETE FROM client_orders")
            for od in orders_in:
                if not isinstance(od, dict):
                    continue
                price_v = _opt_float(od.get("price_charged_pln") if od.get("price_charged_pln") is not None else od.get("final_price"), 0.0) or 0.0
                cost_v = _opt_float(od.get("cost_self_pln"), 0.0) or 0.0
                prof_v = _opt_float(od.get("profit_pln"), round(price_v - cost_v, 2))
                if prof_v is None:
                    prof_v = round(price_v - cost_v, 2)
                sec_v = _opt_int(od.get("print_seconds"))
                if sec_v is None:
                    sec_v = int(round((_opt_float(od.get("print_hours"), 0.0) or 0.0) * 3600))
                od_sid = _opt_int(od.get("spool_id"))
                if od_sid is not None and od_sid not in existing_spool_ids:
                    od_sid = None
                conn.execute(
                    """
                    INSERT INTO client_orders (
                        client_name, title, quantity, grams_total, print_seconds,
                        cost_self_pln, price_charged_pln, profit_pln, spool_id, status, notes, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, datetime('now')))
                    """,
                    (
                        str(od.get("client_name") or "Client"),
                        str(od.get("title") or od.get("item_title") or "3D Print"),
                        max(1, _opt_int(od.get("quantity"), 1) or 1),
                        _opt_float(od.get("grams_total") if od.get("grams_total") is not None else od.get("grams"), 0.0) or 0.0,
                        sec_v,
                        round(cost_v, 2),
                        round(price_v, 2),
                        round(prof_v, 2),
                        od_sid,
                        str(od.get("status") or "wycenione"),
                        str(od.get("notes") or ""),
                        od.get("created_at"),
                    ),
                )

        shopping_in = parsed.get("shopping_items") or parsed.get("shopping_list") or []
        if isinstance(shopping_in, list) and shopping_in:
            conn.execute("DELETE FROM shopping_list")
            existing_spool_ids_sh = {int(r[0]) for r in conn.execute("SELECT id FROM spools").fetchall()}
            for sh in shopping_in:
                if not isinstance(sh, dict):
                    continue
                sh_rgba = str(sh.get("rgba") or sh.get("color_hex") or sh.get("hex") or "00AE42FF").lstrip("#").upper()
                if len(sh_rgba) == 6:
                    sh_rgba += "FF"
                raw_rq = _opt_int(sh.get("refill_qty"), None)
                raw_sq = _opt_int(sh.get("spool_qty"), None)
                sh_qty = max(1, min(99, _opt_int(sh.get("qty"), 1) or 1))
                sh_is_ref_raw = bool(sh.get("is_refill"))
                if raw_rq is not None and raw_sq is not None:
                    rq_clamped = max(0, min(99, raw_rq))
                    sq_clamped = max(0, min(99, raw_sq))
                    sh_qty = max(1, min(99, rq_clamped + sq_clamped))
                    sh_rq = min(sh_qty, rq_clamped) if (rq_clamped + sq_clamped > 0) else (1 if sh_is_ref_raw else 0)
                elif raw_rq is not None:
                    sh_rq = max(0, min(99, raw_rq))
                    sh_qty = max(sh_qty, sh_rq)
                elif raw_sq is not None:
                    sq_clamped = max(0, min(99, raw_sq))
                    sh_qty = max(sh_qty, sq_clamped)
                    sh_rq = max(0, sh_qty - sq_clamped)
                else:
                    sh_rq = sh_qty if sh_is_ref_raw else 0
                sh_is_ref_int = 1 if (sh_rq > 0 and sh_rq == sh_qty) else 0
                raw_src_sid = _opt_int(sh.get("source_spool_id"), None)
                src_sid = raw_src_sid if (raw_src_sid is not None and raw_src_sid in existing_spool_ids_sh) else None
                conn.execute(
                    """
                    INSERT INTO shopping_list (
                        brand, material, subtype, color_name, rgba, is_refill, qty, refill_qty, label_weight, note, source_spool_id, bought
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(sh.get("brand") or "Bambu Lab"),
                        str(sh.get("material") or "PLA"),
                        str(sh.get("subtype") or ""),
                        str(sh.get("color_name") or ""),
                        sh_rgba[:8],
                        sh_is_ref_int,
                        sh_qty,
                        sh_rq,
                        _opt_float(sh.get("label_weight"), 1000.0) or 1000.0,
                        str(sh.get("note") or sh.get("notes") or ""),
                        src_sid,
                        1 if sh.get("bought") else 0,
                    ),
                )

        if settings_in:
            from .db import DEFAULT_SETTINGS
            allowed_setting_keys = set(DEFAULT_SETTINGS.keys()) | {
                "language", "theme", "currency", "bambu_cloud_email", "bambu_cloud_uid",
                "bambu_cloud_region", "ai_guard_enabled",
                "ai_guard_interval_sec", "ai_guard_auto_pause", "ai_guard_sensitivity",
                "backup_local_enabled", "backup_interval_hours",
                "backup_retention_count", "extra_reusable_spools", "electricity_price_kwh",
                "printer_wattage", "default_cost_per_kg", "reorder_lead_days",
            }
            # Never allow JSON bundle import to overwrite local pairing/auth secrets, filesystem paths, or outbound endpoints!
            for _blocked_key in (
                "mobile_pair_token",
                "backup_local_dir",
                "webdav_url",
                "webdav_user",
                "webdav_password",
                "dropbox_access_token",
                "discord_webhook_url",
                "ntfy_topic",
                "smart_plug_ip",
                "smart_plug_user",
                "smart_plug_password",
                "smart_plug_local_key",
                "smart_plug_device_id",
                "smart_plug_pass",
                "smart_plug_key",
                "gemini_api_key",
                "thingiverse_api_token",
            ):
                allowed_setting_keys.discard(_blocked_key)
            for sk, sv in settings_in.items():
                if sv is None or not isinstance(sk, str) or sk not in allowed_setting_keys:
                    continue
                if sk in (
                    "notify_sound", "notify_browser", "notify_windows_toast", "quiet_hours_enabled",
                    "energy_night_tariff_enabled", "energy_g12_midday_enabled", "energy_g12_weekend_enabled",
                    "auto_deduct_filament", "ai_guard_enabled", "ai_guard_auto_pause",
                    "backup_local_enabled", "gamification_enabled",
                ):
                    low_s = ("true" if sv else "false") if isinstance(sv, bool) else str(sv).strip().lower()
                    if low_s not in ("true", "false"):
                        continue
                    val_s = low_s
                elif sk == "preferred_slicer":
                    low_s = str(sv).strip().lower()
                    if low_s not in ("auto", "bambu", "orca", "prusa", "bambu_studio", "orcaslicer", "prusaslicer", "creality_print"):
                        continue
                    val_s = low_s
                elif sk == "update_channel":
                    low_s = str(sv).strip().lower()
                    if low_s not in ("stable", "alpha"):
                        continue
                    val_s = low_s
                else:
                    val_s = ("true" if sv else "false") if isinstance(sv, bool) else str(sv)
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (sk, val_s),
                )

        # Restore or preserve maintenance_items & maintenance_logs across JSON import
        has_explicit_maint = isinstance(parsed.get("maintenance_items"), list)
        maint_items_in = parsed.get("maintenance_items") if has_explicit_maint else (existing_maint_items if printers_in else [])
        maint_logs_in = parsed.get("maintenance_logs") if isinstance(parsed.get("maintenance_logs"), list) else (existing_maint_logs if printers_in else [])
        if maint_items_in:
            cur_pids = [int(r[0]) for r in conn.execute("SELECT id FROM printers ORDER BY id ASC").fetchall()]
            def_pid = cur_pids[0] if cur_pids else None
            if has_explicit_maint:
                conn.execute("DELETE FROM maintenance_logs")
                conn.execute("DELETE FROM maintenance_items")
            item_id_map: dict[int, int] = {}
            for mi in maint_items_in:
                if not isinstance(mi, dict):
                    continue
                mi_pid = _opt_int(mi.get("printer_id"))
                if mi_pid not in cur_pids:
                    mi_pid = def_pid
                if mi_pid is None:
                    continue
                cur_mi = conn.execute(
                    """
                    INSERT INTO maintenance_items (printer_id, name, category, interval_hours, last_performed_hours, notes, enabled)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mi_pid,
                        str(mi.get("name") or "Maintenance"),
                        str(mi.get("category") or "general"),
                        max(1.0, _opt_float(mi.get("interval_hours"), 100.0) or 100.0),
                        max(0.0, _opt_float(mi.get("last_performed_hours"), 0.0) or 0.0),
                        str(mi.get("notes") or ""),
                        1 if mi.get("enabled", 1) else 0,
                    ),
                )
                old_mi_id = _opt_int(mi.get("id"))
                if old_mi_id is not None and cur_mi.lastrowid:
                    item_id_map[old_mi_id] = int(cur_mi.lastrowid)
            for ml in maint_logs_in:
                if not isinstance(ml, dict):
                    continue
                old_iid = _opt_int(ml.get("item_id"))
                new_iid = item_id_map.get(old_iid) if old_iid is not None else None
                ml_pid = _opt_int(ml.get("printer_id"))
                if ml_pid not in cur_pids:
                    ml_pid = def_pid
                if new_iid is None or ml_pid is None:
                    continue
                conn.execute(
                    """
                    INSERT INTO maintenance_logs (item_id, printer_id, performed_at_hours, notes, created_at)
                    VALUES (?, ?, ?, ?, COALESCE(?, datetime('now')))
                    """,
                    (
                        new_iid,
                        ml_pid,
                        max(0.0, _opt_float(ml.get("performed_at_hours"), 0.0) or 0.0),
                        str(ml.get("notes") or ""),
                        ml.get("created_at"),
                    ),
                )

        conn.commit()
        tot_pr = int(conn.execute("SELECT COUNT(*) FROM printers").fetchone()[0] or 0)
        tot_sp = int(conn.execute("SELECT COUNT(*) FROM spools").fetchone()[0] or 0)
        tot_p = int(conn.execute("SELECT COUNT(*) FROM prints").fetchone()[0] or 0)
        return {
            "ok": True,
            "format": "json",
            "safety_backup_path": str(safety_path.resolve()),
            "printers": tot_pr,
            "spools": tot_sp,
            "prints": tot_p,
            "restored_printers": imported_printers or tot_pr,
            "restored_spools": imported_spools or tot_sp,
            "restored_prints": imported_prints or tot_p,
            "restored_media_files": 0,
        }
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": f"Failed to import JSON bundle: {exc}"}
    finally:
        conn.close()


async def restore_backup_from_bytes_or_path(
    raw_bytes: bytes | None = None,
    filename: str = "",
    source_path: str | Path | None = None,
) -> dict[str, Any]:
    """Validates and restores a SpoolPilot `.zip`, `.db`, or `.json` backup, then runs schema migrations."""
    async with _get_backup_lock():
        ensure_dirs()
        src_p = Path(source_path).resolve() if source_path else None
        live_db = get_db_path()
        loop = asyncio.get_running_loop()

        # Detect JSON portable bundle (.json or leading '{')
        is_json_file = filename.lower().endswith(".json") or (src_p is not None and src_p.suffix.lower() == ".json")
        probe_bytes = raw_bytes
        if probe_bytes is None and is_json_file and src_p is not None and src_p.is_file():
            probe_bytes = src_p.read_bytes()
        if probe_bytes is not None and (is_json_file or probe_bytes.lstrip()[:1] == b"{"):
            await init_db()
            res = await loop.run_in_executor(None, _import_json_bundle_sync, probe_bytes, live_db)
            if res.get("ok"):
                await init_db()
            return res

        res = await loop.run_in_executor(None, _restore_db_sync, raw_bytes, filename, src_p, live_db)
        if res.get("ok"):
            await init_db()
        return res


def _is_filesystem_root_str(raw_p: str) -> bool:
    s = raw_p.strip()
    if not s:
        return True
    stripped = s.rstrip("/\\")
    if stripped == "":
        return True
    if len(stripped) == 2 and stripped[0].isalpha() and stripped[1] == ":":
        return True
    return False


def get_allowed_reveal_roots(settings: dict[str, Any] | None = None) -> list[Path]:
    s = settings or {}
    roots: list[Path] = [
        get_data_dir(),
        BASE_DIR / "dist",
        get_default_backups_dir(),
        get_default_exports_dir(),
    ]
    bs_appdata = get_bambu_studio_appdata_dir()
    if bs_appdata is not None:
        roots.append(bs_appdata / "user")

    cfg_local = (s.get("backup_local_dir") or "").strip()
    if cfg_local and not _is_filesystem_root_str(cfg_local):
        roots.append(Path(cfg_local))

    for t in detect_cloud_and_local_targets()["targets"]:
        bdir = str(t.get("backup_dir") or "").strip()
        if t.get("detected") and bdir and not _is_filesystem_root_str(bdir):
            roots.append(Path(bdir))

    resolved_roots: list[Path] = []
    for r in roots:
        if _is_filesystem_root_str(str(r)):
            continue
        try:
            rp = r.resolve()
        except Exception:
            continue
        if rp == rp.parent or _is_filesystem_root_str(str(rp)):
            continue
        resolved_roots.append(rp)
    return resolved_roots


def is_path_within_allowed_roots(target: Path, allowed_roots: list[Path]) -> bool:
    try:
        rp = target.resolve()
    except Exception:
        return False
    for root in allowed_roots:
        if rp == root or root in rp.parents:
            return True
    return False


def reveal_path_in_windows_explorer(raw_path: str, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Safely reveals an existing file or folder inside BambuSpool's whitelisted directories in Windows Explorer."""
    if not raw_path or not str(raw_path).strip():
        return {"ok": False, "status_code": 400, "error": "No file or folder path provided."}
    raw_str = str(raw_path).strip()
    if any(ch in raw_str for ch in ("\x00", "\r", "\n")):
        return {"ok": False, "status_code": 400, "error": "Invalid characters in the system path."}

    p = Path(raw_str)
    try:
        rp = p.resolve()
    except Exception:
        return {"ok": False, "status_code": 400, "error": "Invalid system path."}

    if not rp.exists():
        return {"ok": False, "status_code": 404, "error": f"The selected path does not exist on disk: {rp}"}

    allowed_roots = get_allowed_reveal_roots(settings)
    if not is_path_within_allowed_roots(rp, allowed_roots):
        return {
            "ok": False,
            "status_code": 403,
            "error": "Access denied: only SpoolPilot data, backup and export folders can be opened.",
        }

    if os.environ.get("BAMBUSPOOL_TEST_NO_EXPLORER") == "1" or _is_isolated_temp_runtime() or sys.platform != "win32":
        return {"ok": True, "path": str(rp), "mode": "select" if rp.is_file() else "folder", "dry_run": True}

    if rp.is_file():
        subprocess.Popen(["explorer.exe", f"/select,{str(rp)}"], close_fds=True)
        return {"ok": True, "path": str(rp), "mode": "select"}
    subprocess.Popen(["explorer.exe", str(rp)], close_fds=True)
    return {"ok": True, "path": str(rp), "mode": "folder"}
