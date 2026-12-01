# Historia zmian (Polski)

> 🇬🇧 **[English Changelog (CHANGELOG.md)](CHANGELOG.md)** | 🇵🇱 **[README (PL)](README_PL.md)** | 🇬🇧 **[README (EN)](README.md)**

Wszystkie istotne zmiany w **SpoolPilot** (kanał Stable) są zebrane w tym pliku.

---

## [v8.3.16] — 2026-12-01

### 📱 Android — Dedykowana zakładka AI / Kamera (`#p-ai`) i poprawka aktualizatora
- **Prawdziwa zakładka `🛡️ AI / Kam.`:** Podgląd kamery drukarki na żywo (przez PC `/api/camera/snapshot` lub bezpośrednio z kamery LAN), **🔄 Odśwież**, **🔁 Live 5s**, **💡 LED komory**, **📱 Bambu Handy**, sterowanie **AI Spaghetti Guard** (Skanuj, Guard WŁ./WYŁ., Auto-Pauza WŁ./WYŁ., Ostatnie inspekcje AI), **Smart Plug Auto-Off** oraz skrót do **Skanera etykiet AI**.
- **Naprawiony baner „Dostępna aktualizacja” po aktualizacji:** Telefon porównuje wersję wyłącznie z własnym `MOB_APP_VERSION` / `MOB_BUILD_SHA` / `MOB_BUILD_CHANNEL` (zamiast flagi z PC) i zawsze ukrywa baner po aktualizacji.
- **Stabilność Java i WebView:** Naprawiono wracający przycisk **✖ Dismiss** na ekranie blokady, fałszywe powiadomienie „Ready • 0.0°C” po restarcie telefonu, nieskończoną pętlę 100% CPU w `MqttHelper.java`, wyścig `mqttSocket` przed `CONNECT`/`CONNACK`, zgodność regionu `"china"`/`"cn"`, nadpisywanie Bambu MQTT przez `pollDirectMultiVendorLan`, normalizację materiałów skanera etykiet AI i ochronę kolejki offline w `pullBundleFromPc`.

### 🔒 Bezpieczeństwo, rozliczanie filamentu, sterowniki i Stream Deck
- **Ochrona kopii zapasowych w LAN i sprzątanie plików temp:** Wymagana autoryzacja localhost/Bearer dla `/api/backup/download`, maskowanie sekretów w `/api/backup/export-json` dla niesparowanych klientów LAN oraz automatyczne usuwanie plików tymczasowych.
- **Rozliczanie i sterowniki:** Poprawiona kolejność `_update_active_session_metrics()` przed `sess.finalized = True`, obsługa `ams_mapping` dla druków 1-kolorowych i późno finalizowanych, działanie „Wyczyść stół” w sterownikach REST, czyszczenie `job_settings`, walidacja `mounted_spool_id` w `POST /api/printers`, granice tokenów w `filament_math` oraz sumowanie wag wieloekstruderowego PrusaLink.
- **Backup JSON, AI Guard i Stream Deck:** Naprawiony crash `UNIQUE serial_number` przy imporcie ≥2 drukarek nie-Bambu oraz zachowanie `is_refill`/UUID/kalibracji; zachowane `anomaly_score` Gemini przy warpingu/odklejeniu; poprawione sygnalizowanie błędu kamery na Stream Decku.

---

## [v8.3.15] — 2026-12-01

