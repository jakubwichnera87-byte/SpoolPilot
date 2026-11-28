"""QR / NFC Spool Quick-Action Labels & Commercial/Friend Print Pricing Calculator (PLN)."""

from __future__ import annotations

import base64
import html
import io
import json
import math
import re
import socket
from typing import Any

import qrcode


def get_local_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def _safe_hex_color(raw: Any, fallback: str = "#00AE42") -> str:
    s = str(raw or "").strip()
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", s):
        return s
    if re.fullmatch(r"[0-9A-Fa-f]{6,8}", s):
        return f"#{s[:6]}"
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
    except (ValueError, TypeError):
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
) -> dict[str, Any]:
    """Calculate detailed Polish 3D print quote for both friends and commercial clients."""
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

    hours = max(0.05, clamped_sec / 3600.0) if clamped_sec > 0 else max(0.1, (max(0.1, clamped_grams) / 18.0))
    eff_grams = max(0.1, clamped_grams) * (1.0 + clamped_waste / 100.0)

    # Unit costs (1 pc)
    filament_pln = (eff_grams / 1000.0) * fil_rate
    kwh = hours * (watts / 1000.0)
    energy_pln = kwh * en_rate
    machine_wear_pln = hours * depr_h
    labor_pln = (prep_m / 60.0) * labor_h

    raw_direct = filament_pln + energy_pln + machine_wear_pln
    risk_buffer_pln = raw_direct * (risk_pct / 100.0)
    base_unit_cost = raw_direct + risk_buffer_pln

    # 1. Friend price ("Po koleżeńsku": direct + wear + risk + small buffer, no hourly labor markup)
    friend_unit = round(max(2.0, base_unit_cost * (1.0 + f_markup / 100.0)), 2)
    friend_total = round(friend_unit * qty, 2)

    # 2. Commercial client price (includes labor + commercial margin + optional VAT)
    commercial_base = base_unit_cost + labor_pln
    client_unit_net = round(max(10.0, commercial_base * (1.0 + c_markup / 100.0)), 2)
    # Volume discount for 5+ and 10+ pcs
    vol_discount = 0.90 if qty >= 10 else (0.95 if qty >= 5 else 1.0)
    client_unit_net = round(client_unit_net * vol_discount, 2)
    client_unit_gross = round(client_unit_net * (1.0 + v_pct / 100.0), 2)
    client_total_gross = round(client_unit_gross * qty, 2)
    profit_total = round((client_unit_net - base_unit_cost) * qty, 2)

    hrs_int = int(hours)
    mins_int = int(round((hours - hrs_int) * 60))
    time_str = f"{hrs_int}h {mins_int}m" if hrs_int > 0 else f"{max(1, mins_int)} min"

    clean_title = str(title or "Wydruk 3D").strip() or "Wydruk 3D"
    share_text = (
        f"🖨️ Wycena druku 3D: {clean_title}\n"
        f"• Ilość: {qty} szt. | Materiał: ~{eff_grams * qty:.0f} g | Czas druku: ~{time_str}/szt.\n"
        f"• 🤝 Cena po koleżeńsku: {friend_unit:.2f} zł/szt. (razem: {friend_total:.2f} zł)\n"
        f"• 💼 Cena standardowa (z obróbką): {client_unit_gross:.2f} zł/szt. (razem: {client_total_gross:.2f} zł)"
    )

    return {
        "title": clean_title,
        "quantity": qty,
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
        "estimated_profit_pln": profit_total,
        "share_text": share_text,
    }


