# Jak sprawdzić SpoolPilot 20

[English](TESTING.md) · [Strona główna](../README_PL.md) · [Podręcznik](DOKUMENTACJA_PL.md) · [Porównanie](COMPARISON_PL.md) · [GitHub Actions](https://github.com/jakubwichnera87-byte/SpoolPilot/actions)

## Wersja stabilna 20.0.8

Zsynchronizuj w trakcie pracy, odłącz PC, podaj zakończone zadanie w symulatorze chmury. Po dwóch odświeżeniach i ponownym uruchomieniu sprawdź jeden wpis, jedną zmianę stanu szpuli i brak odpisu przy konflikcie materiałów.

`ui/src/standalone/__tests__/cloudSync.test.ts`

## Wersja stabilna 20.0.7

Po odczytaniu 3MF wyłącz serwer, usuń plik z symulatora i uruchom serwer z tą samą bazą. Sprawdź pojedyncze odliczenie przy FINISH. Samo IDLE bez dowodu ukończenia wymaga potwierdzenia. Sprawdź ponowne zatwierdzenie, ważenie i zapis bez zmiany zapasu.

`tests/test_offline_print_recovery.py`

## Wersja stabilna 20.0.6

Zasymuluj odmowę logowania, utratę sieci, brak pliku i inną liczbę warstw. Po nadejściu właściwego 3MF sprawdź plan i brak odliczenia przed zakończeniem. Sprawdź też odrzucenie niezgodnego materiału, obsługę dwóch identyfikatorów oraz ograniczenia lokalnego MCP.

`tests/test_desktop_helpers.py` · `tests/test_live_resume.py`

## Wersja stabilna 20.0.5

Uruchom aplikację ponownie podczas wydruku z jednej szpuli bez FTPS. Sprawdź, czy wraca to samo zadanie, plan z Cloud aktualizuje pulpit, a powtórny raport o zakończeniu daje tylko jedno odliczenie. Powtórz bez planu i sprawdź, czy sam czas nie daje prognozy masy.

`tests/test_live_resume.py` · `tests/test_golden_fixtures_parity.py`

## Wersja stabilna 20.0.4

- Przy rozliczaniu wydruku SpoolPilot sprawdza materiał. Gdy projekt zgłasza PETG, a w slocie jest przypisane PLA, zużycie pozostaje do sprawdzenia. W historii widać ostrzeżenie o sprzecznych materiałach. Wcześniejsze wpisy i ważenia pozostają bez automatycznych korekt.
- Przy późnej synchronizacji z Bambu Cloud program sprawdza czas przypisania szpuli. Po zamianie dwóch szpul oblicza zmianę zużycia osobno dla każdej z nich i uwzględnia późniejsze ważenia.
- Android Stable wykrywa zainstalowaną obok aplikację TEST i pokazuje w ustawieniach instrukcję przejścia oraz wybór kopii w trybie samodzielnym.

[GitHub Actions](https://github.com/jakubwichnera87-byte/SpoolPilot/actions)

## Wersja stabilna 20.0.3

[Wydanie i pełne wyniki](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/v20.0.3) · [Testy aplikacji](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/runs/49926967120) · [Windows i emulator Androida](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/runs/49926874804) · [Budowanie paczek](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/runs/49926969748)

W 360 próbach z profilami A1, A1 mini i P1S mierzyliśmy czas do pojawienia się nowej temperatury na pulpicie. Serwer z paczki Raspberry Pi, przeglądarka i symulator drukarki działały na jednym komputerze. Poniżej podajemy czas, w którym zmieściło się 95% pomiarów dla każdego scenariusza.

| Po zapisaniu profilu | Po zerwaniu połączenia | Po dwóch odpowiedziach bez temperatury |
| --- | --- | --- |
| 176 ms | 338 ms | 1796 ms |

Po publikacji sprawdziliśmy sumy SHA-256 pobranych paczek. Na podstawie publicznych danych wydania przetestowaliśmy kod aktualizatora Windows oraz interfejs wyodrębniony z pliku APK na Androida. Oba wykryły aktualizację z 9.5.8 i rozpoznały 20.0.3 jako wersję aktualną.

Cztery grupy testów i jedna symulacja A1 mini nie powiodły się, gdy zabrakło wolnych wątków. Po ograniczeniu liczby sesji przeglądarki każda grupa przeszła dwie powtórki, a symulacja zakończyła się poprawnie. Przyczyny poszczególnych błędów pozostają niepewne. Dwie przerwane symulacje wykluczyliśmy. Czasy połączeń z fizyczną drukarką wymagają osobnego pomiaru.

## Wcześniejsze próby serii 20.0

Poniższe wyniki pochodzą z kompilacji rozwojowych z serii 20.0. Dotyczą środowiska testowego. Na rzeczywistym sprzęcie znaczenie mają m.in. sieć, wersja oprogramowania drukarki, uprawnienia i ograniczenia pracy w tle.

| Próba | Wynik i zakres |
| --- | --- |
| [Windows i Android](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/runs/49875892104) | Pulpit pokazał 34% postępu z symulatora po 359 ms w Windows WebView2 i 1271 ms w emulatorze Androida API 34. Po zerwaniu połączenia kolejna wartość pojawiła się odpowiednio po 484 i 1009 ms. To pojedyncze pomiary. |
| Odzyskiwanie połączenia LAN | Profile A1, A1 Mini i P1S. Opóźnione raporty, potwierdzenia MQTT, przerwa w sieci, wznowienie, restart serwera i powtarzane komunikaty o zakończeniu. Sprawdzamy, czy w historii jest jeden wydruk i czy stan obu szpul się zgadza. |
| Aktualizacja bazy | Bazy utworzone przez 9.5.8 i TEST 10.0.5. W każdej 800 aktywnych i 200 archiwalnych szpul oraz 2000 wydruków. Po dwóch uruchomieniach zachowały się wpisy, przypisanie szpuli, ceny zerowe i znaki narodowe. SQLite potwierdził spójność. |
| Kopie i utrata połączenia | [Próby przywracania](../tests/test_restore_preview.py) sprawdzają utratę sieci, przełączenie na inną drukarkę, restart serwera i zapis końcowego zużycia. Podgląd pozostaje dostępny. Zmiana bazy jest zablokowana do zakończenia rozliczeń. |
| Wymiana szpuli podczas druku | [Próba z symulatorem](../tests/test_active_feed.py) obejmuje wymianę szpuli w nieaktywnym gnieździe, restart serwera i ponowne wysłanie tej samej zmiany z telefonu. Sprawdzamy zużycie każdej z trzech szpul, sumę i liczbę wpisów w historii. |
| Ważenie i późna synchronizacja | [Test dwóch szpul](../tests/test_weighed_history.py) korzysta z tych samych [danych](../tests/fixtures/cloud_tasks_grams.json) co test Androida. Sprawdza różne strefy czasowe, korektę po ważeniu i odtworzenie kopii z komputera lub telefonu. |
| Etykiety | Zapisaliśmy w PDF 100 etykiet na arkuszach A4 i 100 na rolce. Odczytaliśmy obrazy w rozdzielczości 150, 203 i 300 dpi. Zgadzało się 600 z 600 kodów. Na papierze znaczenie mają też skala wydruku, kontrast i ostrość. |
| G-code | 172 przypadki podglądu dla dziewięciu profili i dwóch języków na wygenerowanych plikach. Przed drukowaniem obejrzyj zmieniony plik w programie do cięcia. |
| Serwer | Sprawdziliśmy pakiet serwera w emulacji ARM64 oraz współpracę z lokalnymi klientami testowymi. Nośnik danych, Wi-Fi i skutki utraty zasilania wymagają osobnej próby na fizycznym Raspberry Pi. |

Testy korzystają z przykładowych zadań i lokalnego symulatora drukarki. Logowanie do prawdziwego konta Bambu Cloud, reakcja konkretnej drukarki, przełączenie AMS, wydruk i pomiar na wadze wymagają odpowiedniego konta i sprzętu.

## Powtarzanie testów oprogramowania

Przygotuj świeżą kopię repozytorium z Gita w systemie Linux, Python 3.12, Node.js 22, npm, Javę 21 i miejsce na Chromium. Wykonaj polecenia w głównym katalogu projektu. Instalacja zależności przeglądarki może wymagać uprawnień administratora. Użyj profilu testowego bez prywatnych danych drukarki i programu do cięcia.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-pi.txt pytest pytest-asyncio playwright
python -m playwright install --with-deps chromium
(cd ui && npm ci && npm run typecheck && npm run lint && npm test && npm run build:all)
python -m pytest tests/ -q
python scripts/check_api_coverage.py
```

[Kontrola HTTP](../scripts/check_api_coverage.py) ponownie uruchamia pytest w tymczasowej kopii plików śledzonych przez Git oraz kompilacji na PC. Nowe pliki testowe dodaj wcześniej do indeksu. Rejestrujemy tylko metodę, szablon ścieżki i kod odpowiedzi. Każda udokumentowana operacja HTTP w `/api/` musi co najmniej raz zwrócić kod 2xx. Dowolny zaobserwowany błąd 5xx powoduje niepowodzenie kontroli. W wydaniu 20.0 sprawdziliśmy 181 takich operacji. Połączenia WebSocket, funkcje systemowe i poprawność treści odpowiedzi sprawdzamy osobnymi testami.

### Powtórzenie wybranych scenariuszy

```bash
python -m pytest -q tests/test_link_v106.py tests/test_diagnostics20.py tests/test_lan_only_emulator_e2e.py
python -m pytest -q tests/test_spool_split.py tests/test_golden_fixtures_parity.py tests/test_history_range.py
python -m pytest -q tests/test_offline_sync_replay.py tests/test_restore_ui.py tests/test_android_sync_center.py
python -m pytest -q tests/test_labels20.py tests/test_stock_v106.py tests/test_weigh_series.py
```

Do sprawdzenia aplikacji komputerowej zainstaluj [zależności wersji komputerowej](../requirements.txt) i uruchom `python desktop_app.py --smoke-test` z pustym katalogiem danych. Po skonfigurowaniu Android SDK i narzędzi kompilacji użyj `python scripts/build_apk_linux.py --output /tmp/spoolpilot-test.apk`. Tak powstaje lokalny pakiet testowy. Zachowaj instalację stabilną i jej dane. [Testy systemowe](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/workflows/e2e-native.yml) sterują programem Windows i WebView Androida z debugowaniem włączonym na potrzeby CI. [Procedura wydania](https://github.com/jakubwichnera87-byte/SpoolPilot/actions/workflows/stable-release.yml) osobno sprawdza produkcyjny APK i jego certyfikat podpisu.

## Lista kontroli na sprzęcie

1. **Przed połączeniem** · Poczekaj na zakończenie wydruku i wykonaj kopię danych. Zanotuj model, firmware, konfigurację AMS, platformę i warunki sieciowe. Wybierz jedną instalację do rozliczenia wydruku.
2. **Pierwszy raport** · Zapisz profil. Zmierz czas do pierwszego świeżego odczytu, np. zmiany temperatury stołu. Porównaj z wyświetlaczem drukarki. Z pięciu uruchomień podaj medianę, maksimum i liczbę nieudanych połączeń. Samo potwierdzenie logowania nie wystarcza.
3. **Powrót sieci** · Na bezczynnej drukarce odłącz od sieci tylko urządzenie monitorujące. Sprawdź, czy rośnie wiek ostatniego odczytu i czy po powrocie sieci pojawiają się nowe dane. Powtórz po wybudzeniu telefonu.
4. **Magazyn** · Zważ szpulę i zapisz tarę. Wydrukuj pojedynczą etykietę w skali 100%, zeskanuj ją i sprawdź szpulę oraz półkę. Wybierz gramy, następnie metry i sprawdź, czy obliczenie zachowuje rezerwę.
5. **Rozliczenie** · Przy nadzorowanym wydruku zanotuj zmiany szpul i gniazd. Porównaj zapis z pomiarem masy. Sprawdź wpływ płukania i rozruchu. Uruchom program ponownie i sprawdź, czy nie naliczył drugi raz tego samego wydruku.
6. **Próba odtworzenia** · Przywróć kopię wyłącznie w oddzielnej instalacji testowej. Porównaj aktywne i archiwalne szpule, przypisania, ostatni wydruk i historię serwisu. Zachowaj oryginał do czasu potwierdzenia zgodności.

W zgłoszeniu opisz oczekiwany i faktyczny wynik. Wcześniej usuń kody parowania, numery seryjne i prywatne dane. Zobacz [zasady bezpieczeństwa](../SECURITY.md#pl).