### ✨ Czystszy interfejs PC i Android (bez usuwania funkcji)
- **Jednowierszowy górny pasek PC:** Rzadziej używane narzędzia (*Wycena*, *Paruj telefon*, *Mini HUD*, *Lektor TTS*) przeniesiono do kompaktowego menu **Narzędzia ▾**, zostawiając wybór drukarki, status, synchronizację, język i powiadomienia bezpośrednio pod ręką.
- **Szpule rozdzielone na 2 podzakładki (PC i Android):** Oddzielny widok **Magazyn szpul** i **Lista zakupów** (z licznikiem pozycji na żywo). Na PC narzędzia dodatkowe (*Pre-Flight `.3mf`*, *Import Spoolman*, *Eksport CSV*, *Etykiety QR*) trafiły do menu **Narzędzia ▾**, a na kartach szpul zostały główne przyciski **Zważ** i **Edytuj** oraz menu `⋯` z pozostałymi akcjami. Na Androidzie karty szpul widać od razu na pierwszym ekranie.
- **Zwijane alerty, filtry i kategorie Ustawień:** Wiele alertów suszenia na Dashboardzie PC zwija się w jeden rozwijany pasek; silniki i filtry wyszukiwarki modeli są zwijane; w Ustawieniach dodano przyklejony pasek kategorii (**Wszystkie**, **Drukarki i chmura**, **Kopie i aktualizacje**, **Slicery i telefon**, **AI i gniazdko**, **Alerty i RPG**).
- **Szlify Androida:** Kompaktowy nagłówek ~52 px, mniejszy przycisk pływający `46×46` z dodatkowym marginesem przewijania, 2-kolumnowe kafelki KPI w Statystykach (koniec z ucinaniem na `…`) oraz zwijany profil gustu w zakładce Odkrywaj.

### 🛠️ Poprawki błędów
- **Synchronizacja listy zakupów offline na Androidzie:** Edycja ilości / `Refill` oraz usuwanie pozycji dodanych w trybie offline poprawnie aktualizują lub usuwają zakolejkowaną operację (usunięte pozycje nie wracają już po połączeniu z PC).
- **Bezpośredni polling LAN (Moonraker / PrusaLink) na Androidzie:** Moonraker używa fallbacku `display_status.progress` i wylicza ETA z `print_stats.print_duration`; PrusaLink odczytuje `live.job` i zeruje ETA w stanie bezczynności.
- **Pełny parytet tłumaczeń i brak migotania:** Uzupełniono 5 brakujących kluczy EN na Androidzie (`ph_top_search`, `sub_stats`, `btn_to_shop`, `lbl_bg_watch`, `lbl_bg_watch_hint`), naprawiono przełączanie PL→EN karty listy zakupów na PC i usunięto migotanie pustego żółtego boksu przed załadowaniem katalogu.
- **Czyste zamykanie aplikacji Windows Desktop:** `quit_app()` czeka na zakończenie wątku uvicorn, aby FastAPI `lifespan` zamknął MQTT i wykonał checkpoint SQLite WAL przed wyjściem.

---

## [v8.3.14] — 2026-12-01

### ✨ Nowości
- **Dokładniejsze czasy zmian kolorów (korekta tempa):** SpoolPilot mierzy realne tempo bieżącego wydruku względem estymacji slicera (bez pauz i przygotowania) i koryguje wszystkie pozostałe czasy zmian kolorów oraz ETA (`±N% tempa`) na PC, w aplikacji Android i na ekranie blokady (również po LTE).
- **Statystyki offline w aplikacji Android (`Historia → 📊 Statystyki`):** Okresy 7 / 30 / 90 / 365 dni i od początku z trendem, skuteczność druków, koszty filamentu i energii, odpady (*purge*), najpopularniejsze kolory i materiały, seria dni drukowania, rekordy oraz prognoza na ile tygodni wystarczy zapas.
- **Lista zakupów filamentu (PC i Android):** Dodawanie z dowolnej szpuli, z podpowiedzi **💡 Kończą się** lub z katalogu 638 kolorów; przełącznik **Ze szpulą / ♻️ Refill**, ilość (− / +), link do sklepu, kopiowanie/udostępnianie tekstem oraz **✅ Kupione** dodające nowe szpule do magazynu (działa też offline na telefonie).
- **Katalog Bambu Lab PETG Basic:** Dodano 12 kolorów PETG Basic (automatycznie dla nowych i istniejących instalacji).
- **Znacznik Refill na szpuli:** Oznaczanie szpuli jako **♻️ Refill** lub ze szpulą na PC i telefonie (przenoszone na listę zakupów).
- **✏️ Popraw zużycie w Historii:** Różnicowa korekta zużytych gramów dla każdej szpuli w zakończonym wydruku bez podwójnego odliczania, z synchronizacją nowych wag do Bambu Handy / Studio.
- **Szybka edycja ilości filamentu bez wagi:** Bezpośrednie wpisywanie pozostałych gramów na PC (slot AMS / karta szpuli) oraz na telefonie.

