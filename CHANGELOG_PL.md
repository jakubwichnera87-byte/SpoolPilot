# Historia zmian

[English Changelog (CHANGELOG.md)](CHANGELOG.md) | [README (PL)](README_PL.md) | [README (EN)](README.md) | [Archiwum wydań](docs/releases/README.md)

## [20.0.18] Stable

- Dodano na żywo pasek postępu studzenia stołu z możliwością ustawienia docelowej temperatury (`30° / 35° / 39° / 42° / 45°` oraz własna wartość `20–65°C`) bezpośrednio w Dashboardzie na PC i Androidzie (zsynchronizowany 1:1 z paskiem na ekranie blokady Androida przez `NativeBridge.syncBedCooldown` i liczony od realnej temperatury startowej stołu) oraz poprawiono wykrywanie końca wydruku na PC (`backend/printer_hub.py`) i Androidzie (`PrintProgressService.java`, `nativeEventHandler.ts`), dzięki czemu bezpośrednie przejścia `RUNNING/PAUSE → IDLE` po pominięciu krótkiej ramki `FINISH` i wybudzenie na już zakończonym wydruku są rozpoznawane poprawnie bez fałszywego zaliczania przerwanych wydruków. [PL / EN](docs/releases/v20.0.18.md)

## [20.0.17] Stable

- Rozbudowano Kreator G-code Studio i Edytor profili Bambu Studio (zoptymalizowane pod Bambu Lab A1 mini): realne wczytywanie i atomowy zapis w miejscu istniejących profili drukarek z zachowaniem niestandardowych pól i kopią `.bak`, podgląd różnic (Diff) względem fabrycznego G-code i ręczna edycja Start/End G-code, audytor bezpieczeństwa i duplikatów na żywo (M620/M621, M622/M623, `{if}/{endif}`, blokada `M190 R`, limity A1 mini 180 mm / 80°C / 300°C, wykrywanie duplikatów bloków/melodii), Tuner filamentów pod konkretne dysze (0.2 / 0.4 / 0.6 / 0.8 mm z importem Flow/PA K ze szpul, blokadą CF/TPU na 0.2 mm i wiązaniem `compatible_printers`), przywracanie kopii `.bak` i zamykanie Bambu Studio 1 kliknięciem, opisy PL/EN wszystkich opcji kreatora i 55+ pól profili, usunięcie zdublowanego przełącznika `post_fan_cool_90s` oraz zachowywanie dokładnej nazwy drukowanej płytki zamiast ogólnego tytułu projektu `.3mf` podczas aktywnego wydruku. [PL / EN](docs/releases/v20.0.17.md)

## [20.0.16] Stable

- Naprawiono zmiany szpuli RFID w trakcie druku (AMS Lite) i blokadę slotu po zarchiwizowanym duplikacie RFID: natychmiastowe odpinanie nieaktualnej auto-przypisanej szpuli na AMS Lite przy zmianie tagu RFID, możliwość ręcznego przeniesienia tagu RFID ze zarchiwizowanego duplikatu na aktywną szpulę (PC, Pi i Android offline), zachowanie podziału warstw G-code przy zmianie RFID w tym samym slocie (`feed_tags.changed`), podmianę martwego wpisu duplikatu w `assign_log` na oryginalnej warstwie zmiany oraz możliwość oznaczenia podmienionej pustej szpuli jako „Pusta · 0 g” jeszcze w trakcie trwania wydruku bez psucia kalibracji EMA. [PL / EN](docs/releases/v20.0.16.md)

## [20.0.15] Stable

- Naprawiono synchronizację zarchiwizowanych i zakończonych („Pusta · 0 g”) szpul między PC a Androidem: automatyczne odświeżanie `archivedSpools` w `refreshAll()`, koniec fałszywego odrzucania offline `spool_finish`/`spool_delete` po synchronizacji Bambu Cloud, spójne Archiwizuj vs Usuń trwale między PC a Androidem oraz blokada odradzania się zarchiwizowanych szpul Bambu RFID jako nowych 1000 g. [PL / EN](docs/releases/v20.0.15.md)

## [20.0.14] Stable

- 1-klikowe podawanie z zewnętrznej suszarki przez AMS (bypass AMS PTFE): odblokowuje wybór dowolnej szpuli z suszarki mimo wiszącej fizycznej szpuli Bambu RFID na AMS Lite, automatycznie wstrzymuje/przywraca czytnik RFID AMS i wgrywa profil szpuli w trybie LAN-Only + Developer Mode (PC, Raspberry Pi i Android Standalone), działa w 100% bezpiecznie w trybie Cloud-Safe bez komend zapisu MQTT oraz wyklucza zbaipasowane sloty z uczenia dryftu `%` AMS. [PL / EN](docs/releases/v20.0.14.md)

## [20.0.13] Stable

- Uczenie dryftu `%` AMS per slot z Wi-Fi MQTT (w tym wyczerpania w trakcie druku i wycofanie splątań), poprawki liczenia gramów przy wyłączonym PC (`PREPARE`, monotoniczność, szpula zewnętrzna, `ignore_ams_rfid`), poprawki `ams_mapping2` i `ColorTimelineBar` oraz przycisk uruchamiania PocketSlice / Plateful na Androidzie. [PL / EN](docs/releases/v20.0.13.md)

## [20.0.12] Stable

- Android kończy wydruk po odebraniu FINISH, odtwarza wynik zapisany w tle po wyłączeniu drukarki i ukrywa nieaktualny czas. Opóźniony raport zużycia rozlicza ten sam wydruk tylko raz. [PL / EN](docs/releases/v20.0.12.md)

## [20.0.11] Stable

- Edycja profili Bambu Studio z kopią oryginału i wymianą JSON, osobna kalibracja czterech dysz, wspólny kafelek wydruku i szpuli oraz prognoza według warstw na Androidzie po odłączeniu serwera. [PL / EN](docs/releases/v20.0.11.md)

## [20.0.9]

[Opis wydania](docs/releases/v20.0.9.md)

- Precision Filament Accounting V2 rozlicza start według pierwszego narzędzia z G-code, a gęstość, pominięte obiekty i zmiany AMS według filamentu projektu. Przy wspólnym podajniku zmiana narzędzia nie dodaje kosztu wymiany szpuli. Android zachowuje plan 3MF z PC dla tego samego zadania i szpuli.
- Jeśli zadanie Bambu Cloud nie zawiera gramów dla slotów, PC i Android mogą sprawdzić nagłówek G-code właściwej płyty z profilu chmurowego. Ta prognoza wymaga dostępu do pliku i potwierdzonego mapowania. Sama nie zmienia magazynu.
- Podczas druku A1 mini z AMS Lite pokazuje osobno dla A1–A4 zapas przed drukiem, plan i stan po wydruku. Android ostrzega raz o danym niedoborze, także w slocie używanym później. Włącz powiadomienia i ostrzeżenia o małej ilości filamentu.
- Przy odmowie FTPS aplikacja sprawdza dane zadania, dostępny plik z Bambu Studio i poprzednie wydruki tej drukarki. Prognoza z archiwum wymaga zgodności nazwy, warstw, płyty i znanej średnicy dyszy. Masa z profilu 0,8 mm nie wymaga dodatkowego mnożnika. Różne pasujące plany blokują wybór. W polu „Wpisz gramy z Bambu Studio” wpisz zapotrzebowanie danej szpuli ze stratami. Ręczna prognoza i dopasowanie archiwalne nie zmieniają magazynu.
- Po zakończeniu bez planu i pomiaru w gramach serwer może wykorzystać spadek odczytu AMS z tej samej szpuli. Potrzeba dwóch wiarygodnych odczytów powyżej zera. AMS Lite często ich nie udostępnia.
- Tylko jednoznaczne RFID przypisuje szpulę automatycznie. Przy nowym tagu wybierz szpulę lub dodaj ją do magazynu. Bez tagu wybierz podpowiedź w slocie. Aby kontynuować na telefonie po wyłączeniu PC, odśwież dane podczas wydruku, wybierz tryb Auto i zapewnij telefonowi dostęp do drukarki lub Bambu Cloud. Telefon musi otrzymywać dane, aby ostrzegać.

## [20.0.8 Stable] - 2026-12-17

[Pobieranie i aktualizacja](docs/releases/v20.0.8.md) · [Podręcznik](docs/DOKUMENTACJA_PL.md) · [Testy](docs/TESTING_PL.md)

