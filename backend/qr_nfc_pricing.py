"""QR / NFC Spool Quick-Action Labels & Commercial/Friend Print Pricing Calculator (PLN)."""

from __future__ import annotations

import base64
import html
import io
import json
import math
import ipaddress
import re
import socket
import subprocess
from typing import Any

import qrcode


def get_local_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127.") and not ip.startswith("100."):
                return ip
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            cand = str(info[4][0])
            if cand.startswith(("192.168.", "10.", "172.")):
                return cand
    except Exception:
        pass
    return "127.0.0.1"


FX_RATES_FROM_PLN: dict[str, float] = {
    "PLN": 1.0,
    "EUR": 0.2326,
    "USD": 0.25,
    "GBP": 0.196,
    "CZK": 5.85,
}


def convert_pln(amount_pln: float, currency: str = "PLN") -> float:
    cur = str(currency or "PLN").strip().upper() or "PLN"
    rate = FX_RATES_FROM_PLN.get(cur, 1.0)
    try:
        val = float(amount_pln or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(val):
        return 0.0
    return round(val * rate, 2)


def _is_tailscale_ipv4(cand: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(cand.strip())
        return ip in ipaddress.IPv4Network("100.64.0.0/10")
    except ValueError:
        return False


def get_tailscale_ip() -> str:
    """Detects an active Tailscale VPN IPv4 address (100.64.0.0/10) on the host if present."""
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            cand = str(info[4][0])
            if _is_tailscale_ipv4(cand):
                return cand
    except Exception:
        pass
    try:
        res = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=3)
        if res.returncode == 0 and res.stdout:
            for line in res.stdout.splitlines():
                cand = line.strip()
                if cand and _is_tailscale_ipv4(cand):
                    return cand
    except Exception:
        pass
    return ""


def _safe_hex_color(raw: Any, fallback: str = "#00AE42") -> str:
    s = str(raw or "").strip().lstrip("#")
    if re.fullmatch(r"[0-9A-Fa-f]{6,8}", s):
        return f"#{s[:6]}"
    if re.fullmatch(r"[0-9A-Fa-f]{3,4}", s):
        return "#" + "".join(ch * 2 for ch in s[:3])
    return fallback


def make_qr_png_bytes(url: str) -> bytes:
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=6, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_qr_data_uri(url: str) -> str:
    return "data:image/png;base64," + base64.b64encode(make_qr_png_bytes(url)).decode("ascii")


def _finite_nonneg(val: Any, default: float = 0.0, cap: float = 10_000_000.0) -> float:
    try:
        f = float(val if val is not None else default)
    except (ValueError, TypeError, OverflowError):
        return default
    if not math.isfinite(f) or f < 0.0:
        return 0.0 if f < 0.0 else default
    return min(f, cap)


def calculate_print_quote(
    title: str,
    grams: float,
    print_seconds: int,
    filament_cost_per_kg: float = 60.0,
    waste_pct: float = 8.0,
    energy_rate_kwh: float = 1.15,
    avg_watts: float = 95.0,
    depreciation_pln_h: float = 1.50,
    prep_minutes: float = 10.0,
    labor_rate_pln_h: float = 40.0,
    failure_risk_pct: float = 10.0,
    friend_markup_pct: float = 15.0,
    client_markup_pct: float = 120.0,
    quantity: int = 1,
    vat_pct: float = 0.0,
    lang: str = "en",
    currency: str = "PLN",
) -> dict[str, Any]:
    """Calculate detailed 3D print quote for both friends and commercial clients."""
    qty = max(1, min(100_000, int(_finite_nonneg(quantity, default=1.0, cap=100_000.0) or 1)))
    clamped_grams = _finite_nonneg(grams, default=0.0, cap=500_000.0)
    clamped_sec = int(_finite_nonneg(print_seconds, default=0.0, cap=31_536_000.0))
    fil_rate = _finite_nonneg(filament_cost_per_kg, default=60.0, cap=100_000.0)
    clamped_waste = _finite_nonneg(waste_pct, default=8.0, cap=500.0)
    en_rate = _finite_nonneg(energy_rate_kwh, default=1.15, cap=1_000.0)
    watts = _finite_nonneg(avg_watts, default=95.0, cap=50_000.0)
    depr_h = _finite_nonneg(depreciation_pln_h, default=1.50, cap=10_000.0)
    prep_m = _finite_nonneg(prep_minutes, default=10.0, cap=10_000.0)
    labor_h = _finite_nonneg(labor_rate_pln_h, default=40.0, cap=10_000.0)
    risk_pct = _finite_nonneg(failure_risk_pct, default=10.0, cap=500.0)
    f_markup = _finite_nonneg(friend_markup_pct, default=15.0, cap=5_000.0)
    c_markup = _finite_nonneg(client_markup_pct, default=120.0, cap=5_000.0)
    v_pct = _finite_nonneg(vat_pct, default=0.0, cap=100.0)

    is_zero_inputs = clamped_grams <= 0.0 and clamped_sec <= 0
    if is_zero_inputs:
        hours = 0.0
        eff_grams = 0.0
    else:
        hours = max(0.05, clamped_sec / 3600.0) if clamped_sec > 0 else max(0.1, (max(0.1, clamped_grams) / 18.0))
        eff_grams = max(0.1, clamped_grams) * (1.0 + clamped_waste / 100.0)

    # Unit costs (1 pc)
    filament_pln = (eff_grams / 1000.0) * fil_rate
    kwh = hours * (watts / 1000.0)
    energy_pln = kwh * en_rate
    machine_wear_pln = hours * depr_h
    labor_pln = 0.0 if is_zero_inputs and prep_m == 0.0 else (prep_m / 60.0) * labor_h

    raw_direct = filament_pln + energy_pln + machine_wear_pln
    risk_buffer_pln = raw_direct * (risk_pct / 100.0)
    base_unit_cost = raw_direct + risk_buffer_pln

    # 1. Friend price ("Po koleżeńsku": direct + wear + risk + small buffer, no hourly labor markup)
    raw_friend = base_unit_cost * (1.0 + f_markup / 100.0)
    friend_unit = round(max(2.0, raw_friend) if raw_friend > 0.0 else 0.0, 2)
    friend_total = round(friend_unit * qty, 2)

    # 2. Commercial client price (includes labor + commercial margin + optional VAT)
    commercial_base = base_unit_cost + labor_pln
    raw_client = commercial_base * (1.0 + c_markup / 100.0)
    client_unit_net = round(max(10.0, raw_client) if raw_client > 0.0 else 0.0, 2)
    # Volume discount for 5+ and 10+ pcs
    vol_discount = 0.90 if qty >= 10 else (0.95 if qty >= 5 else 1.0)
    client_unit_net = round(client_unit_net * vol_discount, 2)
    client_unit_gross = round(client_unit_net * (1.0 + v_pct / 100.0), 2)
    client_total_gross = round(client_unit_gross * qty, 2)
    profit_total = round((client_unit_net - base_unit_cost) * qty, 2)

    total_mins = 0 if is_zero_inputs else max(1, int(round(hours * 60)))
    hrs_int, mins_int = divmod(total_mins, 60)
    time_str = f"{hrs_int}h {mins_int}m" if hrs_int > 0 else f"{mins_int} min"

    is_pl = str(lang or "en").strip().lower().startswith("pl")
    eff_cur = str(currency or "PLN").strip().upper() or "PLN"
    if eff_cur not in FX_RATES_FROM_PLN:
        eff_cur = "PLN"
    fx_rate = FX_RATES_FROM_PLN[eff_cur]
    unit_sym = "zł" if (eff_cur == "PLN" and is_pl) else eff_cur
    f_u_disp = convert_pln(friend_unit, eff_cur)
    f_tot_disp = convert_pln(friend_total, eff_cur)
    c_u_disp = convert_pln(client_unit_gross, eff_cur)
    c_tot_disp = convert_pln(client_total_gross, eff_cur)

    clean_title = str(title or ("Wydruk 3D" if is_pl else "3D Print")).strip() or ("Wydruk 3D" if is_pl else "3D Print")
    if is_pl:
        share_text = (
            f"🖨️ Wycena druku 3D: {clean_title}\n"
            f"• Ilość: {qty} szt. | Materiał: ~{eff_grams * qty:.0f} g | Czas druku: ~{time_str}/szt.\n"
            f"• 🤝 Cena po koleżeńsku: {f_u_disp:.2f} {unit_sym}/szt. (razem: {f_tot_disp:.2f} {unit_sym})\n"
            f"• 💼 Cena standardowa (z obróbką): {c_u_disp:.2f} {unit_sym}/szt. (razem: {c_tot_disp:.2f} {unit_sym})"
        )
    else:
        share_text = (
            f"🖨️ 3D Print Quote: {clean_title}\n"
            f"• Qty: {qty} pcs | Material: ~{eff_grams * qty:.0f} g | Print time: ~{time_str}/pc\n"
            f"• 🤝 Friend price: {f_u_disp:.2f} {unit_sym}/pc (total: {f_tot_disp:.2f} {unit_sym})\n"
            f"• 💼 Standard price (incl. prep): {c_u_disp:.2f} {unit_sym}/pc (total: {c_tot_disp:.2f} {unit_sym})"
        )

    return {
        "title": clean_title,
        "quantity": qty,
        "currency": eff_cur,
        "fx_rate": fx_rate,
        "hours_per_unit": round(hours, 2),
        "effective_grams_per_unit": round(eff_grams, 1),
        "breakdown_unit": {
            "filament_pln": round(filament_pln, 2),
            "energy_pln": round(energy_pln, 2),
            "energy_kwh": round(kwh, 3),
            "machine_wear_pln": round(machine_wear_pln, 2),
            "risk_buffer_pln": round(risk_buffer_pln, 2),
            "labor_pln": round(labor_pln, 2),
            "raw_cost_pln": round(base_unit_cost, 2),
        },
        "friend_unit_pln": friend_unit,
        "friend_total_pln": friend_total,
        "client_unit_net_pln": client_unit_net,
        "client_unit_gross_pln": client_unit_gross,
        "client_total_pln": client_total_gross,
        "client": {
            "unit_net_pln": client_unit_net,
            "unit_gross_pln": client_unit_gross,
            "total_pln": client_total_gross,
            "unit_gross_display": c_u_disp,
            "total_display": c_tot_disp,
        },
        "friend": {
            "unit_pln": friend_unit,
            "total_pln": friend_total,
            "unit_display": f_u_disp,
            "total_display": f_tot_disp,
        },
        "vat_pct": round(v_pct, 2),
        "estimated_profit_pln": profit_total,
        "share_text": share_text,
    }


def render_printable_qr_labels_html(spools: list[dict[str, Any]], host_url: str, lang: str = "en") -> str:
    is_pl = str(lang or "en").strip().lower().startswith("pl")
    cards_html = []
    safe_host = host_url.rstrip("/")
    materials_seen: list[str] = []
    for sp in spools:
        sid = int(sp["id"])
        quick_url = f"{safe_host}/s/{sid}"
        deep_uri = f"spoolpilot://spool/{sid}"
        qr_uri = make_qr_data_uri(quick_url)
        dr = sp.get("drying") or {}
        raw_mat = str(sp.get("material") or "PLA").strip()
        if raw_mat and raw_mat not in materials_seen:
            materials_seen.append(raw_mat)
        esc_brand = html.escape(str(sp.get("brand") or "SpoolPilot"), quote=True)
        esc_mat = html.escape(raw_mat, quote=True)
        esc_sub = html.escape(str(sp.get("subtype") or ""), quote=True)
        esc_col = html.escape(str(sp.get("color_name") or ""), quote=True)
        esc_url = html.escape(quick_url, quote=True)
        esc_deep = html.escape(deep_uri, quote=True)
        esc_ean = html.escape(str(sp.get("ean_barcode") or ""), quote=True)
        safe_hex = _safe_hex_color(sp.get("hex"))
        core_w = float(sp.get("core_weight")) if sp.get("core_weight") is not None else 250.0
        rec_c = int(dr.get("recommended_temp_c") or 55)
        rec_h = float(dr.get("recommended_hours") or 6.0)
        is_refill = bool(sp.get("is_refill"))
        fmt_badge = ("♻️ Refill" if is_refill else ("🧵 Szpula" if is_pl else "🧵 Spool"))
        noz_t = sp.get("nozzle_temp")
        bed_t = sp.get("bed_temp")
        temp_parts: list[str] = []
        if noz_t is not None and str(noz_t).strip() != "":
            temp_parts.append(f"{int(round(float(noz_t)))}°C")
        if bed_t is not None and str(bed_t).strip() != "":
            temp_parts.append(f"{int(round(float(bed_t)))}°C")
        temp_line = f" • 🌡️ {'/'.join(temp_parts)}" if temp_parts else ""
        tare_lbl = "Tara" if is_pl else "Tare"
        dry_lbl = "Suszenie" if is_pl else "Dry"

        cards_html.append(
            f"""
            <div class="label-card" data-mat="{esc_mat}" data-id="{sid}">
              <input type="checkbox" class="sel-chk" checked onchange="toggleCardPrint(this)" title="{'Uwzględnij na wydruku' if is_pl else 'Include in print'}" />
              <div class="color-rail" style="background:{safe_hex}"></div>
              <img class="qr" src="{qr_uri}" alt="QR" />
              <div class="info">
                <div class="brand">🟢 SpoolPilot • {esc_brand} • #{sid} <span class="fmt-pill">{fmt_badge}</span></div>
                <div class="mat">
                  <span class="swatch" style="background:{safe_hex}"></span>
                  <span>{esc_mat} {esc_sub}</span>
                </div>
                <div class="col">{esc_col}</div>
                <div class="meta">{tare_lbl}: <strong>{core_w:.0f} g</strong> • {dry_lbl}: <strong>{rec_c}°C/{rec_h:.0f}h</strong>{temp_line}</div>
                {f'<div class="meta ean-line">EAN: <code>{esc_ean}</code></div>' if esc_ean else ''}
                <div class="nfc-hint">QR: <code>{esc_url}</code><br>NFC: <code>{esc_deep}</code></div>
              </div>
            </div>
            """
        )

    page_title = (
        "SpoolPilot — Etykiety QR i NFC (A4 / PDF)"
        if is_pl
        else "SpoolPilot — Printable Spool QR & NFC Label Sheet (A4 / PDF)"
    )
    hdr_title = (
        "🏷️ SpoolPilot — Etykiety QR i NFC do druku (A4 / PDF)"
        if is_pl
        else "🏷️ SpoolPilot — A4 Printable Spool QR & NFC Sticker Sheet (PDF)"
    )
    hdr_sub = (
        "Wybierz rozmiar naklejek, zaznacz szpule i kliknij Drukuj / Zapisz jako PDF • Zeskanuj telefonem w SpoolPilot Android"
        if is_pl
        else "Pick sticker size, select spools, and click Print / Save as PDF • Scan with SpoolPilot Android app"
    )
    print_btn = "🖨️ Drukuj / Zapisz PDF (A4)" if is_pl else "🖨️ Print / Save PDF (A4)"
    mat_opts = "".join(f'<option value="{html.escape(m, quote=True)}">{html.escape(m)}</option>' for m in sorted(materials_seen))

    return f"""<!DOCTYPE html>
<html lang="{'pl' if is_pl else 'en'}">
<head>
<meta charset="UTF-8">
<title>{page_title}</title>
<style>
  @page {{ size: A4 portrait; margin: 8mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: Segoe UI, Arial, sans-serif; margin: 16px; color: #111; background: #f1f5f9; }}
  .toolbar {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; margin: 0 auto 14px; max-width: 210mm; padding: 12px 16px; background: #0f172a; color: #fff; border-radius: 10px; }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 0 auto 14px; max-width: 210mm; padding: 10px 14px; background: #fff; border: 1px solid #cbd5e1; border-radius: 10px; font-size: 13px; }}
  .controls select, .controls button {{ padding: 6px 10px; border-radius: 7px; border: 1px solid #cbd5e1; background: #f8fafc; font-weight: 600; cursor: pointer; }}
  .controls button.act {{ background: #00ae42; color: #fff; border-color: #00ae42; }}
  .btn {{ background: #00ae42; color: #fff; border: none; padding: 9px 16px; border-radius: 7px; font-weight: 700; cursor: pointer; }}
  .grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; max-width: 210mm; margin: 0 auto; }}
  .grid.mode-shelf {{ grid-template-columns: repeat(3, 1fr); gap: 6px; }}
  .grid.mode-spool35 {{ grid-template-columns: repeat(4, 1fr); gap: 6px; }}
  .label-card {{ position: relative; display: flex; gap: 9px; align-items: center; border: 1.4px solid #334155; border-radius: 8px; padding: 8px 8px 8px 12px; background: #fff; page-break-inside: avoid; break-inside: avoid; overflow: hidden; }}
  .label-card.excluded {{ opacity: 0.32; border-style: dashed; }}
  .color-rail {{ position: absolute; left: 0; top: 0; bottom: 0; width: 6px; border-right: 1px solid rgba(0,0,0,0.18); }}
  .sel-chk {{ position: absolute; top: 5px; right: 6px; width: 15px; height: 15px; accent-color: #00ae42; cursor: pointer; }}
  .qr {{ width: 88px; height: 88px; flex-shrink: 0; }}
  .info {{ min-width: 0; flex: 1; }}
  .brand {{ font-size: 10px; color: #475569; font-weight: 700; text-transform: uppercase; padding-right: 18px; }}
  .fmt-pill {{ display: inline-block; background: #e2e8f0; color: #0f172a; padding: 1px 5px; border-radius: 99px; font-size: 9px; text-transform: none; }}
  .mat {{ font-size: 14px; font-weight: 800; display: flex; align-items: center; gap: 5px; margin: 2px 0; }}
  .swatch {{ width: 13px; height: 13px; border-radius: 50%; border: 1px solid #333; display: inline-block; flex-shrink: 0; }}
  .col {{ font-size: 12.5px; font-weight: 700; margin-bottom: 3px; }}
  .meta {{ font-size: 10.5px; color: #334155; }}
  .nfc-hint {{ font-size: 8.8px; color: #64748b; margin-top: 3px; word-break: break-all; line-height: 1.3; }}
  .grid.mode-shelf .qr {{ width: 66px; height: 66px; }}
  .grid.mode-shelf .mat {{ font-size: 12px; }}
  .grid.mode-shelf .nfc-hint {{ display: none; }}
  .grid.mode-spool35 .label-card {{ flex-direction: column; text-align: center; padding: 8px 6px 6px; gap: 4px; border-radius: 10px; }}
  .grid.mode-spool35 .color-rail {{ right: 0; bottom: auto; width: auto; height: 6px; border-right: none; border-bottom: 1px solid rgba(0,0,0,0.18); }}
  .grid.mode-spool35 .qr {{ width: 78px; height: 78px; }}
  .grid.mode-spool35 .brand {{ padding-right: 0; font-size: 9px; }}
  .grid.mode-spool35 .mat {{ justify-content: center; font-size: 11.5px; }}
  .grid.mode-spool35 .col {{ font-size: 11px; margin-bottom: 1px; }}
  .grid.mode-spool35 .nfc-hint, .grid.mode-spool35 .ean-line {{ display: none; }}
  @media print {{
    body {{ background: #fff; margin: 0; }}
    .toolbar, .controls, .sel-chk {{ display: none !important; }}
    .label-card.excluded, .label-card.filtered-out {{ display: none !important; }}
  }}
</style>
</head>
<body>
  <div class="toolbar">
    <div>
      <strong>{hdr_title}</strong>
      <div style="font-size:12px;opacity:0.82">{hdr_sub}</div>
    </div>
    <button class="btn" onclick="window.print()">{print_btn}</button>
  </div>
  <div class="controls">
    <span><strong>{'Rozmiar:' if is_pl else 'Layout:'}</strong></span>
    <button type="button" id="m-box" class="act" onclick="setMode('box')">🏷️ {'Pudełko / Worek (2 kol.)' if is_pl else 'Box / Bag (2-col)'}</button>
    <button type="button" id="m-shelf" onclick="setMode('shelf')">📋 {'Półka (3 kol.)' if is_pl else 'Shelf (3-col)'}</button>
    <button type="button" id="m-spool35" onclick="setMode('spool35')">🟢 {'Bok szpuli 35mm (4 kol.)' if is_pl else 'Spool Rim 35mm (4-col)'}</button>
    <select id="mat-flt" onchange="applyMatFilter()">
      <option value="">{'Wszystkie materiały' if is_pl else 'All materials'} ({len(spools)})</option>
      {mat_opts}
    </select>
    <button type="button" onclick="selectAllVisible(true)">☑️ {'Zaznacz' if is_pl else 'Select all'}</button>
    <button type="button" onclick="selectAllVisible(false)">⬜ {'Odznacz' if is_pl else 'Clear'}</button>
    <span id="sel-cnt" style="margin-left:auto;font-weight:700;color:#0f172a"></span>
  </div>
  <div id="label-grid" class="grid">{''.join(cards_html)}</div>
  <script>
    function setMode(m) {{
      const g = document.getElementById('label-grid');
      g.className = 'grid' + (m === 'shelf' ? ' mode-shelf' : m === 'spool35' ? ' mode-spool35' : '');
      ['box','shelf','spool35'].forEach(k => document.getElementById('m-'+k).classList.toggle('act', k === m));
    }}
    function toggleCardPrint(chk) {{
      chk.closest('.label-card').classList.toggle('excluded', !chk.checked);
      updateCount();
    }}
    function applyMatFilter() {{
      const m = document.getElementById('mat-flt').value;
      document.querySelectorAll('.label-card').forEach(c => {{
        const hide = Boolean(m && c.dataset.mat !== m);
        c.classList.toggle('filtered-out', hide);
        c.style.display = hide ? 'none' : '';
      }});
      updateCount();
    }}
    function selectAllVisible(flag) {{
      document.querySelectorAll('.label-card:not(.filtered-out)').forEach(c => {{
        const chk = c.querySelector('.sel-chk');
        if (chk) {{ chk.checked = flag; c.classList.toggle('excluded', !flag); }}
      }});
      updateCount();
    }}
    function updateCount() {{
      const vis = [...document.querySelectorAll('.label-card:not(.filtered-out)')];
      const sel = vis.filter(c => !c.classList.contains('excluded')).length;
      document.getElementById('sel-cnt').textContent = ({'true' if is_pl else 'false'} ? 'Do druku: ' : 'To print: ') + sel + '/' + vis.length;
    }}
    updateCount();
  </script>
</body>
</html>"""


def render_quick_spool_nfc_page(
    spool: dict[str, Any], slots: list[dict[str, Any]] | None = None, lang: str = "en"
) -> str:
    is_pl = str(lang or "en").strip().lower().startswith("pl")
    dr = spool.get("drying") or {}
    sid = int(spool["id"])
    esc_brand = html.escape(str(spool.get("brand") or "SpoolPilot"), quote=True)
    esc_mat = html.escape(str(spool.get("material") or "PLA"), quote=True)
    esc_sub = html.escape(str(spool.get("subtype") or ""), quote=True)
    esc_col = html.escape(str(spool.get("color_name") or ""), quote=True)
    esc_dry_lbl = html.escape(str((dr.get("label_pl") if is_pl else dr.get("label")) or dr.get("label_pl") or ""), quote=True)
    safe_hex = _safe_hex_color(spool.get("hex"))
    rem_g = float(spool.get("remaining_g") or 0.0)
    core_w = (float(spool.get("core_weight")) if spool.get("core_weight") is not None else 250.0)
    gross_est = round(float(spool.get("gross_estimate_g") or (rem_g + core_w)))
    rec_h = float(dr.get("recommended_hours") or 8.0)
    rec_c = int(dr.get("recommended_temp_c") or 65)
    app_deep_link = f"spoolpilot://spool/{sid}"

    slot_buttons_html: list[str] = []
    if slots:
        for sl in slots:
            ams_id = int(sl.get("ams_id") or 0)
            slot_id = int(sl.get("slot_id") or 0)
            raw_lbl = str(sl.get("title") or f"Slot {ams_id}:{slot_id + 1}")
            is_ext = bool(sl.get("is_external"))
            esc_lbl = html.escape(raw_lbl, quote=True)
            js_lbl = html.escape(json.dumps(raw_lbl, ensure_ascii=False), quote=True)
            span_style = ' style="grid-column: span 2"' if is_ext else ""
            slot_buttons_html.append(
                f'<button class="btn"{span_style} onclick="assignTo({ams_id}, {slot_id}, {js_lbl})">{esc_lbl}</button>'
            )
    else:
        ext_txt = "Zamontowana / Zewnętrzna" if is_pl else "Mounted / External Spool"
        slot_buttons_html = [
            '<button class="btn" onclick="assignTo(0, 0, \'AMS A1\')">AMS A1</button>',
            '<button class="btn" onclick="assignTo(0, 1, \'AMS A2\')">AMS A2</button>',
            '<button class="btn" onclick="assignTo(0, 2, \'AMS A3\')">AMS A3</button>',
            '<button class="btn" onclick="assignTo(0, 3, \'AMS A4\')">AMS A4</button>',
            f'<button class="btn" style="grid-column: span 2" onclick="assignTo(255, 0, \'{ext_txt}\')">{ext_txt}</button>',
        ]

    txt_open_app = "📲 Otwórz w aplikacji SpoolPilot Android" if is_pl else "📲 Open in SpoolPilot Android App"
    txt_dried = (
        f"🔥 Właśnie wyjąłem z suszarki ({rec_h:.0f}h / {rec_c}°C)"
        if is_pl
        else f"🔥 Just Dried ({rec_h:.0f}h / {rec_c}°C)"
    )
    txt_weigh = (
        f"⚖️ Zważ teraz na wadze (tara {core_w:.0f} g)"
        if is_pl
        else f"⚖️ Weigh on Kitchen Scale (tare {core_w:.0f} g)"
    )
    txt_assign_hdr = "🎯 Załaduj jednym dotknięciem do slotu:" if is_pl else "🎯 1-Tap Assign to Slot / Printer:"
    txt_back = "← Otwórz pełny panel SpoolPilot" if is_pl else "← Open Full SpoolPilot Dashboard"
    txt_weigh_prompt = (
        f"Wpisz wagę CAŁEJ szpuli na wadze (brutto z rolką {core_w:.0f}g):"
        if is_pl
        else f"Enter GROSS spool weight on scale (including {core_w:.0f}g empty reel):"
    )
    txt_dried_ok = "✅ Zapisano świeże suszenie!" if is_pl else "✅ Fresh drying recorded!"
    txt_weigh_ok = "✅ Zaktualizowano stan:" if is_pl else "✅ Net weight updated:"
    txt_assign_ok = "🎯 Przypisano szpulę do:" if is_pl else "🎯 Assigned spool to:"

    return f"""<!DOCTYPE html>
<html lang="{'pl' if is_pl else 'en'}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>SpoolPilot • {esc_mat} {esc_col} (#{sid})</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, sans-serif; background: #0a0e13; color: #eef2f7; padding: 18px; max-width: 460px; margin: 0 auto; }}
  .card {{ background: #131a24; border: 1px solid #243144; border-radius: 18px; padding: 20px; text-align: center; }}
  .ring {{ width: 72px; height: 72px; border-radius: 50%; background: {safe_hex}; margin: 0 auto 12px; border: 4px solid rgba(255,255,255,0.25); box-shadow: inset 0 0 0 14px rgba(10,14,19,0.55); }}
  h1 {{ font-size: 1.25rem; margin: 0 0 4px; }}
  .rem {{ font-size: 2rem; font-weight: 800; color: #4ade80; margin: 10px 0 4px; }}
  .muted {{ color: #8b9bb0; font-size: 0.85rem; }}
  .btn {{ display: block; width: 100%; box-sizing: border-box; text-decoration: none; padding: 14px; margin-top: 10px; border-radius: 12px; border: 1px solid #2a3a50; background: #1a2332; color: #fff; font-size: 0.96rem; font-weight: 700; cursor: pointer; }}
  .btn-primary {{ background: #00ae42; border-color: #00ae42; }}
  .btn-app {{ background: rgba(56,189,248,0.16); border-color: rgba(56,189,248,0.55); color: #7dd3fc; }}
  .slots {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 10px; }}
  .slots button {{ padding: 11px 6px; font-size: 0.82rem; margin: 0; }}
  .msg {{ margin-top: 12px; color: #4ade80; font-weight: 700; min-height: 22px; }}
</style>
</head>
<body>
  <div class="card">
    <div class="ring"></div>
    <div class="muted">🟢 SpoolPilot • #{sid} • {esc_brand}</div>
    <h1>{esc_mat} {esc_sub} — {esc_col}</h1>
    <div class="rem" id="rem-val">{rem_g:.0f} g</div>
    <div class="muted" id="dry-lbl">{esc_dry_lbl}</div>

    <a class="btn btn-app" href="{app_deep_link}">{txt_open_app}</a>

    <button class="btn btn-primary" onclick="justDried()">
      {txt_dried}
    </button>
    <button class="btn" onclick="weighNow()">
      {txt_weigh}
    </button>

    <div class="muted" style="margin-top:16px;font-weight:700">{txt_assign_hdr}</div>
    <div class="slots">
      {''.join(slot_buttons_html)}
    </div>

    <div id="msg" class="msg"></div>
    <a href="/" style="display:inline-block;margin-top:14px;color:#38bdf8;text-decoration:none;font-size:0.85rem">{txt_back}</a>
  </div>
<script>
const sid = {sid};
const recH = {rec_h};
const recC = {rec_c};
const coreW = {core_w};

async function justDried() {{
  const msgEl = document.getElementById('msg');
  try {{
    const resp = await fetch(`/api/spools/${{sid}}/dry`, {{
      method: 'POST', headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{ duration_hours: recH, temp_c: recC, notes: 'QR/NFC Quick Action' }})
    }});
    const r = await resp.json().catch(() => ({{}}));
    if (!resp.ok) throw new Error(r.detail || ('HTTP ' + resp.status));
    document.getElementById('dry-lbl').textContent = (r.drying && (r.drying.label || r.drying.label_pl)) || '';
    msgEl.style.color = '#4ade80';
    msgEl.textContent = {json.dumps(txt_dried_ok)};
  }} catch (err) {{
    msgEl.style.color = '#f87171';
    msgEl.textContent = '⚠️ ' + (err.message || String(err));
  }}
}}

async function weighNow() {{
  const gRaw = prompt({json.dumps(txt_weigh_prompt)}, '{gross_est}');
  if (!gRaw) return;
  const cleaned = String(gRaw).trim().replace(',', '.').replace(/[^0-9.-]/g, '');
  const parsed = cleaned !== '' ? Number(cleaned) : NaN;
  const msgEl = document.getElementById('msg');
  if (!Number.isFinite(parsed) || parsed < 0) {{
    msgEl.style.color = '#f87171';
    msgEl.textContent = {'"⚠️ Wpisz poprawną wagę w gramach (np. 850)." ' if is_pl else '"⚠️ Enter a valid weight in grams (e.g. 850)."'};
    return;
  }}
  try {{
    const resp = await fetch(`/api/spools/${{sid}}/weigh`, {{
      method: 'POST', headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{ gross_weight_g: parsed, core_weight_g: coreW }})
    }});
    const r = await resp.json().catch(() => ({{}}));
    if (!resp.ok || typeof r.remaining_g !== 'number') throw new Error(r.detail || ('HTTP ' + resp.status));
    document.getElementById('rem-val').textContent = Math.round(r.remaining_g) + ' g';
    msgEl.style.color = '#4ade80';
    msgEl.textContent = {json.dumps(txt_weigh_ok)} + ' ' + r.remaining_g.toFixed(1) + ' g!';
  }} catch (err) {{
    msgEl.style.color = '#f87171';
    msgEl.textContent = '⚠️ ' + (err.message || String(err));
  }}
}}

async function assignTo(amsId, slotId, label) {{
  const msgEl = document.getElementById('msg');
  try {{
    const resp = await fetch('/api/slots/assign', {{
      method: 'POST', headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{ ams_id: amsId, slot_id: slotId, spool_id: sid, manual_lock: {'false' if spool.get('is_rfid') else 'true'} }})
    }});
    const r = await resp.json().catch(() => ({{}}));
    if (!resp.ok) throw new Error(r.detail || ('HTTP ' + resp.status));
    msgEl.style.color = '#4ade80';
    msgEl.textContent = {json.dumps(txt_assign_ok)} + ' ' + label + '!';
  }} catch (err) {{
    msgEl.style.color = '#f87171';
    msgEl.textContent = '⚠️ ' + (err.message || String(err));
  }}
}}
</script>
</body>
</html>"""


def render_mobile_pair_landing_page(
    lan_url: str,
    tailscale_url: str,
    pair_token: str,
    printer_name: str = "3D Printer",
    spools_count: int = 0,
    lang: str = "en",
) -> str:
    """Renders the 1-tap Mobile QR Pairing landing page when scanned with Android's system camera."""
    from urllib.parse import urlencode

    is_pl = str(lang or "en").strip().lower().startswith("pl")
    qs = urlencode({"lan": lan_url, "ts": tailscale_url or "", "t": pair_token})
    deep_link = f"spoolpilot://pair?{qs}"
    intent_link = f"intent://pair?{qs}#Intent;scheme=spoolpilot;package=app.bambuspool;end"

    esc_pr = html.escape(printer_name or "SpoolPilot PC", quote=True)
    esc_lan = html.escape(lan_url, quote=True)
    esc_ts = html.escape(tailscale_url, quote=True) if tailscale_url else ""

    hdr = "📱 Parowanie SpoolPilot Android z PC" if is_pl else "📱 Pair SpoolPilot Android with PC"
    sub = (
        f"Wykryto serwer PC: <strong>{esc_pr}</strong> • Szpule w magazynie: <strong>{spools_count}</strong>"
        if is_pl
        else f"PC Server detected: <strong>{esc_pr}</strong> • Spools in inventory: <strong>{spools_count}</strong>"
    )
    btn_pair = "⚡ Połącz automatycznie w aplikacji SpoolPilot" if is_pl else "⚡ Connect Automatically in SpoolPilot App"
    btn_apk = (
        "📥 Nie masz jeszcze aplikacji? Pobierz SpoolPilot APK"
        if is_pl
        else "📥 Need the app? Download SpoolPilot APK"
    )
    hint = (
        "Jeśli aplikacja SpoolPilot jest już zainstalowana na telefonie, otworzy się automatycznie i pobierze pełną konfigurację drukarek, szpul oraz sieci."
        if is_pl
        else "If SpoolPilot is installed on your phone, it will open automatically and import your printers, spools, and network settings."
    )

    ts_line = f"<div style='margin-top:4px;color:#c4b5fd'>🛡️ Tailscale VPN: <code>{esc_ts}</code></div>" if esc_ts else ""

    return f"""<!DOCTYPE html>
<html lang="{'pl' if is_pl else 'en'}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>SpoolPilot — QR Pairing</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif; background: #090d14; color: #f8fafc; padding: 20px; max-width: 460px; margin: 0 auto; }}
  .card {{ background: #131b26; border: 1.5px solid rgba(0,174,66,0.55); border-radius: 20px; padding: 22px; text-align: center; box-shadow: 0 18px 40px rgba(0,0,0,0.45); }}
  .logo {{ width: 64px; height: 64px; border-radius: 18px; background: rgba(0,174,66,0.18); border: 2px solid #00ae42; display: flex; align-items: center; justify-content: center; font-size: 30px; margin: 0 auto 12px; }}
  h1 {{ font-size: 1.2rem; margin: 0 0 8px; }}
  .muted {{ color: #94a3b8; font-size: 0.86rem; line-height: 1.45; }}
  .net-box {{ background: #0c1118; border: 1px solid #1e293b; border-radius: 12px; padding: 10px 12px; margin: 14px 0; font-size: 0.8rem; color: #86efac; word-break: break-all; }}
  .btn {{ display: block; width: 100%; box-sizing: border-box; text-decoration: none; padding: 14px 16px; margin-top: 10px; border-radius: 12px; font-weight: 800; font-size: 0.95rem; cursor: pointer; border: 1px solid #2a3a50; background: #1a2433; color: #f8fafc; }}
  .btn-p {{ background: #00ae42; border-color: #00c84d; color: #05130a; }}
</style>
</head>
<body>
  <div class="card">
    <div class="logo">🟢</div>
    <h1>{hdr}</h1>
    <div class="muted">{sub}</div>
    <div class="net-box">
      🏠 Wi-Fi LAN: <code>{esc_lan}</code>
      {ts_line}
    </div>
    <a id="btn-deep" class="btn btn-p" href="{html.escape(deep_link, quote=True)}">{btn_pair}</a>
    <a class="btn" href="/download/apk">{btn_apk}</a>
    <p class="muted" style="margin-top:14px;font-size:0.78rem">{hint}</p>
  </div>
<script>
  setTimeout(function() {{
    window.location.href = {json.dumps(deep_link)};
  }}, 250);
  document.getElementById('btn-deep').addEventListener('click', function() {{
    setTimeout(function() {{
      window.location.href = {json.dumps(intent_link)};
    }}, 600);
  }});
</script>
</body>
</html>"""


def render_printable_quote_sheet_html(
    quote: dict[str, Any],
    client_name: str = "Client",
    mode: str = "client",
    printer_name: str = "3D Printer",
    lang: str = "en",
    currency: str = "PLN",
) -> str:
    """Renders a clean A4/PDF printable EN/PL Quote & Order Specification sheet."""
    is_pl = str(lang or "en").strip().lower().startswith("pl")
    is_friend = str(mode or "client").strip().lower() == "friend"
    cur_raw = str(currency or "PLN").strip().upper()[:8] or "PLN"
    if cur_raw not in FX_RATES_FROM_PLN:
        cur_raw = "PLN"
    cur = html.escape(cur_raw, quote=True)
    title = html.escape(str(quote.get("title") or ("Wydruk 3D" if is_pl else "3D Print")), quote=True)
    cname = html.escape(str(client_name or ("Klient" if is_pl else "Client")), quote=True)
    pname = html.escape(str(printer_name or "3D Printer"), quote=True)
    qty = max(1, int(quote.get("quantity") or 1))
    hrs = max(0.0, float(quote.get("hours_per_unit") or 0.0))
    grams = max(0.0, float(quote.get("effective_grams_per_unit") or 0.0))
    total_pln = convert_pln(float((quote.get("friend_total_pln") if is_friend else quote.get("client_total_pln")) or 0.0), cur_raw)
    unit_pln = convert_pln(float((quote.get("friend_unit_pln") if is_friend else quote.get("client_unit_gross_pln")) or 0.0), cur_raw)
    unit_net_pln = convert_pln(float((quote.get("friend_unit_pln") if is_friend else quote.get("client_unit_net_pln")) or 0.0), cur_raw)
    vat_pct = 0.0 if is_friend else max(0.0, float(quote.get("vat_pct") or 0.0))
    b = quote.get("breakdown_unit") or {}
    fil_u = convert_pln(float(b.get("filament_pln") or 0.0), cur_raw)
    en_wear_u = convert_pln(float(b.get("energy_pln") or 0.0) + float(b.get("machine_wear_pln") or 0.0), cur_raw)
    base_direct_u = fil_u + en_wear_u
    vat_u = max(0.0, round(unit_pln - unit_net_pln, 2)) if vat_pct > 0 else 0.0
    vat_tot = max(0.0, round(total_pln - round(unit_net_pln * qty, 2), 2)) if vat_pct > 0 else 0.0
    net_tot = round(total_pln - vat_tot, 2)
    raw_service_u = round(unit_net_pln - base_direct_u, 2)
    raw_service_tot = round(net_tot - base_direct_u * qty, 2)
    discount_u = abs(raw_service_u) if raw_service_u < -0.005 else 0.0
    discount_tot = abs(raw_service_tot) if raw_service_tot < -0.005 else 0.0
    service_u = max(0.0, raw_service_u)
    service_tot = max(0.0, raw_service_tot)

    lbl_doc_title = f"Wycena druku 3D — {title}" if is_pl else f"3D Print Quote — {title}"
    lbl_print_btn = "🖨️ Drukuj / Zapisz jako PDF" if is_pl else "🖨️ Print / Save as PDF"
    lbl_brand = "🟢 SpoolPilot — Specyfikacja i Wycena Druku 3D" if is_pl else "🟢 SpoolPilot — 3D Print Specification & Quote"
    lbl_sub = (
        f"Drukarka: {pname} (FDM) • Przygotowano dla: <strong>{cname}</strong>"
        if is_pl
        else f"Printer: {pname} (FDM) • Prepared for: <strong>{cname}</strong>"
    )
    lbl_spec = (
        f"Ilość sztuk: <strong>{qty} szt.</strong> • Szacowany czas druku 1 szt.: <strong>{hrs:.1f} godz.</strong> • Zużycie materiału z podporami: <strong>{grams:.1f} g / szt.</strong>"
        if is_pl
        else f"Quantity: <strong>{qty} pcs</strong> • Est. print time (1 pc): <strong>{hrs:.1f} h</strong> • Material incl. supports: <strong>{grams:.1f} g / pc</strong>"
    )
    th_item = "Pozycja kalkulacji" if is_pl else "Cost Item"
    th_unit = "Wartość (1 szt.)" if is_pl else "Unit (1 pc)"
    th_tot = f"Razem ({qty} szt.)" if is_pl else f"Total ({qty} pcs)"
    r_mat = "Materiał termoplastyczny 3D (z naddatkiem technologicznym)" if is_pl else "3D thermoplastic filament (incl. support/purge allowance)"
    r_en = (
        f"Energia elektryczna i praca maszyny ({float(b.get('energy_kwh') or 0):.2f} kWh/szt.)"
        if is_pl
        else f"Electricity & machine runtime ({float(b.get('energy_kwh') or 0):.2f} kWh/pc)"
    )
    r_lab = "Przygotowanie w slicerze, kalibracja, kontrola jakości i wykończenie" if is_pl else "Slicing setup, calibration, QC & post-processing"
    disc_pct = 10 if qty >= 10 else (5 if qty >= 5 else 0)
    r_disc = (
        f"Rabat ilościowy ({disc_pct}%)" if disc_pct else "Rabat"
    ) if is_pl else (
        f"Volume discount ({disc_pct}%)" if disc_pct else "Discount"
    )
    r_vat = f"Podatek VAT ({vat_pct:.0f}%)" if is_pl else f"VAT ({vat_pct:.0f}%)"
    if is_friend:
        r_sum = ("Wycena koleżeńska (zwrot kosztów)" if is_pl else "Friend / Cost-Share Total")
    else:
        r_sum = ("Podsumowanie wyceny brutto" if qty > 1 else "Cena jednostkowa brutto") if is_pl else ("Gross Quote Summary" if qty > 1 else "Gross Unit Price")
    u_sfx = "szt." if is_pl else "pc"
    lbl_total = "DO ZAPŁATY" if is_pl else "TOTAL DUE"
    disc_row_html = f"<tr><td>{r_disc}</td><td>-{discount_u:.2f} {cur}</td><td>-{discount_tot:.2f} {cur}</td></tr>" if discount_tot > 0 else ""
    vat_row_html = f"<tr><td>{r_vat}</td><td>{vat_u:.2f} {cur}</td><td>{vat_tot:.2f} {cur}</td></tr>" if vat_pct > 0 else ""

    return f"""<!DOCTYPE html>
<html lang="{'pl' if is_pl else 'en'}">
<head>
<meta charset="UTF-8" />
<title>{lbl_doc_title}</title>
<style>
  body {{ font-family: Segoe UI, Roboto, sans-serif; max-width: 760px; margin: 28px auto; padding: 24px; color: #111827; }}
  .top {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 3px solid #00ae42; padding-bottom: 14px; }}
  .brand {{ font-size: 1.4rem; font-weight: 800; color: #00ae42; }}
  .box {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 12px; padding: 16px; margin-top: 18px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 16px; }}
  th, td {{ padding: 10px 12px; border-bottom: 1px solid #e2e8f0; text-align: left; }}
  th {{ background: #f1f5f9; font-size: 0.85rem; text-transform: uppercase; color: #475569; }}
  .sum {{ font-size: 1.55rem; font-weight: 800; color: #00ae42; text-align: right; margin-top: 18px; }}
  .noprint {{ margin-bottom: 18px; }}
  @media print {{ .noprint {{ display: none; }} body {{ margin: 0; }} }}
</style>
</head>
<body>
  <div class="noprint">
    <button onclick="window.print()" style="background:#00ae42;color:#fff;border:none;padding:10px 18px;border-radius:8px;font-weight:700;cursor:pointer">{lbl_print_btn}</button>
  </div>
  <div class="top">
    <div>
      <div class="brand">{lbl_brand}</div>
      <div style="color:#64748b;font-size:0.9rem;margin-top:4px">{lbl_sub}</div>
    </div>
  </div>
  <div class="box">
    <h2 style="margin:0 0 6px">{title}</h2>
    <div style="color:#475569">{lbl_spec}</div>
  </div>
  <table>
    <thead><tr><th>{th_item}</th><th>{th_unit}</th><th>{th_tot}</th></tr></thead>
    <tbody>
      <tr><td>{r_mat}</td><td>{fil_u:.2f} {cur}</td><td>{fil_u * qty:.2f} {cur}</td></tr>
      <tr><td>{r_en}</td><td>{en_wear_u:.2f} {cur}</td><td>{en_wear_u * qty:.2f} {cur}</td></tr>
      <tr><td>{r_lab}</td><td>{service_u:.2f} {cur}</td><td>{service_tot:.2f} {cur}</td></tr>
      {disc_row_html}
      {vat_row_html}
      <tr><td><strong>{r_sum}</strong></td><td><strong>{unit_pln:.2f} {cur} / {u_sfx}</strong></td><td><strong>{total_pln:.2f} {cur}</strong></td></tr>
    </tbody>
  </table>
  <div class="sum">{lbl_total}: {total_pln:.2f} {cur}</div>
</body>
</html>"""
