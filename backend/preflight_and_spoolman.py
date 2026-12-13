"""1-Click Spoolman Importer for SpoolPilot v9.0."""

from __future__ import annotations

import csv
import io
import json
import logging
import math
import re
from typing import Any

import httpx

from .bambu_cloud import hex6, normalize_rgba

logger = logging.getLogger(__name__)


def _finite_nonneg(val: Any) -> float:
    try:
        fv = float(val or 0.0)
    except (ValueError, TypeError):
        return 0.0
    return fv if (math.isfinite(fv) and fv > 0.0) else 0.0


def _decode_spoolman_bytes(content: bytes) -> str:
    if not content:
        return ""
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return content.decode("utf-16")
        except UnicodeDecodeError:
            pass
    if b"\x00" in content[:200]:
        for enc in ("utf-16-le", "utf-16-be"):
            try:
                return content.decode(enc)
            except UnicodeDecodeError:
                pass
    for enc in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _parse_spoolman_item_detailed(raw: Any) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(raw, dict):
        return None, "Row is not an object"
    fil = raw.get("filament") if isinstance(raw.get("filament"), dict) else {}
    vendor_obj = fil.get("vendor") if isinstance(fil.get("vendor"), dict) else {}

    sm_id_raw = raw.get("id") or raw.get("spool_id") or raw.get("spoolman_id")
    try:
        sm_id = int(sm_id_raw) if sm_id_raw not in (None, "") else None
    except (ValueError, TypeError):
        return None, f"Invalid spool id: {sm_id_raw!r}"

    brand = str(
        vendor_obj.get("name")
        or raw.get("filament.vendor.name")
        or raw.get("vendor")
        or raw.get("brand")
        or "Generic"
    ).strip() or "Generic"

    has_explicit_mat_key = any(k in raw for k in ("material", "filament.material")) or ("material" in fil)
    raw_material = (
        fil.get("material")
        or raw.get("filament.material")
        or raw.get("material")
        or ""
    )
    material = str(raw_material or "").strip()
    if has_explicit_mat_key and not material:
        return None, "Missing filament material"
    if not material:
        material = "PLA"

    fil_name = str(
        fil.get("name")
        or raw.get("filament.name")
        or raw.get("color_name")
        or raw.get("name")
        or ""
    ).strip()

    raw_color = str(
        fil.get("color_hex")
        or raw.get("filament.color_hex")
        or raw.get("color_hex")
        or raw.get("color")
        or "#FFFFFF"
    ).strip()
    rgba = normalize_rgba(raw_color)

    def _f_strict(v: Any) -> tuple[bool, float | None]:
        """Returns (provided_nonempty, parsed_finite_float_or_None)."""
        if v is None or (isinstance(v, str) and not v.strip()):
            return False, None
        if isinstance(v, bool):
            return True, None
        try:
            fv = float(str(v).replace(",", ".").strip())
            return True, (fv if math.isfinite(fv) else None)
        except (ValueError, TypeError):
            return True, None

    # Validate weight fields strictly when explicitly present so corrupt rows are reported, not fabricated!
    init_provided = False
    init_parsed: float | None = None
    for cand in (raw.get("initial_weight"), fil.get("weight"), raw.get("filament.weight")):
        prov, val = _f_strict(cand)
        if prov:
            init_provided = True
            init_parsed = val
            break
    if init_provided and (init_parsed is None or init_parsed < 50.0 or init_parsed > 50000.0):
        return None, "Invalid initial_weight (must be 50-50000 g)"
    initial_w = init_parsed if init_parsed is not None else 1000.0

    rem_prov, rem_w = _f_strict(raw.get("remaining_weight"))
    if rem_prov and (rem_w is None or rem_w < 0.0 or rem_w > 50000.0):
        return None, "Invalid remaining_weight (must be >= 0 g)"

    used_prov, used_w_direct = _f_strict(raw.get("used_weight"))
    if used_prov and (used_w_direct is None or used_w_direct < 0.0 or used_w_direct > 50000.0):
        return None, "Invalid used_weight (must be >= 0 g)"

    if rem_w is not None:
        if rem_w > initial_w:
            initial_w = rem_w
        used_w = round(max(0.0, initial_w - rem_w), 2)
    elif used_w_direct is not None:
        used_w = round(max(0.0, min(initial_w, used_w_direct)), 2)
    else:
        used_w = 0.0

    def _f(v: Any, default: float | None = None) -> float | None:
        _, fv = _f_strict(v)
        return fv if fv is not None else default

    tare_candidates = (
        _f(raw.get("spool_weight")),
        _f(fil.get("spool_weight")),
        _f(raw.get("filament.spool_weight")),
    )
    tare_w = next((v for v in tare_candidates if v is not None and 0.0 <= v <= 1000.0), 200.0)

    fil_full_w = _f(fil.get("weight")) or _f(raw.get("filament.weight"))
    if fil_full_w is None or fil_full_w < 50.0 or fil_full_w > 50000.0:
        fil_full_w = initial_w

    spool_price = _f(raw.get("price"))
    if spool_price is not None:
        price_total = spool_price
        price_basis_w = initial_w
    else:
        price_total = _f(fil.get("price"))
        if price_total is None:
            price_total = _f(raw.get("filament.price"))
        price_basis_w = fil_full_w
    cost_per_kg = round((price_total / (price_basis_w / 1000.0)), 2) if (price_total is not None and price_total > 0 and price_basis_w > 0) else None

    archived_raw = raw.get("archived")
    archived = 1 if str(archived_raw).strip().lower() in ("true", "1", "yes") else 0

    comment = str(raw.get("comment") or raw.get("notes") or "").strip()
    if sm_id is not None and f"Spoolman #{sm_id}" not in comment:
        comment = f"{comment} [Spoolman #{sm_id}]".strip() if comment else f"Imported from Spoolman #{sm_id}"

    return {
        "spoolman_id": sm_id,
        "brand": brand,
        "material": material,
        "subtype": "",
        "color_name": fil_name or f"#{rgba[:6]}",
        "rgba": rgba,
        "label_weight": round(initial_w, 1),
        "core_weight": round(tare_w, 1),
        "weight_used": used_w,
        "cost_per_kg": cost_per_kg,
        "notes": comment,
        "archived": archived,
    }, None


