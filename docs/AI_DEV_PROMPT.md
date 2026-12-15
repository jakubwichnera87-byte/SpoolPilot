# Gotowy Prompt Startowy do Rozwoju SpoolPilot v10+ (w nowych czatach AI)

Plik [`AGENTS.md`](../AGENTS.md) w głównym katalogu repozytorium jest automatycznie czytany przez większość agentów AI (w tym Antigravity) i zawiera pełną mapę architektury oraz zasady bezpieczeństwa v10.0.

Jeśli otwierasz **nowy czat** i chcesz coś dodać, zmienić, naprawić albo wydać nową wersję, po prostu wklej poniższy szablon i uzupełnij sekcję **ZADANIE**:

---

## 📋 Prompt do skopiowania i wklejenia w nowym czacie

```text
Pracujesz w repozytorium SpoolPilot v10+ (czysta architektura: modularny FastAPI w backend/routers/* + jeden frontend React 19 / TypeScript strict / Tailwind v3.4 / Zustand w ui/ kompilowany na PC do frontend/dist/ oraz na Androida jako non-ESM IIFE single-file do android/assets/www/index.html).

ZANIM ZACZNIESZ:
1. Przeczytaj plik AGENTS.md w głównym katalogu repozytorium i ściśle przestrzegaj wszystkich zasad (w szczególności: brak <script type="module"> na Androidzie, synchroniczna rejestracja callbacków window.* przed createRoot, zgodność Python <-> TS przez wspólne Golden Fixtures w tests/fixtures/, brak przywracania usuniętych modułów z v8/v9, pełne tłumaczenia EN + PL w ui/src/i18n/{en,pl}.ts).
2. Zachowaj czystą 5-zakładkową nawigację (Pulpit, Szpule, Historia, G-code, Ustawienia — bez ukrytego menu "Więcej") i 100% kompatybilność wsteczną bazy SQLite.

ZADANIE:
[TUTAJ OPISZ CO CHCESZ DODAĆ / ZMIENIĆ / NAPRAWIĆ]

WYMAGANA WERYFIKACJA PRZED ZAKOŃCZENIEM:
1. cd ui && npm run typecheck && npm run lint && npm test && npm run build:all
2. PYTHONPATH=. pytest tests/ -v (w tym tests/test_golden_fixtures_parity.py oraz tests/test_v10_e2e_pc_and_android.py dla PC, Android offline file:// i Android sparowany w EN i PL)
3. python desktop_app.py --smoke-test
4. python scripts/build_apk_linux.py --output /tmp/spoolpilot-check.apk
5. Jeśli proszę o wydanie wersji — zaktualizuj numer wersji we wszystkich 7 miejscach z checklisty w AGENTS.md, dopisz changelog + docs/releases/vX.Y.Z.md, wypchnij tag i monitoruj GitHub Actions (ci.yml + stable-release.yml) do 100% zielonego statusu.
```

---

## ⚡ Krótkie warianty (gdy agent już sam widzi `AGENTS.md`)

- **Nowa funkcja:**
  > Przeczytaj `AGENTS.md`. Dodaj [opis funkcji] na PC i Androidzie (EN + PL), dopisz testy w `tests/` / `ui/` i zweryfikuj zgodnie z checklistą z `AGENTS.md`.
- **Naprawa błędu:**
  > Przeczytaj `AGENTS.md`. Zdiagnozuj i napraw [opis błędu]. Dopisz test regresyjny (lub Golden Fixture w `tests/fixtures/` jeśli dotyczy logiki Bambu/RFID/Accounting/MQTT) i przejdź pełną weryfikację.
- **Wydanie nowej wersji:**
  > Przeczytaj `AGENTS.md`. Przeprowadź pełną weryfikację lokalną, podbij wersję do `v10.X.Y` we wszystkich 7 miejscach z checklisty, utwórz `docs/releases/v10.X.Y.md`, wypchnij tag i sprawdź zielone workflowy na GitHubie (`.exe` + `.apk`).
- **Pełny test na prawdziwym Windows WebView2 i Emulatorze Androida:**
  > Uruchom workflow `.github/workflows/e2e-native.yml` (np. przez `gh workflow run e2e-native.yml`) i zweryfikuj wyniki `e2e-windows-exe` oraz `e2e-android-emulator`.