def render_printable_qr_labels_html(spools: list[dict[str, Any]], host_url: str) -> str:
    cards_html = []
    safe_host = host_url.rstrip("/")
    for sp in spools:
        sid = int(sp["id"])
        quick_url = f"{safe_host}/s/{sid}"
        qr_uri = make_qr_data_uri(quick_url)
        dr = sp.get("drying") or {}
        esc_brand = html.escape(str(sp.get("brand") or "Bambu Lab"), quote=True)
        esc_mat = html.escape(str(sp.get("material") or "PLA"), quote=True)
        esc_sub = html.escape(str(sp.get("subtype") or ""), quote=True)
        esc_col = html.escape(str(sp.get("color_name") or ""), quote=True)
        esc_url = html.escape(quick_url, quote=True)
        safe_hex = _safe_hex_color(sp.get("hex"))
        core_w = float(sp.get("core_weight") or 250.0)
        rec_c = int(dr.get("recommended_temp_c") or 55)
        rec_h = float(dr.get("recommended_hours") or 6.0)

        cards_html.append(
            f"""
            <div class="label-card">
              <img class="qr" src="{qr_uri}" alt="QR" />
              <div class="info">
                <div class="brand">{esc_brand} • #{sid}</div>
                <div class="mat">
                  <span class="swatch" style="background:{safe_hex}"></span>
                  {esc_mat} {esc_sub}
                </div>
                <div class="col">{esc_col}</div>
                <div class="meta">Tara pustej rolki: <strong>{core_w:.0f} g</strong></div>
                <div class="meta">Suszenie: <strong>{rec_c}°C / {rec_h:.0f}h</strong></div>
                <div class="nfc-hint">NFC URI: <code>{esc_url}</code></div>
              </div>
            </div>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8">
<title>BambuSpool — Etykiety QR i NFC na szpule i worki</title>
<style>
  body {{ font-family: Segoe UI, Arial, sans-serif; margin: 18px; color: #111; background: #f8fafc; }}
  .toolbar {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; padding: 12px 16px; background: #0f172a; color: #fff; border-radius: 10px; }}
  .btn {{ background: #00ae42; color: #fff; border: none; padding: 9px 16px; border-radius: 7px; font-weight: 700; cursor: pointer; }}
  .grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; max-width: 210mm; margin: 0 auto; }}
  .label-card {{ display: flex; gap: 12px; align-items: center; border: 1.5px solid #334155; border-radius: 10px; padding: 10px; background: #fff; page-break-inside: avoid; }}
  .qr {{ width: 96px; height: 96px; flex-shrink: 0; }}
  .brand {{ font-size: 11px; color: #475569; font-weight: 700; text-transform: uppercase; }}
  .mat {{ font-size: 16px; font-weight: 800; display: flex; align-items: center; gap: 6px; margin: 2px 0; }}
  .swatch {{ width: 14px; height: 14px; border-radius: 50%; border: 1px solid #333; display: inline-block; }}
  .col {{ font-size: 13px; font-weight: 600; margin-bottom: 4px; }}
  .meta {{ font-size: 11px; color: #334155; }}
  .nfc-hint {{ font-size: 9.5px; color: #64748b; margin-top: 3px; word-break: break-all; }}
  @media print {{
    body {{ background: #fff; margin: 0; }}
    .toolbar {{ display: none; }}
  }}
</style>
</head>
<body>
  <div class="toolbar">
    <div>
      <strong>🏷️ Arkusz naklejek QR + adresy do tagów NFC (NTAG213 / NTAG215)</strong>
      <div style="font-size:12px;opacity:0.8">Naklej na szpulę lub worek próżniowy • Zeskanuj telefonem lub zapisz link w aplikacji NFC Tools / BambuSpool APK</div>
    </div>
    <button class="btn" onclick="window.print()">🖨️ Drukuj etykiety</button>
  </div>
  <div class="grid">{''.join(cards_html)}</div>
</body>
</html>"""


def render_quick_spool_nfc_page(spool: dict[str, Any], slots: list[dict[str, Any]] | None = None) -> str:
    dr = spool.get("drying") or {}
    sid = int(spool["id"])
    esc_brand = html.escape(str(spool.get("brand") or "Bambu Lab"), quote=True)
    esc_mat = html.escape(str(spool.get("material") or "PLA"), quote=True)
    esc_sub = html.escape(str(spool.get("subtype") or ""), quote=True)
    esc_col = html.escape(str(spool.get("color_name") or ""), quote=True)
    esc_dry_lbl = html.escape(str(dr.get("label_pl") or ""), quote=True)
    safe_hex = _safe_hex_color(spool.get("hex"))
    rem_g = float(spool.get("remaining_g") or 0.0)
    core_w = float(spool.get("core_weight") or 250.0)
    gross_est = round(float(spool.get("gross_estimate_g") or (rem_g + core_w)))
    rec_h = float(dr.get("recommended_hours") or 8.0)
    rec_c = int(dr.get("recommended_temp_c") or 65)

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
        slot_buttons_html = [
            '<button class="btn" onclick="assignTo(0, 0, \'AMS A1\')">AMS A1</button>',
            '<button class="btn" onclick="assignTo(0, 1, \'AMS A2\')">AMS A2</button>',
            '<button class="btn" onclick="assignTo(0, 2, \'AMS A3\')">AMS A3</button>',
            '<button class="btn" onclick="assignTo(0, 3, \'AMS A4\')">AMS A4</button>',
            '<button class="btn" style="grid-column: span 2" onclick="assignTo(255, 0, \'Zewnętrzna\')">Szpula Zewnętrzna</button>',
        ]

    return f"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc_mat} {esc_col} — Szybka Akcja NFC/QR</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, sans-serif; background: #0a0e13; color: #eef2f7; padding: 18px; max-width: 460px; margin: 0 auto; }}
  .card {{ background: #131a24; border: 1px solid #243144; border-radius: 18px; padding: 20px; text-align: center; }}
  .ring {{ width: 72px; height: 72px; border-radius: 50%; background: {safe_hex}; margin: 0 auto 12px; border: 4px solid rgba(255,255,255,0.25); box-shadow: inset 0 0 0 14px rgba(10,14,19,0.55); }}
  h1 {{ font-size: 1.25rem; margin: 0 0 4px; }}
  .rem {{ font-size: 2rem; font-weight: 800; color: #4ade80; margin: 10px 0 4px; }}
  .muted {{ color: #8b9bb0; font-size: 0.85rem; }}
  .btn {{ display: block; width: 100%; padding: 14px; margin-top: 10px; border-radius: 12px; border: 1px solid #2a3a50; background: #1a2332; color: #fff; font-size: 0.96rem; font-weight: 700; cursor: pointer; }}
  .btn-primary {{ background: #00ae42; border-color: #00ae42; }}
  .slots {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 10px; }}
  .slots button {{ padding: 11px 6px; font-size: 0.82rem; margin: 0; }}
  .msg {{ margin-top: 12px; color: #4ade80; font-weight: 700; min-height: 22px; }}
</style>
</head>
<body>
  <div class="card">
    <div class="ring"></div>
    <div class="muted">🏷️ Szpula #{sid} • {esc_brand}</div>
    <h1>{esc_mat} {esc_sub} — {esc_col}</h1>
    <div class="rem" id="rem-val">{rem_g:.0f} g</div>
    <div class="muted" id="dry-lbl">{esc_dry_lbl}</div>

    <button class="btn btn-primary" onclick="justDried()">
      🔥 Właśnie wyjąłem z suszarki ({rec_h:.0f}h / {rec_c}°C)
    </button>
    <button class="btn" onclick="weighNow()">
      ⚖️ Zważ teraz na wadze (tara {core_w:.0f} g)
    </button>

    <div class="muted" style="margin-top:16px;font-weight:700">🎯 Załaduj jednym dotknięciem do slotu:</div>
    <div class="slots">
      {''.join(slot_buttons_html)}
    </div>

    <div id="msg" class="msg"></div>
    <a href="/" style="display:inline-block;margin-top:14px;color:#38bdf8;text-decoration:none;font-size:0.85rem">← Otwórz pełny panel BambuSpool</a>
  </div>
<script>
const sid = {sid};
const recH = {rec_h};
const recC = {rec_c};
const coreW = {core_w};

async function justDried() {{
  const r = await fetch(`/api/spools/${{sid}}/dry`, {{
    method: 'POST', headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{ duration_hours: recH, temp_c: recC, notes: 'Szybki zapis z tagu NFC/QR' }})
  }}).then(x => x.json());
  document.getElementById('dry-lbl').textContent = r.drying.label_pl;
  document.getElementById('msg').textContent = '✅ Zapisano świeże suszenie!';
}}

async function weighNow() {{
  const g = prompt(`Wpisz wagę CAŁEJ szpuli na wadze (brutto z rolką ${{coreW}}g):`, '{gross_est}');
  if (!g) return;
  const r = await fetch(`/api/spools/${{sid}}/weigh`, {{
    method: 'POST', headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{ gross_weight_g: Number(g), core_weight_g: coreW }})
  }}).then(x => x.json());
  document.getElementById('rem-val').textContent = Math.round(r.remaining_g) + ' g';
  document.getElementById('msg').textContent = `✅ Zaktualizowano stan: ${{r.remaining_g.toFixed(1)}} g netto!`;
}}

async function assignTo(amsId, slotId, label) {{
  await fetch('/api/slots/assign', {{
    method: 'POST', headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{ ams_id: amsId, slot_id: slotId, spool_id: sid, manual_lock: {'false' if spool.get('is_rfid') else 'true'} }})
  }});
  document.getElementById('msg').textContent = `🎯 Przypisano szpulę do: ${{label}}!`;
}}
</script>
</body>
</html>"""


def render_printable_quote_sheet_html(
    quote: dict[str, Any],
    client_name: str = "Klient",
    mode: str = "client",
    printer_name: str = "Bambu Lab A1 Mini",
) -> str:
    """Renders a clean A4/PDF printable Polish Quote & Order Specification sheet."""
    title = html.escape(str(quote.get("title") or "Wydruk 3D"), quote=True)
    cname = html.escape(str(client_name or "Klient"), quote=True)
    pname = html.escape(str(printer_name or "Bambu Lab A1 Mini"), quote=True)
    qty = max(1, int(quote.get("quantity") or 1))
    hrs = max(0.0, float(quote.get("hours_per_unit") or 0.0))
    grams = max(0.0, float(quote.get("effective_grams_per_unit") or 0.0))
    total_pln = quote.get("friend_total_pln") if mode == "friend" else quote.get("client_total_pln")
    unit_pln = quote.get("friend_unit_pln") if mode == "friend" else quote.get("client_unit_gross_pln")
    b = quote.get("breakdown_unit") or {}

    return f"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8" />
<title>Wycena druku 3D — {title}</title>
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
    <button onclick="window.print()" style="background:#00ae42;color:#fff;border:none;padding:10px 18px;border-radius:8px;font-weight:700;cursor:pointer">🖨️ Drukuj / Zapisz jako PDF</button>
  </div>
  <div class="top">
    <div>
      <div class="brand">🟢 BambuSpool Pro — Specyfikacja i Wycena Druku 3D</div>
      <div style="color:#64748b;font-size:0.9rem;margin-top:4px">Drukarka: {pname} (FDM) • Przygotowano dla: <strong>{cname}</strong></div>
    </div>
  </div>
  <div class="box">
    <h2 style="margin:0 0 6px">{title}</h2>
    <div style="color:#475569">Ilość sztuk: <strong>{qty} szt.</strong> • Szacowany czas druku 1 szt.: <strong>{hrs:.1f} godz.</strong> • Zużycie materiału z podporami: <strong>{grams:.1f} g / szt.</strong></div>
  </div>
  <table>
    <thead><tr><th>Pozycja kalkulacji</th><th>Wartość (1 szt.)</th><th>Razem ({qty} szt.)</th></tr></thead>
    <tbody>
      <tr><td>Materiał termoplastyczny 3D (z naddatkiem technologicznym)</td><td>{float(b.get('filament_pln') or 0):.2f} PLN</td><td>{float(b.get('filament_pln') or 0) * qty:.2f} PLN</td></tr>
      <tr><td>Energia elektryczna i praca maszyny ({float(b.get('energy_kwh') or 0):.2f} kWh/szt.)</td><td>{float(b.get('energy_pln') or 0) + float(b.get('machine_wear_pln') or 0):.2f} PLN</td><td>{(float(b.get('energy_pln') or 0) + float(b.get('machine_wear_pln') or 0)) * qty:.2f} PLN</td></tr>
      <tr><td>Przygotowanie w slicerze, kalibracja, kontrola jakości i wykończenie</td><td>{max(0.0, float(unit_pln or 0) - float(b.get('filament_pln') or 0) - float(b.get('energy_pln') or 0) - float(b.get('machine_wear_pln') or 0)):.2f} PLN</td><td>{max(0.0, float(total_pln or 0) - (float(b.get('filament_pln') or 0) + float(b.get('energy_pln') or 0) + float(b.get('machine_wear_pln') or 0)) * qty):.2f} PLN</td></tr>
      <tr><td><strong>{'Podsumowanie wyceny brutto' if qty > 1 else 'Cena jednostkowa brutto'}</strong></td><td><strong>{float(unit_pln or 0):.2f} PLN / szt.</strong></td><td><strong>{float(total_pln or 0):.2f} PLN</strong></td></tr>
    </tbody>
  </table>
  <div class="sum">DO ZAPŁATY: {float(total_pln or 0):.2f} PLN</div>
</body>
</html>"""