def _parse_spoolman_item(raw: dict[str, Any]) -> dict[str, Any] | None:
    item, _err = _parse_spoolman_item_detailed(raw)
    return item


def parse_spoolman_json_bytes_with_errors(content: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    text = _decode_spoolman_bytes(content)
    data = json.loads(text)
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get("spools") or data.get("items") or []
    else:
        raise ValueError("Expected JSON array or object of Spoolman spools.")
    if not isinstance(items, list):
        raise ValueError("Expected JSON array of Spoolman spools.")
    out: list[dict[str, Any]] = []
    errors: list[str] = []
    for idx, item in enumerate(items, start=1):
        parsed, err = _parse_spoolman_item_detailed(item)
        if parsed is not None:
            out.append(parsed)
        elif err:
            errors.append(f"Row {idx}: {err}")
    return out, errors


def parse_spoolman_json_bytes(content: bytes) -> list[dict[str, Any]]:
    out, _ = parse_spoolman_json_bytes_with_errors(content)
    return out


def parse_spoolman_csv_bytes_with_errors(content: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    text = _decode_spoolman_bytes(content)
    sample = text[:2048]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    out: list[dict[str, Any]] = []
    errors: list[str] = []
    for row_num, row in enumerate(reader, start=2):
        clean_row = {str(k or "").strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k is not None}
        if not any(v not in (None, "") for v in clean_row.values()):
            continue
        parsed, err = _parse_spoolman_item_detailed(clean_row)
        if parsed is not None:
            out.append(parsed)
        elif err:
            errors.append(f"Row {row_num}: {err}")
    return out, errors


def parse_spoolman_csv_bytes(content: bytes) -> list[dict[str, Any]]:
    out, _ = parse_spoolman_csv_bytes_with_errors(content)
    return out


async def fetch_spoolman_live_spools(
    base_url: str,
    http_client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    import ipaddress
    import socket
    from urllib.parse import urlparse

    clean_base = (base_url or "").strip().rstrip("/")
    if not clean_base or any(ch in clean_base for ch in ("\r", "\n", "\x00")):
        raise ValueError("Provide a valid Spoolman server URL (e.g. http://192.168.1.50:7912).")
    if "://" in clean_base:
        scheme_prefix = clean_base.split("://", 1)[0].lower()
        if scheme_prefix not in ("http", "https"):
            raise ValueError("Spoolman URL must use http:// or https:// scheme.")
    elif re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", clean_base) and not re.match(r"^[A-Za-z0-9.-]+:\d+(?:/.*)?$", clean_base):
        raise ValueError("Spoolman URL must use http:// or https:// scheme.")
    else:
        clean_base = f"http://{clean_base}"

    parsed_u = urlparse(clean_base)
    if parsed_u.scheme.lower() not in ("http", "https") or not parsed_u.hostname:
        raise ValueError("Spoolman URL must be a valid http:// or https:// URL.")
    if parsed_u.username is not None or parsed_u.password is not None or "@" in (parsed_u.netloc or ""):
        raise ValueError("Spoolman URL must not contain embedded credentials.")
    if parsed_u.query or parsed_u.fragment:
        raise ValueError("Spoolman URL must not include query parameters or fragments.")

    host = parsed_u.hostname.strip().lower().rstrip(".")
    if host in ("metadata.google.internal", "169.254.169.254", "0.0.0.0"):
        raise ValueError("Blocked unsafe Spoolman host.")
    try:
        lit_ip = ipaddress.ip_address(host)
        if lit_ip.is_link_local or lit_ip.is_unspecified or lit_ip.is_multicast:
            raise ValueError("Blocked unsafe Spoolman IP address.")
    except ValueError as ip_exc:
        if "Blocked unsafe" in str(ip_exc):
            raise
        # Check shorthand IPv4 (e.g. 169.254.43518) and DNS resolution when no mock client injected
        try:
            packed = socket.inet_aton(host)
            sh_ip = ipaddress.IPv4Address(packed)
            if sh_ip.is_link_local or sh_ip.is_unspecified or sh_ip.is_multicast:
                raise ValueError("Blocked unsafe Spoolman IP address.")
        except OSError:
            if http_client is None:
                try:
                    import asyncio
                    port_num = parsed_u.port or (443 if parsed_u.scheme.lower() == "https" else 80)
                    infos = await asyncio.to_thread(socket.getaddrinfo, host, port_num, type=socket.SOCK_STREAM)
                    for info in infos:
                        res_ip = ipaddress.ip_address(info[4][0])
                        if res_ip.is_link_local or res_ip.is_unspecified or res_ip.is_multicast:
                            raise ValueError("Blocked unsafe Spoolman host (resolved to restricted IP).")
                except ValueError:
                    raise
                except Exception:
                    pass

    norm_path = (parsed_u.path or "").rstrip("/")
    final_path = norm_path if norm_path.endswith("/api/v1/spool") else f"{norm_path}/api/v1/spool"
    api_url = f"{parsed_u.scheme.lower()}://{parsed_u.netloc}{final_path}"

    own_client = http_client is None
    if own_client:
        http_client = httpx.AsyncClient(timeout=15.0, follow_redirects=False)
    try:
        resp = await http_client.get(api_url, headers={"Accept": "application/json"})
        resp.raise_for_status()
        return parse_spoolman_json_bytes(resp.content)
    finally:
        if own_client and http_client is not None:
            await http_client.aclose()