### 🧹 Usunięto
- Usunięto powielane kody błędów HMS (Bambu Handy wyświetla pełne instrukcje krok po kroku dla błędów drukarki).

---

## [v8.3.13] — 2026-11-30

- **Rozdzielenie eksportu presetów slicera od synchronizacji wag w chmurze:** Wyłączenie opcji *„Auto-Sync szpul do Bambu Studio”* nie zatrzymuje już wysyłania aktualnych wag szpul do Bambu Cloud Filament Manager.
- **Linki Wiki dopasowane do modelu drukarki:** Linki pomocy otwierają stronę dla właściwego modelu (A1 mini, A1, P1, H2, X1).

---

## [v8.3.12] — 2026-11-30

- **Czytelna oś zmian kolorów (PC i telefon):** Wyraźny komunikat kolejnej zmiany (godzina, czas do zmiany, slot i nazwa szpuli), kolorowy pasek postępu ze znacznikiem „teraz” oraz rozwijana lista wszystkich pozostałych zmian.
- **Pełne ustawienia slicera w obu aplikacjach:** Profil, wysokość warstwy, ścianki, wypełnienie, podpory, brim, wieża czyszcząca, płyta, dysza, temperatury, profile filamentów, odpady i gramy dla poszczególnych obiektów.
- **Więcej danych z drukarki:** Zamontowana dysza (rozmiar i typ) z ostrzeżeniem o niezgodności, postęp pobierania pliku, prędkość `%`, brak karty SD, timelapse, ustawienia kamery AI, powiadomienie o nowym firmware, link do MakerWorld oraz współczynnik `K` (pressure advance) na slot AMS.
- **Stały klucz podpisujący i aktualizator w aplikacji Android:** Pobieranie, weryfikacja podpisu i instalacja aktualizacji bez utraty danych użytkownika.
- **Zawsze widoczna wyszukiwarka modeli** na górze zakładki Modele na Androidzie.

---

## [v8.3.11] — 2026-11-30

- **Rozliczanie filamentu prosto z G-code:** Dokładne odliczanie po warstwach dla anulowanych/nieudanych wydruków i pominiętych obiektów, podział gramów przy zapasowej szpuli AMS oraz przy zamianie szpuli w trakcie druku, zliczanie odpadów (*purge/tower*) i dopasowanie po kodzie filamentu (`Matte` vs `Basic`).
- **Oś czasu zmian kolorów + kalkulator „Kiedy zacznie się warstwa N?”** na Dashboardzie.
- **Czuwanie w tle na Androidzie:** Pasek postępu i powiadomienie o końcu druku działają nawet przy zamkniętej aplikacji oraz startują automatycznie po restarcie telefonu lub aktualizacji.
- **Data ostatniego suszenia** widoczna na slotach AMS i kartach szpul.

---

## [v8.3.10] — 2026-11-30

- **Odliczanie do kolejnej zmiany koloru** na podstawie znaczników czasu z G-code na PC i telefonie.
- **Poprawka rozliczania anulowanych wydruków:** Restart aplikacji podczas grzania/poziomowania nie przejmuje już 100% postępu z poprzedniego wydruku.

---

## [v8.3.9] — 2026-11-30

- **Poprawka mapowania slotów AMS przy druku wielokolorowym:** Korzysta z realnego mapowania raportowanego przez drukarkę (lub dopasowania materiał → kolor), dzięki czemu gramy są zawsze odejmowane z właściwych szpul.
- **Automatyczne wygaszanie powiadomień Androida:** Powiadomienie o chłodzeniu stołu lub drukowaniu znika samoczynnie, gdy drukarka zniknie z sieci lub wyłączy ją inteligentne gniazdko.
- **Automatyczny test budowania APK w CI** na każdym Pull Requeście.

---

## [v8.3.8] — 2026-11-30

- **Poprawka aktualizatora Windows w aplikacji:** Instalator zamyka już tylko sam proces SpoolPilot (bez zabijania samego siebie) i automatycznie uruchamia SpoolPilot ponownie po cichej aktualizacji.

---

## [v8.3.7] — 2026-11-30

