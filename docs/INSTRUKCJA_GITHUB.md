# 🐙 Instrukcja Publikacji i Wydań SpoolPilot na GitHubie (v8.4.7)

Repozytorium **SpoolPilot** jest w pełni zautomatyzowane przez **GitHub Actions** oraz zabezpieczone wielowarstwową bramką bezpieczeństwa, dzięki czemu **żadne prywatne hasła, tokeny Bambu Cloud, numery seryjne, klucze podpisujące (`.keystore`) ani lokalne bazy danych (`*.db`) nigdy nie trafią na GitHuba**.

---

## 1. Automatyczna Fabryka Wydań Stable (`v*`)

Wypchnięcie tagu `vX.Y.Z` na GitHuba automatycznie uruchamia workflow `.github/workflows/stable-release.yml`, który:
1. Przeprowadza **Security Gate** (brak śledzonych plików `.db`, `.sqlite`, `.keystore`, `.jks`, `seed_bundle.json`, `data/`, `.agents/`).
2. Weryfikuje spójność wersji między `backend/main.py`, `desktop_app.py`, `android/AndroidManifest.xml`, `installer.iss` i `integrations/streamdeck/com.spoolpilot.sdPlugin/manifest.json`.
3. Uruchamia pełną walidację składni Python + JS, bramkę `scripts/qa_browser_audit.py --static-only` (Zero-Polish-Leak EN Gate) oraz pełny pakiet testów `pytest` na odizolowanej bazie tymczasowej.
4. Buduje w chmurze wszystkie 3 artefakty:
   - `SpoolPilot_Setup_vX.Y.Z.exe` — instalator Windows 10/11 (PyInstaller + Inno Setup 6)
   - `SpoolPilot-vX.Y.Z.apk` — podpisana stałym kluczem aplikacja Android (SDK 34, czysta baza seed)
   - `SpoolPilot-StreamDeck-vX.Y.Z.streamDeckPlugin` — wtyczka Elgato Stream Deck SDK v2
5. Publikuje wydanie na [GitHub Releases](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest) używając notatek z `docs/releases/vX.Y.Z.md`.

### Jak wypuścić nowe wydanie Stable:
```powershell
git add -A
git commit -m "feat: opis zmian (v8.4.7)"
git push origin main
git tag -a v8.4.7 -m "SpoolPilot v8.4.7"
git push origin v8.4.7
```

---

## 2. Kanał Rolling Alpha (`auto-alpha`)

Push na gałąź `auto-alpha` uruchamia `.github/workflows/alpha-release.yml`, aktualizując ruchomy pre-release `alpha-latest` bez naruszania stabilnego wydania `Latest`.

---

## 3. Co jest automatycznie chronione przez `.gitignore` i CI Security Gate?

| Chroniony zasób | Mechanizm ochrony |
| :--- | :--- |
| `data/`, `*.db*`, `*.sqlite*` | Lokalna baza SQLite z tokenami, kodami LAN i historią wydruków — wykluczona w `.gitignore` i blokowana przez CI. |
| `android/assets/www/seed_bundle.json` | Generowany w locie z odizolowanej pustej bazy podczas `scripts/build_apk_linux.py` / `build_apk.ps1`. |
| `*.keystore`, `*.jks` | Klucz podpisujący APK przechowywany wyłącznie w GitHub Actions Secrets (`ANDROID_KEYSTORE_B64`). |
| `dist/`, `build/*`, `.venv/`, `.agents/` | Binaria oraz pliki robocze wykluczone z Gita. |