- A1 mini i AMS Lite mogą korzystać z pliku płyty zapowiedzianego przez Bambu Studio. Jeśli FTPS zawiedzie, a serwer odebrał pasujący komunikat z ważnym podpisanym linkiem Bambu i sumą MD5, spróbuje pobrać plik z chmury. Na pulpicie pojawi się „3MF (Bambu Cloud)”. Uruchom serwer przed wysłaniem wydruku. Tryb LAN Only wyłącza pobieranie z chmury.
- Jeśli plan w nagłówku G-code wskazuje PETG, a w podajniku przypisano PLA, pulpit ostrzega o konflikcie. Zachowuje masę płyty i wstrzymuje odliczenie z niewłaściwej szpuli. Program zachowuje kolejność filamentów także przy zerowym zużyciu pierwszego narzędzia.
- Po ostatniej warstwie, gdy grzałki są wyłączone i dysza stygnie, pulpit może pokazać „Chłodzenie”. Widać ostatni procent zgłoszony przez drukarkę i prognozę stanu szpuli po wydruku. Samo chłodzenie nie zamyka zadania ani nie zmienia zapasu.
- Po wyłączeniu PC Android może pobrać wynik z Bambu Cloud. Gdy identyfikatory zadania i drukarki pasują do otwartego wpisu z serwera, telefon zamyka ten wpis, zachowuje jego numer i notatki oraz chroni przed ponownym odliczeniem.
- Jeśli podczas druku brakuje kodu LAN lub drukarka odrzuca logowanie FTPS, serwer może sprawdzić kod tej drukarki na połączonym koncie Bambu. Zapisze nowy kod tylko po udanym logowaniu. LAN Only wyłącza sprawdzanie w chmurze. Przycisk „Pobierz plan ponownie” działa bez restartu. Odmowa odczytu po zalogowaniu ma osobny komunikat.
- Przy aktywnym PC odśwież aplikację na telefonie. Wybierz „Auto (PC → LAN lub chmura)”. Po wyłączeniu komputera otwórz aplikację z dostępem do internetu i w razie potrzeby wybierz „Synchronizuj chmurę”. Potrzebne są aktywna sesja Bambu Cloud i synchronizacja. LAN Only musi być wyłączony na drukarce i w aplikacji.
- Plan z PC pozostaje prognozą. Przy braku potwierdzonej szpuli albo sprzecznym materiale sprawdź historię. Anulowanie znane tylko z chmury nie powoduje odjęcia pełnego planu. Telefon nie musi pracować w tle, aby po otwarciu sprawdzić ostatnie zadania.
- [Jak sprawdzić stan szpuli bez PC](https://github.com/jakubwichnera87-byte/SpoolPilot/blob/v20.0.8/docs/LICZENIE_PL.md)

## [20.0.7 Stable] - 2026-12-17

[Pobieranie i aktualizacja](docs/releases/v20.0.7.md) · [Podręcznik](docs/DOKUMENTACJA_PL.md) · [Testy](docs/TESTING_PL.md)

- Windows i Raspberry Pi zapisują pobrany plik 3MF podczas druku. Po restarcie program sprawdza zgodność zadania, drukarki, płyty, liczby warstw i sumy SHA-256 lokalnej kopii. Może użyć tej kopii nawet po usunięciu pliku z drukarki.
- Jeśli po przerwie brakuje potwierdzenia zakończenia, otwórz wpis w Historii na serwerze lub sparowanym telefonie. Potwierdź wynik, szpule i rzeczywiste gramy. Po ręcznym rozliczeniu wybierz zapis samej historii. Ponowne wysłanie tej samej decyzji nie odejmuje filamentu drugi raz.
- Przed wyłączeniem komputera zaczekaj, aż ta wersja pobierze i odczyta plik. Sam plan nie dowodzi ukończenia druku. Zmiany szpul, pominięcia i przerwania podczas wyłączenia mogą wymagać weryfikacji. Do stałego monitorowania pozostaw włączony serwer.
- [Jak liczymy zużycie, przerwania i odpady](https://github.com/jakubwichnera87-byte/SpoolPilot/blob/v20.0.7/docs/LICZENIE_PL.md)

## [20.0.6 Stable] - 2026-12-17

[Pobieranie i aktualizacja](docs/releases/v20.0.6.md) · [Podręcznik](docs/DOKUMENTACJA_PL.md) · [Testy](docs/TESTING_PL.md)

- SpoolPilot ponawia pobieranie pliku 3MF przez FTPS podczas druku. Przy braku planu pulpit podaje etap odczytu. SpoolPilot sprawdza oba identyfikatory zadania Bambu Cloud i pomija pliki o jedynie podobnych nazwach.
- W profilu drukarki ustaw LAN Only zgodnie z ekranem urządzenia. Przy wyłączonym LAN Only można nadal pobierać pliki w sieci lokalnej, o ile drukarka je udostępnia. Przełącznik zmienia sposób łączenia aplikacji.
- W sekcji aktywnej szpuli otwórz **Plan z Bambu Studio**. Dla jednej szpuli możesz potwierdzić wykryty plan, wybrać pocięty plik lub wpisać masę płyty przed korektami. Samo przypisanie pozostawia stan szpuli bez zmian.
- Android zachowuje plan odebrany z serwera dla tego samego wydruku i szpuli. Przy pracy z wyłączonym PC zalecamy stale włączony serwer Raspberry Pi. Pulpit telefonu rozpoznaje utratę połączenia z serwerem.
- Przycisk **Pusta · 0 g** pozwala skorygować stan i uczyć współczynnik zużycia. Wykryty konflikt materiału w historii blokuje naukę. Windows zawiera lokalne narzędzia Studio i MCP tylko do odczytu diagnostyki.

## [20.0.5 Stable] - 2026-12-17

[Pobieranie i aktualizacja](docs/releases/v20.0.5.md) · [Podręcznik](docs/DOKUMENTACJA_PL.md) · [Testy](docs/TESTING_PL.md)

- Po ponownym uruchomieniu aplikacji na Windows w trakcie druku SpoolPilot wznawia śledzenie otwartego zadania. Odczytuje plan z pliku 3MF przez FTPS lub z aktywnego zadania Bambu Cloud przy włączonej synchronizacji. Sprawdza identyfikatory drukarki i zadania w chmurze. Samo odświeżenie prognozy nie obciąża szpuli.
- Pulpit rozdziela gramaturę płyty, udział aktywnego slotu i prognozę po korektach. Gdy brakuje planu i telemetrii zużycia, czas pozostały do końca nie służy już do wyliczania masy.
- W historii filtr „Do sprawdzenia” pomaga znaleźć rozbieżności w gramach i materiałach. Starsze rozliczenia i ważenia pozostają bez zmian.

## [20.0.4 Stable] - 2026-12-17

[Pobieranie i aktualizacja](docs/releases/v20.0.4.md) · [Podręcznik](docs/DOKUMENTACJA_PL.md) · [Testy](docs/TESTING_PL.md)

- Przy rozliczaniu wydruku SpoolPilot sprawdza materiał. Gdy projekt zgłasza PETG, a w slocie jest przypisane PLA, zużycie pozostaje do sprawdzenia. W historii widać ostrzeżenie o sprzecznych materiałach. Wcześniejsze wpisy i ważenia pozostają bez automatycznych korekt.
- Przy późnej synchronizacji z Bambu Cloud program sprawdza czas przypisania szpuli. Po zamianie dwóch szpul oblicza zmianę zużycia osobno dla każdej z nich i uwzględnia późniejsze ważenia.
- Android Stable wykrywa zainstalowaną obok aplikację TEST i pokazuje w ustawieniach instrukcję przejścia oraz wybór kopii w trybie samodzielnym.

## [20.0.3 Stable] - 2026-12-17

[Pobieranie i aktualizacja](docs/releases/v20.0.3.md) · [Podręcznik](docs/DOKUMENTACJA_PL.md) · [Testy](docs/TESTING_PL.md)

- Gdy drukarka straci łączność w trakcie wydruku, serwer nadal chroni dane przed przywróceniem kopii. Połącz drukarkę ponownie i poczekaj na końcowy status wydruku w historii. Następnie otwórz podgląd kopii jeszcze raz.
- Po ponownym uruchomieniu serwera SpoolPilot pamięta, które szpule podawały filament i na której warstwie zmieniono przypisanie. Gdy wraca do tego samego wydruku z danymi warstw, rozdziela zużycie między poprzednią i nową szpulę.
- Jeśli po wydruku zważysz szpulę, SpoolPilot zachowa wynik ważenia przy późniejszym pobraniu tego wydruku z Bambu Cloud oraz przy korekcie historii. Każdą szpulę sprawdza osobno, także po odtworzeniu kopii JSON.
- Po zapisaniu profilu program rozpoczyna monitorowanie w sieci lokalnej. Odróżnia aktualny odczyt od potwierdzenia połączenia i ponawia żądanie po ustaniu raportów. Osobno sprawdza dostęp do plików.
- Szpule można wybierać według długości lub masy, liczby kopii i rezerwy. Dodano zmianę średnicy filamentu oraz etykiety QR na A4 i rolkę 50 × 25 mm z odczytem offline i skrótem z widżetu Androida.
- Zapis zachowuje równoczesne zmiany różnych pól oraz zerową cenę materiału. Przy konflikcie na wspólnym serwerze można porównać obie wersje.
- Rozliczenia uwzględniają jednocześnie przełączenie AMS i wymianę szpuli w trakcie druku. Kolejne zadania mają niezależny postęp. Historię można porównać z poprzednim okresem tej samej długości.
- Gdy nie można ustalić drukowanej płyty, program pomija sumę mas ze wszystkich płyt projektu 3MF.
- Interfejs, diagnostyka i instrukcje dla Windows, Androida i Raspberry Pi są po polsku i angielsku. Wydanie zawiera kontrolę certyfikatu Androida i sumy SHA-256 trzech pakietów aplikacji i podręcznika offline.

## [10.0.5 TEST] - 2026-12-16

- Strona QR otwiera aplikację i wydanie pasujące do serwera TEST. Dostępne jest ręczne kopiowanie tokenu również przy zablokowanym schowku.
- Zapisanie profilu od razu rozpoczyna połączenie. Program ponawia prośbę o brakujący raport i szybciej wznawia połączenie po powrocie sieci na komputerze, Raspberry Pi i Androidzie.
- Centrum synchronizacji rozpoznaje zgodność serwera i zachowuje zmiany bez potwierdzenia po zerwaniu połączenia. Podgląd kopii porównuje materiały, ulubione i wpisy serwisowe.
- Magazyn i AMS obsługują wyszukiwanie po półce, EAN i materiale. Dodano ważenie seryjne, zmianę tary, plan suszenia, progi dla materiałów i częściowe dostawy.
- Historia, magazyn i zakupy eksportują przefiltrowane wyniki do CSV. Dodano ulubione, notatki, ręczne wpisy z datą, serwis poszczególnych drukarek i ocenę zapasu na serię wydruków z kosztami materiału i prądu.
- Jeśli w projekcie brakuje oznaczeń warstw, rozliczenie przerwanego druku korzysta z raportowanego postępu. Testy Windows i Androida sprawdzają wskazania panelu z symulatorem TLS MQTT.
- Zaktualizuj serwer jako pierwszy. Przed usunięciem poprzedniego APK TEST zapisz prywatną kopię. [Raport wydania](docs/releases/v10.0.5.md).

## [10.0.4 TEST] - 2026-12-16

- Przed przywróceniem kopii JSON na Windows, Raspberry Pi lub Androidzie można sprawdzić miejsce zapisu, masę filamentu i liczbę rekordów. Serwer wykonuje próbę na tymczasowej kopii SQLite. Zmiana pliku lub danych i rozpoczęcie druku blokują zapis.
- Kopie serwera zachowują powiązania wydruków z drukarkami, daty utworzenia, ustawienia slicera i listy obiektów. Import wykrywa sprzeczne wpisy szpul i chroni niewysłane zmiany na telefonie.
- Serwer wymaga uprawnień do pobrania kopii JSON i zabrania jej buforowania. Ręczne sprawdzanie aktualizacji w TEST wyszukuje wydania tego kanału.
- Kopia z komputera bez skonfigurowanej drukarki nie zastąpi obecnych drukarek przykładową A1 Mini.
- Paczki Windows, Android, Raspberry Pi i interfejs WWW powstają z jednej wersji kodu. Procedura wydania sprawdza uruchomienie programu z ZIP na Windows.

Przed usunięciem poprzedniego APK przeczytaj [instrukcję przenoszenia danych](docs/releases/v10.0.4.md).

## [10.0.1] - 2026-12-15

### Naprawiono i przywrócono (Pełna historia wydruków, parowanie QR 1 skanem, pełny katalog szpul i auto-przypisywanie AMS)
- **Przywrócono CAŁĄ historię wydruków i suszenia (PC + Android):** Naprawiono odczyt `{ items, total }` z `/api/prints` i `/api/drying-logs` w `useAppStore.ts`, podniesiono limit `/api/prints` do `10 000`, włączono pełny eksport `full_export=True` w `/api/mobile/bundle` i `/api/mobile/pair-claim`, naprawiono pola w Analityce oraz dodano wyszukiwarkę, filtry statusu i przycisk **„Importuj pełną historię z Chmury”** (`POST /api/cloud/import-full-history`).
- **Przywrócono parowanie kodem QR (1 skan) + 100% zgodności z `MainActivity.java` i migrację z v9:** Dodano wbudowany skaner aparatu QR w WebView (`getUserMedia` + `BarcodeDetector` + wklejenie linku), pobieranie pełnego stanu przez `/api/mobile/pair-claim`, automatyczny fallback LAN → Tailscale, przyciski kopiowania i rotacji QR na PC, dokładną zgodność `NativeBridge` (5-arg `httpRequestAsync`, 2-arg JSON `__onNativeHttpAsync`, 1-arg `onNativeMqttMessage`, SAF backup, widżety) oraz bezstratną migrację istniejącego stanu v9 z `NativeBridge.loadState()`.
- **Przywrócono pełny katalog szpul/kolorów i automatyczne przypisywanie AMS:** Dodano selektor `FilamentCatalogPicker` (600+ kolorów wszystkich marek i linii, wyszukiwarka, automatyczna gęstość i katalog tar pustych szpul z `/api/catalogs` oraz wbudowanego katalogu APK), przycisk **„Auto-przypisz z AMS”** (`unlock_slots: true`), odznaki `AUTO` / `Zablokowany`, opcjonalną blokadę ręczną (domyślnie wyłączona) oraz pełne offline auto-przypisywanie RFID i non-RFID w MQTT na Androidzie.

## [10.0.0] - 2026-12-15

### Zmieniono (Kompletna Przebudowa Architektury — Czysty Ekosystem Bambu Lab)
- **Jeden nowoczesny frontend (`React 19 + TypeScript strict + Vite 6 + Tailwind CSS v3.4 + Zustand`):** Zastąpiono ~2,0 MB starego monolitu JS/HTML jedną, ściśle typowaną bazą kodu kompilowaną na **PC (`frontend/dist/`)** oraz **Androida jako klasyczny non-ESM IIFE single-file (`android/assets/www/index.html`)** — eliminując błędy `file://` CORS i regresje typu `ReferenceError`.
- **5 czystych zakładek głównych (bez ukrytego menu „Więcej”):** **Pulpit**, **Szpule** (Magazyn / Suszenie / Zakupy), **Historia** (Wydruki z rozbiciem zużycia / Analityka z taryfą G12 / Serwis), **G-code** (czysty kreator G-code na PC i sparowanym Androidzie; czytelny komunikat wymagający PC w trybie offline) oraz **Ustawienia**.
- **Synchroniczny mostek Android Java→JS:** Rejestracja wszystkich callbacków `window.*` synchronicznie przed `createRoot(...)` z kolejką FIFO na wczesne zdarzenia z natywnego shella.
- **Modularny backend FastAPI (`backend/core.py` + 10 routerów w `backend/routers/`):** Podział 13 305-linijkowego monolitu na czyste routery domenowe z zachowaniem 100% wstecznej kompatybilności bazy SQLite z v9.
- **Wspólne Golden Test Fixtures (`tests/fixtures/*.json`):** Identyczne przypadki testowe uruchamiane jednocześnie w `pytest` (Python) i `vitest` (TypeScript) — gwarantują zgodność kolorów Bambu, bezduplikatowego RFID, Precision Accounting v2, EMA, gramów z Bambu Cloud oraz naprawy Przed/Po.
- **Natywne testy E2E w GitHub Actions (`.github/workflows/e2e-native.yml`):** Automatyczna weryfikacja na prawdziwym `SpoolPilot.exe` WebView2 (port CDP `9222`) oraz prawdziwym Emulatorze Androida API 34 (flaga CI-only `SPOOLPILOT_WEBVIEW_DEBUG=1` twardo blokowana na kluczach release, port CDP `9223`, test przycisku Wstecz i brak crashy w `logcat`).
- **Usunięty balast:** Trwale wycięto Wyszukiwarkę modeli 3D / 3D Picks / Bibliotekę, RPG/XP, Smart Plugi, skaner AI/kamerę, Spoolmana/Google Drive/WebDAV oraz zewnętrzne webhooki.
- **Przewodnik rozwoju AI w repozytorium:** Zaszyto `AGENTS.md` oraz `docs/AI_DEV_PROMPT.md` z gotowym promptem startowym do kolejnych czatów.

## [9.5.6] - 2026-12-15

### Naprawiono (Krytyczny hotfix Android — start sparowanej apki, Więcej/More, Ustawienia i statystyki)
- **Naprawiono `ReferenceError: lastPcSyncOkMs is not defined` na sparowanych telefonach Android:** Zadeklarowano zmienną `lastPcSyncOkMs`, podpięto jej aktualizację w `callPcIfReachable()` (przy połączeniu LAN / Tailscale i przejściu w tryb offline) oraz poprawiono sprawdzanie `store.remote_base_url` w `refreshMobPrecisionModeBadges()`. Usuwa to błąd z `v9.5.5`, który przerywał start aplikacji na sparowanym telefonie i blokował menu **More/Więcej**, **Ustawienia**, statystyki szpul oraz zakładki.
- **Rozszerzono automatyczne testy UI:** Dodano stały test Chromium CDP (`test_android_paired_full_navigation_more_settings_spools_stats_zero_errors`) weryfikujący sparowanego Androida (z `lan_base_url`, `remote_base_url` i `NativeBridge`) w języku EN i PL na wszystkich zakładkach, menu More, Ustawieniach, naprawie Przed/Po, szpulach, statystykach i MQTT.

## [9.5.5] - 2026-12-15

### Naprawiono (Precyzyjne liczenie filamentu v2 i auto-kalibracja EMA)
- **Koniec z podwójną korektą gęstości (PLA Matte i tryb Cloud):** `compute_density_ratio_with_meta()` stosuje mnożnik `spool_density / slicer_density` wyłącznie wtedy, gdy rzeczywista gęstość slicera została odczytana z metadanych `.3mf` / G-code i różni się o `> 0.01 g/cm³` (koniec z domyślnym `1.24`, które zawyżało Bambu PLA Matte o `+6.45%` / ~65 g na kg).
- **Koniec z dublowaniem narzutu startowego i odpadu AMS:** Dynamiczny narzut startowy (`G-code` + `M983`) zastępuje (a nie sumuje się ze) statycznym `per_print_overhead_g`, a `ams_change_waste_g` jest pomijane, gdy plik `.3mf` (`purge_grams > 0`) lub Bambu Cloud już zawierają płukanie i wieżę.
- **Naprawa kalibracji EMA przy dobiciu do `0.0 g`:** Przechowywanie niesclampowanego `theoretical_remaining_g = label_weight - weight_used` i akceptacja ujemnego `expected_remaining_g` na PC i Androidzie — ważenie zawyżonej szpuli (`0.0 g` w apce vs np. `90 g` na wadze) poprawnie ściąga mnożnik strat EMA w dół, a przekroczenie progu `±15%` wyświetla czytelny komunikat w UI.
- **Tryb Cloud i przejrzyste rozbicie wyliczeń (Debug Breakdown):** Dodano statusy trybu PC vs Cloud przy opcjach v2 oraz zapis pełnego rozbicia (`base_slicer_g`, `density_factor`, `startup_overhead_g`, `ams_waste_g`, `waste_factor_g`, `total_deducted_g`) widocznego w Historii na PC i w szczegółach wydruku na Androidzie.

### Dodano (Przycisk naprawy Przed / Po, auto-dodawanie Bambu RFID offline na Androidzie i mapowanie kolorów Bambu)
- **Przycisk naprawy Przed → Po (PC + Android):** Dodano `🔧 Napraw zawyżone szpule i EMA (Przed / Po)` (`GET /api/accounting/repair-preview`, `POST /api/accounting/repair-apply` oraz tryb offline na Androidzie z synchronizacją `repair_accounting` do PC) pozwalający odzyskać nadmiarowo odjęte gramy, naprawić stare nazwy kolorów `#HEX` i wyzerować skażone EMA bez konieczności ważenia szpul.
- **Oficjalne nazwy kolorów Bambu na Androidzie i leczenie `#HEX`:** Dodano `resolveMobBambuRfidLine()` / `resolveMobBambuRfidColorName()` z pełną paletą Bambu Lab (koniec z zapisywaniem `#HEX` przy imporcie z Bambu Cloud na telefonie) oraz automatyczne leczenie starych nazw `#HEX` w `create_spool`, `_sync_rfid_slot`, `bambu_cloud.py` i narzędziu naprawy.
- **Bezduplikatowe auto-dodawanie szpul Bambu RFID na Androidzie (gdy PC jest wyłączony):** Nieznane szpule Bambu Lab z RFID wykryte w AMS przy wyłączonym PC są automatycznie dodawane (zgodnie z ustawieniem `auto_create_rfid_spools`), łączone z istniejącymi ręcznymi szpulami Bambu bez tworzenia duplikatów, chronione przed wskrzeszaniem zarchiwizowanych RFID, ściśle oddzielone od nieznanych szpul bez RFID oraz bezkolizyjnie scalane z PC po jego włączeniu.

## [9.5.4] - 2026-12-14

### Dodano (Logi diagnostyczne i tryb debugowania — PC + Android)
- **Aplikacja PC (Backend + UI w `Ustawienia → Kopie i dane`):**
  - Dodano `backend/debug_logger.py` z bezpiecznym wielowątkowym buforem (600 ostatnich wpisów), automatycznym maskowaniem sekretów (tokeny JWT, `Bearer`, `access_code`, `bambu_cloud_token`, `pc_pair_token`, hasła, klucze API, webhooki) oraz opcjonalnym rotującym plikiem logów (`data/logs/spoolpilot_debug.log`, 2 MB × 3 kopie) przełączanym na żywo (`debug_logging`).
  - Dodano zabezpieczone endpointy `/api/debug/logs`, `/api/debug/logs/clear` i `/api/debug/logs/download` oraz podgląd na żywo w aplikacji (filtr poziomu, wyszukiwarka, Odśwież, Kopiuj, Pobierz `.txt`, Wyczyść) łączący logi serwera i błędy JS interfejsu.
- **Aplikacja Android Companion (`⚙️ Ustawienia → Kopie`):**
  - Dodano panel `🐛 Logi diagnostyczne i debugowanie` z przełącznikiem szczegółowych logów, buforem 400 wpisów z automatycznym maskowaniem sekretów, filtrowaniem, kopiowaniem, eksportem do `.txt` i czyszczeniem (dostępny również w Katalogu Funkcji).

### Naprawiono (Podmiany szpul przy wyłączonym PC i mignięcie przy starcie Androida)
- **Historyczne mapowanie szpul `cloud_task_spool_map`:**
  - Android zapisuje teraz mapowanie `cloud_task_id → { "ams:slot": spool_id }` przy każdym zakończonym wydruku z Bambu Cloud, dzięki czemu nawet podmiana szpuli w tym samym slocie AMS między wieloma wydrukami przy wyłączonym PC rozliczy każdy wydruk na właściwej szpuli po włączeniu komputera.
  - Dodano wsteczną korektę przypisania w `_apply_mobile_pending_ops_locked()`, jeśli PC zdążył wcześniej pobrać wydruk z chmury na nowszą szpulę (zwraca gramy nowszej szpuli, odlicza właściwej historycznej szpuli i aktualizuje wpis w tabeli `prints`).
- **Brak 6-sekundowego mignięcia przy otwarciu Androida w trakcie druku:**
  - Naprawiono czyszczenie pobranej miniatury (`live.cover`) i szacunku gramów (`live.jobGrams`) przy pierwszym połączeniu MQTT `OFFLINE → RUNNING`, jednocześnie zachowując czyszczenie stanu przy starcie faktycznie nowego wydruku (`IDLE/FINISH/FAILED → RUNNING`).

## [9.5.3] - 2026-12-14

### Naprawiono (Szacowanie gramów na żywo w Androidzie bez PC)
- **Aplikacja Android Companion (tryb Bambu Cloud przy wyłączonym PC):**
  - Naprawiono komunikat `przed wydrukiem, brak szacunku zużycia` (`before print, no usage estimate`) przy wyłączonym PC — synchronizacja Bambu Cloud (`/v1/user-service/my/tasks`) zapisuje teraz wagę aktywnego wydruku (`weight`) oraz dokładne rozbicie per-slot (`amsDetailMapping`) do `live.jobGrams` i `live.jobSlotGrams`.
  - Dodano dokładne wyliczanie per-slot dla druków wielokolorowych AMS, monotoniczne odliczanie na żywo (`przed → teraz → po wydruku`), spójny z PC przelicznik strat/narzutu oraz 3-stanowy alert ryzyka braku filamentu (`Bezpiecznie` / `Na styk` / `Zabraknie`) bez potrzeby włączania komputera.
  - Dodano automatyczne pobieranie wagi bieżącego zadania z Bambu Cloud po 6 s od startu wydruku (z ponowieniem po 22 s) oraz przy otwarciu aplikacji w trakcie trwającego druku (z limitem co 45 s).

## [9.5.2] - 2026-12-14

### Naprawiono (Testy na żywo obu aplikacji — PC + Android)
- **Aplikacja PC (Web / Desktop):**
  - Naprawiono ciche blokowanie zapisu formularza `Zapisz stawki i automatyzacje` (`#form-settings`), gdy samokalibracja zapisała wartość z 2 miejscami po przecinku (np. `3.82`) niezgodną z HTML5 `step="0.1"` w zwiniętej sekcji Zaawansowane (`novalidate` + `step="any"` na wszystkich polach dziesiętnych).
  - Naprawiono kontrast trybu jasnego (Light Theme) na pasku górnym (selektor drukarki, pigułka `Cloud`, `Narzędzia ▾`), pasku sub-zakładek, kafelkach temperatur, kartach, menu i przyciskach.
  - Naprawiono filtr Historii `Nieudane / Anulowane` (uwzględnia zarówno `failed`, jak i `cancelled`), dodano otwieranie szczegółów/korekty po kliknięciu tytułu wydruku oraz poprawiono ciemny/jasny styl pól w oknie korekty zużycia (`.input`).
  - Naprawiono przełączanie języka `PL → EN` w Analityce (przyciski `7d/30d/90d/365d/All time` i karta Miesięcznego Bilansu Kosztów) oraz dodano odstępy i układ pionowy w kafelkach `.waste-kpi`.
  - Naprawiono ostatnie wycieki i18n i detale UI: tłumaczenie domyślnych nazw profili, ostrzeżeń bezpieczeństwa i logów zmian w Kreatorze G-code (EN), tłumaczenie `Thangs (all portals)` i usunięcie starej nazwy `BambuSpool` w `model_hub.py`, `data-i18n` dla motywu / przycisku Kreatora / tokenu Thingiverse, usunięcie powtórzonego `Slots` w nagłówku AMS, szerokość filtrów PRO, odstęp pola HEX szpuli, miejsce na menu `…` dolnego wiersza szpul, opis GitHub Releases + łamanie URL w oknie Paruj Telefon QR oraz przewijanie na górę w Poradach 3D (`420+`).
- **Aplikacja Android Companion:**
  - Naprawiono otwieranie G-code Studio jako `📴 Offline` mimo aktywnego `🏠 PC Sync` — dodano bezpośrednie odpytywanie skonfigurowanego serwera PC (`force: true`) przy starcie zakładki.
  - Zabezpieczono automatyczny dzienny backup (`SpoolPilot_AutoBackup_YYYY-MM-DD.json`), aby uruchamiał się wyłącznie przez natywny `NativeBridge` na Androidzie (zero niechcianych pobrań w przeglądarce przy starcie).
  - Dodano przycisk **↩️ Cofnij / Undo** bezpośrednio w komunikacie toast po zakończeniu szpuli (`🏁`).
  - Naprawiono aktualizację przycisku aktualizacji w menu `☰ Więcej` po przełączeniu `PL → EN`, usunięto stare napisy `v8.4` z tytułu i Wież Kalibracyjnych, usunięto martwe pola WebDAV/Dropbox z ustawień Kopii, przetłumaczono etykiety Narzędzi G-code / Floty / Kopii / Serwisu oraz dodano proxy przez PC w podglądzie MakerWorld (brak błędu CORS w przeglądarce).
  - Dopracowano układ mobilny `390px`: `white-space: nowrap` dla temperatury komory (`— °C`), brak ucinania nagłówka `AMS Lite + Zewnętrzna`, wyrównanie kolumn w Ustawienia → Alerty oraz spójne liczby kategorii (`49`).

## [9.5.1] - 2026-12-14

### Naprawiono i wzmocniono
- **Backend, Bambu Cloud i rozliczanie filamentu:**
  - Naprawiono krytyczny błąd `TypeError` po umyciu płyty PEI (`pei_wash_by_printer_json`), który powodował rollback transakcji i utratę odliczania gramów szpul w kolejnych wydrukach.
  - Naprawiono nadpisywanie zakończonych wydruków na żywo z Bambu Cloud MQTT przez `1,5 g` narzutu anulowania (co na stałe blokowało synchronizację realnej wagi i podziału wielokolorowego z chmury).
  - Zabezpieczono świeżą instalację (pusta lokalna baza) przed kasowaniem szpul użytkownika (`SpoolPilot #N`) w Bambu Cloud Filament Manager — są one bezpiecznie importowane.
  - Naprawiono błąd HTTP 500 (`NameError: _seed_default_maintenance`) przy pierwszym logowaniu do Bambu Cloud oraz uzupełniono pełne parametry importowanych drukarek (`bed_x/y/z`, `avg_watts`).
  - Naprawiono przywracanie backupu JSON (zgodność kolumn `maintenance_items` i `maintenance_logs` ze schematem SQLite).
  - Naprawiono synchronizację slotów RFID (`ams_trays` zamiast nieistniejącego klucza `ams`, poprawne kolumny `color_catalog`, rozróżnienie P1P vs zamknięte CoreXY oraz naprawę `resync_slots_from_live_trays`).
  - Przywrócono zapis 10 aktywnych ustawień (`notify_ams_humidity`, `ams_humidity_alert_pct`, taryfa nocna G12, amortyzacja/robocizna/separator CSV), znormalizowano region `"china" -> "cn"`, wzmocniono autoryzację LAN na `PATCH /api/settings` i ochronę ścieżek w `GET /api/prints/{id}/download-3mf`, dodano `GET /api/health`, naprawiono `POST /api/printers/test-connection`, zablokowano fantomowe zwroty gramów (`cloud_pre_weigh`), dodano naliczanie motogodzin i auto-archiwizację przy synchronizacji Cloud oraz naprawiono kalibrację w dół w `weigh_spool` i pełny `undo-finish`.
- **G-code Studio (Backend + PC + Android):**
  - `ULTRA_START_GCODE_NO_AMS` dostosowany do drukarek CoreXY (omija strefę obcinaka P1/X1 `X0..18, Y0..28` i komendy wyłącznie dla A1); bezpieczne makra serwisowe z limitami Z/stołu per model, bazowaniem przed płukaniem, `M18 E` w Cold-Pull i wyłączeniem grzałki przy wymianie dyszy.
  - Usunięto przedwczesne wyzwalanie wież kalibracyjnych i zdarzeń warstw w Start G-code oraz oscylacje na Z-hop; naprawiono `;LAYER:0`, błędny placeholder `{bed_temperature[current_extruder]}` i podwójną pauzę przy M600, nadpisywanie wentylatora w Fan Tower, zachowanie rozszerzenia `.gcode.3mf`, flagę `re.M` w `_remove_section`, wyciszanie `"Factory Bambu"`, tablice dwudyszowe H2D oraz parytet zapisu i walidacji OrcaSlicer.
  - Naprawiono wybór pliku `.3mf` w Teście CLI Kreatora PC, listę 8 drukarek i tytuł 11 reguł w X-Ray, wykrywanie wyrażeń w Regule 5 i `M109` wyłącznie w Start G-code w Regule 11, wyświetlanie ostrzeżeń i działający Diff + Dry-Run w Kreatorze Androida, wyciek `AudioContext` oraz natywny zapis makr `saveTextToDownloads` na Androidzie.
- **Aplikacja Windows Desktop, Instalator, Frontend PC i Android Companion:**
  - Wyeliminowano powielanie procesów `SpoolPilot.exe` i starego `BambuSpool.exe` (Windows Named Mutex single-instance + przywracanie okna, naprawa `quit_app()` z błędem `hud_window` i `on_closing()`, ujednolicony autostart w rejestrze `HKCU\...\Run\SpoolPilot`, czyszczenie starych skrótów `Startup\*.lnk` i wpisu `BambuSpool` w `installer.iss`, usunięcie `/RESTARTAPPLICATIONS` z updatera, dynamiczne wykrywanie APK w `SpoolPilot.spec`).
  - Usunięto martwe/uszkodzone elementy UI z v8 (import URL, dropzone skanera AI, puste przyciski Kalkulatory/Print Doctor, martwy baner AMS), dodano checkbox taryfy nocnej G12, backoff WebSocket + zamykanie przy `beforeunload`, auto-rozwijanie `<details>` w Global Search i `Cache-Control: no-cache` + `?v=9.5.1`.
  - Naprawiono auto-sync po powrocie na Wi-Fi/VPN na Androidzie (`"wifi".equalsIgnoreCase`), zachowywanie istniejących ustawień i IP/Access Code przy zapisie, znikanie banera wygasłej sesji Cloud po ponownym logowaniu + fallback JWT `uid`, zatrzymywanie MQTT po wylogowaniu z chmury, respektowanie `bg_watch` w `BootReceiver` i trybie offline, przeniesienie odczytu backupu SAF poza wątek UI oraz izolację `SPOOLPILOT_DATA_DIR` w `build_apk.ps1`.

## [8.4.8] - 2026-12-09

### Dodano
- **Opcja wyłączenia automatycznego unloadingu filamentu AMS (`disable_ams_auto_unload`, PC + Android + G-code Studio):**
  - Dodano przełącznik w ustawieniach (domyślnie wyłączony, pełny parytet 6 języków), który blokuje automatyczne wycofywanie filamentu z AMS w backendzie i powiązano go z generatorem End G-code.
- **Dwukierunkowa synchronizacja suszenia filamentu PC ↔ Android (`GET /api/dryers/active`, WS `dryer_updated`):**
  - Uruchomienie, aktualizacja lub zatrzymanie timera suszenia (np. TPU) na telefonie (Android) lub komputerze (PC) natychmiast synchronizuje stan między urządzeniami bez dublowania sesji.

### Naprawiono i ulepszono
- **Auto-podział gramów przy podmianie szpuli RFID w pauzie w tym samym slocie AMS:** Włożenie nowej szpuli RFID (lub ręczna zmiana slotu) podczas pauzy automatycznie dopisuje zmianę warstwy do `sess.assign_log` i dzieli gramy z G-code między szpulę startową (`slot_snapshot`) a nową.
- **Koniec fałszywych alarmów niezgodności dyszy na A1 / A1 mini:** Śledzenie stabilnej średnicy dyszy (`stable_nozzle_diameter`) w `IDLE`/`RUNNING` i ignorowanie chwilowych skoków firmware w fazie `PREPARE` / Filament Swap (`stg_cur in (4, 24)`).
- **Podgląd kalibracji dla szpul archiwalnych `0 g` (`empty_spool`) + ochrona przed podwójnym liczeniem gęstości:** Odczyt ostatniego wpisu `empty_spool` dla szpul `0 g` oraz korekta dryfu dla materiałów o innej gęstości (np. PLA Matte `1,32` vs `1,24 g/cm³`).
- **Poprawki generatora End G-code (A1 / A1 mini):** Usunięcie zbędnego fabrycznego bloku parkowania `M17 Z0.4` przed Unified Post-Print Cooling (z zachowaniem resetów `M220`/`M201.2`/`M73.2`/`M1002`), pomijanie cięcia/cofania AMS (`M620 S255`/`T255`/`G1 X181`) przy wyłączonym unloadingu AMS, złagodzenie uderzeń o wiper (`F30000 → F18000`), clamp pierwszego ruchu Z (`min(max_layer_z + 0.4, 180.0)` / `256.0`) i usunięcie zduplikowanych `M104 S0`/`M140 S0`.
- **Koniec dublowania się szpul w Filament Managerze Bambu:** Pełna idempotentność i jednoznaczna deduplikacja przy wielokrotnej synchronizacji z Bambu Studio, Bambu Cloud i AMS/RFID bez utraty historii zużycia.
- **AI Spaghetti Guard, stabilność API w tle i i18n:** Usunięto wycofany `gemini-2.5-flash-lite`, dodano czarną listę `*-image`/`*-omni`/`*-live`, per-model cooldown (404/429 z `Retry-After`/503), czytelne logi timeoutów oraz bramkowanie przez CV v2 + heartbeat; dodano Circuit Breaker (60 min po 2× 403/429) dla zewnętrznych wyszukiwarek, blokadę pre-fetchu Odkrywaj w Trybie Czystym, backoff 429 w Bambu Cloud oraz zlokalizowano powiadomienie `model_caught` (PL/EN).

## [8.4.7] - 2026-12-08

### Dodano
- **Spool-Finisher `.gcode.3mf` Auto-Import (PC + Android + FTPS + Biblioteka 3D):**
  - Automatyczne wykrywanie pociętych plików `.gcode.3mf` z aktywnego wydruku FTPS, cache drukarki, Biblioteki 3D, Pobranych i cache Bambu/OrcaSlicer (bezpieczne tokeny, pomijanie niepociętych `.3mf` oraz gotowych `*_SpoolFinisher.gcode.3mf`).
  - Nowe endpointy `GET /api/ams/spool-finisher/candidates`, `POST /api/ams/spool-finisher/import-from-printer`, `POST /api/ams/spool-finisher/analyze-auto` i `POST /api/ams/spool-finisher/build-auto` (pełny interaktywny Spool-Finisher na Androidzie!) + automatyczny zapis gotowego pliku z nowym `.md5` do Biblioteki 3D.
  - Naprawiono błąd wielo-AMS (`"0:0"` / `"0:1"` / `"1:2"`) w Spool-Finisher na PC (koniec z HTTP 422).
- **Precyzyjne Liczenie Filamentu v2 (Zero podwójnego liczenia!):**
  - **Dynamiczny narzut startowy z G-code + detekcja M983 Flow Dynamics:** zamiast stałego ryczałtu `1,5 g` liczy realną ekstruzję przed 1. warstwą (~`0,35 g` przy Turbo Start / Poop Saver vs ~`2,3–2,5 g` przy fabrycznym starcie z `M983` / `stg_cur == 8`). Stały ryczałt wchodzi wyłącznie przy braku `.gcode.3mf` — nigdy oba naraz.
  - **Odejmowanie ręcznego Load / Purge poza wydrukiem (`stg_cur == 24`):** automatycznie odejmuje konfigurowalny odpad (domyślnie `1,0 g`, debounce 12 s) z aktywnego slotu AMS/zewnętrznego wyłącznie w stanie IDLE (zero dublowania w trakcie druku).
  - **Korekta gęstości szpuli vs slicer + auto-kalibracja EMA per materiał:** dodano pole `density_g_cm3` na szpuli (z domyślnymi gęstościami podtypów, np. PLA Matte `1,32` vs Generic PLA `1,24 g/cm³`) oraz osobną samokalibrację EMA (`PLA`, `PLA MATTE`, `PETG`, `TPU`, twardy limit `0–6%`, odrzucanie anomalii `>12–15%`).
  - **Osobny licznik strat na zmianę koloru AMS (`ams_change_waste_g`, domyślnie `0,10 g/zmiana`):** oddzielony od procentowego mnożnika wydruku (dokładny do warstwy przerwania przy anulowaniu).
  - **Indywidualna tara pustej szpuli z ważenia „Nowa pełna (1000 g)”:** endpoint `POST /api/spools/{id}/calibrate-tare` + pole w oknie ważenia na PC i Androidzie (`1258 g − 1000 g = 258 g` → dokładność ±1 g wagi kuchennej).
  - **Bezpieczny podgląd kalibracji z archiwalnych szpul na życzenie (`≥500 g`, resztka `1–80 g`, dryft `≤12%`):** podgląd bez zapisu + opcjonalne zastosowanie wyłącznie na przyszłe wydruki (zero grzebania wstecz w historii i wagach).
- **Nowoczesne Uporządkowanie i Oczyszczenie UI (PC Windows + Android — 100% Funkcji Zachowane):**
  - **Synchronizowany Tryb Czysty (Codzienny) vs Tryb Ekspert (`ui_experience_mode`):** spokojny widok na co dzień (ukrywa RPG / 6-silnikowe szukajki), 1 klik przywraca wszystkie narzędzia eksperckie.
  - **Minimalistyczny Ekran LIVE (1 rzut oka):** uproszczony nagłówek drukarki (Nazwa + 1 główna pigułka statusu + 1 klikalna pigułka trybu MQTT; model/IP/FW w jednej dyskretnej linii), ukryty pasek 0% w IDLE, 1-wierszowy zwijany AI Guard (auto-rozwijanie przy alarmie), maks. 3 główne przyciski + rozwijane `⋯ Więcej akcji`.
  - **Czyste Narzędzia i Ustawienia:** podział narzędzi AMS na czyste zakładki (PC i Android), sekcja podstawowych ustawień na górze oraz wyszukiwarka Ustawień automatycznie rozwijająca i podświetlająca pasujące akordeony.

## [8.4.6] - 2026-12-08

### Naprawiono i zweryfikowano (Głęboki Audyt QA obu aplikacji)
- **Naprawiono błąd HTTP 422 w Ustawieniach Androida (`search_default_sort`):** dopasowano wartości `#st-search-sort` w `android/assets/www/index.html` (`smart`, `popular`, `newest`) dokładnie do walidacji backendu `PATCH /api/settings`, dzięki czemu zmiana domyślnego sortowania wyszukiwarki 3D na Androidzie zawsze zapisuje się bez błędu 422.
- **Dodano brakujący typ gniazdka `Home Assistant` w Ustawieniach Androida:** `#st-plug-type` obsługuje teraz komplet 7 typów gniazdek backendu (`shelly`, `tasmota`, `tapo`, `kasa`, `tuya`, `ha`, `webhook`).
- **Usunięto mylący nieaktywny przełącznik `studio_weight_in_preset_name` na Androidzie:** zgodnie z PC, gdzie backend celowo nie zmienia nazw presetów, by nie rozrywać referencji w Bambu Studio.
- **Pełny Zestaw Testów E2E (`tests/test_v845_exhaustive_ecosystem_qa.py` + Test Live w Przeglądarce):** 0 duplikatów ID (`863` PC + `800` Android), 0 brakujących funkcji JS (`472` PC + `656` Android), 0 brakujących metod Java Bridge (`28/28`), 0 błędów konsoli JS w obu aplikacjach na żywo, 100% synchronizacji ustawień + bezpieczeństwa pair-tokena, wszystkie tryby MQTT + Hybrydowe Chłodzenie, idempotentny sync offline Androida, weryfikowane kopie `.zip`, pełny G-code Studio i dwujęzyczne instrukcje PDF.

## [8.4.5] - 2026-12-08

### Dodano
- **❄️⚡ Hybrydowe Chłodzenie Stołu (Oba tryby naraz: G-code Cloud-Safe + LAN MQTT!):**
  - W Kreatorze G-code Studio (PC i Android) można teraz włączyć **jednocześnie** autonomiczne chłodzenie czasowe w G-code (`wait_bed_cool`) oraz chłodzenie na żywo po LAN MQTT do dokładnej °C (`cool_park_center`) + przycisk 1-klik **⚡ Włącz oba (Hybryda)**:
    - W trybie **Cloud-Safe lub przy wyłączonym PC** drukarka wykonuje pełną czasówkę G-code nad wydrukiem i bezpiecznie parkuje (zero błędów HMS!).
    - W trybie **Pełny LAN (Developer Mode) + PC ON**, jeśli stół ma jeszcze powyżej zadanej °C po czasówce, LAN MQTT bezpiecznie podnosi Z (`ZUP`), wraca na `+10 mm` nad wydruk (`ZHOVER`), dogasza omiataniem do dokładnej temperatury z termistora, parkuje i wyłącza silniki (`M18`).
- **📋 Interaktywna Tabela „Co działa w jakim trybie?” w PC i Androidzie:**
  - Dodano rozwijaną tabelę zgodności (`#pc-mqtt-mode-matrix-details` na PC, `#mob-mqtt-mode-matrix-details` na Androidzie) bezpośrednio w ustawieniach trybu MQTT — natychmiast widać, co działa w **`🛡️ Cloud-Safe`**, **`🔓 Pełnym LAN (Developer Mode)`** oraz **`📴 Offline`**, w tym jasne wyjaśnienie cichego chłodzenia pasywnego na A1 / A1 mini (wyłącznie przy modelach do sufitu `>175/251 mm` lub blokadzie MQTT Cloud-Safe).
- **Zaktualizowana Pełna Dokumentacja PL + EN (PDF i Markdown):**
  - Zaktualizowano obie wbudowane instrukcje PDF oraz dokumentacje Markdown o Tryb Hybrydowy chłodzenia, Tabelę Trybów, wyjaśnienie A1/A1 mini oraz 100% parytet ustawień na Androidzie (`111 / 111`).

## [8.4.4] - 2026-12-08

### Dodano i naprawiono
- **100% Parytetu Ustawień na Androidzie (`111 / 111` ustawień backendu):**
  - Dodano wszystkie 26 brakujących wcześniej ustawień PC do aplikacji Android (w zakładkach `Backup`, `Alerty/Zaawansowane` i `Flota/Chmura`, w pełni synchronizowane z PC i przetłumaczone PL + EN): pełna konfiguracja Auto-Kopii PC (interwał, liczba kopii, miniaturki, własny folder), 5 lokalnych luster chmury (Dokumenty / Google Drive / OneDrive / Dropbox / MEGA), WebDAV i Dropbox API, `export_all_slicers`, gramy `[g]` w nazwach presetów Bambu Studio, dwujęzyczne wyszukiwanie 3D + domyślne sortowanie + token Thingiverse, nocne Auto-Off gniazdka Smart Plug, interwał synchronizacji Bambu Cloud oraz zdalne przełączniki Windows PC (`start_with_windows`, `close_to_tray`, powiadomienia Windows/przeglądarki).
- **Realny Status Trybu MQTT i Wykrywanie Nowego Firmware Bambu (PC i Android):**
  - Android aktualizuje teraz `mqtt_write_restricted`, `mqtt_write_blocked`, `mqtt_cloud_safe_mode`, `auth_locked_fw_suspected` i wersję firmware przy **każdym** odświeżeniu Live `/api/dashboard` (nie tylko przy pełnym bundle).
  - Na PC i Androidzie tryb `Auto` odróżnia teraz nowszy firmware z Bambu Authorization Control (`⚠️ Auto (Nowy FW • Cloud-Safe zalecany)`) od potwierdzonego `🛡️ Cloud-Safe`, `🔓 Pełny LAN (Developer Mode)` oraz odblokowanego `✅ Auto LAN`, i wyświetla dokładny opis połączenia i wersji FW w Ustawieniach.

## [8.4.3] - 2026-12-08

### Dodano i ulepszono
- **Pełnopredkościowa Ochrona Podpór Drzewiastych („🌲 Anti-Knock”) Wbudowana we WSZYSTKIE 124 Profile Dysz i 27 Profili Filamentów (0% zwalniania!):**
  - Zamiast osobnych wolniejszych profili usunięto 4 osobne profile `*_tree_antiknock` (`128 → 124`) i wbudowano pełnopredkościowe poprawki przeciw łamaniu podpór drzewiastych do **absolutnie każdego ze 119 profili niewazowych (dysze 0.2 / 0.4 / 0.6 / 0.8 mm)** — **bez żadnego zwalniania prędkości druku, podpór ani ruchów jałowych**: `support_type="tree(auto)"`, `support_style="tree_strong"`, `tree_support_wall_count="2"`, średnica gałęzi dobrana do dyszy (`2 / 2.8–3 / 3.5 / 4 mm`), kąt rozszerzania `6°`, `Tree Brim 6–8 mm`, `reduce_crossing_wall="1"`, bezkolizyjne wypełnienie, 2 warstwy interfejsu i czyste odrywanie `Top Z-dist`.
  - Do **wszystkich 27 profili filamentów** dodano pełnopredkościowy **Spiral Lift Z-Hop** (`0.5 mm` PLA, `0.6 mm` PETG/kompozyty, `0.4 mm Slope Lift` miękkie TPU).
  - Zaktualizowano preset 1-klik `.3mf` `🌲 Podpory Drzewiaste Anty-Łamanie — Pełna Prędkość` (do plików z MakerWorld), aby również nie zwalniał prędkości, i dodano plakietki `🌲 Anti-Knock` na kartach profili (PC i Android).
- **Widoczny na Żywo Tryb Sterowania MQTT (PC i Android):**
  - Dodano klikalne plakietki trybu MQTT bezpośrednio na pasku Live na PC (`#live-mqtt-mode-pill`), pasku Live na Androidzie (`#pr-mqtt-mode-badge`) oraz w Ustawieniach Androida (`#cfg-mqtt-cloud-safe-badge`) — od razu widać, czy drukarka pracuje w `🛡️ Cloud-Safe (LED + Odczyt)`, `🔓 Pełny LAN (Developer Mode)` czy `✅ Auto LAN (Pełny MQTT)`.
  - Dodano polskie tłumaczenia dla sekcji Zaawansowane / MQTT w Ustawieniach Androida.
- **Zero Konfliktów Chłodzenia Stołu (Ustawienia `Keep cooling fan ON until bed cools` vs G-code Studio):**
  - `backend/gcode_analysis.py` wykrywa zakończone chłodzenie czasowe z G-code Studio (`has_gcode_timed_cool`), dzięki czemu przy włączeniu obu opcji naraz SpoolPilot na A1 / A1 mini przechodzi płynnie na cichy nadzór pasywny (nigdy nie dmucha bez sensu P1 nad czyścikiem), a na zamkniętych CoreXY używa wyłącznie Aux P2 + Komory P3.
- **Android G-code Studio — Inteligentne Łączenie Katalogu i Dynamiczne Liczniki:**
  - `android/assets/www/gcode_studio_mobile.js` nie nadpisuje już nowszych profili z APK starszym katalogiem z PC oraz dynamicznie wyświetla realne liczby profili dysz i 27 filamentów.

## [8.4.2] - 2026-12-08

### Dodano
- **Kompletne 19-Rozdziałowe Instrukcje PDF i Markdown (Polski + Angielski, Wbudowane Offline):**
  - Utworzono pełną angielską instrukcję PDF i Markdown (`docs/SpoolPilot_Manual_PC_Windows_EN.pdf`, `docs/DOCUMENTATION_EN.md`, `scripts/generate_manual_pdf_en.py`) oraz zaktualizowano pełną polską instrukcję (`docs/SpoolPilot_Instrukcja_PC_Windows.pdf`, `docs/DOKUMENTACJA_PL.md`) do 19 rozdziałów opisujących każdą funkcję, ustawienie, narzędzie G-code i wszystkie 4 konfiguracje PC/Android ON/OFF.
  - Dodano automatyczny wybór języka w `GET /docs/manual.pdf?lang=en|pl` (oraz `/docs/manual_en.pdf`, `/docs/manual_pl.pdf`) i spakowano oba pliki PDF oraz wszystkie nowe moduły `backend.gcode_studio.*` bezpośrednio do instalatora Windows (`build/SpoolPilot.spec`).
- **Pakiet Anty-Łamanie Podpór Drzewiastych (PC + Android, PL + EN):**
  - Dodano **4 dedykowane profile procesowe `Tree Support Anti-Knock`** (`124 → 128` profili dyszy: `0.12mm`, `0.16mm`, `0.20mm` dla dyszy 0.4 mm + `0.08mm` dla dyszy 0.2 mm) oraz wzmocniono istniejące profile miniatur `Tree Slim` do 2 ścianek + 6 mm Brima + `reduce_crossing_wall`.
  - Dodano preset 1-klik **`.3mf` `🌲 Podpory Drzewiaste Anty-Łamanie`** (`97 → 98` presetów) + **Poradnik #53** + **Print Doctor #13** na PC i Androidzie.
- **Zestaw Testów 4 Topologii (PC/Android ON/OFF) i Codziennych Scenariuszy (`tests/test_v842_full_scenarios_and_topologies.py`).**

### Naprawiono
- **Głęboki Audyt Duplikatów, Osi Czasu Zmian Koloru i Chłodzenia:**
  - Naprawiono krytyczny błąd `_parse_dt()` w `backend/recommendation_engine.py` (ucinanie znacznika czasu do 17 znaków zerowało `prints_7d` i `streak_days`).
  - Naprawiono ucinanie osi czasu zmian koloru powyżej 300 zmian (`backend/main.py`), brak wyświetlania podczas nagrzewania `PREPARE` (`rem_min == 0`) oraz błąd koercji `Number(null) === 0` na PC (`frontend/app.js`).
  - Naprawiono błąd przesunięcia o 1 warstwę (`0-based layer_num`) w `backend/gcode_studio/layer_events.py`, aktualizację `different_settings_to_system` w `.3mf` oraz przeliczanie sum `.md5` dla pociętych `.gcode.3mf` w `layer_events.py` i `calibration_towers.py`.
  - Naprawiono brak sprawdzania trybu Cloud-Safe oraz komend `M140 S0`/`M104 S0` w `set_bed_cooldown_watch(active_fan=True)` (`backend/printer_hub.py`), ujednolicono zakres `cool_bed_now` do `65°C`, naprawiono przeładowanie profili `slow_anneal_cooldown` w `wizard_engine.py`, usunięto 3 martwe funkcje chłodzenia w `engine.py` i zapobieżono podwójnemu parkowaniu `present_print` + `end_showcase_pose`.
  - Usunięto duplikaty `_read_zip_member_capped` (`gcode_analysis.py` → `threemf.py`), ujednolicono `threemf.extract_color_changes`, usunięto zduplikowaną funkcję `safeJsonParse` w `android/assets/www/index.html` i wyrównano licznik profili (`128`) w `frontend/i18n.js`.

## [8.4.1] - 2026-12-08

### Dodano
- **G-code Studio v8.4.1 — Addytywne Ulepszenia (PC + Android):**
  - Dodano przycisk **`⚖️ Porównaj 2`** oraz panel porównania JSON w Menedżerze Profili na PC (`POST /api/gcode-studio/profiles/diff`).
  - Dodano przycisk **`🧙 Wyślij do Kreatora (End G-code)`** w Kompozytorze Melodii RTTTL na PC i Androidzie oraz ujednolicono silnik offline RTTTL na Androidzie do pełnego 3-głosowego `M17`/`M400 S1`/`M1006`.
  - Dodano **Generator Makr Serwisowych G-code 100% Offline** na PC i Androidzie: **Cold-Pull** (bez `M190 R`), **Wygrzewanie stołu/komory (Heat-Soak)**, **Bezpieczna wymiana/dokręcanie dyszy** oraz **Płukanie koloru** (bezpieczne segmenty `<=25 mm` w `M83`) z kopiowaniem i pobieraniem `.gcode`.
  - Dodano na Androidzie pełny parytet v8.4.1: **Podgląd Diff vs Fabryczny** w Kreatorze, **Inspektor Warstw X-Ray & 10 Reguł Bezpieczeństwa** (z wykresami SVG) oraz **Planer Zdarzeń Wielowarstwowych**.
  - Dodano pełną obsługę pociętych plików **`.gcode.3mf`** (`Metadata/plate_*.gcode`) w Wieżach Kalibracyjnych i Planerze Zdarzeń.
- **Alerty i Telemetria Warsztatowa:**
  - Podpięto codzienne przypomnienia serwisowe (`check_daily_maintenance_reminders`) oraz alert wysokiej wilgotności AMS (`notify_ams_humidity`, `ams_humidity_alert_pct`, 6h cooldown + 5% histerezy, z wyłączeniem otwartego AMS Lite).
  - Podpięto `maintenance_warn_before_hours` do statusu konserwacji oraz pełne przeliczanie `°C`/`°F` w telemetrii dyszy, stołu, komory, chłodzenia PEI i AMS na PC i Androidzie.

### Naprawiono
- **Krytyczne Poprawki Backendu i Sterowników:**
  - Naprawiono krytyczny błąd `TypeError` w `backend/notifier.py` (`discord_only=False`), który blokował powiadomienia `ntfy.sh` i przerywał wysyłkę do Discorda.
  - Naprawiono błąd SQL `OperationalError` w auto-archiwizacji pustych szpul w `backend/printer_hub.py` (poprawne kolumny `drying_started_at`, `drying_until`, `drying_target_temp`).
  - Wzmocniono `backend/smart_plug.py` (ochrona `math.isfinite` przed obejściem chłodzenia przez `NaN` + zamykanie połączeń Kasa/Tuya), `MoonrakerDriver` / `OctoPrintDriver` (zerowanie nieaktualnych pól w stanie `IDLE` oraz priorytet `FAILED` przed `OFFLINE`), `PrusaLinkDriver` i limit czasu strumieniowania kamer w `base.py`.
- **Utwardzenie G-code Studio, Motywów i Skryptów:**
  - Naprawiono fałszywe alarmy `M622.1 S1` i `M620 M` w `gcode_inspector.py`, deduplikację sąsiednich znaczników `; CHANGE_LAYER` / `; LAYER_CHANGE` (dokładna liczba warstw), śledzenie `G90`/`G91`, odrzucanie pustych/binarnych plików, sanityzację nazw RTTTL przed wstrzyknięciem nowej linii G-code i walidację JSON w `profiles/diff`.
  - Dopracowano kontrast motywów **Jasny Warsztat** i **OLED Czysta Czerń** na PC i Androidzie (karty G-code Studio, aktywne przyciski, nagłówek Szybkiego Startu i chipy statusu) oraz przetłumaczono modal dodawania drukarki na Androidzie.
  - Zaktualizowano `build_apk.ps1`, `Publikuj-Na-GitHub.ps1` i `scripts/generate_manual_pdf.py` (dynamiczna wersja i wykrywanie wycieku klucza Gemini).

## [8.4.0] - 2026-12-08

### Dodano
- **G-code Studio v8.4.0 — Addytywny Pakiet Narzędzi (`backend/gcode_studio/`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `gcode_studio_offline.js`):**
  - **Pakiet Wież Kalibracyjnych** (`calibration_towers.py` + `POST /api/gcode-studio/tools/calibration-tower`): Pressure Advance K-Factor (`M900 K`), Flow Rate (`M221 S`), Prędkość (`M220 S`) i Wentylator (`M106 P1`) dla `.3mf` oraz `.gcode` wraz z gotową tabelą linijki Z.
  - **Inspektor Warstw X-Ray & Audyt 10 Reguł Bezpieczeństwa** (`gcode_inspector.py` + `POST /api/gcode-studio/tools/inspect-layers`): wykresy SVG dla dyszy, stołu, wentylatora i prędkości, dziennik pauz/zmian narzędzi i 10 dwujęzycznych kontroli bezpieczeństwa.
  - **Planer Zdarzeń Wielowarstwowych** (`layer_events.py` + `POST /api/gcode-studio/tools/inject-layer-events`): planowanie wielu pauz (`M400 U1`), zmian koloru (`M600`), sygnałów (`M1006`) i zmian temp/prędkości/wentylatora na wybranych warstwach lub wysokościach Z.
  - **Kompozytor Melodii M1006 & Importer RTTTL** (`melody_composer.py` + 100% offline na Androidzie) z odsłuchem Web Audio.
  - **Podgląd Diff vs Fabryczny** + oszczędność czasu w Kreatorze, porównywarka profili użytkownika (`POST /api/gcode-studio/profiles/diff`) oraz przeszukiwalna **Ściągawka G-code Bambu Lab offline**.
- **14 Nowych Ustawień i Motywów Warsztatowych (Windows PC + Android):**
  - Motywy interfejsu (`Ciemny Grafit`, `OLED Czysta Czerń`, `Jasny Warsztat`), gęstość (`Komfortowa` / `Kompaktowa`), jednostki temperatur (`°C`/`°F`), przypomnienie mycia PEI (`pei_wash_interval_prints`), alert serwisowy + wyprzedzenie (`maintenance_warn_before_hours`), alert wilgotności AMS (`ams_humidity_alert_pct` + `notify_ams_humidity`), domyślne stawki Kalkulatora Wycen (`marża`/`VAT`/`odpad`/`ryzyko`), domyślna tara i średnica nowej szpuli, auto-archiwizacja pustych szpul (`auto_archive_empty_g`) oraz pełne pola Smart Plug Tapo/Tuya i czyszczenie klucza Gemini na Androidzie.
- **Spójność GitHuba i Dokumentacji:** Dodano `CONTRIBUTING.md` i `SECURITY.md`, zaktualizowano `README.md`, `README_PL.md`, `ROADMAP.md`, `docs/DOKUMENTACJA_PL.md` i `docs/INSTRUKCJA_GITHUB.md` do v8.4.0.

### Naprawiono
- **CI, Ostrzeżenia Teardownu i Błędy Międzywarstwowe:**
  - Wyeliminowano ostrzeżenia `aiosqlite` `RuntimeError: Event loop is closed` poprzez bezpieczne anulowanie w `get_db()` i śledzenie zadań w `PrinterHub`.
  - Zaktualizowano wszystkie workflowy GitHub Actions do wersji zgodnych z Node 24 (`checkout@v6`, `setup-python@v6`, `setup-node@v6` + Node 22, `setup-java@v5`, `upload-artifact@v6`, `download-artifact@v7`), dodano kontrolę spójności wersji i bramkę Zero-Polish-Leak EN do `ci.yml`, naprawiono dynamiczną nazwę pliku w `installer.iss` i `manifest.json` Stream Decka.
  - Naprawiono ucinanie wyników Analizatora Plików w G-code Studio, formatowanie wyniku Test CLI w Kreatorze, wczytywanie `available_printers` na Androidzie oraz dynamiczne liczniki katalogu (`97`/`124`/`27`).
  - Uzupełniono tłumaczenia EN/PL na Windows i Androidzie, naprawiono nadpisywanie języka PC przez `#mob-lang`, ujednolicono domyślne wartości na Androidzie (`0.75`/`100 g`) i dodano ścisłą walidację enum/HH:MM/webhook w `PATCH /api/settings`.

## [8.3.95] - 2026-12-08

### Dodano
- **Pełne uzupełnienie brakujących funkcji i ustawień na Windows PC (`frontend/index.html`, `frontend/app.js`, `frontend/i18n.js`, `desktop_app.py`):**
  - Dodano podgląd kamery drukarki na żywo (`/api/camera/snapshot` + `/api/camera/stream`), przełącznik lampki komory `💡 LED` oraz wybór prędkości druku (`Cichy`/`Standard`/`Sport`/`Ludicrous`) bezpośrednio na Dashboardzie Windows.
  - Dodano przycisk `Wyloguj` w Bambu Cloud, wybór regionu chmury (`global`/`cn`), przycisk `Połącz ponownie` (`Reconnect`), edycję korekty motogodzin (`print_hours_offset`), eksport CSV zleceń, przycisk `🧼 Umyto PEI` z licznikiem oraz czyszczenie duplikatów presetów slicera.
  - Udostępniono brakujące ustawienia: `printer_purchase_price_pln` (ROI), `energy_night_start`/`end`, `dry_days_pa_tpu`, `notify_low_spool`, `smart_plug_off_nozzle_c`, `backup_include_thumbnails`, `export_all_slicers`, ustawienia wyszukiwarki 3D (`search_bilingual_enabled`, `search_default_sort`, `thingiverse_api_token`), usuwanie klucza Gemini API + plakietki `✓ Saved` oraz przełączniki aplikacji Windows (`start_with_windows`, `close_to_tray`).
- **Pełne uzupełnienie brakujących funkcji i ustawień na Androidzie (`android/assets/www/index.html`, `backend/main.py`):**
  - Rozszerzono `/api/mobile/bundle` i zakładki ustawień Androida o: przełącznik i godziny taryfy nocnej, przełączniki automatyzacji po druku, szczegółowe zdarzenia powiadomień + godziny Ciszy Nocnej + webhooki/test na PC, osobny interwał `dry_days_pa_tpu`, zaawansowane ustawienia AI Guard + test klucza Gemini, pełną obsługę Smart Plug (`kasa`/`webhook` + próg dyszy), tryb Bambu MQTT Control Mode, opcje synchronizacji Cloud/Slicer, separator CSV, auto-sprawdzanie aktualizacji, eksport CSV zleceń i zdalne uruchamianie kopii `.zip` na PC.
  - Dodano: przycisk Stop (z podwójnym potwierdzeniem), wybór prędkości druku, `🧼 Umyto PEI`, usuwanie nieaktywnej drukarki z floty, akcje Bambu Cloud (wykrywanie drukarek, pobieranie Access Code, pełna historia), korektę motogodzin, import kalibracji slicera i czyszczenie duplikatów, Undo-Finish szpuli oraz w szczegółach wydruku: edycję/korektę gramów, odświeżenie z chmury, pobieranie `.3mf`, ponowne otwarcie w Studio i pytanie o zwrot gramów przy usuwaniu.

### Naprawiono
- **4. runda poprawek cross-layer i platformowych (`backend/main.py`, `printer_hub.py`, `desktop_app.py`, `frontend/app.js`, `android/`):**
  - Naprawiono `POST /api/ams/auto-refill-bridge` (odczyt koloru `"rgba"` + zapis `"printer_id"`), auto-czyszczenie stanu Cloud-Safe w `PrinterHub._maybe_auto_restore_ams_refill_spoof`, nadpisywanie pustym stringiem `ip_address` w `PATCH /api/printers/{id}` oraz blokadę HTTP 409 dla `POST /api/ams/lite-unlock` w trybie Cloud-Safe.
  - Naprawiono listy slotów multi-AMS (`B1–D4` i `AMS HT`) na Windows i Androidzie, obsługę `low_spool_threshold_g = 0`, synchronizację dwóch pól `bed_cooled_temp_c`, dynamiczny język menu zasobnika Windows oraz próg chłodzenia `bed_cooled_temp_c` w `desktop_app.py` i `/mini-hud`.
  - Naprawiono na Androidzie błędny klucz `#st-studio-sync` (`studio_auto_sync_spools`), blokadę HTTP 403 przy zapisie ustawień bez parowania, respektowanie Ciszy Nocnej i flag `notify_*` oraz odświeżanie `bed_cooled_temp_c` w `PrintProgressService`, sprawdzanie `haptic_enabled` w natywnej wibracji `MainActivity`, kolejkowanie wszystkich przełączników ustawień offline, synchronizację `armBedCooldown()` z PC oraz separator `csv_delimiter` w eksporcie CSV.

## [8.3.94] - 2026-12-08

### Naprawiono
- **3. runda głębokiego audytu całego projektu — 32 potwierdzone poprawki bezpieczeństwa G-code, Androida, synchronizacji offline, bezpieczeństwa LAN, multi-drukarek i parserów:**
  - **Bezpieczeństwo G-code Studio i Kreatora (`backend/gcode_studio/engine.py`, `wizard_engine.py`, `android/assets/www/gcode_studio_offline.js`):**
    - Zastąpiono zachłanne/niezachłanne wyrażenia `M623` w `disable_clump_detect` i `disable_timelapse` zbalansowanym usuwaniem zagnieżdżonych bloków `M622/M623` (zero osieroconych `M623`/`SKIPPABLE_END` w Bambu Studio 2025/2026 przy zachowaniu pełnej zgodności ze starszym G-code).
    - Naprawiono `_apply_short_prime_line` na pełnowymiarowym Bambu Lab A1 (256×256): bezpieczne `Y-0.5` zamiast `Y-2.5` oraz podniesienie `G0 Z5` przed `M109` i szybkim przejazdem `F30000`.
    - Zachowano `G4 S120` Heat Soak przy wyłączonym ABL na pełnowymiarowym A1, naprawiono wymuszanie ABL/Flow (`force_full_calibration` / `abl_mode="force"`) na A1, dodano sanityzację `build_plate` (ochrona przed wstrzyknięciem G-code i `re.PatternError`) oraz mapowanie `"Engineering Plate"` w `_wizard_plate_to_bambu`.
  - **Android Java i WebView Offline Sync (`MainActivity.java`, `PrintProgressService.java`, `android/assets/www/index.html`):**
    - Naprawiono crash `ReferenceError: save is not defined` w trybie offline funkcji `enableMobDryerFeed()`/`disableMobDryerFeed()`.
    - Naprawiono utratę operacji offline na szpulach z tymczasowym ujemnym ID w `queueOrPushOp()`, przekierowano `saveSpoolFromEditor()` przez `queueOrPushOp()`, zabezpieczono przywracanie szpul offline oraz usuwanie tymczasowych pozycji zakupów/kolejki/zleceń w trakcie trwającego flusha.
    - Zapobieżono nadpisywaniu zapisanych `access_code` i `api_key` pustymi polami z redagowanych odpowiedzi PC w `pollPcExtras()` i `mergeBundleIntoStore()` oraz dodano natychmiastowe rozłączanie MQTT Cloud przy wylogowaniu (`mobBambuCloudLogout()`).
    - Zabezpieczono `MainActivity.java` przed `IllegalStateException` po anulowaniu uprawnienia kamery (`onPermissionRequestCanceled`) i dodano odłączanie nasłuchu UI w `onBackPressed()` dla stabilnego działania Background Watch na Androidzie 12–15.
    - Naprawiono przycisk 🔄 Odśwież na widgetach (`ACTION_PUSHALL`) podczas offline/reconnectu (`wakeOrRetryIfOffline()`) oraz wprowadzono limity rozmiaru buforów pakietów MQTT chroniące przed OOM.
  - **Bezpieczeństwo LAN, Multi-Drukarki, Parsery i Bambu Studio (`backend/main.py`, `gcode_analysis.py`, `threemf.py`, `bambu_studio.py`, `qr_nfc_pricing.py`, `frontend/app.js`):**
    - Ukryto `dev_access_code` dla niesparowanych klientów LAN w `GET /api/cloud/devices`, dodano autoryzację `_request_has_pair_auth` w `/api/cloud/login|verify|token|logout` i ograniczono otwieranie Eksploratora Windows (`reveal-path`) oraz lokalne `bambu-connect://` do localhost.
    - Dodano strażniki `printer_id` i `hub.reload_active_printer_meta()` w `assign_slot`, swapie na pauzie, Virtual RFID i Dryer Feed; dodano remapowanie zagnieżdżonego ujemnego `spool_id` w `queue_add`/`queue_patch`/`print_manual`; ujednolicono `avg_watts` kalkulatora wycen z aktywną drukarką; zmieniono status otwartych zleceń kolejki na `'launched'` (przycisk `✅ Wydrukowano` nie zwraca już HTTP 409).
    - Naprawiono parsowanie bezspacjowych komentarzy `;LAYER_CHANGE`/`;FLUSH_START`/`;FEATURE:` w `gcode_analysis.py`, dodano limitowane strumieniowanie ZIP (`iter_zip_lines_bounded`), naprawiono czyszczenie nazw z kropkami, dopasowanie uchwytu zewnętrznego (`EXT`) i pomijanie tombstone'ów `sync_info = delete` w `bambu_studio.py`, oraz zablokowano zerowanie wagi szpuli przy nieliczbowym wejściu w szybkim ważeniu NFC.

## [8.3.93] - 2026-12-08

### Naprawiono
- **2. runda głębokiego audytu wszystkich pozostałych modułów — 41 potwierdzonych poprawek bezpieczeństwa, sterowników, 3MF/Mesh, aktualizatora, kamery, aplikacji desktopowej, Androida i Stream Decka:**
  - **Uzgodnienie wczesnego zatrzymania suszarki offline (`backend/main.py`):**
    - Dodano uzgadnianie wstecznego `dryer_stop` (`completed_at`) z Androida z wpisem automatycznie zakończonym wcześniej przez `_auto_complete_expired_dryers` (np. gdy PC wybudził się przed synchronizacją telefonu), aktualizując rzeczywisty czas suszenia w `spool_drying_logs` oraz `spools.last_dried_at`/`last_dried_hours` zamiast cichego ignorowania wcześniejszego zatrzymania.
  - **Bezpieczeństwo i SSRF (`backend/lan_discovery.py`, `backend/preflight_and_spoolman.py`, `backend/notifier.py`, `backend/slicer_bridge.py`, `backend/drivers/base.py`, `backend/updater.py`):**
    - Zabezpieczono `discover_lan_printers(custom_targets=...)` (tylko prywatne/loopback IP, limit celów/portów, semafor i timeout), zwalidowano adresy `Location` z SSDP oraz zamknięto gniazda `_probe_bambu_tls` w `finally:`.
    - Zablokowano obejścia `/api/v1/spool` przez query/fragment oraz adresy metadanych/link-local/multicast w `fetch_spoolman_live_spools`.
    - Zablokowano obejścia SSRF z końcową kropką (`metadata.google.internal.`, `sub.localhost.`) i skróconym IPv4 (`127.1`) w `notifier.py` oraz przeniesiono DNS do `asyncio.to_thread` (koniec z blokowaniem pętli zdarzeń).
    - Zablokowano ścieżki sieciowe UNC/SMB (`\\host\share`) i błędy `OSError` w `open_in_slicer` oraz zabezpieczono eksport OrcaSlicer/PrusaSlicer przed błędami `mkdir`.
    - Usunięto wyciek nagłówków `X-Api-Key`/`Authorization` przy przekierowaniach kamery na inny host (`drivers/base.py`), odrzucono puste hosty w `normalize_host_and_base_url` i poprawiono `boundary=---` w MJPEG.
    - Dodano weryfikację `Content-Length`, obsługę limitu przekierowań (bez promocji starego `.part`) i sprzątanie niepełnych archiwów w `updater.py`.
  - **Sterowniki drukarek, Kamera i Desktop (`backend/drivers/bambu_driver.py`, `backend/drivers/octoprint_driver.py`, `backend/camera_stream.py`, `desktop_app.py`):**
    - Dodano sprawdzanie `_hub_matches_printer()` w `BambuPrinterDriver.pause/resume/stop/get_slots` (brak sterowania złą drukarką w konfiguracjach wielodrukarkowych), naprawiono stan `OFFLINE` i dopasowanie IPv6.
    - Naprawiono klasyfikację `"Offline after error"` w `OctoPrintDriver` jako `OFFLINE` (`online=False`) zamiast `online=True, state="FAILED"`.
    - Wyeliminowano konflikt pojedynczego gniazda portu 6000 w 8-sekundowym oknie bezczynności w `CameraBroadcaster`, naprawiono 8 s przycięcia `stream_mjpeg` oraz kodowanie `access_code` i IPv6 w RTSPS.
    - Zabezpieczono równoległe zamykanie w `DesktopController._shutdown_backend_gracefully()` blokadą z `logging.shutdown()` i domknięto uchwyt SQLite w `_maybe_migrate_legacy_appdata`.
  - **Silnik 3MF/OBJ, AMS Swap, Model Hub i Rekomendacje (`backend/mesh_engine.py`, `backend/ams_swap.py`, `backend/preflight_and_spoolman.py`, `backend/model_hub.py`, `backend/recommendation_engine.py`):**
    - Rozszerzono `_read_3mf_triangles()` o jednostki `<model unit>`, transformacje `<build>/<component>`, obsługę >8 obiektów i izolację błędów; naprawiono OBJ z tabulatorami i przesuwanie indeksów wierzchołków; zabezpieczono przed `OverflowError`/`ValueError` dla ekstremalnych współrzędnych i `cost_per_kg=""`/`nan`.
    - Naprawiono kalibrację gramów dla płyt 2+ w wielopłytowych `.gcode.3mf` (`ams_swap.py`, `preflight_and_spoolman.py`), zachowano `safety_margin_g=0.0`, obsłużono uszkodzone/zaszyfrowane ZIP-y oraz poprawiono gęstość `PAHT` (`1.18`).
    - Dodano sanityzację nazw plików MakerWorld na Windows, fallback podziału `weight_g / len(fils)` przy braku gramów per slot, filtrowanie materiałów inżynierskich (`PA`, `PC`), wykluczenie zarchiwizowanych szpul w `enrich_model_pro_metadata`, przekazanie `design_id` w `import_from_any_3d_url` oraz naprawy `KeyError`/`TypeError` i `taste_profile` w `recommendation_engine.py`.
  - **Android `MqttHelper.java`, Desktop `gcode_studio.js` i Stream Deck (`pi.js`, `pi.html`, `svg_renderer.js`):**
    - Dodano niestandardowy `:port` w nagłówku `Host` i pomijanie body dla odpowiedzi `HEAD`/`204`/`304`/`1xx` w `MqttHelper.httpsViaDirectIpSni`.
    - Wyeliminowano wielokrotne równoległe wywołania `/profiles` (`mgrSeq`), czyszczenie usuniętych ścieżek z edytora/kreatora oraz wyścig `gsSelectMelody()` vs `gsSetMelodyVol()`.
    - Naprawiono reset/wyciek `serverUrl`, nadpisywanie aktywnych pól i reset etykiet AMS po rozłączeniu w PI Stream Decka oraz ochronę przed `NaN%` w `svg_renderer.js`.

## [8.3.92] - 2026-12-08

### Naprawiono
- **Pełna izolacja katalogu danych użytkownika i blokady bezpieczeństwa aktualizacji / sandboxa (`desktop_app.py`, `backend/updater.py`, `backend/backup_sync.py`, `backend/main.py`):**
  - Dodano `_sanitize_frozen_temp_data_dir_env()` w `desktop_app.py`, dzięki czemu zainstalowany `SpoolPilot.exe` nigdy nie odziedziczy tymczasowej zmiennej `SPOOLPILOT_DATA_DIR` / `BAMBUSPOOL_DATA_DIR` z `%TEMP%` i nie uruchomi się z pustą bazą zamiast prawdziwego katalogu `SpoolPilotData`.
  - Dodano pole `data_dir_hash` w `GET /api/updater/status` oraz weryfikację w `DesktopController.ensure_backend_running()` — interfejs nigdy nie podepnie się do backendu na porcie 8090 działającego na innym katalogu danych.
  - Zabezpieczono `backend/updater.py` przez `_is_temp_data_dir()` i `_sanitized_installer_env()`, blokując uruchamianie instalatora Windows z tymczasowych sandboxów oraz czyszcząc zmienne środowiskowe przed uruchomieniem Inno Setup.
  - Dodano `_is_isolated_temp_runtime()` w `backend/backup_sync.py` i `backend/main.py`, dzięki czemu tymczasowe środowiska testowe nigdy nie dotykają prawdziwych folderów `Dokumenty/BambuSpool_Backups`, `BambuSpool_Eksporty`, chmur, `Pobrane`, profili Bambu Studio ani Explorera.

## [8.3.91] - 2026-12-08

### Naprawiono
- **Kompleksowy audyt całego projektu i naprawa 35 błędów (Backend, Printer Hub, Chmura, FTPS, G-code Studio, PC UI, Android i Stream Deck):**
  - **Printer Hub, Chmura, FTPS, AI Guard i Smart Plug (`backend/printer_hub.py`, `backend/bambu_cloud.py`, `backend/bambu_ftp.py`, `backend/ai_guard.py`, `backend/smart_plug.py`):**
    - Naprawiono `wait_for_finalizations()` — zastąpiono `asyncio.wait_for(gather)` przez `asyncio.wait`, dzięki czemu timeout (np. przy wolnej kamerze na drukarce REST) nie anuluje już finalizacji wydruku i nie gubi odliczenia filamentu.
    - Naprawiono podmianę szpuli w trakcie druku na drukarkach REST/bez `.3mf` (nie gubi już gramów gdy stara szpula jest zarchiwizowana oraz poprawnie dzieli gramy proporcjonalnie do `max_progress` przy anulowanych wydrukach).
    - Naprawiono zamrażanie statusu `ONLINE` po nieudanym handoverze Cloud MQTT (180 s) oraz zatrzymanie sondowania `pushall` po pierwszym wyłączeniu drukarki w trybie Cloud-only.
    - Naprawiono wyścig w `_fetch_and_parse_active_3mf()` (zapis `settings_json`/`objects_json` i brak wycieku plików tymczasowych `.3mf`), dodano walidację `printer_id` i sukcesu zapisu MQTT w `_maybe_auto_restore_ams_refill_spoof()` przed czyszczeniem bazy, naprawiono odczyt `nozzle_2_target = 0°C` dla drukarki H2D oraz etykiety slotów AMS HT/External i fallback pustych stringów w `_check_filament_mismatch()`.
    - Zachowano warianty `-CF`/`-GF` i dopasowanie od najdłuższego klucza w Bambu Cloud Filament Manager, dodano `TYPE I` i fallback `PROT P`/`PROT C` po `error_perm` w `bambu_ftp.py`, wyczyszczono cooldown alertów w `AICameraGuard.reset_session()` i naprawiono stan `is_on` wtyczki Webhook.
  - **Bezpieczeństwo, walidacja i cykl życia zadań (`backend/main.py`, `backend/db.py`, `backend/backup_sync.py`):**
    - Wymuszono `is_pair_auth` dla `clear_gemini_api_key` w `PATCH /api/settings`, naprawiono bloklistę sekretów w imporcie JSON (`smart_plug_password`, `smart_plug_local_key`, `smart_plug_device_id`, `thingiverse_api_token`), odblokowano `ams_id=255` (External) i `128..135` (AMS HT) w `PauseSpoolSwapRequest`, dodano walidację skończoności/zakresu w `SpoolUndoFinishRequest`, wprowadzono strumieniowy limit rozmiaru uploadów (`_read_upload_capped`), zablokowano błędny fallback w `/api/ams/lite-unlock`, dodano kolumnę `cloud_deleted` do bazowego schematu `db.py` i podpięto czyste anulowanie zadań `asyncio` przy zamykaniu.
  - **G-code Studio (`backend/gcode_studio/engine.py`, `backend/gcode_studio/router.py`, `android/assets/www/gcode_studio_offline.js`):**
    - Dodano pełną ochronę sufitu `raw_max_z` i trybu `by object` w trybie surowego `.gcode` dla Anti-Ooze Clean Tip (brak niekontrolowanego `G91; G1 Z3.0` i ruchów `F30000` na wysokich/nieznanych modelach), wykluczono nagrobki `sync_info = delete` w skanowaniu duplikatów profili, naprawiono zmianę wielkości liter nazw profili na Windows (`old_j.name != new_j.name`) oraz podpięto filtrowanie `mode="safe"` w `POST /api/gcode-studio/install-process`.
  - **Frontend PC, Android WebView, Android Java i Stream Deck (`frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html`, `android/assets/www/gcode_studio_mobile.js`, `android/src/app/bambuspool/MainActivity.java`, `PrintProgressService.java`, `integrations/streamdeck/.../bin/core.js`):**
    - Wyrównano limit `max="80"` na `#inp-workshop-bed-cool-temp` (koniec z cichym blokowaniem zapisu `#form-settings` przy ustawieniach 66–80°C).
    - Uszeregowano wysyłkę wag do Bambu Cloud z współdzielonym `claimedIds` (brak kolizji `cloud_spool_id` i przeciążenia `httpPool`), wymuszono kolejność FIFO w `queueOrPushOp()`, naprawiono zapis offline edycji nowych zadań Kolejki Druku, zabezpieczono 10 wywołań `JSON.parse()` przez `safeJsonParse()` oraz naprawiono suwaki głośności melodii w mobilnym G-code Studio.
    - Zabezpieczono eksport SAF przed ubiciem aktywności Androida (plik tymczasowy w `cacheDir`), przeniesiono `requestPermissions()` na wątek UI z fallbackiem udostępniania przez `CacheFileProvider` na Androidzie 8–9, poprawiono flagę `idleWatching` po błędzie `startForeground()` w `PrintProgressService` oraz naprawiono przełączanie WebSocketa i bezpieczne `testConnection` we wtyczce Stream Deck.

## [8.3.90] - 2026-12-08

### Naprawiono
- **Poprawne wyświetlanie aktywnej szpuli podczas rozładowania/chłodzenia po druku i druku z uchwytu zewnętrznego (`backend/main.py`, `backend/printer_hub.py`, `android/assets/www/index.html`):**
  - Naprawiono błąd, w którym `_compute_active_print_filament()` po rozładowaniu filamentu (`M621 S255` → `tray_now = 255` podczas końcowego chłodzenia nad modelem) lub przy nieprzypisanej szpuli zewnętrznej przeskakiwało na `Slot A1` i wyświetlało fałszywy alarm braku filamentu.
  - Dodano ścisłą kolejność wykrywania: aktywny slot (z blokadą zarówno dla slotów AMS, jak i External), ostatni fizycznie drukujący slot z sesji (`sess.active_trays_seen[-1]`), `ams_mapping` (w tym fallback pojedynczego slotu w `plan_slots_to_trays`) oraz zabezpieczenie koloru z pliku `.3mf` — plus zapamiętywanie `_lastPrintingTrayNow` w aplikacji Android.

## [8.3.89] - 2026-12-08

### Naprawiono
- **Niezawodny zapis offline na Androidzie przy wyłączonym PC i synchronizacja z Bambu Handy (`android/assets/www/index.html`, `android/src/app/bambuspool/MainActivity.java`):**
  - Wymuszono natychmiastowy zapis na dysk `persist(true)` dla każdej operacji kolejkowanej offline (`queueOrPushOp`, zapis szpuli, ważenie, szybkie odjęcie) oraz dodano wywołanie `flushPersistNow()` w `MainActivity.onPause()`, dzięki czemu natychmiastowe ubicie aplikacji nie traci ostatniej zmiany.
  - Przeniesiono wywołania `deleteSpoolInBambuCloud(..., { force: true })` i `pushSpoolWeightToBambuCloud(..., { force: true })` za potwierdzenie niedostępności PC w `queueOrPushOp`, dzięki czemu nieaktualny stan `"wifi_lan"` tuż po wyłączeniu PC nie pomija już zapisu w Bambu Handy.
  - Dodano automatyczne dopisywanie `cloud_spool_id` zwróconego przez `POST` do oczekującego wpisu `spool_create` w `store.pending_ops`, eliminując wyścigi ID po ponownym włączeniu PC.

## [8.3.88] - 2026-12-07

### Naprawiono
- **Kompleksowa naprawa synchronizacji Bambu Cloud Filament Manager i Bambu Handy (`backend/bambu_cloud.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Dodano automatyczne usuwanie (`DELETE /my/filament/v2/{id}` z fallbackiem `?id=` oraz zerowaniem `netWeight = 0` dla szpul OEM RFID) w Bambu Cloud po zakończeniu, archiwizacji lub usunięciu szpuli na PC i Androidzie.
  - Dodano bezpieczne dopasowywanie 1-do-1 dla szpul bez RFID (etap 6) na PC i Androidzie, eliminujące powstawanie duplikatów między Bambu Handy a SpoolPilot przy zachowaniu odrębności wielu identycznych rolek.
  - Rozszerzono `PUT` o aktualizację koloru, producenta, nazwy i notatek (z automatycznym fallbackiem do samego `netWeight` przy HTTP 400/422 dla szpul OEM RFID) oraz zwiększono paginację `GET` do 2000 szpul na PC i Androidzie.
  - Podpięto synchronizację Filament Managera pod `POST /api/cloud/sync` i `POST /api/slicers/export-spools`, skrócono automatyczną synchronizację Handy w tle do 3 minut, dodano pełne `POST`/`DELETE` na Androidzie, pokazano realne błędy API Bambu Cloud w powiadomieniach UI (w tym wygasły token 401/403) oraz naprawiono nadpisywanie ustawień `0` (koszt/energia) w `bambu_cloud.py`.

## [8.3.87] - 2026-12-07

### Naprawiono
- **G-code Studio — szybkie 6 s Anti-Ooze bez długiego wycia nad wycieraczką + blokada kolizji (`backend/gcode_studio/engine.py`, `backend/gcode_studio/i18n_en.py`, `android/assets/www/gcode_studio_offline.js`):**
  - Usunięto blokujące `M109 S140` z etapu 3 presetu `anti_ooze_clean_tip` (powodujące 45–110 s wycia wentylatora 100% nad wycieraczką po unload filamentu) — zastąpiono natychmiastowym `M104 S0` i krótkim 6-sekundowym przedmuchem (`M106 P1 S255` → `M400 P6000` → `M106 P1 S0`).
  - Zabezpieczono ruchy strząsania wycieraczki (`G1 X0` / `G1 X-28.5`) warunkiem `{if max_layer_z <= safe_ceiling && print_sequence != "by object"}` oraz pełnym podniesieniem osi Z dla wysokich modeli i trybu `by object`.
- **G-code Studio — nawiew prosto w środek modelu w chłodzeniu czasowym i LAN MQTT (`backend/gcode_studio/engine.py`):**
  - Usunięto błędne przesunięcie `-14 mm` w osi Y w `_detect_printer_envelope`, `_apply_unified_post_cooling` oraz `_apply_cool_park_center`, dzięki czemu pierścieniowy kanał nawiewu A1 / A1 mini dmucha centralnie w model (zarówno duży, jak i mały) w obu trybach chłodzenia przy zachowaniu twardej kolejności Z-najpierw (`Z+15 mm` → XY → `Z+10 mm`).
- **Pełna spójność samouczenia zużycia filamentu (`backend/gcode_analysis.py`, `backend/bambu_cloud.py`, `backend/printer_hub.py`, `android/assets/www/index.html`):**
  - Dodano stosowanie nauczonego `waste_multiplier_pct` + pojedynczego narzutu `per_print_overhead_g` w synchronizacji Bambu Cloud (PC i autonomiczny Android) oraz w ścieżce LAN non-3MF / single-spool.
  - Poprawiono sufit samokalibracji w Pythonie i JS na Androidzie (`eff_max = max(6.0, min(15.0, current))`), aby ręcznie ustawiony mnożnik `> 6%` (do `15%`) nie był cicho obcinany do `6.0%` przy zerowym dryfie ważenia.

## [8.3.86] - 2026-12-07

### Zmieniono
- **Znacznie prostsze i bardziej czytelne GUI na Windows (100% zachowanych funkcji):**
  - Ustawienia otwierają się teraz domyślnie w czystej kategorii **Drukarki i Chmura** (z pełnym zachowaniem widoku **Wszystkie** i natychmiastowego wyszukiwania po wszystkich sekcjach), zmniejszając wysokość startową o 69% i liczbę widocznych pól o 84%.
  - Usunięto zduplikowane etykiety `Offline`/`OFFLINE` oraz jaskrawozielony napis `OFF` na Pulpicie, wyrównano pasek studzenia stołu do jednej linii (dzięki czemu sloty AMS i AI Spaghetti Guard widać wyżej) oraz przeprojektowano karty Szpul na czytelny, kompaktowy układ 3-kolumnowy bez uciętych podpowiedzi.
- **Znacznie prostsze i bardziej czytelne GUI na Androidzie (100% zachowanych funkcji):**
  - Przeniesiono stały pasek wyszukiwania pod przycisk `🔍` w górnym nagłówku (odzyskując 48 px przestrzeni na każdym ekranie i usuwając podwójne paski wyszukiwania).
  - Scalono podsumowanie magazynu szpul w jeden zgrabny wiersz i przebudowano karty szpul (pasek postępu, czytelna gramatura, poziomy rząd akcji).
  - Zwinięto panel `Zastosuj do pliku` w mobilnym G-code Studio oraz dodano stronicowanie presetów (15 na stronę + **Pokaż więcej / Wszystkie**), redukując wysokość ekranu z 20 622 px (24,4 ekranu) do ok. 2 590 px (~3 ekrany).

### Naprawiono
- Naprawiono błąd zawijania paska bocznego PC w drugą kolumnę (poziomy pasek przewijania) po rozwinięciu podmenu.
- Naprawiono zacinającą się kartę powitalną Quick Start na Pulpicie Androida (dodano brakujące wywołanie `renderLive()` w `renderTabContent("live")`) oraz zabezpieczono wywołanie `Bridge.startMqtt(...)`.
- Naprawiono nieaktualizujący się język w wynikach Kalkulatora Wyceny po przełączeniu `PL ↔ EN` (synchroniczny `renderQuoteResultsBox()`).
- Dodano walidację HTTP 400 w `POST /api/gcode-studio/install-process` (nieprawidłowy `mode`, `nozzle` lub nieznane `preset_ids`) oraz poprawiono izolację wykrywania katalogów systemowych Bambu Studio.

## [8.3.73] - 2026-12-06

### Dodano
- **Pełne ustawienia Z-Hop oraz chłodzenia LIVE LAN MQTT w mobilnym Kreatorze na Androidzie (`android/assets/www/gcode_studio_mobile.js`, `android/assets/www/index.html`):**
  - Dodano sekcję **🔼 Z-Hop & Unikanie kolizji dyszy (Ekstruder)** w aplikacji Android (`☰ Więcej → G-code i Profile Studio → Kreator`) z 7 szybkimi przyciskami sytuacyjnymi, 4 polami Bambu Studio (`z_hop`, `z_hop_types`, `retract_lift_above`, `retract_lift_below`) i ściągą „Który tryb do czego?”.
  - Dodano również **❄️💨 Chłodzenie LIVE do dokładnej °C (LAN MQTT)** wraz z polem **🎯 Docelowa temp. stołu LAN MQTT (°C)** i automatycznym wykluczaniem opcji czasowych w mobilnym Kreatorze oraz zaktualizowano szybką wyszukiwarkę na Androidzie (`94 Presety`, `Z-Hop`).

## [8.3.72] - 2026-12-06

### Dodano
- **Ustawienia Z-Hop i 7 presetów pod różne sytuacje w G-code Studio (`backend/gcode_studio/engine.py`, `backend/gcode_studio/wizard_engine.py`, `backend/gcode_studio/i18n_en.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_offline.js`):**
  - Dodano 7 gotowych presetów Z-Hop pod konkretne zastosowania (`zhop_off` 0 mm płaskie PLA, `zhop_spiral_04` anty-nitka PETG/PLA, `zhop_slope_04` PLA Silk/gładkie szwy, `zhop_overhang_06` anty-szorowanie po infillu/nawisach + omijanie ścian, `zhop_safe_08` wysokie modele i podpory drzewiaste, `zhop_miniatures_02` dysza 0.2 mm/miniatury, `zhop_custom` własna wysokość mm) działających na projektach `.3mf` oraz przy zapisie profili drukarki Bambu Studio.
  - Dodano sekcję **🔼 Z-Hop & Unikanie kolizji dyszy (Ekstruder)** w Kreatorze Stałego G-code z 7 szybkimi przyciskami sytuacyjnymi, pełnymi ustawieniami Bambu Studio (`z_hop`, `z_hop_types`, `retract_lift_above`, `retract_lift_below`), ściągą „Który tryb do czego?” oraz wczytywaniem ustawień z istniejących profili JSON.

## [8.3.71] - 2026-12-06

### Dodano
- **Bezpośrednie ustawianie docelowej temperatury stołu dla chłodzenia LIVE LAN MQTT (`frontend/gcode_studio.js`, `frontend/index.html`, `frontend/app.js`, `backend/gcode_studio/*`, `backend/gcode_analysis.py`, `backend/printer_hub.py`):**
  - Dodano pole **🎯 Docelowa temp. stołu LAN MQTT (°C)** (`cool_target_temp`, `20–65 °C`) bezpośrednio w Kreatorze G-code Studio — zapisywane per profil jako `TARGET=<temp>` w znaczniku End G-code i automatycznie respektowane przez `PrinterHub` (np. osobno 35°C pod PLA i 40°C pod PETG).
  - Dodano pole `≤ [35] °C` od razu obok przełącznika aktywnego chłodzenia w **Ustawienia → Warsztat** (zsynchronizowane 1:1 z `bed_cooled_temp_c`).

## [8.3.70] - 2026-12-06

### Naprawiono
- **Usunięcie dubla opcji chłodzenia po wydruku (`frontend/gcode_studio.js`, `backend/gcode_studio/wizard_engine.py`, `backend/gcode_studio/engine.py`):**
  - Rozdzielono nazwy i opisy **Chłodzenie CZASOWE w G-code (offline)** vs **Chłodzenie LIVE do dokładnej °C (SpoolPilot LAN MQTT)** oraz wprowadzono automatyczne wzajemne wykluczanie w Kreatorze (włączenie trybu LAN MQTT automatycznie odznacza `wait_bed_cool`, `present_print` i `end_showcase_pose`, i odwrotnie).
  - Dodano twardą deduplikację w `wizard_engine.py` i wszystkich 3 pętlach presetów w `engine.py`, dzięki czemu End G-code nigdy nie wygeneruje podwójnego omiatania nad modelem.

## [8.3.69] - 2026-12-06

### Dodano i Ulepszono
- **Ruchome omiatanie +10 mm nad modelem do dokładnej zadanej °C stołu przez LAN MQTT (`backend/gcode_studio/engine.py`, `backend/gcode_analysis.py`, `backend/printer_hub.py`, `frontend/*`, `android/assets/www/gcode_studio_offline.js`):**
  - Rozbudowano `_apply_cool_park_center()` (`cool_park_center_mqtt` / Kreator `cool_park_center`): podnosi `Z + 15 mm`, centruje kanał nawiewu nad wydrukiem (`first_layer_center_no_wipe_tower`, korekta `-14 mm` Y), schodzi na `+10 mm` nad najwyższą warstwę, utrzymuje włączone silniki (`M18` wyłącznie w `{else}`) i zapisuje wyliczony obrys modelu `MQTT_COOL_SWEEP_SAFE` ściśle wewnątrz warunku `{if max_layer_z <= max_z - 5 && print_sequence != "by object"}`.
  - Dodano `PrinterHub._run_active_cool_sweep_loop()` (płynne 9-punktowe omiatanie wyłącznie w osiach X/Y z `F900`, ograniczone do `[bed_min..bed_max]`, nigdy nie rusza Z) oraz `_finish_active_cool_and_park()` (atomowe `M106 S0` + podniesienie Z + parkowanie z boku + wysunięcie stołu do przodu + `M18`) uruchamiane w chwili osiągnięcia `bed_temp <= bed_cooled_temp_c`, po limicie 25 min, po kliknięciu Anuluj/Zdejmij wydruk lub od razu na już chłodnej płycie; start nowego wydruku przerywa pętlę bez wysyłania G-code.

## [8.3.68] - 2026-12-06

### Dodano
- **Aktywne chłodzenie stołu w pętli zamkniętej przez LAN MQTT (`backend/printer_hub.py`, `backend/gcode_analysis.py`, `backend/db.py`, `backend/main.py`, `frontend/*`):**
  - Dodano `PrinterHub.set_cooling_fans(on)` (`M106 P1 S255`/`S0` na A1/A1 mini; `P1`/`P2`/`P3` na zamkniętych P1/X1/P2/H2) z 3-sekundową osłoną przed resetem wentylatora przez firmware po `FINISH` (`_reconfirm_active_cool_fan`), automatycznym wyłączeniem dokładnie przy `bed_temp <= bed_cooled_temp_c`, opcjonalnym 3× mrugnięciem LED po ostygnięciu, bezpiecznikiem 25 min, ochroną przed nowym wydrukiem (nigdy nie wysyła `M106 S0` w trakcie druku), statusem na żywo w pasku chłodzenia oraz przełącznikiem `active_fan_until_bed_cooled` w **Ustawienia → Warsztat**.
- **Bezpieczne parkowanie głowicy nad środkiem stołu w End G-code (`backend/gcode_studio/engine.py`, `backend/gcode_studio/wizard_engine.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_offline.js`):**
  - Dodano preset `cool_park_center_mqtt` oraz opcję Kreatora `cool_park_center` (`_apply_cool_park_center()`): najpierw podnosi `Z + 15 mm`, ustawia kanał wentylatora dokładnie nad środkiem stołu (`X90 Y76` na A1 mini, `X128 Y114` na A1/CoreXY), blokuje wjazd nad stół przy druku `by object` lub zbyt wysokim modelu, wyłącza sprzeczne parkowanie boczne / dogrzewanie stołu i automatycznie uruchamia chłodzenie LAN MQTT w SpoolPilot przez znacznik `GcodeAnalysis.wants_mqtt_bed_cool`.

## [8.3.67] - 2026-12-06

### Naprawiono
- **Prawdziwe 3× mrugnięcie LED-em po zakończeniu wydruku przez LAN MQTT (`backend/printer_hub.py`, `backend/gcode_analysis.py`, `backend/gcode_studio/engine.py`, `backend/main.py`, `frontend/*`):**
  - Dodano `PrinterHub.blink_chamber_light()`, które fizycznie mruga 3× diodą kamery/komory Bambu przez LAN MQTT (`ledctrl`) po zakończeniu wydruku (naprawiając A1 / A1 mini / P1S, gdzie firmware ignoruje G-code `M960 S5`) — uruchamiane automatycznie po wykryciu presetu mrugania z G-code Studio (`wants_led_blink`) lub nowego przełącznika `blink_led_on_finish` w **Ustawienia → Warsztat**; zaktualizowano `_apply_end_lamp_blink()` do 3× z natywną pauzą Bambu `M400 P450`.
- **Naprawiony Anti-Ooze Clean Tip (`backend/gcode_studio/engine.py`, `android/assets/www/gcode_studio_offline.js`):**
  - Zastąpiono krótką retrakcję `-4.5 mm` przed `M620 S255` kontrolowanym opróżnieniem strefy topnienia `-12.0 mm @ F600` (oraz gorącym `-8.0 mm @ F600` przy wyłączonym cofaniu AMS), zastąpiono sztywne `G4 S20` realnym schłodzeniem dyszy do `140 °C` (`M106 P1 S255` + `M109 S140` + `M104 S0`) przed 3× strzałem wycieraczki oraz rozszerzono regex Stage 1 (`G1 E-0.[4-9] F\d+`) dla profili Bambu Studio 2024–2026.

## [8.3.66] - 2026-12-06

### Dodano i Naprawiono
- **Śledzenie filamentu na żywo po „Skip Object” (`skipped_objects`) (`backend/gcode_analysis.py`, `backend/printer_hub.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Dodano `GcodeAnalysis.counted_mm_in_layer()` i `object_remaining_mm()`, aby odejmować wyłącznie niewydrukowaną część pominiętego obiektu (`> skip_layer` lub `waga_obiektu * (1 - skip_progress)`) bez zwracania już wydrukowanych warstw.
  - Zastąpiono naiwne `nowa_waga * postęp` monotonicznym, segmentowanym śledzeniem (`compute_segmented_used_g()`) i trwałymi snapshotami pominięć (`active_skipped_objects_json`) działającymi spójnie po restarcie, na PC WebSocket oraz w `computeMobileActiveSpoolInfo()` na Androidzie.
- **Narzut startowy, współczynnik strat i odliczanie anulowanych wydruków (`backend/gcode_analysis.py`, `backend/db.py`, `backend/printer_hub.py`, `backend/main.py`, `backend/preflight_and_spoolman.py`):**
  - Dodano konfigurowalne `per_print_overhead_g` (domyślnie `1,5 g`) i `waste_multiplier_pct` (domyślnie `2,0%`) stosowane wg wzoru `surowe_g * (1 + waste_multiplier_pct / 100) + per_print_overhead_g` w podglądzie na żywo, sprawdzaniu Pre-Flight `.3mf` oraz odliczeniu po wydruku (**Ustawienia → Warsztat**).
  - Naprawiono rozliczanie anulowanych wydruków bez `.3mf`: wykrywanie aktywnego slotu AMS/zewnętrznego i odliczanie faktycznego `used_so_far` (lub `per_print_overhead_g` przy wczesnym przerwaniu na 1. warstwie).
- **Dynamiczny margines dryfu, 3-stanowe ostrzeżenia o braku filamentu i samokalibracja przy ważeniu (`backend/db.py`, `backend/gcode_analysis.py`, `backend/main.py`, `backend/preflight_and_spoolman.py`, `frontend/*`, `android/assets/www/index.html`):**
  - Dodano `grams_used_since_last_weigh` na każdej szpuli (zerowany przy ważeniu) z dynamicznym `drift_margin_g = clamp(grams_used_since_last_weigh * 0.025, 5, 30)` oraz 3-stanowymi znacznikami ryzyka (`🟢 Bezpiecznie`, `🟡 Na styk / Ryzyko`, `🔴 Braknie`) na PC, Androidzie i w oknie Pre-Flight `.3mf`.
  - Wdrożono samokalibrację `waste_multiplier_pct` przy ważeniu (`POST /api/spools/{spool_id}/weigh`) z wygładzaniem EMA (`alpha = 0,30`, próbka `≥150 g`, odrzucanie błędów `> ±15%`, zakres `0,0%–6,0%`), przełącznikiem `auto_calibrate_waste_factor` i powiadomieniami na PC/Androidzie.

## [8.3.65] - 2026-12-06

### Naprawiono i Wzmocniono
- **G-code Studio i szablony Bambu Studio 2026 (`backend/gcode_studio/engine.py`, `wizard_engine.py`, `android/assets/www/gcode_studio_offline.js`):**
  - Zakotwiczono `_VIBRATION_SWEEP_RE` bezpośrednio nad `M970`, aby wcześniejsze ruchy `G1 X Y F` nigdy nie wycinały ładowania AMS (`M620`/`M621`) ani bazowania `G28`; dodano usuwanie pełnego ogona A1 (`M970.2`/`M974 Q2 S2`).
  - Wykrywanie drukarek CoreXY (`P1S`/`X1C`/`P2`/`H2`) przeniesiono przed bed-slingery w `_detect_printer_envelope`, rozróżniono `A1M` (180 mm) od pełnego `A1` (`park_y = 250.0`) i dodano rozpoznawanie wycierania dyszy pełnego A1 (`X-48.2`/`X-48`) w `wizard_engine`.
  - Naprawiono zgodność z Bambu Studio 2026 dla `parallel_preheat` (`gcode_claim_action : 54`), `disable_abl` (zachowanie `M190` + `M109 S140` na pełnym A1), `short_prime_line`/`no_prime_line` (zachowanie `M109`), `disable_plate_detect` (`build_plate_detect_flag` / `G39.4`) oraz usunięto podwójne grzanie po bazowaniu w `ULTRA_START_GCODE_NO_AMS`.
  - Naprawiono cichy błąd mutacji `ZipInfo.header_offset` (`BadZipFile`) i zachowano przestrzenie nazw XML (`xmlns` / `xmlns:p`) w `strip_slow_modifiers`, zsumowano wielokolorowe wagi/długości filamentu w `analyze_file` i `slice_with_bambu_cli`, a w `inject_temp_tower` usunięto `Metadata/slice_info.config`, wyczyszczono `gcode_file` w `plate_*.json` i dodano tolerancję `+1e-6` dla granic Z.
- **Interfejs PC, Backend, Sterowniki i Stream Deck (`frontend/app.js`, `backend/printer_hub.py`, `backend/bambu_studio.py`, `backend/drivers/octoprint_driver.py`, `integrations/streamdeck/*`):**
  - Poprawiono selektory i adresy PC Omnibox (`#gcode-studio-root`, `#slots-container`, filtr archiwum, `/api/spools/export/csv`, `/api/prints/export/csv`, `#pc-manual-print-card`, `run3DModelSearch`), zbuforowano `state.prints`/`state.orders`/`state._archivedCache`, naprawiono rozwijanie `#spool-adv-details` w `cloneSpool()` i usunięto 0 ms przecieki PL→EN.
  - Połączono `flow_ratio` z plików `.json` użytkownika z `pa_k` z `BambuStudio.conf`, ustawiono `tel.online = False` w `OctoPrintDriver` dla `OFFLINE`/`closedOrError`, obsłużono `RuntimeError` przy zamykaniu MQTT w `printer_hub`, usunięto nawiasy IPv6 w Stream Deck `core.js` oraz dodano osłony `OFFLINE`/`IDLE` w `svg_renderer.js`.
- **Aplikacja Android (`android/assets/www/index.html`, `android/src/app/bambuspool/PrintProgressService.java`, `android/AndroidManifest.xml`):**
  - Poprawiono cele Mobile Omnibox (`#mob-slots`, `#mob-manual-print-card`, `#hist-search-inp` + `renderPrintsHistoryList`), naprawiono zamykanie wyszukiwarki klawiszem `Escape` (`clearMobGlobalSearch`) i usunięto duplikat listenera, zachowano `Old Flow` w trybie Suwmiarki (`mcs-flow-old-wall`) oraz dodano `print_del`/`print_manual`/`drying_clear`/`maint_*` do idempotentnego `/api/mobile/sync-ops`.
  - Wyczyszczono stare nadpisania LAN przy przełączaniu drukarki, rozdzielono 15 s retry błędu Cloud Access Code od 5 min cooldownu sukcesu w `PrintProgressService.java` oraz zawężono ogólny intent `http(s)://*/s/` i `/pair` do NFC (`NDEF_DISCOVERED`).

## [8.3.64] - 2026-12-06

### Naprawiono i Wzmocniono
- **Purge Old Filament i bezpieczeństwo G-code Studio (`backend/gcode_studio/engine.py`, `wizard_engine.py`, `router.py`, `official_bambu_specs.py`, `backend/threemf.py`, `backend/gcode_analysis.py`, `backend/bambu_studio.py`):**
  - Wprowadzono wspólne `_replace_initial_flush()` z bezpiecznym `F200` (bez ryzykownego podbicia `F300`/`F250`) obsługujące A1 mini (`F200` + `F{...}`), pełnego A1 (dwie linie `F200`) oraz pocięty `.gcode` (`F200` + liczbowe `F<num>`); poprawiono `ULTRA_START_GCODE_NO_AMS` na `{nozzle_temperature_initial_layer[initial_extruder]}`.
  - Zablokowano Auto-Eject i ujemne ruchy X Anti-Ooze na CoreXY (`P1S`/`X1C`/`H2D`), zagwarantowano ≥420 s chłodzenia (`prior_cool_sec`) zawsze PRZED Auto-Eject (również przy własnej melodii), dodano warunek `Textured PEI Plate` + `PLA`, odrzucono Auto-Eject dla wysokich modeli `.gcode` (`>= 120 mm`) oraz wyłączono `keep_bed_warm` przy Auto-Eject/chłodzeniu.
  - Poprawiono regex `disable_timelapse` (kończy się na `M623`, zachowuje `G1 Z`), dodano walidację HTTP 400 (`pei_z_offset`, `preset_ids`, `mode`, `bed_type`), poprawiono skalarne `process_ov` w `tuned_pla_silk`, obsłużono test wibracji pełnego A1 (`X128`), naprawiono szpulę zewnętrzną `T254` i retrakcje w `.3mf` oraz zachowano rodziny `PLA-CF`/`PETG-CF` z wykluczeniem dyszy `0.2 mm` dla ściernych/TPU.
- **Harmonogram suszenia, bezpieczeństwo i stabilność backendu (`backend/notifier.py`, `backend/main.py`, `backend/backup_sync.py`, `backend/ai_guard.py`, `backend/label_scanner.py`, `backend/printer_hub.py`, `backend/camera_stream.py`, `backend/drivers/*`, `desktop_app.py`):**
  - Naprawiono pierwszeństwo kluczy harmonogramu suszenia (`dry_days_pa_tpu` = 3 dni, `dry_days_petg_abs` = 7 dni ponad starszym `dry_days_petg_tpu` = 14 dni) oraz automatyczne domykanie wygasłych timerów suszarki co 12 s w tle.
  - Ukryto `access_code` i `discord_webhook_url` dla niesparowanych klientów LAN na `/api/dashboard` i `/api/printers`, wymagane jest parowanie dla importu/przywracania kopii i pobierania Stream Decka, dodano ścisłą białą listę ustawień przy imporcie kopii i przeniesiono klucz Gemini do nagłówka `x-goog-api-key`.
  - Naprawiono kolizje strumienia MJPEG przy zrzutach kamery, przypisanie `mounted_spool_id` przy wielu drukarkach, zamykanie MQTT, obsługę nierozwiązanych ujemnych ID w `sync-ops`, wykrywanie offline w OctoPrint i czyste zamykanie backendu w `desktop_app.py`.
- **Interfejs PC, Stream Deck i aplikacja Android (`frontend/*`, `android/*`, `integrations/streamdeck/*`):**
  - Naprawiono `ReferenceError` na polach Wieży Temperatur (`gs`/`ms is not defined`) na PC i Androidzie, poprawiono XSS i wyścig ładowania historii na PC, zachowano język serwera przy pierwszym uruchomieniu, zabezpieczono offline'owe operacje suszenia i slotów na Androidzie, poprawiono `assignSlotMobile(null)` → `/api/slots/unassign` oraz tłumaczenia EN.
  - Wzmocniono natywny aktualizator Androida (`AtomicBoolean` + ręczne przekierowania między protokołami), dodano `Content-Length: 0` dla pustych zapytań HTTP po IP, naprawiono crash FGS widżetu na Androidzie 12+ i lokalizację dni tygodnia w EN, przełączono tymczasowe zdjęcia skanera na prywatny `CacheFileProvider` z `ClipData` oraz odświeżono MQTT po wylogowaniu z Cloud lub przywróceniu kopii JSON.

## [8.3.63] - 2026-12-05

### Naprawiono
- **Łączenie drukarki w trybie Wi-Fi Standalone na Androidzie przy wyłączonej aplikacji PC (`android/src/app/bambuspool/MqttHelper.java`, `PrintProgressService.java`, `MainActivity.java`, `android/assets/www/index.html`):**
  - Przypisano gniazda lokalnego LAN (`192.168.x.x` / `10.x.x.x` / `172.16–31.x.x`) w pierwszej kolejności do interfejsu Wi-Fi/Ethernet (z fallbackiem na trasę domyślną dla Tailscale) oraz rozszerzono `isOnWifiOrVpn()` o sprawdzanie wszystkich aktywnych sieci (`getAllNetworks()`), dzięki czemu telefony z równoczesnym Wi-Fi + LTE/VPN nie gubią pakietów do drukarki.
  - Zwiększono timeout połączenia LAN MQTT z `1.8 s` do `4.5 s` (stabilne wybudzanie Wi-Fi drukarek Bambu A1 / A1 Mini), przekazano aktualne dane drukarki (`ip`, `access_code`, `serial`) bezpośrednio w `Intent` extras z `startMqtt()`, zachowano aktywną sesję MQTT zamiast jej zrywania przy otwieraniu aplikacji oraz dodano fallback `startService()` przy ograniczeniach FGS na Android 12–15.
  - Dodano automatyczne pobieranie/odświeżanie LAN `access_code` z Bambu Cloud (`/v1/iot-service/api/user/bind`) gdy brakuje kodu lub został zrotowany (`auth_failed`), wyeliminowano 25-sekundową pętlę rozłączania Cloud MQTT gdy LAN nie ma poprawnego kodu, podpięto `connectMqttAuto()` i `pollDirectMultiVendorLan()` pod przycisk **`⚡ Połącz ponownie`** / tryb **Standalone** oraz dodano czytelną diagnostykę statusu MQTT w oknie trybu połączenia.

## [8.3.62] - 2026-12-04

### Dodano, Ulepszono i Naprawiono
- **Uniwersalna Wyszukiwarka Omnibox 2.0 i Mega-Wyszukiwarka Modeli 3D 3.0 (`frontend/app.js`, `frontend/i18n.js`, `android/assets/www/index.html`, `backend/model_hub.py`):**
  - Rozbudowano górny pasek wyszukiwania na **PC (`Ctrl+K`) i Androidzie** — indeksuje teraz ponad 50 funkcji/kalkulatorów/ustawień, wszystkie 52 poradniki ściągawki (w tym parametry jak `scarf`, `gyroid`), 12 usterek Print Doctor, presety G-code Studio **ORAZ żywe dane użytkownika** (szpule aktywne i zarchiwizowane po `#ID`, marce, materiale, kolorze, EAN, Flow Ratio i slocie AMS; historię wydruków, kolejkę druku, zlecenia klientów, bibliotekę 3D, zakładki i flotę drukarek).
  - Dodano polską odmianę wyrazów (stemming), ponad 75 grup synonimów PL↔EN, **tolerancję literówek i przestawień liter Damerau-Levenshtein `<= 1`** (np. `kolejak`, `suszrka`), zróżnicowane grupowanie wyników oraz 1-klikowe przejście *„Szukaj modelu 3D w 6 bazach”*.
  - W Mega-Wyszukiwarce Modeli 3D (PC + Android) dodano polski stemmer fleksyjny i leksykalne punktowanie trafności tytułu/tagów, dzięki czemu dokładne polskie zapytania zawsze wygrywają z niepowiązanym szumem.
- **Spójny ekosystem `Flow Ratio` i `PA K-Factor` od A do Z (`backend/slicer_bridge.py`, `backend/threemf.py`, `backend/mesh_engine.py`, `backend/gcode_analysis.py`, `backend/preflight_and_spoolman.py`, `backend/bambu_studio.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Zastąpiono sztywne `0.98` w eksporcie do OrcaSlicer/Creality/PrusaSlicer domyślnymi wartościami dobranymi do materiału (`PLA: 0.98`, `PETG: 0.95`, `PETG HF: 0.94`, `TPU: 1.00`, `ABS/ASA: 0.95`, `PLA-CF/PC/PA-CF: 0.96`).
  - Dodano wstrzykiwanie `filament_flow_ratio` i `pressure_advance` w Smart Plate `.3mf`, odczyt w analizatorze `.3mf`/G-code, **ostrzeżenie Pre-Flight o rozbieżności Flow Ratio** (`|Δ| >= 0.015`) oraz **1-klikowy import kalibracji Flow/PA K z `BambuStudio.conf`** (`POST /api/studio/import-calibrations`).
  - Rozbudowano **Kalkulator Flow Ratio (PC + Android)** o 3 tryby (**Bambu/Orca Płytki Pass 1–2 `%`**, **OrcaSlicer YOLO `±0.0X`**, **Suwmiarka ścianka `mm`**), wybór szpuli, 3 miejsca po przecinku (`0.975`) oraz przycisk **`💾 Zapisz na szpuli`** (z automatycznym zerowaniem modyfikatora do Pass 2).
- **G-code Studio: Płynne chłodzenie po wydruku po pierścieniu `15%` nad modelem (`backend/gcode_studio/engine.py`):**
  - Naprawiono chłodzenie po wydruku dla dużych okrągłych modeli (np. drukowanych szpul), gdzie poprzednie 4 narożniki prostokąta obrysowego dmuchały w puste powietrze poza szpulą i zatrzymywały głowicę na 60 s w każdym punkcie.
  - Zastąpiono je **ciągłym, 9-punktowym ruchem po pierścieniu odsuniętym o `15%` do wnętrza obrysu + środek** przy cichej prędkości `F900` (`15 mm/s`, 1–4 pełne okrążenia z krótkimi pauzami `2–8 s`) — również dla surowych plików `.gcode`, z zachowaniem wszystkich zabezpieczeń kolizyjnych Z-first i `by object` dla A1 / A1 Mini.
- **Odporność synchronizacji offline i skrajnych przypadków (`backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Dodano automatyczną normalizację wpisów procentowych Flow (`97.5` -> `0.975`), obsługę `0.0 g` w wadze szpuli i odporność na uszkodzone pola w `POST /api/mobile/sync-ops`.
  - Naprawiono nadpisywanie działającego adresu LAN/VPN w `mergeBundleIntoStore()` na Androidzie przy PC z wieloma kartami sieciowymi oraz podwójne szybkie przełączanie języka w Analityce PC.

## [8.3.61] - 2026-12-04

### Dodano, Ulepszono i Naprawiono
- **Znacznie rozbudowane Statystyki i Analityka Warsztatu (PC + Android) (`backend/main.py`, `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Rozbudowano `GET /api/analytics` oraz panele statystyk na **PC (`Analityka i Koszty`) i Androidzie (`Statystyki` — 100% offline i online)** o: **12-kafelkowy pulpit KPI** (przepływ `g/h`, obciążenie drukarki `Duty Cycle %`, struktura kosztów materiał/prąd, potencjał oszczędności taryfy nocnej G12, spłata ROI), **pasek niezawodności i bilansu strat** (`Ukończone / Anulowane / Błędy` + purge vs straty), **porównanie 30 dni vs poprzednie 30 dni (MoM)**, **6-miesięczny wykres trendu**, **mapę aktywności 7×4** (dzień tygodnia × pora dnia), **ranking marek filamentu**, **pełną wycenę magazynu** (wartość pozostała, zakupiona i zużyta, najtańsza/najdroższa szpula, wolne puste szpule pod Refill) oraz **rekordy przepływu (`g/h`) i ekonomii (`zł/g`)**.
- **Pełny CRUD i parytet funkcji PC ↔ Android (`backend/main.py`, `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html`):**
  - **Archiwum szpul:** Dodano trwałe usuwanie pojedynczych szpul (`🗑️ Usuń trwale`) oraz masowe czyszczenie archiwum (`🧹 Wyczyść archiwum`) na PC i Androidzie, a także licznik `(N)` na filtrze `📦 Archiwum` na PC.
  - **Kolejka wydruków:** Dodano edycję pozycji (`✏️`), zmianę priorytetu `⬆️`/`⬇️`, oznaczanie jako wydrukowane z odjęciem gramów i wpisem do historii (`✅`) oraz czyszczenie kolejki (`🧹`) na PC i Androidzie.
  - **Historia wydruków, Serwis, Biblioteka 3D i Suszenie:** Dodano ręczne logowanie wydruków (`➕ Dodaj wydruk ręcznie`), ponowne kolejkowanie `🔁`, bezpośredni eksport CSV / wycenę / usuwanie w historii na Androidzie, pełny CRUD zadań serwisowych (`➕` / `✏️` interwał / `🗑️`), import z linku URL w Bibliotece 3D na Androidzie oraz czyszczenie historii suszenia (`🧹`).
- **Uproszczenie UI, spójność tłumaczeń PL i poprawki mobilne (`frontend/*`, `android/assets/www/index.html`):**
  - Usunięto poziomy overflow (`390 px`) w modalach Androida, dodano reset przewijania przy zmianie zakładek, obsługę klawisza `Escape` na Androidzie, timeout z przyciskiem `🔄 Ponów` dla karty microSD FTPS, czytelne stany `:disabled` i ciemne pola plików, dodano `⚙️ G-code Studio` bezpośrednio w lewym pasku bocznym PC, pogrupowano zaawansowane pola edytora szpuli w sekcję `⚙️ Zaawansowane`, uporządkowano `Kalkulatory` / `Print Doctor` z kompaktowym wyborem tematu oraz uzupełniono tłumaczenia PL i jednostki walutowe (`zł/g`).

## [8.3.60] - 2026-12-04

### Dodano i Ulepszono
- **Globalna wyszukiwarka funkcji na szczycie okna (PC + Android) (`frontend/index.html`, `frontend/app.js`, `frontend/styles.css`, `android/assets/www/index.html`):**
  - Dodano pasek wyszukiwania wszystkich funkcji aplikacji na samej górze okna na **Windows PC (`Ctrl+K`) oraz Androidzie** (40+ zindeksowanych modułów, podzakładek, narzędzi G-code Studio, kalkulatorów, ustawień i okien modalnych z obsługą odmian i polskich znaków oraz przejściem jednym kliknięciem).
- **Dedykowana Kolejka wydruków w menu bocznym na PC + szybkie dodawanie (`frontend/index.html`, `frontend/app.js`, `frontend/i18n.js`):**
  - Dodano bezpośrednią pozycję **`📋 Kolejka wydruków`** w lewym pasku bocznym z licznikiem zadań (`#nav-btn-queue`), osobną podzakładkę `#studio-pane-queue` na samej górze widoku oraz pasek szybkiego ręcznego dodawania zadania do kolejki (nazwa, gramy, czas, rezerwacja szpuli, klient, Auto-Off).

## [8.3.59] - 2026-12-04

### Naprawiono
- **Natywna komunikacja i pobieranie plików w G-code Studio na Androidzie (`android/assets/www/gcode_studio_mobile.js`):**
  - Przekierowano zapytania JSON w `apiPc()` przez `callPcIfReachable` (`Bridge.httpRequestAsync`) z obsługą Tailscale VPN, DoH, tokenu parowania oraz błyskawicznym (`~3 ms`) przejściem w tryb offline przy wyłączonym PC zamiast 30–60 s zawieszenia na `fetch()`.
  - Dodano timeouty `AbortController` i autoryzację `Bearer` przy wysyłaniu `.3mf`/`.gcode` oraz zastąpiono linki `<a target="_blank">` natywnymi przyciskami **`⬇️ Pobierz`** i **`📤 Udostępnij`** (`Bridge.downloadBinaryToDownloads`).
- **Ochrona dwukierunkowej synchronizacji Android ↔ PC i odliczeń z chmury (`android/assets/www/index.html`):**
  - Dodano blokady `hasPendingOrderOps`, `hasPendingQueueOps` i `hasPendingBookmarkOps` w `mergeBundleIntoStore()`, dzięki czemu niewysłane jeszcze offline zlecenia, elementy kolejki druku i zakładki modeli nie są nadpisywane przy odświeżeniu paczki z PC.
  - Zachowano odjęte gramy z wydruków Bambu Cloud zsynchronizowanych wcześniej na telefonie (`appliedMobileAheadPrints`), gdy PC nie pobrał jeszcze danego `cloud_task_id` — bez podwójnego odejmowania po dosynchronizowaniu PC przez Cloud lub LAN MQTT.
- **Poprawki G-code Studio na PC (`frontend/gcode_studio.js`):**
  - Pobieranie eksportu ZIP profili nie zrywa już aktywnego połączenia WebSocket `/ws` (`<a download>` zamiast `window.location.href`), a komunikat po czyszczeniu duplikatów jest w pełni dwujęzyczny (PL/EN).

## [8.3.58] - 2026-12-04

### Naprawiono
- **Wykrywanie włączonej drukarki na Androidzie bez włączonego PC (`android/src/app/bambuspool/PrintProgressService.java`, `MainActivity.java`, `android/assets/www/index.html`):**
  - `PrintProgressService.onUiAttached()` i `MainActivity.onStart()` natychmiast odtwarzają aktualny stan `Online` w WebView (jeśli drukarka włączyła się, gdy aplikacja była w tle) oraz natychmiast budzą uśpiony backoff MQTT lub przerywają sesję Cloud MQTT w trybie `printer_offline` na domowym Wi-Fi, by od razu połączyć się po LAN.
  - Ograniczono backoff ponownych prób przy otwartej aplikacji do `10 s` (w tle nadal oszczędne `60 s`), skrócono powrót z Cloud-offline na LAN na Wi-Fi z `75 s` do `25 s` oraz sondowanie `pushall` z `45 s` do `20 s`, a także dodano fallback w `visibilitychange` w WebView.

## [8.3.57] - 2026-12-04

### Dodano i Ulepszono
- **Uniwersalne wykrywanie i usuwanie duplikatów profili Bambu Studio (`backend/gcode_studio/engine.py`, `backend/gcode_studio/router.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`):**
  - Dodano `find_all_duplicate_profiles()`, `cleanup_all_duplicate_profiles()`, `GET /api/gcode-studio/profiles/duplicates` oraz rozszerzony `POST /api/gcode-studio/profiles/cleanup-duplicates` — wykrywa identyczne nazwy, stare duplikaty `BambuSpool`, starsze wersje MVS / pojedyncze `- Tuned` filamentów oraz starsze profile procesu `[1_3]`–`[1_5]` / `1. 0.20mm...`, zawsze z kopią zapasową `_backup_duplicates_*` i obsługą tombstone'ów Bambu Cloud Sync.
  - Dodano panel **`🧹 Duplikaty (N)`** z podglądem powodów i checkboxami w Menedżerze Profili na PC oraz przycisk czyszczenia na Androidzie.
- **Natychmiastowe dociągnięcie z chmury po starcie PC (`backend/printer_hub.py`):**
  - Gdy SpoolPilot po uruchomieniu zastanie drukarkę w stanie `FINISH` lub `FAILED` (wydruk zakończony przy wyłączonym PC), natychmiast uruchamia `sync_cloud_tasks()` bez czekania na kolejny cykl 60 s.

## [8.3.56] - 2026-12-03

### Dodano i Ulepszono
- **Porównanie z oficjalną specyfikacją Bambu Studio w aplikacjach (PC + Android) i odświeżone PETG Basic V3.0 (`backend/gcode_studio/official_bambu_specs.py`, `backend/gcode_studio/engine.py`, `backend/gcode_studio/router.py`, `frontend/gcode_studio.js`, `frontend/styles.css`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8356_official_bambu_comparison_ui.py`):**
  - Pobrano pełne, oficjalne drzewa dziedziczenia prosto z `bambulab/BambuStudio` (`master @ 0fb12db`, `2026-12-03`) dla wszystkich **14 bazowych filamentów** (wszystkie 24 profile) i **29 bazowych profili procesowych** (wszystkie 120 profili dysz) wraz z oficjalnymi kartami TDS — w tym dla **odświeżonego Bambu PETG Basic V3.0** (`75 MPa XY / 56 MPa Z`, `245°C`, `13 mm³/s`, `overhang fan 50%`, `Spiral Lift`).
  - Dodano interaktywne tabele porównawcze **`📊 vs Bambu`** bezpośrednio w aplikacjach **PC** i **Android** (online i offline, PL i EN) na każdej karcie filamentu, w rozwiniętym opisie presetu filamentu oraz na każdym ze 120 profili dysz, a także pełną **tabelę porównawczą wszystkich 24 filamentów** u góry zakładki *Filamenty*.
  - Wyrównano `supertack_plate_temp` i `cool_plate_temp` we wszystkich 24 filamentach do oficjalnych reguł płyt Bambu Studio (`cool_plate_temp: 0` dla PETG, `supertack_plate_temp: 0` dla PLA Silk i TPU 95A).

## [8.3.55] - 2026-12-03

### Ulepszono i Skalibrowano
- **Kalibracja 24 Dostrojonych Filamentów i 120 Profili Procesowych Dysz pod realia A1 / A1 mini (`backend/gcode_studio/engine.py`, `backend/gcode_studio/nozzle_profiles.py`, `backend/gcode_studio/i18n_en.py`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8355_tuned_filaments_and_process_profiles_polish.py`):**
  - Odblokowano obsługę dyszy `0.2 mm` (`A1 mini 0.2 nozzle` i `A1 0.2 nozzle`) dla wszystkich 19 czystych filamentów PLA/PETG, przy twardym zablokowaniu dyszy `0.2 mm` dla 5 filamentów zatykających/ściernych/elastycznych (`PLA Wood/Marble`, `PLA-CF`, `PLA Glow`, `PETG-CF`, `TPU 95A`).
  - Podniesiono `textured_plate_temp` dla PLA z `58°C` → `62°C` (zero podwijania rogów na otwartej ramie A1) oraz dodano jawne temperatury Smooth PEI (`hot_plate_temp*`) i SuperTack/Cool (`cool_plate_temp*`) dla wszystkich 24 filamentów.
  - Skalibrowano maksymalne przepływy objętościowe pod realny hotend A1/A1 mini (`PLA Basic Szybki 26→24`, `PLA Basic Turbo 28→25`, `PLA Matte Szybki 25→23`, `PETG HF Szybki 23→21 mm³/s`), podniesiono `PLA Wood/Marble` na `220°C`, dodano `close_fan_the_first_x_layers: ["3"]` w `PETG HF`, jawny Wipe w `PETG Translucent` oraz poprawiono schemat listowy `process_ov` w `PLA Silk`.
  - Dodano `_normalize_tuned_catalog()` przycinający prędkości wszystkich 120 profili dysz do realnych limitów topienia (`0.2≤7.5`, `0.4≤26`, `0.6≤30`, `0.8≤32 mm³/s`) i przyspieszeń bed-slingera (`default≤7500`, `travel_short≤8000`, `outer_wall≤5000 mm/s²`), obniżono `infill_wall_overlap` do `15%` na profilach codziennych/jakościowych/draft (zostawiając `25%` na konstrukcyjnych), zwiększono liczbę górnych warstw `0.8mm Turbo Draft` z 2 do 3 (`1.68 mm`) i zachowano zweryfikowany w źródłach Bambu Studio parametr `ensure_vertical_shell_thickness: "enabled"`.

## [8.3.54] - 2026-12-03

### Ulepszono i Utwardzono
- **Miękki Auto-Eject z bezpiecznikiem `M17 Y0.3` + blokadą tyłu stołu + `G28 Y` (`backend/gcode_studio/engine.py`, `backend/gcode_studio/wizard_engine.py`, `backend/gcode_studio/i18n_en.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8354_soft_safe_auto_eject.py`):**
  - Ulepszono Auto-Eject o ograniczenie mocy silnika Y do 30% (`M17 S` / `M17 Y0.3` + delikatny ruch `F1200`), blokadę wolnego tyłu płyty (`<= 135 mm` A1 mini / `<= 211 mm` A1), celowanie w środek X wydruku, pełne wsparcie A1 (`256 mm` / `X-48`) i A1 mini (`180 mm` / `X-13`), podniesienie Z przed powrotem (`max_layer_z + 20 mm`), przywrócenie `M17 R`, bazowanie `G28 Y` oraz pomijanie podwójnego chłodzenia przy włączonym Aktywnym chłodzeniu po druku.

## [8.3.53] - 2026-12-03

### Ulepszono
- **Mocniejsze chłodzenie nad modelem na `+10 mm` i szerszy próg wysokości (`backend/gcode_studio/engine.py`, `backend/gcode_studio/i18n_en.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8352_cooling_safety_and_clear_ui.py`):**
  - Obniżono wysokość 5-punktowego omiatania z `+20 mm` do **`+10 mm`** (podejście `+15 mm` najpierw w Z) dla wyraźnie mocniejszego nadmuchu oraz poszerzono próg przelotu nad modelem do `max_z - 5 mm` (`<= 175 mm` na A1 mini / `<= 251 mm` na A1) przy zachowaniu pełnej ochrony *Print by Object* i skrajnie wysokich wydruków pod sufit.

## [8.3.52] - 2026-12-03

### Naprawiono i Ulepszono
- **100% bezpieczne antykolizyjne chłodzenie po druku (A1 / A1 mini / CoreXY / surowe `.gcode`) i ujednolicone czytelne menu chłodzenia (`backend/gcode_studio/engine.py`, `backend/gcode_studio/wizard_engine.py`, `backend/gcode_studio/i18n_en.py`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8352_cooling_safety_and_clear_ui.py`):**
  - Dodano automatyczne wykrywanie przestrzeni roboczej drukarki (`_detect_printer_envelope`) dla **Bambu Lab A1 (`256 mm`, park `X-48`, wycieraczka `X-48.2↔X-28.5`)**, **A1 mini (`180 mm`, park `X-13`, wycieraczka `X-13.5↔X0`)** i **CoreXY (`250 mm`)**, zaostrzono próg przelotu nad modelem do `max_z - 25 mm` (`+25 mm` podejście, `+20 mm` omiatanie), wymuszono kolejność **najpierw Z w górę, potem X/Y** we wszystkich gałęziach awaryjnych/`by object`/Anti-Ooze oraz utwardzono skanowanie rzeczywistego Z i blokadę `by object` w surowych plikach `.gcode`.
  - Usunięto zdublowany checkbox *„Nadmuch chłodzący 90 s”* z Kreatora PC, przeniesiono **`90 s — Szybkie chłodzenie modelu`** do wspólnej listy trybów chłodzenia na PC i Androidzie, dodano czytelne wyszarzanie/blokowanie pól zależnych, dodano *Powolne studzenie Anti-Warp* do Kreatora na Androidzie oraz zaktualizowano opisy kart presetów do rzeczywistych czasów (`5 min` / `90 s`, `+20 mm`).

## [8.3.51] - 2026-12-03

### Dodano i Ulepszono
- **Pełne tłumaczenie G-code Studio na angielski oraz czytelne nazwy i opisy opcji Kreatora (`backend/gcode_studio/i18n_en.py`, `backend/gcode_studio/router.py`, `scripts/export_gcode_studio_offline.py`, `frontend/gcode_studio.js`, `frontend/styles.css`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`, `tests/test_v8351_gcode_studio_en_i18n_and_clear_options.py`):**
  - Dodano kompletne tłumaczenia na język angielski dla całego katalogu G-code Studio: wszystkich **86 presetów**, **120 profili dysz**, **24 dostrojonych filamentów**, **12 melodii M1006**, odznak, szablonów Kreatora oraz statusów Menedżera Profili (online z API i offline w paczce Android — zero polskich wstawek w trybie EN).
  - Zastąpiono niejasne wartości list wyboru Kreatora (`checkbox`, `skip`, `force`, `factory`, `short`, `none`, `off`, `warm_55`, `warm_70`, `-0.04`..`+0.04`, `100%`..`166%`) czytelnymi etykietami po polsku i angielsku oraz dodano przejrzyste 1-linijkowe opisy działania pod każdym przełącznikiem Kreatora Stałego G-code na **PC** i **Androidzie**.

## [8.3.50] - 2026-12-03

### Dodano i Ulepszono
- **W 100% klikalne menu G-code & Profile Studio na Androidzie bez połączenia z PC (`android/assets/www/gcode_studio_mobile.js`, `tests/test_v8350_android_offline_clickable_gcode_studio.py`):**
  - Odblokowano pełną interakcję offline w zakładkach **Presety** (aktywny pasek wyboru i pola parametrów), **Kreator Stałego G-code** (pełen zestaw list wyboru, melodie z odsłuchem Web Audio `▶`, natychmiastowy podgląd `Start/End/Layer/Timelapse`, ręczna edycja G-code i zapis szkicu w telefonie) oraz **Menedżer Profili i Wieża Temperatur** (lokalna kopia profili z PC + wyraźnie oznaczone profile podglądu offline, **Edytor Parametrów w miejscu**, nowa zakładka **`{ } Raw JSON`** oraz pola `Krok °C` i `Wysokość sekcji` Wieży Temperatur), dzięki czemu wszystkie opcje można swobodnie przeklikać także poza domem bez PC.

## [8.3.49] - 2026-12-03

### Naprawiono i Utwardzono
- **Głęboki audyt i naprawa błędów w G-code Studio, Bambu Cloud Sync, Kreatorze, Slicer Bridge oraz UI PC i Android (`backend/gcode_studio/`, `backend/bambu_studio.py`, `backend/slicer_bridge.py`, `frontend/gcode_studio.js`, `frontend/styles.css`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/index.html`):**
  - **Bezpieczeństwo i API:** Zastąpiono fallback na CWD dynamicznym `_get_bambu_studio_root()`/`_get_bambu_exe()`, wymuszono ścisły układ `<uid|default>/<kind>/<file>.json` i `allowed_kinds` w `_validate_user_profile_path`, dodano obronę przed Zip-Slip i bombą ZIP (5 MB), zablokowano path-traversal w `load_printer_templates`, utwardzono `_sanitize_profile_filename` (nazwy zastrzeżone Windows, znaki kontrolne), naprawiono parsowanie `"false"`/`"0"` w Kreatorze, przeniesiono wywołania blokujące do `asyncio.to_thread` i dodano limit + czyszczenie plików tymczasowych `_DOWNLOAD_STORE`.
  - **Bambu Cloud Sync i Slicer Bridge:** Zapisywanie nagrobków `sync_info = delete` (z podbitym `updated_time`) przy usuwaniu/zmianie nazwy/sprzątaniu sierot w chmurze zapobiega ich przywracaniu przez Bambu Cloud; zablokowano klonowanie profili do innych katalogów użytkowników przy edycji w miejscu; naprawiono parser `BambuStudio.conf` (stopka `# MD5 checksum` + zapis atomowy); rozszerzono sprzątanie duplikatów (`BambuSpool #` i `SpoolPilot #`); utwardzono OrcaSlicer, Creality Print i PrusaSlicer.
  - **Silnik G-code, Kreator i Melodie:** Naprawiono patchowanie surowych `.gcode` (`is_raw_gcode=True`, zero nierozwiniętych `{...}`), zakotwiczono regex `M18`, naprawiono `disable_timelapse`, wprowadzono atomowy zapis `.3mf`/`.gcode`/Wieży Temperatur, naprawiono synchronizację 1–2 filamentów, temperatury `SuperTack`/`Engineering` i ponowne wstrzykiwanie Wieży Temperatur, naprawiono wyciszanie melodii startowej i konflikt `post_fan_cool_90s` w Kreatorze, dodano cross-platformowe wykrywanie procesu Bambu Studio oraz naprawiono `scale_m1006_volume` (komentarze `;`) i atomowy cache WAV.
  - **UI PC i Android:** Naprawiono zmianę języka PL↔EN na żywo + tłumaczenia katalogu EN (`trLabel`), domyślny język i toasty na Androidzie (`showMobToast`), dodano parametry presetów na Androidzie, niedestrukcyjny pasek pliku, zachowywanie fokusu wyszukiwarki i szkiców edycji profili, zachowywanie `base_printer`, obsługę `Engineering Plate`, strażników wyścigów (`wizSeq`/`melSeq`), auto-ładowanie po powrocie z offline, fallback schowka i 0 px poziomego overflow na Androidzie `412×915`.

## [8.3.48] - 2026-12-03

### Dodano i Naprawiono
- **Pełny Menedżer Profili Bambu Studio z edycją w miejscu na PC i Androidzie (`backend/gcode_studio/`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `scripts/export_gcode_studio_offline.py`):**
  - Dodano pełną **edycję w miejscu bez tworzenia duplikatów** dla profili Drukarek, Filamentów i Procesów w Bambu Studio — w tym edytor parametrów, edytor `{ } Raw JSON` (`POST /api/gcode-studio/profiles/raw-update`), bezpośredni zapis płyty roboczej (`POST /api/gcode-studio/profiles/set-bed-type`), masowe usuwanie (`POST /api/gcode-studio/profiles/batch-delete`), bogate podsumowania/statusy chmury/ostrzeżenia oraz filtr ukrywania auto-szpul `BambuSpool #` (PC i Android).
  - Dodano w Kreatorze Stałego G-code pasek **„📂 Wczytaj istniejący profil drukarki”** (PC i Android), przyciski **`💾 Nadpisz profil`** (z czystą zmianą nazwy bez duplikatu przez `editing_path`), **`📋 Zapisz jako kopię`**, **`🗑️ Usuń profil`** oraz ręczną edycję G-code (`✏️ Edytuj G-code ręcznie`).
  - Naprawiono błąd dublowania profili w Bambu Cloud przy edycji w miejscu (`_write_updated_info_preserve_cloud` zachowuje `setting_id` i zapisuje `sync_info = update`), naprawiono zakładkę `Timelapse` (`time_lapse_gcode`), dopasowano nazwy płyt roboczych, przełączono wersję profilu Kreatora na dynamiczną, dodano przycisk „🚀 Otwórz w Studio” oraz skrypt `scripts/export_gcode_studio_offline.py`.

## [8.3.47] - 2026-12-03

### Dodano
- **Wbudowane Bambu G-code & Profile Studio na PC i Androidzie — Online + 100% Offline (`backend/gcode_studio/`, `frontend/gcode_studio.js`, `android/assets/www/gcode_studio_mobile.js`, `android/assets/www/gcode_studio_offline.js`):**
  - Zintegrowano pełny katalog 86 presetów G-code/`.3mf`, 120 profili procesu dla dysz `0.2 / 0.4 / 0.6 / 0.8 mm` (po 30 na dyszę), 24 filamenty Tuned, Kreator Stałego G-code (podgląd na żywo, audyt bezpieczeństwa, cel °C i czas nadmuchu chłodzenia stołu, test w Bambu CLI), Menedżer Profili Bambu Studio (edycja, ZIP import/eksport, Cloud Sync, ochrona ścieżek), generator Wieży Temperatur `.3mf`, porównywarkę Diff `.3mf` oraz 3-głosowy Jukebox 12 melodii `M1006` (Web Audio API) wewnątrz `Biblioteka i Slicery → ⚙️ G-code i Profile` (PC) oraz `☰ Więcej → ⚙️ G-code i Profile Studio` (Android).
  - Zawarto najnowsze zabezpieczenia sprzętowe G-code: odjazd `X-13` poza stół przed wysunięciem wydruku, chroniony `Auto-Eject` (7 min aktywnego chłodzenia + blokada dla wysokich modeli i `by object`) oraz 3-etapowy `Anti-Ooze Clean Tip` (`-4.5 mm` przed obcięciem `M620`, schłodzenie `<150°C`, strzepnięcie `F3000/F30000` i ochrona `Z180`).

## [8.3.46] - 2026-12-03

### Naprawiono i Usunięto
- **Trwałe usunięcie duplikowania plików `.json` w Bambu Studio / OrcaSlicer przy każdej zmianie wagi szpuli (`backend/bambu_studio.py`, `backend/slicer_bridge.py`, `backend/db.py`, `backend/main.py`, `frontend/index.html`, `frontend/app.js`, `frontend/i18n.js`):**
  - Trwale usunięto dopisywanie zmiennej wagi (`[XXXg]` / `(XXXg)`) do nazw i plików profili filamentów w Bambu Studio, OrcaSlicer, Creality Print i PrusaSlicer — każda aktywna szpula ma teraz **dokładnie 1 stały plik profilu**, który nigdy nie mnoży się po wydruku ani ważeniu.
  - Dodano pomijanie zapisu niezmienionych plików oraz aktualizację w miejscu (`sync_info = update`), dzięki czemu zmiana samej wagi powoduje **0 zapisów `.json`** i **0 duplikatów w Bambu Cloud Sync** (bieżąca waga nadal aktualizuje się automatycznie w Bambu Cloud Filament Manager oraz w SpoolPilot na PC i Androidzie).
  - Dodano automatyczne sprzątanie starych duplikatów z wagą w nazwie (`cleanup_duplicate_bambu_studio_presets`, `cleanup_duplicate_slicer_presets` oraz `POST /api/studio/cleanup-duplicates`) uruchamiane przy starcie aplikacji i każdej synchronizacji (bez naruszania własnych profili użytkownika).
  - Usunięto opcję dopisywania wagi w nazwie profilu z zakładki Bambu Studio i Ustawień oraz dodano migrację SQLite wyłączającą ją na stałe u wszystkich aktualizujących użytkowników.

## [8.3.45] - 2026-12-03

### Dodano
- **Historia użycia dla każdego filamentu na Windows (PC) i Androidzie — online oraz 100% offline/4G (`backend/main.py`, `frontend/app.js`, `frontend/index.html`, `frontend/styles.css`, `android/assets/www/index.html`):**
  - Wzbogacono `GET /api/spools/{spool_id}/logs` o status wydruku, czas trwania, miniaturkę, nazwę drukarki oraz fallback dla starszych wydruków powiązanych przez `prints.spool_id`, a także dodano eksport `spool_usage_logs` do `/api/mobile/bundle` dla trybu offline na telefonie.
  - Na Windows (PC) dodano bezpośredni przycisk **`📊 Historia`** na każdej karcie szpuli oraz rozbudowano okno historii o 4 kafelki KPI (zużyte gramy i %, liczba wydruków z podziałem ✅/❌, łączny koszt, średnia g/wydruk i łączny czas), wyszukiwarkę, filtry statusu/korekt, eksport **CSV (`⬇️ CSV`)**, miniaturki wydruków oraz szybki skok do zakładki Wydruki (`🔎`).
  - Na Androidzie dodano przycisk **`📊`** na kartach aktywnych i zarchiwizowanych szpul oraz sekcję **📊 Historia użycia filamentu** wewnątrz arkusza szpuli (`#spool-modal`) z kafelkami KPI, filtrami (`Wszystkie`/`✅`/`❌`), czasem lokalnym telefonu, fallbackiem offline z `store.prints` i automatycznym odświeżaniem z domowego PC.

## [8.3.44] - 2026-12-03

### Naprawiono i Ulepszono
- **AI Spaghetti Guard — znacznie skuteczniejsze wykrywanie odklejenia, przechylenia wydruku i analiza 2 klatek (`backend/ai_guard.py`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Zmieniono główny model wizyjny AI Guard z lekkiego `gemini-3.5-flash-lite` na pełny multimodalny **`gemini-3.8-flash`** (z `gemini-3.6-flash` i `gemini-3.5-flash-lite` jako fallback), znacznie poprawiając ocenę przestrzeni 3D i styku ze stołem.
  - Dodano osobny wskaźnik **`detachment_score`** oraz rygorystyczny, sceptyczny prompt 4-punktowy sprawdzający w pierwszej kolejności czy spód modelu siedzi płasko i pionowo na płycie PEI (wykrywa przechylone, przewrócone, przesunięte i zaklinowane pod głowicą wydruki zamiast zwracać fałszywe `0% Clean`).
  - Dodano automatyczne rozjaśnianie cieni z ciemnych kamer drukarek (`_enhance_frame_for_vision`, np. Bambu A1 / A1 Mini), porównywanie 2 klatek w czasie (`[poprzednia, bieżąca]` z tego samego wydruku), pełny kontekst zadania (`stan`, `nazwa`, `postęp %`, `warstwa`) oraz wymuszenie świeżej klatki (`force_refresh=True`) przy ręcznym kliknięciu **Inspect AI Frame**.
  - Naprawiono strefę czasową w `Recent AI Inspections` na Androidzie (czas lokalny zamiast UTC), dodano etykietę użytego modelu (`gemini-3.8-flash` / `CV v2`) w historii inspekcji na PC i Androidzie oraz naprawiono łamanie odznaki `#mob-ai-pill` (`✅ Clean`) do dwóch linii.

## [8.3.43] - 2026-12-03

### Naprawiono i Ulepszono
- **Naprawa błędu Gemini Vision „Model no longer available” (HTTP 404) i automatyczne wykrywanie modeli (`backend/ai_guard.py`, `backend/label_scanner.py`, `android/assets/www/index.html`):**
  - Zastąpiono wycofany model `gemini-2.5-flash` aktywną pulą modeli Flash (`gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.1-flash-lite`, `gemini-3-flash-preview`, `gemini-2.5-flash-lite`), dodano automatyczne wykrywanie dostępnych modeli z `/v1beta/models` (cache 1h) oraz czytelny 1-liniowy komunikat fallbacku CV v2 w historii AI Guard.
- **Czytelniejszy, spokojniejszy interfejs na PC i Androidzie — bez usuwania żadnej funkcji (`frontend/styles.css`, `frontend/app.js`, `android/assets/www/index.html`):**
  - Złagodzono ramki, zwiększono oddech kart, poprawiono czytelność typografii (`line-height`) oraz uporządkowano domyślne sekcje Listy Zakupów (Magazyn zwinięty do czasu otwarcia, Katalog otwierany domyślnie przy pustej liście) z zachowaniem 100% dotychczasowych funkcji.
- **Głęboki audyt i naprawa błędów Backend (`backend/printer_hub.py`, `backend/main.py`, `backend/qr_nfc_pricing.py`):**
  - Naprawiono `TypeError` w `_emit_online_offline_notif()` blokujący powiadomienia Online/Offline drukarki.
  - Dodano ochronę `_finalizing_print_ids` przed nadpisywaniem wydruków przy szybkich reprintach i sprzątaniu sierot, bezpieczne zamykanie finalizacji w `finally:` i `stop()`, zachowanie czasu offline przy powrocie LAN >60s, cooldown 45s dla zapytań Cloud API, walidację `[0, 100]` dla `ai_guard_sensitivity` oraz poprawne `0°C` dla zimnych płyt na etykietach QR.
- **Głęboki audyt Android Native i WebView (`PrintProgressService.java`, `MainActivity.java`, `android/assets/www/index.html`):**
  - Dodano licznik generacji `workerGen` w `PrintProgressService` — wątki `pinger`/`staleWatchdog` niezawodnie dostarczają status `printer_offline` do WebView, awaria LAN przełącza się płynnie na Cloud MQTT, a sesja wznawia próby po powrocie z offline.
  - Utwardzono cykl życia `MainActivity` przy aparacie/galerii/SAF (`!launchingChildActivity` w `onStop`, `onSaveInstanceState`, kolejka `pendingJsCalls` do `onPageFinished`, bezpieczny `MqttHelper.optStr`).
  - Naprawiono zamienione argumenty `Bridge.shareText` w poradnikach, czerwoną kropkę offline `#hdr-brand-dot`, 1-tapowy restock zarchiwizowanego EAN, kolejkę offline dla `extra_reusable_spools` oraz zachowywanie danych i `0g` purge w kalkulatorach 3D.
- **Głęboki audyt Frontend PC (`frontend/app.js`, `frontend/studio_guides_extra.js`):**
  - Ukryto nieaktualną temperaturę komory i dane pobierania pliku gdy drukarka jest offline, naprawiono parsowanie linii katalogu w Edytorze Szpul (`parseCatalogMaterialLine` + `CR-Silk`/`FiberSilk`), dodano limit `99` rolek dla własnych kolorów, zachowanie wyboru z wyszukiwania globalnego, doliczanie pustych szpul z szuflady w katalogu, walutę w Kalkulatorze Bulk, zachowywanie wszystkich 14 pól kalkulatorów 3D (w tym `0g` purge) oraz brak czyszczenia Listy Zakupów przy zmianie języka PL↔EN.

## [8.3.42] - 2026-12-03

### Dodano
- **Interaktywny Diagnosta Wad Wydruku 3D („Print Doctor”) na PC i Android (100% offline, PL + EN)** (`frontend/studio_guides_extra.js`, `frontend/index.html`, `frontend/app.js`, `frontend/styles.css`, `android/assets/www/index.html`):
  - Dodano moduł **Print Doctor (`🩺`)** z **12 najczęstszymi wadami wydruków 3D** (nitkowanie, warping, przesunięcie warstw, pillowing, nawisy, bąble, rozwarstwianie, stopa słonia, VFA, szew, zator, 1. warstwa) — 3-krokowy plan naprawy pod konkretny materiał (`PLA`, `PETG`, `ABS/ASA`, `TPU`, `PA/CF`) + szybki skok do pełnego poradnika.
- **Symulator AMS Batch & Purge + Porównywarka Materiałów A vs B (4 → 6 kalkulatorów 3D offline)** (`frontend/app.js`, `frontend/studio_guides_extra.js`, `android/assets/www/index.html`):
  - Dodano **Symulator AMS Batch & Purge (Poop)** (porównanie odpadu i kosztu na sztukę dla 1× vs N× sztuk na płycie) oraz **Porównywarkę Materiałów A vs B** dla 8 filamentów (`PLA Basic`, `PLA Matte`, `PETG HF`, `ABS`, `ASA`, `TPU 95A`, `PLA-CF`, `PA6-CF`).
- **Kalkulator Bulk 4+/6+/8+, Oszczędności Refill i Pula Wolnych Pustych Szpul** (`backend/db.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - Przeliczanie progów Bambu Bulk (`4+ −15%`, `6+ −20%`, `8+ −25%`, własny %), oszczędności na Refillach, podpowiedzi „ile rolek do kolejnego progu” oraz synchronizowana **Pula wolnych pustych szpul** (z archiwum + edytowalny licznik szpul w szufladzie `extra_reusable_spools`) z ostrzeżeniem o braku szpul lub podpowiedzią zamiany na Refill.
- **Arkusz A4 Etykiet QR do Druku + Skaner Kodów Kreskowych EAN/UPC/Code128/QR w Telefonie** (`backend/qr_nfc_pricing.py`, `android/assets/www/index.html`):
  - Nowa strona `/spools/labels` z układem A4 (`Box 2-kol.`, `Półka 3-kol.`, `Rant szpuli 35mm 4-kol.`), filtrem materiału, checkboxami wyboru, plakietką `♻️ Refill`/`🧵 Spool`, temperaturami i EAN.
  - Rozszerzono skaner w telefonie (`BarcodeDetector`) o **EAN-13 / EAN-8 / UPC-A / UPC-E / Code128 / Code39** + dodano pole `ean_barcode` w edytorze szpul Androida i automatyczne dopasowanie producenta z prefiksu EAN prosto do 580-kolorowego katalogu offline.

### Naprawiono i Ulepszono
- **Nieblokująca finalizacja wydruku w tle (`backend/printer_hub.py`):** Przeniesiono ciężkie operacje FTPS/kamery/backupu po zakończeniu druku poza `_mqtt_payload_lock` do zadań w tle — telemetria MQTT na żywo już nigdy nie zacina się przy końcu wydruku.
- **Ochrona telemetrii przy otwieraniu Aparatu/Galerii/Plików na Androidzie (`android/src/app/bambuspool/MainActivity.java`):** Dodano strażnika `launchingChildActivity` w `onUserLeaveHint()` dla wszystkich 5 okien wyboru plików/aparatu, dzięki czemu ekran główny nie rozłącza telemetrii przy robieniu zdjęcia.

## [8.3.41] - 2026-12-02

### Dodano
- **Wielka Rozbudowa Poradników Studio Guides (32 → 52 kategorie · 420+ praktycznych wskazówek · 4 kalkulatory 3D offline na PC i Android)** (`frontend/studio_guides_extra.js`, `frontend/index.html`, `frontend/app.js`, `frontend/styles.css`, `frontend/i18n.js`, `android/assets/www/index.html`):
  - Dodano **20 zupełnie nowych poradników eksperckich (+140 konkretnych recept)**: Łączenie materiałów w AMS (`PLA+PETG`, PVA/BVOH, HIPS), Figurki RPG na dyszy `0.2 mm`, Nawisy i Mosty, Print-in-Place & Flexi, Spiral Vase i tekstury Fuzzy Skin, TPU i elastyczne (`85A–68D`), Kompozyty CF/GF i wyżarzanie PA/PC, Post-Processing i malowanie, Zasady CAD i DFM pod FDM, Wodoszczelność i kontakt z żywnością, Gridfinity / Multiboard / Skådis, Cosplay i dzielenie dużych modeli, Pauzy na warstwie / ukryte magnesy / G-Code, Harmonogram konserwacji (`50h–1000h`), Wyciszanie i walka z VFA, Bezpieczeństwo / opary VOC i filtracja bezkwasowa, Klipper i multi-vendor, Wycena wydruków i biznes 3D, Projekty `.3MF`/`.STEP` oraz Szybka Matryca Wyboru.
  - Dodano **8 zakładek grup tematycznych** (`Wszystkie`, `⭐ Zapisane`, `Slicer i Ustawienia`, `Materiały i Filamenty`, `AMS, Figurki i Tekstury`, `CAD, Mechanika i Pro`, `Sprzęt, Płyty i Farma`, `Kalibracja i Naprawy`), **przypinanie ulubionych poradników (`⭐`)**, **kopiowanie / udostępnianie 1-klikiem (`📋`/`📤`)**, licznik dopasowań oraz **4 wbudowane kalkulatory 3D offline** (Flow Ratio, Volumetric Speed `mm³/s`, dobór warstwy pod dyszę, otwory pod śruby i inserty `M2–M6`) na PC i Androidzie.

## [8.3.40] - 2026-12-02

### Dodano
- **Zaawansowany Katalog Filamentów z paletami pod rodzaj i producenta (580+ kolorów · 15 marek · 100% lokalnie offline na PC i Android)** (`backend/filament_catalog.py`, `backend/db.py`, `backend/main.py`, `frontend/app.js`, `frontend/styles.css`, `android/assets/www/index.html`):
  - Rozbudowano wbudowany katalog ze 130 do **580 oficjalnych kolorów od 15 producentów** (Bambu Lab, Polymaker, Sunlu, eSUN, Elegoo, Rosa3D, Spectrum Filaments, Prusament, Overture, Fiberlogy, Devil Design, Creality, Eryone, Anycubic, 3DJake) i **86 linii materiałowych** — w tym dedykowane palety **PLA Matte / Matt / PolyTerra PLA Matte / ePLA-Matte** dla każdego producenta oraz pełne 20 linii Bambu Lab (`PLA Matte`, `PLA Basic`, `PLA Silk`, `PLA Metal`, `PLA Marble`, `PLA Sparkle`, `PLA Galaxy`, `PLA Glow`, `PLA Wood`, `PLA-CF`, `PETG HF`, `PETG Basic`, `PETG Translucent`, `PETG-CF`, `ABS`, `ASA`, `TPU 95A HF`, `PAHT-CF`, `PC`, `Support for PLA`).
  - Przebudowano przeglądarkę katalogu zakupów na PC i Androidzie: **pigułki kategorii materiału** (`Wszystkie`, `✨ PLA Matte`, `PLA / PLA+`, `PLA Silk`, `PLA Specjalny`, `PETG`, `ABS / ASA`, `TPU`, `Techniczne`), wybór **Wszyscy producenci / konkretna marka**, klikalne **chipy linii materiałowych**, **filtr rodzin odcieni** (Czerń/Biel, Czerwień, Pomarańcz/Żółty, Zieleń, Niebieski, Fiolet, Ziemia), **żywe plakietki stanu magazynu (`📦` / `⚠️`) i koszyka (`🛒`)** na każdym kolorze, **pasek parametrów materiału i dostępności Refill** (temperatury, AMS, tara, wolne puste szpule z archiwum), wybór wagi rolki (`250g/500g/1000g/2000g`), przyciski `−`/`+` oraz **kreator własnych kolorów** (`POST /api/catalogs/colors` + zapis lokalny na telefonie).
  - Ulepszono katalog kolorów w Edytorze Szpul na PC i Androidzie (filtry kategorii/marki + poprawne dzielenie nazw linii na materiał i wariant).

### Poprawiono
- **Aktualizacja katalogu w istniejących bazach danych i parser linii materiałowych** (`backend/db.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - `init_db()` dogrywa teraz brakujące wbudowane kolory także do starszych, niepustych baz PC jednym szybkim przebiegiem (bez duplikatów i bez ruszania własnych wpisów użytkownika — rozwiązuje problem brakującego `PLA Matte` po aktualizacji).
  - Zastąpiono naiwne dzielenie nazwy po spacji parserem `parseCatalogMaterialLine()` / `mobParseCatalogMaterialLine()`, dzięki czemu np. `PolyTerra PLA Matte` czy `Easy PET-G` zapisują poprawny materiał bazowy (`PLA` / `PETG`) i czysty wariant.

## [8.3.39] - 2026-12-02

### Dodano
- **W 100% lokalny Katalog Kolorów na telefonie (Lista zakupów i Edytor szpul) + Rozszerzona baza 130 kolorów** (`backend/db.py`, `android/assets/www/index.html`, `MqttHelper.java`, `MainActivity.java`):
  - Wbudowano pełny katalog 130 kolorów (`MOB_BUILTIN_COLOR_CATALOG`) bezpośrednio w aplikację Android oraz dodano natywny mostek `Bridge.loadBundledColorCatalog()` (`MqttHelper.loadBundledColorCatalogRaw()`), dzięki czemu wybieranie szpul do kupienia z Katalogu Kolorów działa **natychmiast lokalnie w 100% offline** (także po aktualizacji ze starszego APK, na 4G/5G i przy wyłączonym PC), a gdy PC jest dostępny — w tle dogrywa dodatkowo własne kolory użytkownika.
  - Rozszerzono `CATALOG_ADDITIONS` w `backend/db.py` do 130 kolorów obejmujących pełne palety Bambu Lab (**PLA Basic, PLA Matte, PLA Silk, PETG HF, PETG Basic, PETG Translucent, ABS, ASA, TPU 95A HF**) oraz Polymaker, Prusament, Fiberlogy, Devil Design, Sunlu i eSUN.

## [8.3.38] - 2026-12-02

### Dodano
- **Prawdziwy status drukarki ONLINE / OFFLINE (Backend, PC, Mini-HUD, Android, usługa w tle i wszystkie widżety)** (`backend/printer_hub.py`, `backend/drivers/moonraker_driver.py`, `backend/main.py`, `frontend/index.html`, `frontend/app.js`, `frontend/styles.css`, `android/assets/www/index.html`, `PrintProgressService.java`, `PrinterAppWidget.java`, `MiniPrinterWidget.java`, `SlimStatusWidget.java`):
  - Rozdzielono połączenie z brokerem (`broker_connected`) od realnej dostępności drukarki (`printer_online`, `last_seen`, `online_since`, `offline_since`). Bambu Cloud MQTT nie pokazuje już fałszywego „Online / Gotowa” przy wyłączonej drukarce — watchdog 12 s / 45–65 s z sondą `pushall` wykrywa wyłączenie, a pozostawienie nasłuchu Cloud natychmiast przełącza status na **🟢 Online** po włączeniu drukarki.
  - Dodano wyraźne pigułki **`🟢 Online` / `🔴 Offline`** (z czasem `ostatnio HH:MM`, czerwoną ramką karty offline, statusem `OFF` i wygaszonymi temperaturami `—`) na pasku i pulpicie PC, w Desktop Mini-HUD, w aplikacji Android, w powiadomieniach w tle oraz na wszystkich widżetach ekranu głównego (`4×2`, `2×2`, `4×1`).
  - Dodano opcjonalne powiadomienia o przejściu drukarki **Offline / Online** w Ustawieniach PC (`notify_printer_offline`, `notify_printer_online`).

### Poprawiono
- **Backend i sterowniki (8 poprawek)** (`backend/printer_hub.py`, `backend/drivers/moonraker_driver.py`, `backend/drivers/bambu_driver.py`, `backend/smart_plug.py`, `backend/bambu_cloud.py`, `backend/notifier.py`, `backend/main.py`):
  - `_mark_disconnected()` przełącza teraz `gcode_state` na `"OFFLINE"` i zeruje zamrożone temperatury/wentylatory; losowy `client_id` MQTT zapobiega kolizjom sesji na brokerze; częściowe pakiety delta AMS nie kasują już wilgotności `humidity_pct` ani temperatury `temp_c`.
  - Sterownik Moonraker odpytuje `&webhooks` i wykrywa `shutdown`/`error`/`disconnected` Klippy jako `OFFLINE`; poprawiono dopasowanie hosta/SN w `BambuPrinterDriver`, martwy klucz `cloud_connected` w zabezpieczeniu `smart_plug.py`, blokadę AI Camera Guard przy drukarce offline, automatyczny reconnect po logowaniu/wylogowaniu z Bambu Cloud oraz bezpieczne parsowanie `status` w `sync_cloud_tasks()` i `drying_target_temp` w `evaluate_spool_drying()`.
- **Frontend PC i Android (7 poprawek)** (`frontend/i18n.js`, `frontend/app.js`, `android/assets/www/index.html`, `MainActivity.java`, `PrintProgressService.java`):
  - Naprawiono zdublowane etykiety `"Mini-HUD Mini-HUD"` / `"Quote Quote"` w menu Narzędzia na PC, priorytet tłumaczenia stanu `OFFLINE` w `translatePrinterState()`, wyścig odpowiedzi w `loadDashboard()` (`_dashReqSeq`) oraz wskaźnik ponownego łączenia po zerwaniu WebSocket.
  - Naprawiono kolizję `PendingIntent` (`requestCode 20`) z `MiniPrinterWidget`, podwójne czyszczenie i miganie powiadomienia w `clearFinishedPrintState()`, nieosłonięte wywołania `JSON.parse()` (`safeJsonParse`), zachowywanie `lastSeenMs` po restarcie usługi w tle oraz natychmiastowe odświeżanie widżetu i telemetrii przy zmianie drukarki w `switchMobilePrinter()`.

## [8.3.37] - 2026-12-02

### Dodano
- **Inteligentna Prognoza Zakupów: dokładny podział `♻️ Refill` vs `🧵 Ze szpulą` oraz daty „Kiedy kupić” (Backend, PC i Android)** (`backend/burn_rate.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - `enrich_spools_with_burn_rate()` oraz `build_filament_shopping_list()` zliczają wolne, puste szpule wielorazowe Bambu Lab z archiwum (`archived = 1`, `is_refill = 0`) i dla każdego kończącego się filamentu wyliczają dokładne `recommended_refills` vs `recommended_with_spool` (własna zwalniana szpula + pula pustych szpul z archiwum), a także sumaryczne `total_recommended_refills`, `total_recommended_with_spool`, `free_reusable_spools` oraz `next_order_by_date`.
  - **Karty Inteligentnej Listy Zakupów na PC i Androidzie** (oraz lista „Obserwuj” w Planerze Zakupów PC) wyświetlają dokładny podział (`♻️ X Refill + 🧵 Y Ze szpulą`), liczbę wolnych szpul z archiwum oraz terminy `📆 Zamów do DD.MM`, a przyciski **🛒 Do listy** i **🛒 Dodaj wszystkie** przenoszą ten dokładny podział `refill_qty` / `spool_qty` na listę zakupów!
- **Edycja czy zużyta (zarchiwizowana) szpula była Refillem czy ze szpulą (PC i Android)** (`frontend/app.js`, `android/assets/www/index.html`):
  - Dodano przyciski 1-klik / 1-tap **`♻️ Refill` ↔ `🧵 Ze szpulą`** na każdej karcie w zakładce **📦 Archiwum** na PC (`renderArchivedSpools` + `toggleSpoolRefill`) oraz Androidzie (`renderSpoolsInventory` + `mobSetRefill`), działające online i offline oraz natychmiast przeliczające pulę wolnych pustych szpul i rekomendacje zakupowe.

## [8.3.36] - 2026-12-02

### Dodano
- **Podgląd Magazynu filamentów bezpośrednio w Liście zakupów (Android i PC) + Katalog kolorów offline** (`backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - Dodano przeszukiwalną sekcję **📦 Magazyn filamentów** bezpośrednio w zakładce Zakupy na telefonie i PC — z podglądem wszystkich posiadanych kolorów/materiałów, gramatury, liczby `🧵 Ze szpulą` vs `♻️ Refill`, pustych szpul z archiwum, znacznikiem `🛒 Na liście` oraz szybkimi przyciskami `+1 🧵 Szpula` i `+1 ♻️ Refill`.
  - Dołączono pełny katalog `catalog_colors` do `/api/mobile/bundle`, dzięki czemu katalog kolorów (Bambu Lab i inne marki) działa na telefonie także 100% offline na 4G/5G.

### Poprawiono
- **Backend i bezstratny backup (7 poprawek)** (`backend/backup_sync.py`, `backend/bambu_cloud.py`, `backend/main.py`):
  - Zachowano podział `refill_qty`/`spool_qty`, `source_spool_id` oraz `archived_spools` przy przywracaniu kopii JSON; odizolowano aktywne szpule i zdjęto limity 200/500 dla `shopping_list`/`drying_logs` w `full_export=True`; ujednolicono deduplikację pustej marki/materiału oraz uzupełnianie `source_spool_id`/`note` przy łączeniu pozycji zakupowych; poprawiono zgłaszanie niekompletnych operacji `spool_refill` w `unapplied_op_ids`; naprawiono domykanie w Bambu Cloud wydruków oznaczonych po restarcie PC jako `failed / 0g` (gdy Chmura potwierdziła `completed`) oraz bezpieczne parsowanie `h.get("id")` w synchronizacji filamentów.
- **Frontend PC (`frontend/app.js`)**:
  - Dodano ochronę kolejności odpowiedzi `_shopReqSeq`, optymistyczne aktualizacje i kolejkowanie `PATCH` (szybkie klikanie `+`/`−` nie gubi już kliknięć), blokadę podwójnego kliknięcia w `addAllUrgentToShoppingList` oraz zaokrąglanie ilości całkowitych w katalogu kolorów.
- **Android WebView i natywna Java / widżety (13 poprawek)** (`android/assets/www/index.html`, `MqttHelper.java`, `PrintProgressService.java`, `PrinterAppWidget.java`, `MainActivity.java`):
  - Naprawiono zerowanie widżetów ekranu głównego do `IDLE / 0% / 0°C` po zimnym starcie/restarcie `PrintProgressService`; wyeliminowano literowe `"null"` w widżetach i powiadomieniach (`MqttHelper.optStr()`); usunięto zawieszone powiadomienie przy odświeżaniu widżetu offline (`bg_watch=false`) i braku numeru seryjnego; naprawiono utratę telemetrii przy odtworzeniu aktywności (`clearUiListener()`); zmieniono kopiowanie APK przy różnicy podpisu na strumieniowe (bez ryzyka OOM) i dodano token parowania PC.
  - Naprawiono przełączanie `mobSetRefill()` na tymczasowych szpulach offline (`id < 0`), dodano mapowanie `shopIdMap` i `source_spool_id` w `flushPendingOpsToPc()`, zabezpieczono `mobShopBought()` przed podwójnym dotknięciem i nieaktualną ilością na PC, ochroniono oczekujące operacje szpul i czyszczenie `deleted_cloud_spool_ids` przy przywracaniu w `mergeBundleIntoStore()`, naprawiono usuwanie szpuli podczas trwającej synchronizacji, parsowanie pustej tary/reset presetu w edytorze oraz resetowanie `store.settings.preferred_conn_mode` przy parowaniu QR.

## [8.3.35] - 2026-12-02

### Dodano
- **Wybór Refill vs Ze szpulą oraz podział zakupów (ile Refilli i ile ze szpulą) na PC i Androidzie** (`backend/db.py`, `backend/main.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - Dodano kolumnę `refill_qty` z migracją w `shopping_list`, pełną obsługę podziału `refill_qty` + `spool_qty` w `POST`/`PATCH`/`GET /api/shopping-list`, łączenie tej samej pozycji filamentu niezależnie od `is_refill`, podsumowanie stanu magazynu (w tym wolnych szpul z archiwum) oraz tworzenie dokładnej liczby szpul `is_refill=0` i `is_refill=1` po kliknięciu **Kupione → dodaj do magazynu** (zarówno online na PC, jak i offline na Androidzie 4G/5G).
  - Dodano wygodne liczniki `🧵 Szpula [−/+]` i `♻️ Refill [−/+]` na każdej pozycji listy zakupów, przyciski `100% szpula` / `100% refill`, osobne pola ilości w katalogu kolorów oraz podsumowanie i eksport podziału przy kopiowaniu/udostępnianiu listy (PC + Android).
  - Dodano przełącznik 1-kliknięciem `♻️ Refill` ↔ `🧵 Ze szpulą` na każdej karcie szpuli, filtry `🧵 Ze szpulą` i `♻️ Refill` na PC i Androidzie oraz jawny wybór formatu szpuli w edytorze szpuli na Androidzie (z synchronizacją offline `spool_refill` w `/api/mobile/sync-ops`).
- **Pełny Magazyn filamentów na telefonie (Android)** (`backend/main.py`, `android/assets/www/index.html`):
  - Dodano górny pasek podsumowania magazynu KPI (liczba szpul, pozostałe kg, wartość zapasu oraz klikalne filtry `🧵 Ze szpulą`, `♻️ Refill`, `⚠️ Końcówki`, `💧 Do suszenia`), sortowanie szpul (`Domyślnie`, `Najmniej g`, `Najwięcej g`, `Najmniej %`, `Materiał`, `Marka`), szybki przycisk `🛒` na kartach szpul oraz zakładkę **`📦 Archiwum`** synchronizowaną przez `/api/mobile/bundle` (`archived_spools`) z przywracaniem 1 dotknięciem (`↩️ Przywróć` + `spool_restore`).

## [8.3.34] - 2026-12-02

### Poprawiono
- **Automatyczne naprawianie wydruków zablokowanych na statusie „Printing / W druku” (PC + Android 4G/5G)** (`backend/bambu_cloud.py`, `backend/printer_hub.py`, `backend/main.py`, `android/assets/www/index.html`):
  - Naprawiono zakleszczenie w `sync_cloud_tasks()`, przez które wydruki pozostawione w statusie `printing` (np. po restarcie/aktualizacji PC lub zerwaniu połączenia) były bezterminowo odraczane przez synchronizację Bambu Cloud; ograniczono okno karencji finalizatora LAN do 120–180 s od `endTime`/`completed_at`, zniesiono pomijanie przez `cloud_baseline_task_id` dla zakończonych zadań pasujących do otwartego wpisu `printing`/`finalizing`, włączono dopasowanie i aktualizację wpisu w miejscu (bez duplikatów) oraz poprawiono dopasowanie szpuli (`effective_deduct`).
  - Rozszerzono `PrinterHub._reconcile_orphaned_printing_rows()` tak, aby domykało osierocone wpisy również po pierwszym połączeniu (co 30 s, z progiem wieku 60 s), gdy drukarka jest w stanie `IDLE`/`FINISH`/`FAILED` bez aktywnej sesji, oraz dodano odzyskiwanie po błędach w `_finalize_print_session()`.
  - Odblokowano usuwanie (`DELETE /api/prints/{id}`) przeterminowanych wpisów `finalizing` (>180 s) zamiast zwracania `409 Conflict`.
  - W Androidzie (`syncBambuCloudNow()`) wykluczono otwarte wpisy `printing`/`finalizing` z wyliczania `baseline_task_id`, dodano aktualizację zablokowanych wpisów w miejscu z Bambu Cloud oraz automatyczne domykanie osieroconych wpisów `printing` starszych niż 15 min, gdy ani drukarka, ani Chmura nie zgłaszają trwającego wydruku.

## [8.3.33] - 2026-12-02

### Poprawiono
- **Backend, Księgowanie, Statystyki i Bezstratny Backup** (`backend/main.py`, `backend/backup_sync.py`, `backend/burn_rate.py`, `backend/notifier.py`, `backend/qr_nfc_pricing.py`):
  - Dopasowanie generycznych wpisów `PLA (#000000)` w Statystykach preferuje teraz pasujące szpule z magazynu użytkownika (np. `PLA Matte Charcoal`) przed domyślnym `Basic Black`; odizolowano żywą telemetrię slotów wyłącznie do aktywnej drukarki; zablokowano cofanie `last_dried_at` przy wstecznym logowaniu suszenia; zachowano `grams_deducted=1` przy korekcie ukończonego wydruku do `0 g`; zabezpieczono parametry URL strony `/pair` tokenem parowania i ograniczono skrajne wartości w `/quote/sheet`.
  - Backup/import JSON jest teraz bezstratny (obejmuje szpule zarchiwizowane, pełną historię wydruków/zleceń/suszenia, `slot_assignments` + `manual_lock` dla wielu drukarek, pełne pola kalibracji/suszenia, `spool_drying_logs` i `client_orders.spool_id`) oraz weryfikuje typ `manifest.json` w archiwach ZIP.
  - Naprawiono sprawdzanie nieaktualnych zapisów w paczkach `/api/mobile/sync-ops` (`pre_batch_updated` + `batch_created_spools`), mapowanie `temp_id_map` dla duplikatów `spool_create`, alias `spool_weigh`, `spool_delete` po `cloud_spool_id` oraz błędy 404 dla brakujących szpul/drukarek.
  - Usunięto podwójne naliczanie 30-dniowego zużycia na nietkniętych szpulach w `burn_rate.py`, dodano osłony `OverflowError`/`NaN` w `notifier.py` i `qr_nfc_pricing.py` oraz jawny wiersz rabatu ilościowego w wycenach do druku.
- **Sprzęt, Sterowniki, Kamera, Smart-gniazdka, AI Guard i Chmura** (`backend/printer_hub.py`, `backend/camera_stream.py`, `backend/smart_plug.py`, `backend/ai_guard.py`, `backend/bambu_cloud.py`, `backend/bambu_ftp.py`, `backend/model_hub.py`, `backend/drivers/base.py`):
  - Zablokowano rejestrowanie zmian slotu w `_apply_tray_now` przed startem ekstruzji (`PREPARE`/warstwa 0), ograniczono wyszukiwanie `subtask_id` do `printer_id`, dodano wykrywanie nowego wydruku po chwilowym rozłączeniu, odblokowano rozłączanie MQTT i zabezpieczono porzucone pliki `.3mf`.
  - Utwardzono auto-off smart-gniazdek (walidacja SSRF, nawiasy IPv6, flaga `_saw_active_print` chroniąca przed odcięciem na starym zimnym `FINISH`, kontrola obu dysz `max(nozzle_c, nozzle_2_c)`).
  - Utwardzono AI Spaghetti Guard (reset sesji przy zmianie drukarki, brak zaśmiecania `_prev_gray` klatkami w spoczynku, obsługa `DecompressionBombError`, ponowna weryfikacja aktywnej drukarki i stanu `RUNNING` przed auto-pauzą, spójne podsumowania PL/EN dla Gemini).
  - Naprawiono parser wieloczęściowych strumieni MJPEG (ramkowanie boundary + `Content-Length` + EOF + limit 10 MB), nieblokujące zamykanie FTPS, budzenie strumienia kamery przy przełączeniu drukarki, osłony typów i dopasowanie czasowe w Bambu Cloud oraz walidację portu SSRF i ścieżek GitHub `/blob/...?raw=true` w Model Hub.
- **Launcher PC i Frontend Web** (`desktop_app.py`, `frontend/index.html`, `frontend/app.js`):
  - Dodano niezależny od języka systemu parser `netstat` na Windows (PL/DE/FR/ES/CS/EN), kodowanie URI SQLite dla ścieżek ze znakami `#`/`%`, automatyczny dobór wolnego portu gdy 8090 jest zajęty przez inną aplikację, czyste zamykanie bez `pystray` oraz awaryjne otwarcie w przeglądarce bez `pywebview`.
  - Poprawiono atrybuty HTML5 `step`, dodano blokady podwójnego wysłania formularzy i obsługę `try/catch` w akcjach asynchronicznych, naprawiono nieobsłużone błędy sieci, zresetowano flagi formularza dodawania drukarki, osłonięto brak API `Notification` i usunięto napisy `undefined`/`null` w toastach.
- **Android (Natywny, Widgety, WebView) i Stream Deck** (`android/`, `integrations/streamdeck/com.spoolpilot.sdPlugin/bin/core.js`):
  - Wyeliminowano `ForegroundServiceStartNotAllowedException`, oznaczono `ccSched`/`ccLoadedMs` jako `volatile`, dodano żywe przeliczanie odliczania zmian koloru offline, zatrzymano przesuwanie godziny końca na nieaktualnych widgetach (`isStale`), ograniczono odświeżanie widgetów do skonfigurowanego numeru seryjnego oraz poprawiono granice EXIF APP1, obsługę tagów NFC `RTD_TEXT` na pierwszym planie, regex `/s/<id>` i `try-with-resources` w strumieniach HTTP/SAF.
  - Poprawiono parsowanie czasu suszarki w WebView (`mobParseTs`), blokadę niezsynchronizowanych ID dla QR i szybkiego odliczania, osłony `Number.isFinite` w kalkulatorze wycen i statystykach, normalizację nazw materiałów dla skuteczności druku, zachowanie własnego modelu drukarki w Ustawieniach, żywe przeliczanie zmian koloru offline, poszanowanie `plateClearedByUser` w odczytach PC/Moonraker/PrusaLink, zachowanie offline `mount_spool` przy odświeżaniu paczki oraz przełączanie z trybu `"standalone"` na `"auto"` przy parowaniu QR/NFC z PC.
  - Poprawiono obsługę IPv6 i 8-sekundowy timeout WebSocket w wtyczce Stream Deck, czyszczenie timerów w `willDisappear` oraz poprawne domykanie przytrzymania Safe Pause/Resume.

## [8.3.32] - 2026-12-02

### Dodano
- **32 Poradniki Bambu Studio / OrcaSlicer (+11 nowych kategorii, 280+ wskazówek — PC + Android, PL + EN)** (`frontend/app.js`, `frontend/index.html`, `frontend/i18n.js`, `android/assets/www/index.html`):
  - Rozbudowano Poradniki Studio z 21 do **32 kategorii offline**: **Płyty robocze (PEI/SuperTack/Efekty)**, **Malowanie kolorów AMS**, **Modyfikatory, Height Range i Boolean**, **Gwinty, nakrętki, zatrzaski i łożyska**, **HueForge i Litofany**, **Krystalicznie przezroczyste druki (Clear PETG/PC)**, **Chłodzenie i komora**, **Suszenie i przechowywanie**, **Bambu Studio vs OrcaSlicer**, **Druk seryjny i Auto-Refill AMS** oraz **Kody błędów Bambu (HMS) i Cold Pull** — plus przycisk **Rozwiń / Zwiń wszystko** na Androidzie.
- **Ulepszone widgety ekranu głównego Android (wszystkie 4 widgety)** (`android/res/drawable/widget_*.xml`, `android/res/layout/widget_*.xml`, `android/res/xml/widget_info*.xml`, `android/src/app/bambuspool/PrinterAppWidget.java`, `MiniPrinterWidget.java`, `SlimStatusWidget.java`, `SpoolRackWidget.java`, `PrintProgressService.java`):
  - Nowe ciemne gradientowe tła, wydzielone kafelki slotów i stopki, zaokrąglone pigułki statusu i skrótów, gładkie zaokrąglone paski postępu, odczyt następnej zmiany koloru (`🎨 →A1 14m`), duży `%` + szybki przycisk Szpul (`🧵`) w Command Center, 4dp pasek postępu w Slim Status Bar, etykiety slotów (`A1–A4`) + zaokrąglone paski koloru + paski poziomu napełnienia + alert niskiego stanu w Regale Szpul oraz polskie/angielskie opisy i `targetCellWidth`/`targetCellHeight` w selektorze widgetów Androida.

### Zmieniono
- **Oczyszczenie i dopracowanie interfejsu PC oraz Android (100% funkcji zachowane)** (`frontend/styles.css`, `android/assets/www/index.html`):
  - Czystsza hierarchia kart, obramowań, aktywnych zakładek, ulepszony wygląd kart Poradników Studio i pigułek parametrów, wyraźne focus-ringi i dyskretne paski przewijania bez usuwania żadnej funkcji.

### Poprawiono
- **Deduplikacja statystyk kolorów/szpul i automatyczne łączenie `#000000` (PC + Android)** (`backend/main.py`, `android/assets/www/index.html`):
  - Połączono rozdrobnione wpisy bez nazwy i z surowym heksem (`PLA`, `PETG`, `PLA (#000000)`, `PETG (#000000)`) w rankingu **Najczęściej używane kolory / szpule** z pasującymi szpulami z magazynu (ten sam materiał + kolor RGB, preferując aktywne `Basic`) lub czystymi nazwami domyślnymi (`PLA Basic Black`, `PETG Basic Black`, `PLA Basic White`, `PLA Basic Gray`) bez nadpisywania nazwanych szpul; oczyszczono też `(#000000)` w Historii wydruków (`_enrich_breakdown_entry`).
- **Poprawki z audytu na żywo w Playwright Chromium** (`frontend/app.js`, `android/assets/www/index.html`):
  - Synchroniczne czyszczenie/tłumaczenie kontenerów Statystyk i Globalnej Historii Suszenia na PC oraz `#sm-dry-logs-hdr` na Androidzie przy zmianie języka PL→EN (0 wycieków na 9 600+ elementach PC i 5 200+ Androida) oraz pełne osłony `try/catch` w `refreshDryingLogsList` / `removeDryingLog` / `removeGlobalDryingLog`.

## [8.3.31] - 2026-12-02

### Poprawiono
- **Koniec z fałszywymi zmianami koloru na każdej warstwie przy druku jednokolorowym (PC + Android + powiadomienia ekranu blokady)** (`backend/main.py`, `backend/gcode_analysis.py`, `backend/threemf.py`, `frontend/app.js`, `android/assets/www/index.html`, `android/src/app/bambuspool/PrintProgressService.java`):
  - Dodano redukcję kolejnych przełączeń narzędzi zmapowanych na ten sam fizyczny slot AMS `(ams_id, slot_id)` w `_next_color_change()` (zwraca `None`, gdy cały wydruk leci z jednej szpuli), w PC `renderColorTimeline()`, w Android `mobColorSchedule()`/`renderMobColorTimeline()` (wraz z czyszczeniem starego `store.cc_sched`) oraz w powiadomieniach `PrintProgressService.nextColorChangeText()` — projekty wielokolorowe drukowane jednym kolorem nie wypisują już każdej warstwy jako `→ A2`.
  - Wykluczono niefunkcyjne kody narzędzi `T >= 64` (np. `T254`/`T255`/`T1000`) w analizatorze G-code i `threemf.py`.
  - Zsumowano `used_g` oraz zużycie G-code ze wszystkich filamentów projektu zmapowanych na ten sam fizyczny slot AMS w `_compute_active_print_filament()`.
  - Dodano proporcjonalne skalowanie postępu paska i czasów zmian przez `slicer_rem_cur`, dzięki czemu na warstwie 0 pasek nie pokazuje już `70%` ani `teraz` dla każdej przyszłej zmiany.

## [8.3.30] - 2026-12-02

### Poprawiono
- **Dogłębne polowanie na błędy w całym stosie (46 zweryfikowanych poprawek — Backend, Sterowniki, Parser, PC UI, Natywny Android/WebView i Stream Deck)**:
  - **Bezpieczeństwo i autoryzacja**: ukryto jawne `access_code` i `api_key` drukarek (`printer`, `printer_config`, `printers_list`, `printers`) przed niesparowanymi klientami LAN w `GET /api/mobile/bundle`; ograniczono `POST /api/updater/install-windows` wyłącznie do zapytań lokalnych (`403` dla LAN) i zignorowano niezaufany parametr `download_url`, by zawsze działała weryfikacja SHA-256; przeniesiono klucz API Gemini ze skanera etykiet z URL `?key=` do nagłówka `x-goog-api-key`; dodano ochronę przed path-traversal (`_safe_bambuddy_child`) i białą listę rozszerzeń obrazów w importerze Bambuddy oraz sanityzację ścieżek/repozytoriów w `model_hub.py`.
  - **Synchronizacja offline, Historia suszenia i Statystyki**: dodano śledzenie `deducted_spool_ids` (`print_quick_deduct`) i `spool_id` (`delete_drying_log`) w `batch_touched_spools` podczas `/api/mobile/sync-ops` (koniec z błędnym odrzucaniem operacji `weigh`/`spool_update` w tej samej paczce); przekazano czas `completed_at` w offline `dryer_stop` bez cofania nowszego `last_dried_at`; ograniczono `drying_stats` i `by_spool` do wybranego okresu `days` oraz podzielono wielomateriałowe `slot_breakdown_json` w `by_material` (PC i Android); naprawiono `addAllUrgentToShoppingList` na PC wysyłające `color_hex` zamiast `rgba` (wszystkie hurtowo dodane szpule nie robią się już białe `#FFFFFF`) i dodano odświeżanie Historii suszenia na żywo; skierowano `delete_drying_log` i `print_fav` na Androidzie do `/api/mobile/sync-ops`, powiązano optymistyczne wpisy suszenia przez `client_log_id` (usunięte wpisy offline nie wracają po synchronizacji), zapisano wygasłe timery suszarki w `store.drying_logs`, przepisano `drying_logs.spool_id` przy `id_map`, naprawiono licznik wilgotnych szpul `evalDrying(s).due` oraz przekazano `recommended_rolls` do `mobShopAddFromSpool`.
  - **Sprzęt, Kamera, Smart-gniazdka, AI Guard i Chmura**: wyeliminowano zrywanie podglądu MJPEG na A1/A1 Mini przez konkurencyjne gniazdo TLS-6000 w `get_snapshot()`; naprawiono `poll_status()` smart-gniazdka Webhook (nie przestawia już wyłączonego gniazdka z powrotem na ON co 12 s) i znormalizowano adres URL; na Androidzie automatyczne wyłączanie smart-gniazdka rozbraja się dopiero po udanym wyłączeniu (z ponowieniem po 60 s i powiadomieniem przy błędzie); zablokowano fałszywe podnoszenie oceny `"ok"` z Gemini Vision do `"alert"` przy niskiej czułości AI Guard; dodano proporcjonalne skalowanie zużycia z Bambu Cloud dla przerwanych/nieudanych wydruków; rozpoznano drukarki Bambu połączone przez Cloud MQTT jako online w `BambuPrinterDriver`; obsłużono adresy IPv6 w nawiasach w `resolve_camera_candidates()`; naprawiono `_split_breakdown_by_layers` (jednokolorowy wydruk ze slotu ≥ 2), finalizację 3MF (`persist_only`) i etykiety `sess.ams_type`.
  - **Parsery, Slicer Bridge, Natywny Android i Stream Deck**: naprawiono `M73 P.. R.. L..`, nazwy obiektów ze spacjami w `EXCLUDE_OBJECT_START NAME="..."`, literówkę regexu odpadu (`purged`), strażnik `NaN` gęstości i `effective_wanted_plate` w `gcode_analysis.py`/`threemf.py`; przepisano fallback ASCII STL per-facet (bez przesunięcia wierzchołków), pominięto zdegenerowane trójkąty 3MF z unikalnym `<part id>` w `mesh_engine.py`; zmapowano materiały techniczne (`PA6-CF`/`PA12-CF`/`PAHT-CF`/`Nylon`/`TPE`/`BVOH`) w `slicer_bridge.py`, zachowano koszt `0.0` i przycięto ujemne gramy do `0`; obsłużono `#`/`?` w ścieżkach bazy Bambuddy; naprawiono 0-bajtowy fallback FTPS `PROT C` i dopasowanie dokładnej nazwy; dodano strażniki `NaN`/`Inf` i gęstości `PET-G`/`PA6`/`TPU95A` w `filament_math.py`; naprawiono `_safe_hex_color("#FF0000FF")`; przeniesiono zamykanie `mqttSocket` na wątek w tle w `PrintProgressService` i odpinanie powiadomienia `Idle` przy otwartej aplikacji; naprawiono `removeJavascriptInterface("NativeBridge")` w `MainActivity`, sprawdzanie `isNull("hex")` w `PrinterAppWidget`, zachowanie materiałów kompozytowych w Skanerze Etykiet AI, resety PrusaLink/OctoPrint, historyczne podziały w Pełnym Imporcie Bambu Cloud oraz miganie ręcznego alarmu AI Guard na Stream Decku.

## [8.3.29] - 2026-12-01

### Dodano
- **Pełne nazwy filamentów w Historii wydruków (PC + Android)** (`backend/db.py`, `backend/main.py`, `backend/printer_hub.py`, `backend/bambu_cloud.py`, `frontend/app.js`, `android/assets/www/index.html`):
  - Dodano kanoniczne formatowanie `format_spool_filament_label()` / `format_spool_display_name()` z deduplikacją powtórzonych słów oraz wzbogacaniem w locie w `_serialize_print()`, dzięki czemu zarówno nowe, jak i starsze wydruki w bazie wyświetlają pełną nazwę `materiał + podtyp + kolor` (np. **`PLA Matte Ash Gray`**) w Historii PC, na kartach i w szczegółach Historii na Androidzie (z zawijaniem wierszy bez ucinania) oraz w wyszukiwarce.
- **Historia suszenia z możliwością usuwania (PC + Android)** (`backend/main.py`, `frontend/index.html`, `frontend/app.js`, `frontend/i18n.js`, `android/assets/www/index.html`):
  - Dodano globalny endpoint `GET /api/drying-logs`, dołączono `drying_logs` do `/api/mobile/bundle` i dodano obsługę operacji offline `delete_drying_log` w `/api/mobile/sync-ops`.
  - Dodano trzecią podzakładkę **🔥 Historia suszenia** w **Szpulach** zarówno na PC, jak i na Androidzie (oraz historię suszenia danej szpuli w jej oknie szczegółów na Androidzie) z przyciskiem **🗑️ Usuń** przy każdym wpisie, który automatycznie przelicza `last_dried_at`.
- **Rozbudowane Statystyki i Inteligentny Doradca Zakupów Szpul (PC + Android)** (`backend/burn_rate.py`, `backend/main.py`, `frontend/index.html`, `frontend/app.js`, `android/assets/www/index.html`):
  - Dodano przełącznik okresu (`7d` / `30d` / `90d` / `Wszystko`), **Doradcę Zakupów Szpul** (tempo zużycia g/tydzień, dni zapasu, data zamówienia, baner **pakietu 4+ szpul z oszczędnością ~15%**, prognoza zapotrzebowania materiałów na 30/60 dni, Lista obserwacyjna 15–45 dni, wskazówki ♻️ Refill, przyciski dodawania pojedynczo i hurtowo do Listy zakupów), ranking **Top kolorów/filamentów** z pełnymi nazwami, **Koszt/wydruk + Koszt/h + Koszt/g**, **Niezawodność materiałów (% OK)**, rytm tygodnia i pory dnia, serie (streaks), rekordy, kondycję magazynu i statystyki suszenia.
- **Rozbudowane Tipy do Bambu Studio i Poradniki Ustawień (15 → 21 kategorii na PC + Android)** (`frontend/app.js`, `frontend/index.html`, `frontend/i18n.js`, `android/assets/www/index.html`):
  - Dodano 6 obszernych nowych kategorii (190+ wskazówek): **Gotowe recepty ustawień**, **Dysze 0.2–0.8 mm**, **Filamenty Pro**, **Modele Bambu (A1 / P1S / X1C / H2D)**, **Powierzchnia i szwy** oraz **Workflow Pro**.

### Poprawiono
- **Dogłębny przegląd błędów całego stosu (33 zweryfikowane poprawki — 12 Backend, 21 PC i Android)**:
  - **Backend**: wyeliminowano wyścig FTPS `.3mf` z finalizacją wydruku, naprawiono odczyt `remain` i `tray_weight` nieprzypisanych slotów RFID AMS na Stream Decku, zakres czasowy odpadów i `COALESCE` w agregatach SQL, zablokowano cofanie nowszego `last_dried_at` przez `_auto_complete_expired_dryers`, poprawiono priorytet `cloud_task_id` w `sync_cloud_tasks`, zabezpieczono niefinitywne wagi z Chmury, zachowano `core_weight == 0.0` i `cost_per_kg == 0.0` (darmowe szpule/refile), dodano `COALESCE(weight_used, 0.0)`, dodano operację `print_fav` i odświeżanie aktywnej drukarki w `/api/mobile/sync-ops`, przekazano `printer_spec` do eksportu wielu slicerów, przełączono `/api/studio/analyze-3mf` na `_load_serialized_spools`, poprawiono reset `skipped_objects` na słownik i zabezpieczono `NaN` w `/quote/sheet`.
  - **Frontend PC i Android**: poprawiono parsowanie czasu UTC (`dryAgoText`/`fmtDate`), zachowanie `<details open>` w `renderDryingBanner`, przeliczanie kosztów i statystyk po `quickDeductPrintMobile`, etykiety aktywnych wydruków `printing`/`finalizing`, reset podtypu w `mobSpoolPickCatColor`, spójność odpadów `completed_purge_grams`, strażnik offline `photo_url`, odświeżanie UI po zakończeniu 30-sekundowego timera suszarki, wysyłkę temp-ID w `launchQueueItemMobile`, pomijanie niezmienionej wagi w PATCH, synchronizację `print_fav` po `cloud_task_id`, strażnik pustego adresu w `downloadPcSqliteDb`, obsługę `unit_telemetry` (snake_case) z PC, zegar rzeczywisty w `renderMobColorTimeline`, zachowanie `false` dla Strażnika AI, czyszczenie `live.job` po IDLE w bezpośrednim LAN multi-vendor, zachowanie stanu oświetlenia komory LED oraz przekazywanie `?lang=` przy zmianie/ponownym łączeniu drukarki.

## [8.3.28] - 2026-12-01

### Poprawiono
- **Moduły backendu, sterowniki drukarek, backup/restore, suszenie i aplikacja desktop (14 poprawek)** (`backend/backup_sync.py`, `backend/threemf.py`, `backend/preflight_and_spoolman.py`, `backend/bambu_ftp.py`, `backend/camera_stream.py`, `backend/ai_guard.py`, `backend/notifier.py`, `backend/burn_rate.py`, `backend/drivers/base.py`, `backend/drivers/prusalink_driver.py`, `backend/smart_plug.py`, `backend/importer.py`, `desktop_app.py`):
  - **Backup i przywracanie bazy:** włączono `PRAGMA foreign_keys = ON` w przywracaniu JSON (kaskadowe czyszczenie `spool_drying_logs`), czyszczenie `spool_usage_logs` przy imporcie samych wydruków, bezpieczne parsowanie liczb z domyślną średnicą `1.75 mm` i ochroną przed `NaN`/`Inf`, serializację restore przez `_get_backup_lock()`, domknięcie połączeń SQLite przy błędach, blokadę nadpisywania `last_backup_at` po nieudanym backupie oraz strumieniowe limity dekompresji ZIP/3MF chroniące przed ZIP-bombą.
  - **Pre-Flight `.3mf`, Spoolman i bezpieczeństwo suszenia:** naprawiono ucinanie wielokolorowego `; total filament weight [g]` po pierwszym przecinku (z zachowaniem wszystkich slotów, materiałów i kolorów), pomijanie pustych wierszy CSV w Spoolman, zachowanie tary `0.0 g` (refill) i prawidłowy przelicznik `cost_per_kg` dla napoczętych szpul; zmieniono dopasowanie materiałów w `notifier.py` i `burn_rate.py` na granice słów (koniec z traktowaniem `"PASTEL PLA"` jako Nylonu `PA` 80°C i `"PCTG"` jako `"PC"`), dodano presety `PPA-CF` / `PET-CF` / `PPS-CF` i poprawiono próg `order_soon`.
  - **Sterowniki, kamera, AI Guard, smart-gniazdka, importer i desktop:** domknięto gniazda TCP FTPS przy błędach TLS, naprawiono zawieszanie `get_snapshot(force_refresh=True)` podczas 8-sekundowego cooldownu kamery, uwzględniono czułość `ai_guard_sensitivity < 55%` w filtrze CV, naprawiono `normalize_host_and_base_url()` (reverse-proxy Moonraker, błędne porty, IPv6), dodano odczyt firmware PrusaLink z `/api/version`, usunięto nagłówek `Accept: application/json` i ograniczono wysyłanie `X-Api-Key` kamery tylko do hosta drukarki, obsłużono Tasmota `POWER1` i prefiks `http://`, naprawiono import 638 kolorów z Bambuddy i pojedynczą flagę `is_active = 1`, a w `desktop_app.py` wczytano `backup_local_dir` i `preferred_slicer` z bazy.
- **REST API i PC Frontend (13 poprawek)** (`backend/main.py`, `frontend/app.js`):
  - Zabezpieczono zapisany `api_key` przy zapisie konfiguracji aktywnej drukarki (`PUT /api/printer` i `#form-printer`) oraz dodano `printer_id` do **Testuj połączenie**.
  - Usunięto błędy XSS/escapowania w `dismissRecommendationModel` (`jsArg()`), linkach kolejki i podglądu modeli (`safeUrl()` + `rel="noopener noreferrer"`) oraz podwójnie eskejpowanym `&` w linkach sklepu.
  - Naprawiono pomijanie eventów WebSocket AI Guard na żywo w Mini-HUD, przeciekanie karty `#card-bambu-cloud` do innych kategorii Ustawień co 30 s, błędy HTTP 422 w wycenie/PDF/zleceniu, duplikaty zarchiwizowanych szpul Spoolman, pętlę retry po `ValidationError` w `/api/mobile/sync-ops`, brak ponownego połączenia drukarki i smart-gniazdka po przywróceniu backupu, przywracanie 0 g przy usuwaniu wydruków z backupu JSON, czyszczenie pól korekty zużycia dla niedopasowanych slotów z Chmury, fałszywy sukces otwarcia w Studio, podwójnie skalowaną godzinę końca na osi zmian kolorów, anulowanie okien `prompt()` i lokalizację toasta AI Check.
- **Natywny Android, Widgety, Mobile WebView i Stream Deck (14 poprawek)** (`MainActivity.java`, `PrintProgressService.java`, `PrinterAppWidget.java`, `android/assets/www/index.html`, `integrations/streamdeck/`):
  - Naprawiono warunek `pendingTempCreates` w `flushPendingOpsToPc()` (brak utraty operacji offline na nowo dodanych szpulach) i znormalizowano `slot.spool_id` dla drukarek dodatkowych w `printers_list`.
  - Przełączono `downloadBinaryToDownloads()` na zapis strumieniowy (koniec z `OutOfMemoryError` na dużych timelapsach z karty SD), dodano `PrintProgressService.onUiAttached()` czyszczące `idleWatching` po powrocie do aplikacji, zabezpieczono `ioPool`/`httpPool` w `onDestroy()`, odizolowano stare wątki MQTT (`isCurrentWorker()`), dodano natychmiastowe wybudzanie MQTT po odzyskaniu sieci i zaktualizowano wszystkie 4 widgety ekranu głównego do 64-bitowych ID (`long`).
  - Odczyt adresów PC w `getReachablePcBase()` / `callPcIfReachable()` wyłącznie ze `store`, zatrzymywanie MQTT i reset `live` przy dodaniu/zmianie drukarki na nie-Bambu, zapis `#cfg-cloud-region`, wysyłanie `X-Api-Key` w bezpośredniej pauzie/wznowieniu Moonraker LAN, respektowanie `plateClearedByUser` w `onNativeMqttMessage()`, kierowanie adresów Tailscale `*.ts.net` do `remote_base_url` oraz zablokowanie fałszywego czerwonego alarmu spaghetti na Stream Decku przy wyłączonym Strażniku AI.

## [8.3.27] - 2026-12-01

### Poprawiono
- **Rozliczanie wydruków, oś zmian kolorów, wielodrukarkowość i Bambu Cloud (11 poprawek backendu)** (`backend/printer_hub.py`, `backend/main.py`, `backend/gcode_analysis.py`, `backend/bambu_cloud.py`):
  - **Harmonogram zmian kolorów i mapowanie AMS:** przestano przekazywać wszystkie załadowane sloty AMS jako `seen_trays` do `plan_slots_to_trays()` w `_next_color_change`, dzięki czemu jawne `ams_mapping` drukarki nie jest już odrzucane przy wydrukach 2–3-kolorowych w 4-slotowym AMS; zablokowano wpisywanie starej szpuli z poprzedniego wydruku w trakcie `PREPARE` / warstwy 0; naprawiono etykiety AMS HT (`128..135`) przez `format_slot_label()`; naprawiono gubienie pierwszej zmiany koloru bez jawnego `T0`; uzupełniono czas zmian na 1. warstwie przed pierwszym `M73 R`; przełączono wyliczanie ETA warstw i zmian kolorów na skalowanie proporcjonalne, by tryby `Sport / Ludicrous / Silent` nie zerowały ani nie podwajały czasu.
  - **Izolacja wielu drukarek i cykl sesji:** dodano `printer_id`, `ams_type` i `avg_watts` do `ActivePrintSession` (przywracając rozliczanie zmiany szpuli zewnętrznej w trakcie wydruku i blokadę usuwania drukarki podczas aktywnej sesji, bez crasha na `None` przy zdjęciu szpuli); zabezpieczono callbacki MQTT przed przestarzałymi połączeniami i `poll_rest_driver_once` przed zmianą sterownika; wyzerowano `_ams_mapping_*`, `skipped_objects*`, `firmware_version` i `wifi_signal` przy zmianie drukarki; wyczyszczono stare `ams_mapping` na końcu wydruku (by wydruk #2 w ciągu 180 s nie blokował własnego mapowania); przestano oznaczać jawnie przerwane wydruki (`FAILED` przy `>= 99%`) jako ukończone; zachowano dokładny nieprzypisany slot AMS na żywo bez podstawiania Slotu A1; dodano fallback `tool = 0` dla jednokolorowych wydruków ze slotu `>= 2`; odfiltrowano zakończone sesje w `_compute_active_print_filament` i `printer_layer_eta`; wyczyszczono `_last_rfid_sig` przy opróżnieniu/przeniesieniu slotu (przełożenie szpuli RFID `A1 → A2 → A1` znów poprawnie przypisuje `A1`).
  - **Synchronizacja i korekta Bambu Cloud:** naprawiono paginację `sync_cloud_tasks` (sprawdzanie najstarszego zadania na stronie zamiast warunku `all(...)`); zabezpieczono `fetch_cloud_breakdown_for_print` blokiem `try/except`, filtrem `device_id` i skanowaniem do 600 zadań (`limit=50`); ujednolicono zewnętrzny slot `254` jako Zewnętrzna #1 (`255:0`), a `253` jako Zewnętrzna #2 (`254:0`).
- **Frontend PC i kontrakt z API (12 poprawek)** (`frontend/app.js`, `frontend/index.html`, `frontend/styles.css`):
  - Wyrzucono `#live-cc-timeline` i `#live-job-info` poza flexowy wiersz `.job-metrics-row` (pełna szerokość osi zmian kolorów pod metrykami) i uniezależniono `renderColorTimeline` od `estimated_total_g > 0`.
  - Naprawiono `quickSearchIdea()`, `activateZeroWasteBounty()`, skróty `/` i `Ctrl+K`, baner serwisu, przyciski onboardingu/pustej historii, skok z wyceny do Zleceń, importy do Biblioteki i linki ustawień Strażnika AI, by zawsze otwierały właściwą podzakładkę/kategorię.
  - Naprawiono ponowne użycie cache w `switchTab("rpg")`, zsynchronizowano widoczność karty `#card-bambu-cloud` między WebSocketem a filtrem kategorii Ustawień, zabezpieczono wyłączenie grywalizacji na zakładce RPG przed pustym ekranem, zresetowano `#sel-active-printer` po wyborze `add_new`, poprawiono licznik zsynchronizowanych drukarek z Bambu Cloud, dodano strażniki sekwencji do wyszukiwarki 6 silników i `#inp-layer-eta` (`max="100000"`, czyste komunikaty 422) oraz przepuszczono 4 endpointy `FormData` przez `api()`.
- **Natywny Android i mobilny WebView (7 poprawek)** (`MainActivity.java`, `PrintProgressService.java`, `android/assets/www/index.html`):
  - Naprawiono niedziałający przycisk `📱 Bambu Handy` w zakładce AI / Kamera (`openBambuHandy()` → `openBambuHandyMobile()`).
  - Zablokowano kasowanie zapisanego adresu Tailscale VPN w `pullBundleFromPc()` przed otwarciem Ustawień.
  - Dodano `Bridge.stopMqtt()` i bezwarunkową obsługę `ACTION_STOP` w `PrintProgressService`, aby przełączenie na drukarkę spoza Bambu natychmiast zatrzymywało stare połączenie MQTT.
  - Dodano `requestPushAllStatic()` w `MainActivity.onStart()`, dzięki czemu powrót do aplikacji natychmiast odświeża ekran Live.
  - Usunięto przenikanie slotów i danych telemetrii między drukarkami w `switchMobilePrinter()`.
  - Naprawiono warunek `inForeground` w `enterIdleWatch()`, komunikat powiadomienia w tle w trakcie trwającego wydruku oraz strażnik `idleWatching` w `refreshLockScreenNotification()`.
  - Dodano limit prób (`<= 20`) dla `customOps`, czyszczenie osieroconych tymczasowych szpul oraz przepisywanie prawdziwych ID z serwera dla pozycji kolejki/zleceń/zakupów dodanych offline.

## [8.3.26] - 2026-12-01

### Dodano
- **Mocno rozbudowane Wskazówki Bambu 3D (15 kategorii, 135+ praktycznych porad na PC i Android)** (`frontend/app.js`, `android/assets/www/index.html`, `frontend/i18n.js`): ponad dwukrotnie powiększono offline'ową bazę wskazówek do Bambu Studio / OrcaSlicer (z 7 do **15 kompletnych kategorii** w języku polskim i angielskim) w dokładnie tej samej czytelnej formie tabel, pro-tipów i ostrzeżeń — *Warstwy i dysze (0.2–0.8 mm)*, *Ściany i powłoki*, *Wypełnienie (Infill)*, *Podpory i interfejs PLA↔PETG*, *Purge (AMS / AMS Lite)*, *Płyty PEI i 1. warstwa*, *Prędkość, Max Volumetric Flow i Wentylatory*, *Szwy Scarf, Ironing, Fuzzy Skin i Mosty*, *Kalibracja (K-Factor, Flow, Retrakcja)*, *Co zaznaczać (Checkboxy)*, *Materiały, Suszenie i Dysze*, *Tolerancje, Śruby i Magnesy*, *Konstrukcja FDM i Orientacja*, *Diagnostyka błędów (Objaw → Naprawa)* oraz *Skróty i triki*.

### Ulepszono
- **Pełne rozdzielenie Pulpitu głównego od wyszukiwarki modeli, funkcji społecznościowych i RPG (PC i Android)** (`frontend/index.html`, `frontend/app.js`, `frontend/styles.css`, `frontend/i18n.js`, `android/assets/www/index.html`):
  - **Pulpit główny PC (`#tab-dashboard`)** to teraz w 100% czysty panel warsztatu (KPI, podgląd na żywo, sloty AMS, Strażnik AI, Ostatnie wydruki) — bez rekomendacji, wyszukiwarki i elementów RPG.
  - **Pasek boczny PC** otrzymał osobną sekcję **Odkrywaj i Społeczność** z dwiema oddzielnymi zakładkami głównymi: **Modele i AI** (*Wyszukiwarka i Import*, *Dla Ciebie 200+*, *Kategorie i Konkursy*) oraz **RPG i Społeczność** (nowa zakładka `#tab-rpg` z kartą 50 rang, 16 drzewkami umiejętności, 60 wyzwaniami, Bossem tygodnia, ruletką pomysłów i rekomendacjami „Co wydrukować dalej?”).
  - **Ekran główny Android (`#p-live`)** zawiera teraz wyłącznie telemetrię drukarki i sloty AMS — karta RPG oraz sekcja *Co wydrukować dalej? (+XP)* zostały przeniesione do dedykowanej podzakładki **RPG MAX** (`#msub-ch`).

## [8.3.25] - 2026-12-01

### Ulepszono
- **Uporządkowanie interfejsu PC (bez usuwania żadnej funkcji)** (`frontend/index.html`, `frontend/styles.css`, `frontend/app.js`, `frontend/i18n.js`): zastąpiono łamiący się dwuwierszowy topbar czytelnym **bocznym paskiem nawigacji** (sekcje *Warsztat*, *Strefa 3D*, *Finanse i System* z selektorem języka w stopce) oraz smukłym, przyklejonym jednowierszowym paskiem narzędzi (przełącznik drukarki + status, Cloud, menu Narzędzia, powiadomienia); dodano segmentowane podzakładki w 3 najdłuższych widokach — **Modele i AI** (*Wyszukiwarka i Import* ze zwijanym mostkiem URL/.ZIP, *Dla Ciebie 200+*, *Kategorie i Plany*, *RPG i Wyzwania*), **Biblioteka i Studio** (*Biblioteka i Kolejka*, *Slicery i Pre-Flight*, *Ściągawki*, *Karta SD i Timelapse* z przypiętym Koszykiem Stołu) oraz **Zlecenia i Serwis** (*Zlecenia i ROI*, *Serwis i Konserwacja*, *Analityka i Koszty*); przeniesiono **Ostatnie wydruki** na Pulpicie nad rekomendacje (domyślnie 4 propozycje + przycisk *Pokaż wszystkie 12*) i zwinięto pusty dziennik Strażnika AI; rozdzielono nagłówek Historii od paska filtrów; odchudzono zagnieżdżone ramki kart szpul i uspokojono nadmiar zielonych gradientów; rozdzielono gigantyczną kartę Floty i Stawek w Ustawieniach na dwie przejrzyste karty z jawnymi atrybutami `data-settings-cat` i zwinięto listę ostatnich kopii; naprawiono układ 3 etykiet w `.two-col` w modalu szpuli, przeniesiono wynik wyceny nad zwijane parametry w kalkulatorze wyceny i zwinięto poradnik konfiguracji w kreatorze drukarki.
- **Uporządkowanie interfejsu Android (bez usuwania żadnej funkcji)** (`android/assets/www/index.html`): odchudzono górny pasek do jednego wiersza 44 px (`SpoolPilot` + pełny, nieprzycinany `#net-pill` + `📷 / ⚙️ / 🔄`) przez przeniesienie języka i TTS do uporządkowanego menu **Więcej** z podziałem na *Workshop Modules*, *Quick Tools & Preferences* i *System*; zamieniono długi ekran Ustawień w **4-zakładkowy arkusz** (*Fleet*, *Alerts*, *Rates*, *Backup*) z domyślnie otwartą Flotą i Bambu Cloud, zwiniętym eksportem CSV/DB oraz przyklejonym przyciskiem *Zapisz*; przeniesiono **Sloty AMS** na Pulpicie od razu pod kartę drukarki, a karuzelę inspiracji zwinięto poniżej; wyeliminowano podwójny pasek wyszukiwania w *6-Engines*, zwinięto drugorzędne formularze (wklejanie URL, dodawanie do kolejki, parametry wyceny, wykres 14-dniowy, logi AI), usunięto podwójne ramki listy szpul, zmieniono ściągawki Bambu Studio w zwijane akordeony (wszystkie 7 mieści się na jednym ekranie) oraz zwiększono dolny margines, by przycisk skanera FAB nie zasłaniał kart.

## [8.3.24] - 2026-12-01

### Poprawiono
- Integracje sprzętowe, kamera, FTPS, smart-gniazdka i slicery (`backend/bambu_ftp.py`, `backend/camera_stream.py`, `backend/ai_guard.py`, `backend/smart_plug.py`, `backend/preflight_and_spoolman.py`, `backend/lan_discovery.py`, `backend/notifier.py`, `backend/label_scanner.py`, `backend/updater.py`, `backend/importer.py`, `backend/bambu_studio.py`, `backend/slicer_bridge.py`, `backend/mesh_engine.py`): naprawiono przełączanie FTPS `PROT P` -> `PROT C` na Bambu A1 / A1 Mini oraz zablokowano zatruwanie cache `_working_skip_ssl_cache` po błędach kanału danych TLS; dodano parametr `force_refresh` w `CameraBroadcaster` / `BambuDriver` / `PrinterHub`, dzięki czemu Auto-LED w Strażniku AI pobiera świeżą doświetloną klatkę zamiast starego ciemnego zdjęcia z cache, wyeliminowano konflikt jedynego gniazda portu 6000 podczas podglądu MJPEG i odizolowano cache klatek per IP drukarki; dodano blokadę `inspect_now` w Strażniku AI, respektowanie progu czułości `ai_guard_sensitivity` powyżej 75% oraz odfiltrowanie bloków `thought` Gemini w Strażniku AI i Skanerze etykiet; zachowano pozycyjne indeksy slotów/materiałów/kolorów dla slotów `0 g` w G-code oraz strumieniowy odczyt `.3mf` (ochrona przed zip-bombą i limitem 50 MB); dodano walidację odpowiedzi błędów Tuya i nieznanych typów gniazdek oraz podtrzymanie oczekiwania na ostygnięcie w Night Auto-Off po przejściu `FINISH -> IDLE`; naprawiono bindowanie/multicast SSDP (`239.255.255.250:2021/1990`), domyślny wymiar stołu A1 Mini (`180×180×180 mm`) i wykrywanie PrusaLink/OctoPrint; odroczono dzienne przypomnienia o suszeniu w Ciszy Nocnej i naprawiono sprawdzanie prefiksu URL w `ntfy`; naprawiono rozpoznawanie `PCTG`, temperatury stołu `0°C` i pewności `0.0` w Skanerze etykiet; uszczelniono walidację URL i blokadę w `updater.py`; naprawiono przypisanie `printer_id` historii konserwacji w importerze Bambuddy i obsługę starszych schematów baz; usunięto ograniczanie temperatury stołu dla wysokotemperaturowych materiałów (`ABS`/`PC`/`PA`) do 80°C z A1 Mini, dodano normalizację `PA12-CF`/`PET-G`, poprawiono dziedziczenie `PLA+` w Creality Print, kolor `hex` i eksport Bambu Studio z `appdata_override`; zabezpieczono parser 3MF przed współrzędnymi `NaN`/`Inf` i parser Spoolman JSON przed prymitywami.
- Rdzeń API, aplikacja desktopowa Windows i Stream Deck (`backend/main.py`, `desktop_app.py`, `backend/recommendation_engine.py`, `backend/inspiration_hub.py`, `integrations/streamdeck/`): uodporniono `DELETE /api/prints/{id}` na równoległe wywołania (`BEGIN IMMEDIATE`, `404` przy braku, `409` w stanie `finalizing`, jednokrotny zwrot gramów, aktualizacja `spools.updated_at`); wykluczono wydruki `printing`/`finalizing` ze statystyk pulpitu, odpadu i analityki oraz zachowano zważony stan `spools.weight_used` w `by_spool`; dodano zapis zmian zewnętrznej szpuli w trakcie druku do `assign_log`, blokadę montażu zarchiwizowanych szpul, synchronizację slotu `(255, 0)` przy `PUT /api/printer`, transakcję `BEGIN IMMEDIATE` i blokadę aktywnej sesji w `DELETE /api/printers/{id}` oraz czyszczenie kolejki i nagrobków `deleted_cloud_spools` przy archiwizacji/przywracaniu przez `PATCH /api/spools/{id}`; naprawiono błąd `NameError` (`wintypes`) w pasku postępu na pasku zadań Windows (`WindowsTaskbarProgress.update()`); pominięto zapytania `xp_quests` przy wyłączonej grywalizacji i naprawiono fallback kategorii w `inspiration_hub`; naprawiono priorytet `active_spool`, status `online` na Cloud MQTT, stan `OFF` dla wyłączonego Strażnika AI, ponowne odrysowanie przycisku Pauzy po długim przytrzymaniu w Stream Decku oraz obsługę `refresh`/`ai_guard_update` w `/mini-hud`.
- Android natywny, mobilny WebView i interfejs PC (`MainActivity.java`, `MqttHelper.java`, `android/assets/www/index.html`, `frontend/app.js`): wyeliminowano wyścig zapisu `saveState`/`saveStateAsync` za pomocą monotonicznego licznika sekwencji, dodano fallback SAF `"wt"` i uprawnień API 26–28 oraz czyszczenie nieaktualnego `DNS_CACHE` przy błędach TLS/HTTPS; naprawiono ucieczkę znaków regex w `importNewCloudSpoolsOnMobile` i kolejkowanie operacji `spool_create`, wstrzymanie `customOps` przy błędzie paczki lub niezmapowanym ujemnym ID, dodano `spool_id` w `mobSetRefill`, zabezpieczono `saveSpoolFromEditor` przed modyfikacją wysyłanego `spool_create`, wyczyszczono `mounted_spool_id`/`slots` wszystkich drukarek i dodano nagrobki chmurowe przy usuwaniu szpuli, dodano synchronizację `pending_ops` przed `refreshQueueMobile`, blokadę `quickDeductPrintMobile` przy braku dopasowanej szpuli, stabilne odniesienie w `togglePrintFavMobile` dla filtra ulubionych oraz czyszczenie starych metryk MQTT przy starcie nowego wydruku; dodano obsługę `ai_guard_update` i przeliczanie gramów na żywo w `frontend/app.js`, poprawiono przełącznik drukarek przy 0 drukarkach i czyszczenie flag sesji przy zmianie drukarki, zachowanie filtra `#shop-color-filter` oraz rozpoznawanie statusu `"paid"` w Zamówieniach klientów.

## [8.3.23] - 2026-12-01

### Dodano
- Pobieranie dokładnych gramów z Bambu Cloud jednym kliknięciem w oknie `Popraw zużycie` (`POST /api/prints/{id}/resync-cloud` oraz `GET /api/prints/{id}`): pozwala odczytać z Bambu Cloud realny podział na sloty AMS (np. korpus PLA vs interfejs podpór PETG) dla dowolnego zapisanego wydruku (również starszego niż ostatnie 300) i automatycznie wypełnić pola korekty szpul.

### Poprawiono
- Krytyczna naprawa parsowania `.3mf` po LAN i finalizacji wydruków (`backend/printer_hub.py`, `backend/bambu_cloud.py`, `backend/gcode_analysis.py`, `backend/threemf.py`): przywrócono brakujący `import re` w `printer_hub.py`, który przerywał parsowanie `.3mf` z FTPS błędem `NameError` i blokował wydruki w stanie `status='finalizing'`; zabezpieczono finalizację `.3mf` blokiem `try/except`; objęto `'finalizing'` procedurami porządkowania otwartych sesji i zablokowano nadpisywanie zakończonych wydruków przy ponownym druku tego samego pliku; dodano znacznik `completed_at` i 10-minutowy bezpiecznik blokady w `bambu_cloud.py`; naprawiono czyszczenie wyjętych szpul z `tray_exist_bits` (koniec „szpul-duchów”), zachowanie `ams_mapping` między komendą `project_file` a startem sesji, dekodowanie AMS HT (`512..1023`), mapowanie `plan_slots_to_trays` dla tej samej szpuli / wczesnego przerwania, ignorowanie starego `s_obj` w fazie `PREPARE` oraz fallback jednofilamentowy tool-0; inicjalizacja `cloud_baseline_task_id` bierze pod uwagę wyłącznie zakończone zadania (`status 2/3`), anulowane wydruki z chmury zapisują realny czas trwania (`endTime - startTime`), a zaimportowane nieprzypisane wydruki nie odliczają się ponownie na kolejnym cyklu.
- Backend API, kopie zapasowe, sterowniki drukarek, wyceny i interfejs PC (`backend/main.py`, `backend/backup_sync.py`, `backend/burn_rate.py`, `backend/drivers/`, `backend/qr_nfc_pricing.py`, `frontend/app.js`): uszczelniono `correct-usage` (`BEGIN IMMEDIATE`, blokada w trakcie `finalizing`, odczyt `old_bd` przy pustym dzienniku, realne etykiety slotów, zachowanie oryginalnej daty wydruku i aktualizacja `filament_type`/`filament_color`); wsteczne wpisy suszenia nie nadpisują nowszej daty `last_dried_at` ani aktywnego timera suszarki, a `#dry-when` konwertuje lokalny czas do UTC ISO; poprawiono kolejność wygaszania suszarek, częściowe aktualizacje szpul i ponawianie błędów `409/429/5xx` w `/api/mobile/sync-ops`; naprawiono przywracanie kopii JSON (`printers.id`/`runtime_seconds`, jedna aktywna drukarka, zagnieżdżone `drying`, `slot_assignments`, `purge_grams` i odbudowa `spool_usage_logs`); naprawiono błąd `burn_rate` przy `settings=None`, priorytet stanów `error`/`paused`/`cancelling` i fallback `length` w OctoPrint, sumowanie list metadanych w PrusaLink, błędną etykietę „Zamontowana szpula” podczas druku z AMS, ukrywanie przyszłych warstw na osi zmian kolorów, podwójne liczenie odpadu w `renderWasteStrip`, dokładność `0.1 g` w oknie ważenia, parametry i walutę karty `/quote/sheet` oraz księgowanie kwoty netto (bez VAT) do ROI.
- Widżety Android, usługa w tle i aplikacja mobilna (`PrinterAppWidget.java`, `PrintProgressService.java`, `MainActivity.java`, `android/assets/www/index.html`): naprawiono `NullPointerException` w `PrinterAppWidget` przy pustych slotach AMS i odizolowano aktualizację każdego widżetu; dodano flagi `plateCleared` i `inForeground` w `PrintProgressService` (koniec powracającego `FINISH` po Wyczyść, fałszywych alertów studzenia po anulowaniu do `IDLE`, utraty usługi foreground w trakcie druku i wycieków stanu przy zmianie drukarki); dodano nagłówek `Authorization: Bearer` dla pobrań binarnych po LAN/VPN; dołączono `slots` każdej drukarki do `/api/mobile/bundle` i uszczelniono samodzielną synchronizację z Bambu Cloud (baseline wyłącznie z zadań zakończonych, fallback zewnętrznej szpuli przy `amsDetailMapping` z wagą 0 g, agregacja slotów, realny czas anulowanych druków, deduplikacja względem druków LAN i powiadamianie PC); poprawiono dekodowanie `tray_now` (AMS HT / External / brak filamentu `255`), mapowanie ujemnych tymczasowych ID (`-?\d+`) i `mobShopBought`, stawki `0` w `calcQuoteMobile`, deduplikację slotów i `printer_id` w `assignSlotMobile`, ważenie próbek 50 g, wywołanie `renderSpoolsInventory` w 30-sekundowym timerze suszarki, `persist(true)` przed startem MQTT oraz priorytet bezpośredniego MQTT Bambu nad `PC • BAMBU`.

## [8.3.22] - 2026-12-01

### Poprawiono
- Mapowanie slotów AMS dla wydruków wielomateriałowych / wielokolorowych z Bambu Cloud (PC i Android): poprawiono `map_cloud_ams_detail()` w `backend/bambu_cloud.py` oraz `parseCloudAmsCoords()` / `resolveCloudAmsSlot()` w aplikacji Android tak, aby realne odpowiedzi `amsDetailMapping` z Bambu Cloud (wysyłające globalny indeks slotu w polu `ams`: `0=A1, 1=A2, 2=A3, 3=A4, 4=B1, 128=AMS HT, 255=External` przy wyzerowanych domyślnych `amsId: 0, slotId: 0`) nie scalały już wszystkich filamentów (np. korpusu z PLA + interfejsu podpór z PETG) do jednego slotu AMS A1; dodano priorytet dla `targetFilamentType` nad `filamentType` oraz zachowanie nieprzypisanych slotów w `slot_breakdown` na Androidzie.
- Zachowanie odpadu płukania i wyświetlanie materiałów przy `prime_tower`: zapisywanie planowanego `purge_grams` (płukanie + wieża czyszcząca) już na starcie druku w `printer_hub._after_gcode_analysis()`, dzięki czemu wydruki kończone przez Bambu Cloud po wyłączeniu PC nie tracą wartości odpadu; wyłączenie starszego filtra jednego materiału w `slicerSettingsRows()` (PC) i `mobSlicerRows()` (Android), gdy włączona jest wieża czyszcząca (`prime_tower`), aby wydruki wielomateriałowe nigdy nie ukrywały drugiego materiału i jego temperatury.

## [8.3.21] - 2026-12-01

### Poprawiono
- Dokładność ustawień slicera (backend, PC i Android): filtrowanie `filament_profiles` i `nozzle_temps` w `gcode_analysis.settings_summary()` wyłącznie do narzędzi, które faktycznie drukowały (`>0.1 mm`), wraz z deduplikacją, dzięki czemu nieużywane sloty z Bambu Studio (np. PETG 245°C przy wydruku wyłącznie z PLA) nie zaśmiecają szczegółów wydruku; dodano też filtrowanie po `slot_breakdown` i skracanie sufiksów `@BBL ...` na warstwie widoku dla starszych zapisanych wydruków.
- Notatki z chmury i tłumaczenia EN: zmieniono automatyczne etykiety notatek w `bambu_cloud.py` na neutralne `MakerWorld:` / `Source:` / `Plate:`, ukryto nieaktualne notatki z tytułem profilu MakerWorld w szczegółach wydruku na Androidzie, gdy dostępne są realne ustawienia z `.3mf` (koniec sprzecznych liczb ścianek/wypełnienia i polskich słów w trybie EN), oraz dodano lokalizację tych etykiet w widoku bez `.3mf`.
- Układ mobilny i przejrzystość gramatury obiektów: usunięto wymuszone `white-space:nowrap` w `mobSlicerRows()` na Androidzie i zabezpieczono zawijanie tekstu, dzięki czemu długie nazwy filamentów nie wychodzą poza prawą krawędź karty; dodano etykietę `Podpory / brim / odpad • +X.X g` obok wag obiektów na PC i Androidzie, gdy łączne zużycie przekracza sumę samych obiektów o co najmniej `0.5 g`.
- Etykieta sieci na Androidzie przy VPN: dodano jawne stany `VPN Standalone` i `Offline` w `updateNetworkBadge()`, dzięki czemu telefon na 4G/5G z aktywnym VPN nie pokazuje już błędnie `Wi-Fi Standalone`.

## [8.3.20] - 2026-12-01

### Dodano
- Bezpośrednie logowanie do Bambu Cloud na Androidzie (bez PC): dodano logowanie e-mail/hasło, weryfikację 6-cyfrowym kodem z maila, wybór regionu (Global/China), status połączenia oraz przyciski `Synchronizuj Chmurę` / `Wyloguj` w Ustawieniach aplikacji, dzięki czemu wydruki i zużycie filamentu synchronizują się po 4G/5G nawet przy wyłączonym komputerze.

### Poprawiono
- Samodzielna synchronizacja wydruków z Bambu Cloud na Androidzie: inicjalizacja `baseline_task_id` korzysta najpierw z najwyższego `cloud_task_id` w historii (lub znacznika czasu wydruków LAN), więc świeżo zakończony wydruk przy wyłączonym PC nie jest już pomijany; ujednolicono parsowanie liczbowych/tekstowych kodów `status`; dodano automatyczną synchronizację z Bambu Cloud po powrocie do aplikacji (`visibilitychange`), po otwarciu zakładek Historia/Statystyki/Szpule, co 45 s oraz po `+8 s` i `+25 s` od zakończenia/przerwania wydruku po MQTT; dodano czytelny komunikat przy wygasłej sesji `HTTP 401/403`; przeniesiono import szpul z chmury po przetwarzaniu zadań z użyciem ujemnych tymczasowych ID.
- Brak dublowania zużycia przy powrocie PC: zachowywanie wydruków pobranych samodzielnie z chmury na telefonie do czasu ich importu przez PC (z automatycznym `POST /api/cloud/sync` i odświeżeniem stanu); uruchamianie `sync_cloud_tasks()` na PC przed przetworzeniem mobilnych operacji `weigh` / `spool_update` / `print_quick_deduct` w `/api/mobile/sync-ops`; zapisywanie w `bambu_cloud.py` realnego czasu zakończenia wydruku (`dt_end_iso`) w `spools.updated_at` i `last_used_at` zamiast czasu startu PC, dzięki czemu ważenie szpuli wykonane po wydruku offline jest zachowywane, a stare sprzed wydruku odrzucane.

## [8.3.19] - 2026-12-01

### Dodano
- Ściągawki Bambu Studio / OrcaSlicer (PC i Android offline): rzeczowy dwujęzyczny (PL/EN) poradnik wbudowany w zakładkę Bambu Studio na PC oraz w menu Więcej -> Ściągawki Studio na Androidzie (działa w 100% offline), obejmujący 7 tematów (Warstwy i grubości linii, Purge Volume / płukanie AMS, Co kiedy zaznaczać, Materiały, temperatury i suszenie, Tolerancje i pasowanie pod śruby/magnesy, Szybka diagnostyka błędów oraz Skróty klawiszowe) z filtrami kategorii i wyszukiwarką na żywo.

### Poprawiono
- Bezpieczeństwo, pobieranie i ochrona przed zip-bombami: uszczelniono walidację SSRF za pomocą `is_global` (blokada CGNAT/Tailscale `100.64.0.0/10`, link-local i multicast) z bezpiecznym odrzucaniem przy błędzie DNS (fail-closed); dodano walidację ID MakerWorld, Thangs i GitHub przeciwko path traversal; wprowadzono strumieniowy limit 150 MB (HTTP 413 w `/api/library/upload`) oraz strumieniowe limity bajtów wpisów ZIP w `threemf.py`, `gcode_analysis.py` i `mesh_engine.py`; usunięto trwałe keszowanie błędów NASA 3D i odizolowano błędy źródeł w `inspiration_hub.py`.
- Wielopłytowe pliki `.3mf` i analiza G-code: wyciąganie aktywnego numeru płyty `plate_N` z `sess.gcode_file` (oraz automatyczny wybór jedynej płyty z G-code w `parse_3mf_file`), dzięki czemu projekty wielopłytowe nie sumują już gramów i czasu wszystkich płyt naraz; obsługa połączonych linii `M73 L.. R..` i interpolacja rzadkich warstw w `minutes_until_layer()`; pomijanie błędnych obiektów `identify_id <= 0`; obsługa markerów `M625` i `EXCLUDE_OBJECT_START`; śledzenie długu retrakcji, aby deretrakcje nie zawyżały obliczeń ekstruzji.
- Kolejka druku, zlecenia, wyceny i eksport do slicerów: zwracanie `id` z `POST /api/queue` dla poprawnego mapowania tymczasowych ID z Androida; ujednolicenie statusu opłaconych zleceń do `"rozliczone"` w `GET`/`POST`/`PATCH /api/orders`; obsługa prefiksu języka (`pl-PL`), marży w trybie koleżeńskim i wiersza VAT w `/quote/sheet` i `qr_nfc_pricing.py`; ujednolicenie normalizacji `hide_printed`; naprawa pomijania plików 5+ w obserwatorze folderu Pobrane i zabezpieczenie `stat()` przed `OSError`; poprawki `bambu_studio.py` (`utf-8-sig`, ochrona przed uszkodzonym `conf`) i `slicer_bridge.py` (katalogi wieloplatformowe, OrcaSlicer `user/<uid>/filament` + `user_id`, zachowanie materiałów `-CF`, limit 110 znaków nazwy, przekazywanie `printer_spec` i poprawna flaga `ok`).
- Android (szpule offline, suszenie, statystyki i NFC): przełączenie offline `spool_create` na ujemne tymczasowe ID (`_nextMobTempId`), lokalne scalanie edycji/usuwania bez kolizji ze szpulami na PC oraz blokada zapisu stałego tagu NFC do czasu synchronizacji; rozszerzenie listy materiałów `#se-mat` i dynamiczne zachowywanie niestandardowych materiałów; naprawa wygasania drzemki suszenia offline, resetu statusu przy anulowaniu i dodanie 30-sekundowego odświeżania timera suszarki; poprawki `mobParseTs`, sanityzacji kolorów HEX w statystykach, kotwiczenia wykresu 14-dniowego, wykluczenia aktywnych wydruków z `okRate`, asynchronicznego dociągania z PC po skanie NFC, tary `core_weight ?? 250`, walidacji URL parowania QR oraz odczytu rekordów `RTD_TEXT` w `MainActivity.java`.

## [8.3.18] - 2026-12-01

### Poprawiono
- Rozliczanie filamentu i wyścigi LAN/Chmura: oznaczanie aktywnego wydruku jako `finalizing` przed pobraniem FTPS, aby synchronizacja chmury Bambu odraczała zapis zamiast podwójnie odliczać lub nadpisywać LAN Skip Object i podział AMS Backup; zapisanie początkowego slotu w `sess.tray_log`, aby przełączenie na zapasową szpulę w AMS dzieliło gramy na obie szpule; przetwarzanie `s_obj` po utworzeniu sesji i czyszczenie pominiętych obiektów dopiero po zapisie w bazie; pozostawienie `grams_deducted = 0` przy przerwanych wydrukach 0 g lub bez przypisanych szpul; blokada `quick-deduct` dla trwających wydruków (HTTP 409); zachowanie `grams_deducted`, `cloud_task_id`, `slot_breakdown_json` i usuniętych rekordów chmury przy przywracaniu kopii JSON.
- Aplikacja Android (sterowanie przez PC i tryb samodzielny): poprawione ścieżki API dla Smart Plug (`/api/smart-plug/power`), Pauza/Wznów (`/api/printer/action`) i ustawień AI Guard (`PATCH /api/settings`); brak oznaczania PC jako offline przy błędach HTTP 4xx; inicjalizacja `baseline_task_id` i blokada współbieżności w `syncBambuCloudNow` (wraz z dopasowaniem `deviceId` wielu drukarek, filtrowaniem `deleted_cloud_task_ids` i obsługą `amsId=255`); czyszczenie starego `active_print_filament` przy nowym wydruku MQTT; wysyłka `pending_ops` przed przełączeniem drukarki i ponownym połączeniem; zapisywanie `preferred_slicer`, statusu `bought` na liście zakupów, `id`/`status` zleceń i dopasowania `is_refill`; usunięty wyciek kamery QR i poprawione skanowanie QR szpuli HTTP; poprawki w `PrintProgressService.java` (ochrona usługi w tle przy `lockBarSuppressed`, backoff MQTT, wybudzanie przy `PAUSE`, reset alertu studzenia po `FAILED`) oraz odświeżanie widgetów na Android 12+ (`PendingIntent.getForegroundService`, wyrównanie slotów AMS, znacznik czasu telemetrii).
- Aktualizator (PC i Android): ignorowanie nieaktualnego `build_info.json` z innej wersji, porównywanie SHA i 30-minutowy bufor publikacji CI, poprawione parsowanie `Build SHA` w `extractAlphaSha`, odblokowanie przycisku pobierania po anulowaniu zgody instalacji na Androidzie, brak przedwczesnego zatrzymania paska postępu na PC po 600 ms, ukrywanie banera przy błędzie/wyłączonym auto-sprawdzaniu, poprawiona etykieta Alpha przy powrocie na Stable oraz weryfikacja kanału/SHA w `desktop_app.py`.
- Stabilność backendu, bezpieczeństwo Smart Plug i sterowniki: przeniesienie `PRAGMA journal_mode = WAL` do `init_db()` z `busy_timeout` jako pierwszym i zamykaniem połączenia przy błędzie; oczekiwanie na anulowane zadania tła i procesy `ffmpeg` przy zamykaniu; zabezpieczenie `_connection_supervisor` i callbacków MQTT; wymóg odczytu `nozzle_temp > 5°C` przed automatycznym wyłączeniem gniazdka i rozbrajanie dopiero po udanym wyłączeniu; atomowe `shopping-list/to-stock`; serializacja `/api/mobile/sync-ops`; blokada przekierowania lokalnego tokenu `/pair`; priorytet aktywnego slotu AMS na pasku statusu; poprawki OctoPrint (`finishing`, suma wielu ekstruderów) i zachowanie ścieżek reverse-proxy w adresach sterowników.
- Frontend PC, aplikacja desktopowa i Stream Deck: obsługa 3/6/8-znakowego HEX RGBA w edytorze szpul, tokenizowane wyszukiwanie wizualnego katalogu i resetowanie pól modali, synchronizacja `state.dashboard.printer` przez WebSocket z odświeżaniem po ponownym połączeniu, zachowanie zarchiwizowanych szpul w korekcie zużycia, bezpieczne kopiowanie do schowka w LAN HTTP, mnożenie `print_seconds` przez liczbę sztuk w wycenie, ograniczenie szerokości paska zużycia serwisu do 100%, 64-bitowe `FindWindowW` i aktualizacja temperatury studzenia na ikonie traya w `desktop_app.py` oraz poprawki Stream Deck (pierścień przytrzymania pauzy, debounce `dialDown`/`dialPress`, nagłówek `Host` bez domyślnych portów i zamykanie po rozłączeniu hosta).

## [8.3.17] - 2026-12-01

### Dodano
- Wizualny wybór kolorów (PC i Android): zastąpiono tekstowe listy rozwijane w katalogu listy zakupów i edytorze szpul przewijanymi siatkami kafelków z widocznymi próbkami kolorów, kontrastowymi obwódkami dla ciemnych/białych barw, paskiem podglądu (`nazwa + #HEX`), filtrowaniem i priorytetem `PLA Basic` / `PLA Matte` / `PETG` na górze.
- Tryb samodzielny Androida bez PC: bezpośrednie sterowanie LED komory oraz Pauza/Wznów po MQTT Bambu (i LAN dla Moonrakera), bezpośrednie sterowanie i lokalny Auto-Off po ostygnięciu dla gniazdek Shelly (Gen1/Gen2) i Tasmota po Wi-Fi, offline `Kupione -> Dodaj do magazynu` z idempotentną synchronizacją `spool_create` oraz wbudowany katalog 59 kolorów w `seed_bundle.json`.
- Obsługa Skip Object na żywo: trwałe zapisywanie `skipped_objects` w SQLite między restartami PC, korekta prognozy `estimated_total_g` / `spool_after_g` / `to_use_g` w trakcie druku bez podwójnego skalowania `used_so_far_g` oraz wskaźnik pominiętych obiektów na Dashboardzie PC i Androida (także bezpośrednio z MQTT `s_obj` bez PC).

### Poprawiono
- Synchronizacja listy zakupów PC <-> Android: usunięto 20-sekundowe opóźnienie odświeżania na PC przy zdarzeniach WebSocket `refresh`, dodano wysyłkę kolejki offline przed pobraniem w `mobShopRefresh`, ochronę oczekujących zmian listy zakupów i ustawień w `mergeBundleIntoStore`, scalanie powtarzanych `shop_patch` i `settings_patch`, przycisk ręcznego Sync oraz odświeżanie przy powrocie do aplikacji i co 35 s w LAN/Tailscale.
- Synchronizacja offline i rozliczanie z chmury na Androidzie: usunięto wracanie usuniętych offline pozycji kolejki druku i zleceń klientów, dodano natychmiastowe przyjmowanie ID z serwera online, aktualizację `baseline_task_id` dla anulowanych wydruków z chmury, wyliczanie `cost_pln` z realnych cen poszczególnych szpul oraz wyzwalanie `/api/cloud/sync` na PC po wykryciu nowego wydruku.
- Backend, Android Java, Desktop i Stream Deck: przywracanie `shopping_list` przy imporcie kopii JSON, blokady `_backup_locks` per pętla zdarzeń w `backup_sync`, uwzględnienie `pace_factor()` w `/api/printer/layer-eta`, respektowanie progu `low_spool_threshold_g` w `burn_rate`, poprawiony komunikat PL w AI Guard, poprawka 4-bajtowego `readVarLen` w `MqttHelper.java`, atomowe pobieranie APK przez `.tmp`, cache ikony traya w `desktop_app.py` oraz poprawki stanu `IDLE` i pauzy na Stream Decku.

## [8.3.16] - 2026-12-01

### Dodano
- Android: dedykowana zakładka `AI / Kam.` (`#p-ai`) z podglądem kamery drukarki na żywo (przez serwer PC lub bezpośrednio z kamery LAN), ręcznym odświeżaniem, auto-odświeżaniem co 5 s, przełącznikiem LED komory, skrótem do Bambu Handy, sterowaniem AI Spaghetti Guard (skanowanie, włączanie/wyłączanie, auto-pauza, ostatnie inspekcje), Smart Plug Auto-Off i skrótem do skanera etykiet AI.

### Poprawiono
- Aktualizator Androida: usunięto fałszywy baner „Dostępna aktualizacja” po zainstalowaniu nowej wersji — aplikacja porównuje teraz wyłącznie własną wersję, hash kompilacji i kanał wydania zamiast przejmować flagę z PC.
- Powiadomienia i sieć Androida: przycisk odrzucenia na ekranie blokady pozostaje aktywny do kolejnego wydruku, usunięto fałszywe powiadomienie `Ready • 0.0°C` po starcie systemu, naprawiono nieskończoną pętlę przy urwanym EOF w odpowiedziach chunked HTTPS (`MqttHelper.java`), przesunięto publikację gniazda MQTT po zakończeniu `CONNECT`/`CONNACK` i ujednolicono obsługę regionu `"china"`/`"cn"`.
- Telemetria i synchronizacja offline Androida: polling LAN innych producentów nie nadpisuje już żywej telemetrii Bambu MQTT, znormalizowano nazwy materiałów ze skanera etykiet AI, dodano reset pola wyboru zdjęcia QR i zabezpieczono kolejkę operacji offline w `pullBundleFromPc`.
- Bezpieczeństwo i kopie zapasowe: wymagana autoryzacja localhost/Bearer dla `/api/backup/download`, maskowanie sekretów w `/api/backup/export-json` dla niesparowanych klientów LAN, sprzątanie plików tymczasowych po pobraniu, naprawa błędu importu JSON przy wielu drukarkach nie-Bambu oraz zachowanie pól `is_refill`/UUID/kalibracji przy przywracaniu z JSON.
- Rozliczanie, sterowniki i integracje: aktualizacja metryk aktywnej sesji przed oznaczeniem wydruku jako zakończonego, obsługa `ams_mapping` dla wydruków jednokolorowych i późno finalizowanych, naprawa „Wyczyść stół” w sterownikach REST, czyszczenie nieaktualnego `job_settings` przy końcu druku/zmianie drukarki, walidacja `mounted_spool_id` przy dodawaniu drukarki, poprawne granice nazw materiałów w `filament_math`, sumowanie wag z wielu ekstruderów w PrusaLink, zachowanie `anomaly_score` z Gemini oraz poprawne raportowanie błędów AI Guard na Stream Decku.

## [8.3.15] - 2026-12-01

### Zmieniono
- Górny pasek PC: przeniesiono rzadsze narzędzia (Wycena, Paruj telefon, Mini HUD, Lektor TTS) do jednego menu Narzędzia, zostawiając wybór drukarki, status, synchronizację, język i powiadomienia bezpośrednio pod ręką.
- Widok szpul (PC i Android): rozdzielono Magazyn szpul i Listę zakupów na osobne podzakładki z licznikiem pozycji; na PC przeniesiono narzędzia pomocnicze do menu Narzędzia, a drugorzędne akcje na kartach szpul do menu `⋯`, pozostawiając Zważ i Edytuj bezpośrednio widoczne.
- Nawigacja i układ: zwinięto wiele alertów suszenia na PC w jeden rozwijany pasek, dodano zwijane filtry wyszukiwania w Odkrywaj, dodano pasek kategorii w Ustawieniach, zmniejszono nagłówek i pływający przycisk na Androidzie oraz zmieniono kafelki KPI w Statystykach Androida na układ 2-kolumnowy.

### Poprawiono
- Lista zakupów offline na Androidzie: edycja lub usuwanie pozycji dodanych offline aktualizuje lub anuluje zakolejkowaną operację, dzięki czemu usunięte pozycje nie wracają po połączeniu z PC.
- Bezpośredni polling LAN na Androidzie: dodano fallback `display_status.progress` i wyliczanie ETA z czasu trwania dla Moonraker oraz odczyt `live.job` i zerowanie ETA w spoczynku dla PrusaLink.
- Tłumaczenia i interfejs: dodano 5 brakujących kluczy EN na Androidzie, naprawiono przełączanie PL->EN na karcie listy zakupów na PC oraz usunięto mignięcie pustej karty przed załadowaniem katalogu.
- Zamykanie aplikacji Windows Desktop: `quit_app()` czeka na zakończenie wątku uvicorn, aby FastAPI `lifespan` czysto zamknął MQTT i wykonał checkpoint SQLite WAL przed wyjściem.

## [8.3.14] - 2026-12-01

### Dodano
- Korekta czasów zmian kolorów i ETA na podstawie rzeczywistego tempa wydruku względem estymacji slicera na PC, Androidzie i ekranie blokady.
- Zakładka statystyk offline na Androidzie (`Historia -> Statystyki`) dla okresów 7/30/90/365 dni i od początku: skuteczność druków, koszty filamentu i energii, odpady, najpopularniejsze kolory/materiały, serie dni i prognoza zapasu.
- Lista zakupów filamentu na PC i Androidzie z podpowiedziami kończących się szpul, wyborem z katalogu, przełącznikiem Refill / ze szpulą, ilościami, linkami do sklepów, kopiowaniem/udostępnianiem tekstu oraz dodawaniem kupionych szpul do magazynu.
- Katalog Bambu Lab PETG Basic (12 kolorów) dodawany automatycznie dla nowych i istniejących instalacji.
- Znacznik Refill per szpula na PC i Androidzie.
- Różnicowa korekta zużycia filamentu w historii wydruków z synchronizacją nowych wag do Bambu Cloud.
- Szybka edycja pozostałej wagi netto bez wagi kuchennej na PC i Androidzie.

### Usunięto
- Powielane opisy kodów błędów HMS (dostępne bezpośrednio w Bambu Handy).

## [8.3.13] - 2026-11-30

### Zmieniono
- Rozdzielono eksport presetów do Bambu Studio od synchronizacji wag z Bambu Cloud — wyłączenie eksportu presetów nie zatrzymuje już aktualizacji wag w chmurze.
- Dopasowano linki pomocy Wiki do skonfigurowanej rodziny drukarki (A1 mini, A1, P1, H2, X1).

## [8.3.12] - 2026-11-30

### Dodano
- Oś czasu zmian kolorów na PC i Androidzie z odliczaniem do kolejnej zmiany, docelowym slotem, nazwą szpuli, paskiem postępu i listą pozostałych zmian.
- Pełne ustawienia slicera (profil, wysokość warstwy, ścianki, wypełnienie, podpory, brim, wieża czyszcząca, płyta, dysza, temperatury, profile filamentów, podział odpadów, wagi obiektów) na PC i Androidzie.
- Rozszerzona telemetria drukarki: zamontowana dysza z ostrzeżeniem o niezgodności, postęp pobierania pliku, prędkość `%`, ostrzeżenie o braku karty SD, status timelapse i kamery AI, powiadomienie o nowym firmware, link do MakerWorld oraz współczynnik `K` (pressure advance) per slot.
- Stały klucz podpisujący Androida i aktualizator APK wewnątrz aplikacji z weryfikacją podpisu.
- Stały pasek wyszukiwania modeli na górze zakładki Modele na Androidzie.

## [8.3.11] - 2026-11-30

### Dodano
- Rozliczanie filamentu na podstawie G-code: odliczanie per warstwa dla anulowanych/nieudanych wydruków i pominiętych obiektów, podział przy zapasowej szpuli AMS i zmianie szpuli w trakcie druku, śledzenie odpadów z czyszczenia/wieży oraz dopasowanie kodów filamentu (`Matte` vs `Basic`).
- Oś zmian kolorów oraz kalkulator „Kiedy zacznie się warstwa N?” na Dashboardzie.
- Usługa Czuwania w tle na Androidzie utrzymująca pasek postępu i powiadomienia o zakończeniu druku przy zamkniętej aplikacji oraz po restarcie telefonu lub aktualizacji.
- Data ostatniego suszenia widoczna na slotach AMS i kartach szpul.

## [8.3.10] - 2026-11-30

### Dodano
- Odliczanie do kolejnej zmiany koloru na podstawie znaczników czasu z G-code na PC i Androidzie.

### Poprawiono
- Restart aplikacji podczas grzania lub poziomowania nie przejmuje już 100% postępu z poprzedniego wydruku.

## [8.3.9] - 2026-11-30

### Dodano
- Automatyczny test budowania APK w CI dla każdego Pull Requesta.

### Poprawiono
- Mapowanie slotów AMS przy druku wielokolorowym korzysta z mapowania raportowanego przez drukarkę (z fallbackiem materiał/kolor), dzięki czemu gramy są odejmowane z właściwych szpul.
- Powiadomienia o drukowaniu i chłodzeniu stołu na Androidzie wygasają automatycznie po wyłączeniu lub rozłączeniu drukarki.

## [8.3.8] - 2026-11-30

### Poprawiono
- Aktualizator Windows w aplikacji zamyka wyłącznie proces SpoolPilot (bez przerywania własnego instalatora) i automatycznie uruchamia aplikację ponownie po cichej instalacji.

## [8.3.7] - 2026-11-30

### Poprawiono
- Usunięto podwójne otwieranie plików `.3mf` z MakerWorld w Bambu Studio i utrzymano wyszukiwarkę modeli na górze zakładki Modele.
- Zablokowano ponowny import usuniętych wydruków z chmury, usunięcie aktywnej drukarki lub trwającego wydruku, fałszywe zakończenia na 100% przy wczesnym anulowaniu oraz dodano czyszczenie osieroconych zdjęć wydruków i AI Guard.
- Naprawiono fałszywe nieudane wydruki na PrusaLink, ciągłość po pauzie/wznowieniu na OctoPrint i wykrywanie stanu startowego na Moonraker.
- Ograniczono czyszczenie portu `8090` przy starcie w Windows wyłącznie do procesów SpoolPilot/BambuSpool.

## [8.3.6] - 2026-11-29

### Dodano
- Wyszukiwarka szpul (`/`), szybkie filtry (Mało, W AMS, Do suszenia, Archiwum), sortowanie, cofanie archiwizacji, klonowanie szpuli („Kup ponownie”), ostrzeżenie o niewystarczającej ilości filamentu oraz postęp druku w tytule karty przeglądarki.
- Proporcjonalne rozliczanie taryfy dziennej i nocnej energii elektrycznej.

### Poprawiono
- Odczyty mocy Tuya DPS 19 w nowszych gniazdkach.
- Kolejkowanie kopii zapasowych i blokada przywracania w trakcie druku, statystyki w lokalnej strefie czasowej, ochrona przed formułami CSV, weryfikacja certyfikatu TLS Bambu Cloud na Androidzie i walidacja zakresów wyników skanera etykiet AI.

## [8.3.5] - 2026-11-29

### Poprawiono
- Bezpieczeństwo: ograniczenie auto-updatera do wydań tego repozytorium z weryfikacją SHA-256, zawężenie CORS i utrzymanie sekretów parowania wyłącznie lokalnie.
- Księgowanie filamentu: rozliczanie wydruków zakończonych offline, brak zgadywania nieprzypisanych slotów AMS, eliminacja podwójnych odliczeń LAN+Cloud, poprawne zliczanie ponownych wydruków oraz przyciski szybkiego odliczania (25/50/75/100%/własne) w Historii.

## [8.3.0 - 8.3.4] - 2026-11-28 do 2026-11-29

### Dodano
- Timer suszarki, profile kalibracji per szpula, analityka odpadów i przełącznik kanału aktualizacji Stable/Alpha (`8.3.0`).
- Wykres wilgotności AMS, pasek szpuli przed/teraz/po oraz godzina końca druku na PC, Mini-HUD i Androidzie (`8.3.1` - `8.3.4`).
- Zestaw testów regresyjnych i skrypt audytu przeglądarkowego.

### Poprawiono
- Poprawki stabilności, walidacji API i zgodności między platformami w backendzie, frontendzie i Androidzie.

## [8.2.0] - 2026-11-28

### Dodano
- Asynchroniczna obsługa sieci, opóźniony zapis stanu, leniwe renderowanie zakładek, paginacja po 25 pozycji, 5-ikonowa dolna nawigacja i pływający przycisk kamery na Androidzie.
- Wieloźródłowa synchronizacja szpul, auto-updater GitHub, skaner etykiet AI (Gemini), kontrola `.3mf` przed drukiem, importer Spoolman i 4 widżety ekranu głównego Androida.

## [8.1.0 - 8.1.1] - 2026-11-28

### Dodano
- Obsługa drukarek wielu producentów (Bambu Lab, Klipper/Moonraker, PrusaLink, OctoPrint) z automatycznym wykrywaniem w sieci LAN i ponad 43 profilami drukarek.
- Wtyczka Elgato Stream Deck SDK v2 (`com.spoolpilot.sdPlugin`) z 6 akcjami na żywo.
- Parowanie telefonu kodem QR, ujednolicony port `8090` oraz import/eksport kopii `.db`/`.zip`/`.json`.
