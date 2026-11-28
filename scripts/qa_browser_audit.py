#!/usr/bin/env python3
"""SpoolPilot Headless Playwright Browser QA & Zero-Polish-Leak EN Gate.

Modes:
  --static-only   Run static HTML/CSS/Android checks (CI Job 1: verify-alpha).
  --pc-only       Run PC checks only (static + live headless Chromium).
  --android-only  Run Android checks only (static + live headless Chromium).
  (default)       Run full static + live headless Chromium QA for PC & Android.

Hard Gates:
  1. ZERO Polish diacritics (/[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]/) and ZERO common Polish UI
     words (Wydruk, Szpul, Ustawienia, Wyszukaj, Katalog, Wyzwa, Zakładki,
     Studzenie) anywhere in the entire EN DOM (visible + hidden tabs, modals,
     <option>, <optgroup label>, placeholder, title), excluding only
     "🇵🇱 Polski" / "🇵🇱 PL".
  2. ZERO JS console/page errors.
  3. ZERO HTTP >= 400 responses on local server endpoints/assets.
  4. ZERO synchronous Bridge.httpRequest( calls in android/assets/www/index.html.
  5. ZERO Anti-AI-Slop CSS regressions in frontend/styles.css.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PC_HTML = REPO_ROOT / "frontend" / "index.html"
PC_CSS = REPO_ROOT / "frontend" / "styles.css"
PC_I18N = REPO_ROOT / "frontend" / "i18n.js"
ANDROID_HTML = REPO_ROOT / "android" / "assets" / "www" / "index.html"

POLISH_DIACRITIC_RE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
POLISH_WORD_RE = re.compile(
    r"(?:Wydruk|Szpul|Ustawienia|Wyszukaj|Katalog|Wyzwa|Zakładki|Studzenie)",
    re.IGNORECASE,
)

EXCLUDED_LANG_LABELS = {"🇵🇱 Polski", "🇵🇱 PL"}


def _clean_allowed_tokens(text: str) -> str:
    s = text
    for tok in EXCLUDED_LANG_LABELS:
        s = s.replace(tok, "")
    return s


def _find_polish_leaks_in_text(text: str) -> list[str]:
    cleaned = _clean_allowed_tokens(text or "")
    hits: list[str] = []
    if POLISH_DIACRITIC_RE.search(cleaned):
        hits.append(f"diacritic:{POLISH_DIACRITIC_RE.findall(cleaned)[:4]}")
    word_matches = POLISH_WORD_RE.findall(cleaned)
    if word_matches:
        hits.append(f"word:{word_matches[:4]}")
    return hits


class _StaticHtmlLeakParser(HTMLParser):
    """Inspects HTML elements that lack data-i18n* attributes for Polish leaks."""

    def __init__(self, check_i18n_attrs: bool = True) -> None:
        super().__init__()
        self.check_i18n_attrs = check_i18n_attrs
        self.stack: list[dict] = []
        self.leaks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        amap = {k.lower(): (v or "") for k, v in attrs}
        has_i18n = self.check_i18n_attrs and ("data-i18n" in amap)
        has_ph_i18n = self.check_i18n_attrs and (
            "data-i18n-placeholder" in amap or "data-i18n-ph" in amap
        )
        has_title_i18n = self.check_i18n_attrs and ("data-i18n-title" in amap)
        has_label_i18n = self.check_i18n_attrs and ("data-i18n-label" in amap or "data-i18n" in amap)

        # Check placeholder, title, label attributes
        if amap.get("placeholder") and not has_ph_i18n:
            hits = _find_polish_leaks_in_text(amap["placeholder"])
            if hits:
                self.leaks.append(
                    f"<{t} id={amap.get('id','')} placeholder={amap['placeholder']!r}> ({', '.join(hits)})"
                )
        if amap.get("title") and not has_title_i18n:
            hits = _find_polish_leaks_in_text(amap["title"])
            if hits:
                self.leaks.append(
                    f"<{t} id={amap.get('id','')} title={amap['title']!r}> ({', '.join(hits)})"
                )
        if t == "optgroup" and amap.get("label") and not has_label_i18n:
            hits = _find_polish_leaks_in_text(amap["label"])
            if hits:
                self.leaks.append(
                    f"<optgroup label={amap['label']!r}> ({', '.join(hits)})"
                )

        parent_i18n = self.stack[-1]["has_i18n"] if self.stack else False
        self.stack.append(
            {
                "tag": t,
                "id": amap.get("id", ""),
                "has_i18n": has_i18n or parent_i18n,
            }
        )

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if self.stack:
            self.stack.pop()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        txt = data.strip()
        if not txt:
            return
        cur = self.stack[-1] if self.stack else {"tag": "root", "id": "", "has_i18n": False}
        if cur["has_i18n"]:
            return
        hits = _find_polish_leaks_in_text(txt)
        if hits:
            self.leaks.append(
                f"<{cur['tag']} id={cur['id']}> text={txt[:70]!r} ({', '.join(hits)})"
            )


def run_static_checks(check_pc: bool = True, check_android: bool = True) -> list[str]:
    failures: list[str] = []

    if check_pc:
        # 1. PC HTML untranslated EN leak check
        pc_html_src = PC_HTML.read_text(encoding="utf-8")
        parser = _StaticHtmlLeakParser(check_i18n_attrs=True)
        parser.feed(pc_html_src)
        if parser.leaks:
            for lk in parser.leaks[:20]:
                failures.append(f"[STATIC PC HTML LEAK] {lk}")
        else:
            print("[OK] Static PC HTML: 0 untranslated Polish leaks.")

        # 2. Anti-AI-Slop CSS regression check
        css_src = PC_CSS.read_text(encoding="utf-8")
        slop_patterns = [
            ("backdrop-filter: blur", r"backdrop-filter\s*:\s*blur"),
            ("purple rgb(168, 85, 247)", r"168,\s*85,\s*247"),
            ("purple rgb(192, 132, 252)", r"192,\s*132,\s*252"),
            ("hover translateY bounce", r"translateY\s*\(\s*-"),
        ]
        css_slop_hits = []
        for label, pat in slop_patterns:
            matches = re.findall(pat, css_src)
            if matches:
                css_slop_hits.append(f"{label} ({len(matches)} hits)")
        if css_slop_hits:
            failures.append(f"[STATIC CSS ANTI-SLOP] Regressions: {', '.join(css_slop_hits)}")
        else:
            print("[OK] Static PC CSS: 0 Anti-AI-Slop regressions.")

    if check_android and ANDROID_HTML.is_file():
        and_src = ANDROID_HTML.read_text(encoding="utf-8")
        # 3. Android 120 Hz zero-sync-HTTP check
        sync_calls = re.findall(r"Bridge\.httpRequest\s*\(", and_src)
        if sync_calls:
            failures.append(
                f"[STATIC ANDROID 120Hz] Found {len(sync_calls)} synchronous Bridge.httpRequest( calls!"
            )
        else:
            print("[OK] Static Android: 0 synchronous Bridge.httpRequest( calls.")

        # 4. Android HTML EN default leak check
        and_parser = _StaticHtmlLeakParser(check_i18n_attrs=True)
        and_parser.feed(and_src)
        if and_parser.leaks:
            for lk in and_parser.leaks[:20]:
                failures.append(f"[STATIC ANDROID HTML LEAK] {lk}")
        else:
            print("[OK] Static Android HTML: 0 untranslated Polish leaks.")

        # 5. Android CSS / markup Anti-AI-Slop purple & blur check
        and_markup = and_src.split("<script>", 1)[0]
        and_slop_patterns = [
            ("backdrop-filter: blur", r"backdrop-filter\s*:\s*blur"),
            ("purple rgb(168, 85, 247)", r"168,\s*85,\s*247"),
            ("purple rgb(192, 132, 252)", r"192,\s*132,\s*252"),
            ("purple hex #a855f7", r"(?i)#a855f7"),
        ]
        and_slop_hits = []
        for label, pat in and_slop_patterns:
            matches = re.findall(pat, and_markup)
            if matches:
                and_slop_hits.append(f"{label} ({len(matches)} hits)")
        if and_slop_hits:
            failures.append(f"[STATIC ANDROID CSS ANTI-SLOP] Regressions: {', '.join(and_slop_hits)}")
        else:
            print("[OK] Static Android CSS: 0 Anti-AI-Slop regressions.")

    return failures


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_server(base_url: str, timeout_s: float = 25.0) -> None:
    deadline = time.time() + timeout_s
    last_err = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/dashboard", timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:
            last_err = exc
        time.sleep(0.35)
    raise RuntimeError(f"SpoolPilot server did not become ready at {base_url}: {last_err}")


DOM_AUDIT_JS = r"""
() => {
  const DIACRITIC_RE = /[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]/;
  const WORD_RE = /(Wydruk|Szpul|Ustawienia|Wyszukaj|Katalog|Wyzwa|Zakładki|Studzenie)/i;
  const EXCLUDE_EXACT = new Set(["🇵🇱 Polski", "🇵🇱 PL"]);

  function cleanStr(s) {
    let out = String(s || "").trim();
    if (!out) return "";
    if (EXCLUDE_EXACT.has(out)) return "";
    out = out.replace(/🇵🇱\s*Polski/g, "").replace(/🇵🇱\s*PL/g, "");
    return out.trim();
  }

  function describeEl(el) {
    if (!el || !el.tagName) return "node";
    const tag = el.tagName.toLowerCase();
    const id = el.id ? "#" + el.id : "";
    const cls = (typeof el.className === "string" && el.className.trim())
      ? "." + el.className.trim().split(/\s+/).slice(0, 2).join(".")
      : "";
    return `${tag}${id}${cls}`;
  }

  const diacriticLeaks = [];
  const wordLeaks = [];

  function checkValue(val, sourceDesc) {
    const cleaned = cleanStr(val);
    if (!cleaned) return;
    if (DIACRITIC_RE.test(cleaned)) {
      diacriticLeaks.push({ source: sourceDesc, text: cleaned.slice(0, 120) });
    }
    if (WORD_RE.test(cleaned)) {
      wordLeaks.push({ source: sourceDesc, text: cleaned.slice(0, 120) });
    }
  }

  // 1. Walk ALL text nodes (visible + hidden tabs + modals + options)
  const walker = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const parent = node.parentElement;
    if (!parent) continue;
    const tag = parent.tagName.toLowerCase();
    if (tag === "script" || tag === "style" || tag === "noscript") continue;
    checkValue(node.nodeValue, `${describeEl(parent)} [text]`);
  }

  // 2. Inspect ALL elements' placeholder, title, optgroup label, aria-label, and option text
  const allEls = document.querySelectorAll("*");
  for (const el of allEls) {
    const tag = el.tagName.toLowerCase();
    if (tag === "script" || tag === "style") continue;
    const ph = el.getAttribute("placeholder");
    if (ph) checkValue(ph, `${describeEl(el)} [placeholder]`);
    const ttl = el.getAttribute("title");
    if (ttl) checkValue(ttl, `${describeEl(el)} [title]`);
    if (tag === "optgroup") {
      const lbl = el.getAttribute("label");
      if (lbl) checkValue(lbl, `${describeEl(el)} [optgroup:label]`);
    }
  }

  // 3. Document title
  checkValue(document.title, "document.title");

  return {
    lang: document.documentElement.lang || "",
    totalElements: allEls.length,
    diacriticLeaks,
    wordLeaks,
  };
}
"""


def _launch_browser(p):
    chrome_path = "/usr/bin/google-chrome"
    if os.path.isfile(chrome_path):
        return p.chromium.launch(
            headless=True,
            executable_path=chrome_path,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        )
    return p.chromium.launch(headless=True, args=["--no-sandbox"])


def _audit_pc_live(browser, base_url: str) -> list[str]:
    failures: list[str] = []
    viewports = [(1366, 768), (1920, 1080)]
    langs = ["en", "pl"]

    for lang in langs:
        for vw, vh in viewports:
            context = browser.new_context(viewport={"width": vw, "height": vh})
            context.add_init_script(f"window.localStorage.setItem('bs_lang', {json.dumps(lang)});")
            page = context.new_page()

            console_errors: list[str] = []
            page_errors: list[str] = []
            http_errors: list[str] = []

            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "response",
                lambda resp: http_errors.append(f"{resp.status} {resp.url}")
                if resp.status >= 400 and resp.url.startswith(base_url)
                else None,
            )

            # Ensure backend DB language matches requested mode
            page.goto(base_url, wait_until="networkidle", timeout=30000)
            page.evaluate(
                f"async () => {{ if (window.applyLanguage) await window.applyLanguage({json.dumps(lang)}, true); }}"
            )
            page.wait_for_timeout(450)

            # Click through ALL 7 PC tabs
            tabs = ["dashboard", "models", "studio", "spools", "prints", "maintenance", "settings"]
            for tab in tabs:
                btn = page.locator(f".nav-tab[data-tab='{tab}']")
                if btn.count() > 0:
                    btn.first.click()
                    page.wait_for_timeout(200)

            # On Settings tab, verify Updater Channel Switch (Stable -> Alpha -> Stable)
            if vw == 1366:
                sel_ch = page.locator("#sel-update-channel")
                if sel_ch.count() == 0:
                    failures.append(f"[PC {lang} {vw}x{vh}] Missing #sel-update-channel in Settings!")
                else:
                    sel_ch.select_option("alpha")
                    page.wait_for_timeout(450)
                    # Verify Alpha badge and Switch back to Stable button become visible
                    alpha_badge_hidden = page.locator("#updater-set-alpha-badge").evaluate(
                        "el => el.classList.contains('hidden')"
                    )
                    switch_btn_hidden = page.locator("#btn-updater-switch-stable").evaluate(
                        "el => el.classList.contains('hidden')"
                    )
                    if alpha_badge_hidden:
                        failures.append(f"[PC {lang} {vw}x{vh}] #updater-set-alpha-badge stayed hidden on alpha!")
                    if switch_btn_hidden:
                        failures.append(f"[PC {lang} {vw}x{vh}] #btn-updater-switch-stable stayed hidden on alpha!")

                    # Switch back to Stable with 1 click
                    if not switch_btn_hidden:
                        page.locator("#btn-updater-switch-stable").click()
                        page.wait_for_timeout(450)
                        cur_val = sel_ch.input_value()
                        if cur_val != "stable":
                            failures.append(f"[PC {lang} {vw}x{vh}] Switch back to Stable failed (val={cur_val})")

            # HARD ZERO-POLISH-LEAK EN DOM ASSERTION
            if lang == "en":
                dom_report = page.evaluate(DOM_AUDIT_JS)
                d_leaks = dom_report["diacriticLeaks"]
                w_leaks = dom_report["wordLeaks"]
                print(
                    f"[PC EN {vw}x{vh}] elements={dom_report['totalElements']} "
                    f"diacritic_leaks={len(d_leaks)} word_leaks={len(w_leaks)} "
                    f"js_errors={len(console_errors)+len(page_errors)} http_4xx5xx={len(http_errors)}"
                )
                for lk in d_leaks[:15]:
                    failures.append(f"[PC EN {vw}x{vh} DIACRITIC LEAK] {lk['source']}: {lk['text']!r}")
                for lk in w_leaks[:15]:
                    failures.append(f"[PC EN {vw}x{vh} WORD LEAK] {lk['source']}: {lk['text']!r}")
            else:
                print(
                    f"[PC PL {vw}x{vh}] js_errors={len(console_errors)+len(page_errors)} "
                    f"http_4xx5xx={len(http_errors)}"
                )

            for e in console_errors:
                failures.append(f"[PC {lang} {vw}x{vh} CONSOLE ERROR] {e}")
            for e in page_errors:
                failures.append(f"[PC {lang} {vw}x{vh} PAGE ERROR] {e}")
            for e in http_errors:
                failures.append(f"[PC {lang} {vw}x{vh} HTTP ERROR] {e}")

            context.close()

    # PC PL -> EN Round-Trip Regression Gate (1366x768)
    rt_ctx = browser.new_context(viewport={"width": 1366, "height": 768})
    rt_ctx.add_init_script("window.localStorage.setItem('bs_lang', 'pl');")
    rt_page = rt_ctx.new_page()
    rt_console: list[str] = []
    rt_page_err: list[str] = []
    rt_http: list[str] = []
    rt_page.on("console", lambda msg: rt_console.append(msg.text) if msg.type == "error" else None)
    rt_page.on("pageerror", lambda err: rt_page_err.append(str(err)))
    rt_page.on(
        "response",
        lambda resp: rt_http.append(f"{resp.status} {resp.url}")
        if resp.status >= 400 and resp.url.startswith(base_url)
        else None,
    )

    rt_page.goto(base_url, wait_until="networkidle", timeout=30000)
    rt_page.evaluate("async () => { if (window.applyLanguage) await window.applyLanguage('pl', true); }")
    rt_page.wait_for_timeout(400)

    # Visit all 7 tabs in PL to populate Prints, ROI, Maintenance, Studio, and trigger Discovery/RPG/Recs
    for tab in ["dashboard", "models", "studio", "spools", "prints", "maintenance", "settings"]:
        btn = rt_page.locator(f".nav-tab[data-tab='{tab}']")
        if btn.count() > 0:
            btn.first.click()
            rt_page.wait_for_timeout(200)

    # Switch immediately to EN and wait for async fetches to settle / stale PL fetches to be discarded
    rt_page.locator("#sel-lang").select_option("en")
    rt_page.wait_for_timeout(3500)

    # Seed an unpaid client order (backend default status: "wycenione") to verify EN status localization
    order_req = urllib.request.Request(
        f"{base_url}/api/orders",
        data=json.dumps(
            {
                "client_name": "QA Client",
                "title": "QA Bracket",
                "quantity": 2,
                "grams_total": 45.0,
                "print_seconds": 3600,
                "cost_self_pln": 12.0,
                "price_charged_pln": 35.0,
                "notes": "",
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(order_req, timeout=5.0) as ord_resp:
        if ord_resp.status != 200:
            failures.append(f"[PC ORDERS SEED] Unexpected HTTP {ord_resp.status} from POST /api/orders")

    for tab in ["dashboard", "models", "prints", "maintenance", "settings"]:
        btn = rt_page.locator(f".nav-tab[data-tab='{tab}']")
        if btn.count() > 0:
            btn.first.click()
            rt_page.wait_for_timeout(350 if tab == "maintenance" else 200)
            if tab == "maintenance":
                orders_txt = rt_page.locator("#client-orders-list").inner_text()
                if "WYCENIONE" in orders_txt.upper():
                    failures.append(
                        f"[PC EN ORDER STATUS LEAK] Raw Polish enum 'WYCENIONE' found in #client-orders-list: {orders_txt[:160]!r}"
                    )
                elif "QUOTED" not in orders_txt.upper():
                    failures.append(
                        f"[PC EN ORDER STATUS MISSING] Expected localized 'QUOTED' in #client-orders-list: {orders_txt[:160]!r}"
                    )
                else:
                    print("[OK] PC EN client order status regression: 'QUOTED' rendered, 'WYCENIONE' absent.")

    # Open & close key modals to ensure modal DOM is clean in EN
    rt_page.evaluate(
        "() => { if (typeof openModal === 'function') { openModal('modal-add-printer'); closeModal('modal-add-printer'); openModal('modal-quote'); closeModal('modal-quote'); } }"
    )
    rt_page.wait_for_timeout(150)

    rt_dom = rt_page.evaluate(DOM_AUDIT_JS)
    print(
        f"[PC PL->EN 1366x768] elements={rt_dom['totalElements']} "
        f"diacritic_leaks={len(rt_dom['diacriticLeaks'])} word_leaks={len(rt_dom['wordLeaks'])} "
        f"js_errors={len(rt_console)+len(rt_page_err)} http_4xx5xx={len(rt_http)}"
    )
    for lk in rt_dom["diacriticLeaks"][:15]:
        failures.append(f"[PC PL->EN DIACRITIC LEAK] {lk['source']}: {lk['text']!r}")
    for lk in rt_dom["wordLeaks"][:15]:
        failures.append(f"[PC PL->EN WORD LEAK] {lk['source']}: {lk['text']!r}")
    for e in rt_console:
        failures.append(f"[PC PL->EN CONSOLE ERROR] {e}")
    for e in rt_page_err:
        failures.append(f"[PC PL->EN PAGE ERROR] {e}")
    for e in rt_http:
        failures.append(f"[PC PL->EN HTTP ERROR] {e}")

    rt_ctx.close()

    return failures


def _start_android_http_server(www_dir: Path) -> tuple[ThreadingHTTPServer, str]:
    seed_payload = json.dumps(
        {
            "spools": [],
            "prints": [],
            "smart_blueprints": [],
            "settings": {"language": "en", "update_channel": "stable"},
        }
    ).encode("utf-8")

    class _AndroidQaHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(www_dir), **kwargs)

        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            req_path = self.path.split("?", 1)[0]
            if req_path == "/seed_bundle.json" and not (www_dir / "seed_bundle.json").is_file():
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(seed_payload)))
                self.end_headers()
                self.wfile.write(seed_payload)
                return
            if req_path == "/favicon.ico" and not (www_dir / "favicon.ico").is_file():
                self.send_response(204)
                self.end_headers()
                return
            super().do_GET()

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _AndroidQaHandler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def _android_bridge_init_script(lang: str, base_url: str, android_base_url: str) -> str:
    seed_mob_state = json.dumps(
        {
            "pc_url": base_url,
            "settings": {"language": lang, "update_channel": "stable"},
        }
    )
    return f"""
    window.localStorage.setItem('bs_lang', {json.dumps(lang)});
    window.localStorage.setItem('bs_server_url', {json.dumps(base_url)});
    if (!window.localStorage.getItem('bs_mob')) {{
      window.localStorage.setItem('bs_mob', {json.dumps(seed_mob_state)});
    }}
    const _QA_PC_BASE = {json.dumps(base_url)};
    const _QA_AND_BASE = {json.dumps(android_base_url)};
    window.NativeBridge = {{
      loadState: () => window.localStorage.getItem('bs_mob') || '{{}}',
      saveState: (s) => {{ try {{ window.localStorage.setItem('bs_mob', s); }} catch (_) {{}} return true; }},
      saveStateAsync: (s) => {{ setTimeout(() => {{ try {{ window.localStorage.setItem('bs_mob', s); }} catch (_) {{}} }}, 0); }},
      getNetworkMode: () => 'wifi',
      getServerUrl: () => _QA_PC_BASE,
      setServerUrl: () => {{}},
      getPref: (k, d) => (k === 'lang' || k === 'language') ? {json.dumps(lang)} : (d || ''),
      setPref: () => {{}},
      vibrate: () => {{}},
      vibrateShort: () => {{}},
      notifyUser: () => {{}},
      speakPolish: () => {{}},
      speakText: () => {{}},
      startMqtt: () => {{}},
      stopLockScreenBar: () => {{}},
      previewLockScreenBar: () => {{}},
      sendMqttCommand: () => false,
      clearFinishedPrintState: () => {{}},
      isNfcSupported: () => false,
      armNfcWrite: () => {{}},
      cancelNfcWrite: () => {{}},
      openExternalUrl: () => {{}},
      openBambuHandy: () => false,
      saveExportToDownloads: (fn) => JSON.stringify({{ ok: true, path: '/Downloads/' + fn, uri: 'file:///' + fn }}),
      shareExportFile: (fn) => JSON.stringify({{ ok: true, path: '/Downloads/' + fn, uri: 'content://downloads/' + fn }}),
      saveExportViaSafPicker: () => {{}},
      openBackupViaSafPicker: () => {{}},
      downloadBinaryToDownloads: () => {{}},
      httpRequestAsync: (cbId, method, urlStr, bodyJson, bearerToken) => {{
        const target = String(urlStr || '');
        const isLocal = target.startsWith(_QA_PC_BASE) || target.startsWith(_QA_AND_BASE);
        if (!isLocal) {{
          Promise.resolve().then(() => {{
            if (window.__onNativeHttpAsync) {{
              window.__onNativeHttpAsync(cbId, JSON.stringify({{ ok: false, status: 0, error: 'external_offline_qa_stub' }}));
            }}
          }});
          return;
        }}
        const headers = {{ 'Accept': 'application/json' }};
        if (bearerToken) headers['Authorization'] = 'Bearer ' + bearerToken;
        if (bodyJson) headers['Content-Type'] = 'application/json; charset=utf-8';
        fetch(target, {{
          method: method || 'GET',
          headers,
          body: (bodyJson && method !== 'GET' && method !== 'HEAD') ? bodyJson : undefined,
        }})
          .then(async r => {{
            const t = await r.text();
            if (window.__onNativeHttpAsync) {{
              window.__onNativeHttpAsync(cbId, JSON.stringify({{ ok: r.ok, status: r.status, body: t }}));
            }}
          }})
          .catch(err => {{
            if (window.__onNativeHttpAsync) {{
              window.__onNativeHttpAsync(cbId, JSON.stringify({{ ok: false, status: 0, error: String(err) }}));
            }}
          }});
      }},
    }};
    """


def _audit_android_live(browser, base_url: str) -> list[str]:
    failures: list[str] = []
    if not ANDROID_HTML.is_file():
        return [f"[ANDROID] Missing {ANDROID_HTML}"]

    httpd, android_base_url = _start_android_http_server(ANDROID_HTML.parent)
    android_url = f"{android_base_url}/index.html"
    try:
        for lang in ["en", "pl"]:
            context = browser.new_context(viewport={"width": 412, "height": 915})
            context.add_init_script(_android_bridge_init_script(lang, base_url, android_base_url))
            page = context.new_page()

            console_errors: list[str] = []
            page_errors: list[str] = []
            http_errors: list[str] = []

            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "response",
                lambda resp: http_errors.append(f"{resp.status} {resp.url}")
                if resp.status >= 400
                and (resp.url.startswith(base_url) or resp.url.startswith(android_base_url))
                else None,
            )

            page.goto(android_url, wait_until="load", timeout=30000)
            page.wait_for_timeout(600)

            max_overflow = 0
            # Deterministic bottom-nav & tab traversal (NO silent except: pass)
            for nav_id in ("#nav-live", "#nav-spools", "#nav-search", "#nav-ai"):
                nav_loc = page.locator(nav_id)
                if nav_loc.count() == 0 or not nav_loc.first.is_visible():
                    failures.append(f"[ANDROID {lang}] Missing or hidden nav button {nav_id}!")
                else:
                    nav_loc.first.click()
                    page.wait_for_timeout(200)
                    ov = page.evaluate(
                        "() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)"
                    )
                    max_overflow = max(max_overflow, int(ov or 0))
                    if ov and ov > 0:
                        failures.append(f"[ANDROID {lang} 412x915 OVERFLOW] {nav_id}: +{ov}px")

            for tab_name in ("cfg", "quote", "lib", "live"):
                page.evaluate(f"() => {{ if (typeof mobTab === 'function') mobTab({json.dumps(tab_name)}); }}")
                page.wait_for_timeout(180)
                ov = page.evaluate(
                    "() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)"
                )
                max_overflow = max(max_overflow, int(ov or 0))
                if ov and ov > 0:
                    failures.append(f"[ANDROID {lang} 412x915 OVERFLOW] mobTab('{tab_name}'): +{ov}px")

            # Verify Settings Section 5 (Updates & Channel Switch: Stable -> Alpha -> Stable)
            page.evaluate("() => openSettingsModal('updates')")
            page.wait_for_timeout(250)
            if page.locator("#sec-updates").count() == 0 or page.locator("#st-update-channel").count() == 0:
                failures.append(f"[ANDROID {lang}] Missing #sec-updates or #st-update-channel in Settings!")
            else:
                ch_sel = page.locator("#st-update-channel")
                ch_sel.select_option("alpha")
                page.wait_for_timeout(300)
                pill_hidden = page.locator("#st-upd-alpha-pill").evaluate("el => el.classList.contains('hidden')")
                btn_hidden = page.locator("#btn-mob-switch-stable").evaluate("el => el.classList.contains('hidden')")
                if pill_hidden:
                    failures.append(f"[ANDROID {lang}] #st-upd-alpha-pill stayed hidden on alpha!")
                if btn_hidden:
                    failures.append(f"[ANDROID {lang}] #btn-mob-switch-stable stayed hidden on alpha!")
                if not btn_hidden:
                    page.locator("#btn-mob-switch-stable").click()
                    page.wait_for_timeout(300)
                    cur_ch = ch_sel.input_value()
                    pill_after = page.locator("#st-upd-alpha-pill").evaluate("el => el.classList.contains('hidden')")
                    if cur_ch != "stable" or not pill_after:
                        failures.append(
                            f"[ANDROID {lang}] Switch back to Stable failed (val={cur_ch}, pill_hidden={pill_after})"
                        )
            page.evaluate("() => { if (typeof closeSettingsModal === 'function') closeSettingsModal(); }")
            page.wait_for_timeout(150)

            if lang == "en":
                dom_report = page.evaluate(DOM_AUDIT_JS)
                d_leaks = dom_report["diacriticLeaks"]
                w_leaks = dom_report["wordLeaks"]
                print(
                    f"[ANDROID EN 412x915] elements={dom_report['totalElements']} "
                    f"diacritic_leaks={len(d_leaks)} word_leaks={len(w_leaks)} "
                    f"max_overflow={max_overflow}px "
                    f"js_errors={len(console_errors)+len(page_errors)} http_4xx5xx={len(http_errors)}"
                )
                for lk in d_leaks[:15]:
                    failures.append(f"[ANDROID EN DIACRITIC LEAK] {lk['source']}: {lk['text']!r}")
                for lk in w_leaks[:15]:
                    failures.append(f"[ANDROID EN WORD LEAK] {lk['source']}: {lk['text']!r}")
            else:
                print(
                    f"[ANDROID PL 412x915] max_overflow={max_overflow}px "
                    f"js_errors={len(console_errors)+len(page_errors)} "
                    f"http_4xx5xx={len(http_errors)}"
                )

            for e in console_errors:
                failures.append(f"[ANDROID {lang} CONSOLE ERROR] {e}")
            for e in page_errors:
                failures.append(f"[ANDROID {lang} PAGE ERROR] {e}")
            for e in http_errors:
                failures.append(f"[ANDROID {lang} HTTP ERROR] {e}")

            context.close()

        # Android PL -> EN Round-Trip Regression Gate (412x915)
        rt_ctx = browser.new_context(viewport={"width": 412, "height": 915})
        rt_ctx.add_init_script(_android_bridge_init_script("pl", base_url, android_base_url))
        rt_page = rt_ctx.new_page()
        rt_console: list[str] = []
        rt_page_err: list[str] = []
        rt_http: list[str] = []
        rt_page.on("console", lambda msg: rt_console.append(msg.text) if msg.type == "error" else None)
        rt_page.on("pageerror", lambda err: rt_page_err.append(str(err)))
        rt_page.on(
            "response",
            lambda resp: rt_http.append(f"{resp.status} {resp.url}")
            if resp.status >= 400
            and (resp.url.startswith(base_url) or resp.url.startswith(android_base_url))
            else None,
        )

        rt_page.goto(android_url, wait_until="load", timeout=30000)
        rt_page.wait_for_timeout(500)
        rt_page.locator("#nav-search").click()
        rt_page.wait_for_timeout(300)
        rt_page.evaluate("() => mobTab('cfg')")
        rt_page.wait_for_timeout(250)
        # AND-2 regression: PL -> populate store.pending_ops -> renderAll -> clear -> renderAll -> EN
        and2_res = rt_page.evaluate(
            """() => {
              if (typeof setMobLang === 'function') setMobLang('pl');
              store.pending_ops = [{ kind: 'qa_and2_test' }];
              renderAll();
              const bannerPl = (document.getElementById('pending-ops-banner')?.textContent || '').trim();
              store.pending_ops = [];
              renderAll();
              if (typeof setMobLang === 'function') setMobLang('en');
              const bannerEn = document.getElementById('pending-ops-banner')?.textContent ?? '';
              const bannerHidden = !!document.getElementById('pending-ops-banner')?.classList.contains('hidden');
              return { bannerPl, bannerEn, bannerHidden };
            }"""
        )
        rt_page.wait_for_timeout(1500)
        if not and2_res.get("bannerPl"):
            failures.append("[ANDROID AND-2] Expected non-empty PL #pending-ops-banner when pending_ops populated")
        if and2_res.get("bannerEn") != "" or not and2_res.get("bannerHidden"):
            failures.append(
                f"[ANDROID AND-2 LEAK] #pending-ops-banner after clear + PL->EN was not cleared: {and2_res!r}"
            )
        else:
            print("[OK] Android AND-2 regression: hidden #pending-ops-banner cleared on PL->EN (0 stale text).")

        rt_page.locator("#nav-spools").click()
        rt_page.wait_for_timeout(200)
        rt_page.locator("#nav-search").click()
        rt_page.wait_for_timeout(250)
        rt_page.evaluate("() => mobTab('cfg')")
        rt_page.wait_for_timeout(200)
        rt_page.evaluate("() => openSettingsModal('updates')")
        rt_page.wait_for_timeout(200)

        rt_ov = int(
            rt_page.evaluate(
                "() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)"
            )
            or 0
        )
        rt_dom = rt_page.evaluate(DOM_AUDIT_JS)
        print(
            f"[ANDROID PL->EN 412x915] elements={rt_dom['totalElements']} "
            f"diacritic_leaks={len(rt_dom['diacriticLeaks'])} word_leaks={len(rt_dom['wordLeaks'])} "
            f"overflow={rt_ov}px js_errors={len(rt_console)+len(rt_page_err)} http_4xx5xx={len(rt_http)}"
        )
        if rt_ov > 0:
            failures.append(f"[ANDROID PL->EN 412x915 OVERFLOW] +{rt_ov}px")
        for lk in rt_dom["diacriticLeaks"][:15]:
            failures.append(f"[ANDROID PL->EN DIACRITIC LEAK] {lk['source']}: {lk['text']!r}")
        for lk in rt_dom["wordLeaks"][:15]:
            failures.append(f"[ANDROID PL->EN WORD LEAK] {lk['source']}: {lk['text']!r}")
        for e in rt_console:
            failures.append(f"[ANDROID PL->EN CONSOLE ERROR] {e}")
        for e in rt_page_err:
            failures.append(f"[ANDROID PL->EN PAGE ERROR] {e}")
        for e in rt_http:
            failures.append(f"[ANDROID PL->EN HTTP ERROR] {e}")

        rt_ctx.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    return failures


def run_live_playwright(check_pc: bool = True, check_android: bool = True) -> list[str]:
    from playwright.sync_api import sync_playwright

    port = _pick_free_port()
    base_url = f"http://127.0.0.1:{port}"
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="spoolpilot_qa_") as tmpdir:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(REPO_ROOT)
        env["SPOOLPILOT_DATA_DIR"] = tmpdir
        env["BAMBUSPOOL_DATA_DIR"] = tmpdir

        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            _wait_for_server(base_url, timeout_s=25.0)
            with sync_playwright() as p:
                browser = _launch_browser(p)
                try:
                    if check_pc:
                        failures.extend(_audit_pc_live(browser, base_url))
                    if check_android:
                        failures.extend(_audit_android_live(browser, base_url))
                finally:
                    browser.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

    return failures


def main() -> int:
    ap = argparse.ArgumentParser(description="SpoolPilot Headless Playwright QA & Zero-Polish-Leak EN Gate")
    ap.add_argument("--static-only", action="store_true", help="Run static HTML/CSS/Android checks only (CI fast gate)")
    ap.add_argument("--pc-only", action="store_true", help="Audit PC UI only")
    ap.add_argument("--android-only", action="store_true", help="Audit Android UI only")
    args = ap.parse_args()

    check_pc = not args.android_only
    check_android = not args.pc_only

    all_failures = run_static_checks(check_pc=check_pc, check_android=check_android)
    if not args.static_only:
        all_failures.extend(run_live_playwright(check_pc=check_pc, check_android=check_android))

    if all_failures:
        print(f"\n[FAIL] QA Browser Audit failed with {len(all_failures)} issue(s):")
        for f in all_failures:
            print(f"  - {f}")
        return 1

    print("\n[PASS] SpoolPilot QA Browser Audit — 100% GREEN (0 leaks, 0 JS errors, 0 HTTP >=400)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