- **Poprawki Bambu Studio i MakerWorld:** Usunięto podwójne otwieranie modeli pobranych z MakerWorld i przywrócono wyszukiwarkę modeli na samą górę zakładki.
- **Stabilność rozliczania i czyszczenie dysku:** Usunięte wydruki nie wracają już z chmury, zablokowano usuwanie drukarki lub wydruku w trakcie drukowania oraz dodano czyszczenie starych zdjęć AI Guard i załączników.
- **Poprawki sterowników Klipper / Prusa / OctoPrint:** Wyeliminowano fałszywe „nieudane” wydruki na PrusaLink oraz przerywanie ciągłości po Pauzie/Wznowieniu na OctoPrint.
- **Bezpieczny start na Windows:** Na porcie `8090` zastępowane są wyłącznie stare instancje SpoolPilot/BambuSpool, nigdy inne programy użytkownika.

---

## [v8.3.6] — 2026-11-29

- **Wyszukiwarka szpul (`/`), szybkie filtry, sortowanie i Archiwum z Cofnij:** Filtry (*Mało*, *W AMS*, *Do suszenia*, *Archiwum*), przycisk **„Kup ponownie”**, ostrzeżenie **„Czy starczy szpuli?”** oraz postęp druku w tytule karty przeglądarki.
- **Sprawiedliwa taryfa dzienna/nocna i poprawka gniazdek Tuya DPS 19:** Proporcjonalne naliczanie kosztów energii i poprawne odczyty mocy w nowszych gniazdkach Tuya / Smart Life.
- **Poprawki bezpieczeństwa i stabilności:** Blokada przywracania kopii podczas druku, kolejkowanie backupów, statystyki w lokalnej strefie czasowej, ochrona przed formułami CSV w Excelu, weryfikacja certyfikatu TLS Bambu Cloud na Androidzie oraz limity sensowności dla skanera etykiet AI.

---

## [v8.3.5] — 2026-11-29

- **Wzmocnienie bezpieczeństwa (audyt):** Auto-updater akceptuje wyłącznie wydania z tego repozytorium z weryfikacją SHA-256, zawężony CORS (localhost/LAN/Tailscale/WebView) oraz ochrona sekretów parowania.
- **Poprawki księgowości filamentu:** Rozliczanie wydruków zakończonych przy wyłączonym PC, brak zgadywania losowych szpul dla nieprzypisanych slotów AMS, eliminacja podwójnych odliczeń LAN+Cloud oraz przyciski szybkiego odliczania 25/50/75/100%/własne w Historii.

---

## [v8.3.0 – v8.3.4] — 2026-11-28 – 2026-11-29

- **Timer suszarki, kalibracja per szpula, analityka odpadów i przełącznik kanału Stable/Alpha** (`v8.3.0`).
- **Wykres wilgotności AMS, pasek szpuli przed/teraz/po oraz godzina końca druku** na PC, Mini-HUD i Androidzie (`v8.3.1`–`v8.3.4`).
- **Ponad 65 poprawek stabilności, walidacji API i sterowników** wraz z zestawem testów regresyjnych i audytu przeglądarkowego.

---

## [v8.2.0] — 2026-11-28

- **Przebudowa Androida pod 120 Hz:** 100% asynchroniczna sieć, leniwe renderowanie zakładek, paginacja po 25 pozycji, dolna nawigacja i pływający przycisk aparatu.
- **4-kierunkowa synchronizacja szpul bez podwójnego odliczania**, **1-klik Auto-Updater GitHub**, **Skaner Etykiet AI (Gemini 3 Flash)**, **Kontrola przed drukiem `.3mf` (Pre-Flight)**, **Importer Spoolman** oraz **4 widżety Androida**.

---

## [v8.1.0 – v8.1.1] — 2026-11-28

- **Uniwersalna obsługa wielu producentów** (Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint) z **30-sekundowym skanerem sieci Wi-Fi** i ponad **43 profilami drukarek**.
- **Oficjalna wtyczka Elgato Stream Deck SDK v2 (`com.spoolpilot.sdPlugin`)** z 6 żywymi akcjami SVG i obsługą Touch Strip.
- **Parowanie telefonu 1 skanem QR**, ujednolicony port `8090` oraz pełny import/eksport kopii `.db`/`.zip`/`.json`.
