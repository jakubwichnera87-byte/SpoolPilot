# SpoolPilot 10.0.5 TEST

Windows, Android i Raspberry Pi korzystają z jednego interfejsu do obsługi szpul i historii druku. To gałąź testowa. Przed przejściem na inną wersję zrób kopię bazy i zapisz ją również poza urządzeniem.

## Nowości w tej wersji

Aplikacja szybciej wznawia połączenie i ponawia prośbę o stan, jeśli zaginie pierwszy raport. W magazynie możesz oznaczyć półki, ważyć szpule po kolei, zmieniać tarę i przyjmować częściowe dostawy. W historii znajdziesz ulubione, notatki, filtry po dacie i drukarce oraz eksport CSV. W centrum synchronizacji sprawdzisz zmiany oczekujące na potwierdzenie serwera.

## Pobieranie i instalacja

1. Wejdź w [Releases](https://github.com/jakubwichnera87-byte/SpoolPilot/releases). Odszukaj wydanie **TEST** z etykietą **Pre-release**. Strona „Latest” może wskazywać inną wersję. Numer po nazwie wydania to skrót identyfikatora wersji kodu. W widoku repozytorium kliknij nazwę gałęzi i wybierz [test](https://github.com/jakubwichnera87-byte/SpoolPilot/tree/test), aby zobaczyć zmiany.
2. Rozwiń **Assets** i pobierz plik dla urządzenia, raport i sumy kontrolne z tego samego wydania. Na Windows możesz sprawdzić plik w PowerShell poleceniem `Get-FileHash .\SpoolPilot-Windows-x64-test.zip -Algorithm SHA256`. Porównaj wynik z `SHA256SUMS.txt`.
3. **Windows x64** — rozpakuj cały ZIP w osobnym katalogu z prawem zapisu, uruchom `Start-SpoolPilot-test.cmd`. Potrzebne są WebView2 i .NET Framework 4.8. Awaryjnie po zamknięciu programu uruchom `Start-Web.cmd` i otwórz `http://127.0.0.1:8091`. Ten drugi tryb obsługuje wyłącznie lokalny komputer. Dane są w podkatalogu `data`.
4. **Android** — pobierz `SpoolPilot-test.apk`. Nazwa pakietu to `app.bambuspool.test`. Jeśli instalator odrzuca podpis, zapisz kopię z poprzedniej aplikacji TEST, sprawdź plik kopii i dopiero wtedy odinstaluj poprzednie TEST. Zostaw aplikację produkcyjną. Odinstalowanie usuwa lokalne dane.
5. **Raspberry Pi** — użyj `SpoolPilot-Raspberry-Pi-test.tar.gz` oraz [instrukcji instalacji i parowania](docs/RASPBERRY_PI_3B.md). Archiwum zawiera serwer i zbudowany interfejs. Serwer przechowuje wspólny magazyn, nawet gdy komputer jest wyłączony.

W gałęzi testowej aktualizuj program ręcznie z kolejnych wydań TEST. Przed migracją wyłącz drugą kopię programu rozliczającą te same wydruki. Przywracaj dane w Ustawieniach po zakończeniu drukowania. Import może zastąpić istniejące rekordy.

## Przenoszenie danych do TEST 10.0.5

1. Poczekaj na zakończenie druku. Zsynchronizuj oczekujące zmiany z telefonu, a następnie wybierz **Ustawienia → Eksportuj kopię JSON**. Sprawdź zapisany plik poza aplikacją. Kopia jest nieszyfrowana i może zawierać dane logowania oraz kody drukarek. Przechowuj ją prywatnie.
2. Zaktualizuj najpierw wspólny serwer. Zachowaj poprzedni katalog z danymi. Każdy APK TEST ma nowy klucz podpisu, więc przed usunięciem poprzedniej aplikacji TEST upewnij się, że masz kopię poza telefonem.
3. Jeśli na serwerze są już aktualne dane, wystarczy ponownie sparować telefon i pobrać dane. Kolejny import mógłby nadpisać nowsze wpisy.
4. Gdy potrzebujesz przywrócić kopię, w **Ustawieniach** wybierz **Importuj kopię JSON**. Dla wspólnej bazy wybierz **Sprawdź na serwerze**. Plik trafi na Twój serwer, gdzie próbny import wykona się w tymczasowej bazie. Aby przywrócić kopię wyłącznie na telefonie, najpierw wybierz tryb **Bez PC**.
5. Porównaj stan magazynu, liczbę wydruków i pozostałe wpisy. Równe liczby mogą oznaczać różne rekordy. Potwierdź dopiero po sprawdzeniu miejsca zapisu. Jeżeli w międzyczasie zmieniły się dane, ponownie otwórz plik.

Przycisk **Sprawdź aktualizacje GitHub** w wydaniu TEST wyszukuje wyłącznie wersje testowe. Szczegóły znajdziesz w [raporcie wydania](docs/releases/v10.0.5.md).

## Gdy komputer jest wyłączony

- Aby mieć jeden wspólny magazyn przez całą dobę, podłącz oba urządzenia do serwera Pi. Wyświetl QR na stronie serwera i zeskanuj go aplikacją TEST.
- Bez serwera wybierz w Ustawieniach tryb **Bez PC (LAN lub chmura)**. W sieci lokalnej skonfiguruj adres IP, numer seryjny i kod drukarki. Do pracy przez Bambu Cloud zaloguj się na telefonie. Tryb **Auto** próbuje najpierw połączenia z serwerem.
- Dostępne polecenia zależą od modelu, firmware i konfiguracji drukarki. Telefon bez serwera nie inicjuje analizy pełnego G-code dla nowego zadania. Pasek AMS potrzebuje planu zmian z pliku. Odsetek ukończenia sam nie mówi, ile gramów zużyto. Oszczędzanie energii w Androidzie może ograniczać pracę w tle.

## Historia i rzeczywiste zużycie

**Historia → Bez szpuli** pokazuje wydruki, w których brakuje identyfikatora szpuli. Rozwiń wydruk i wybierz szpulę w odpowiednim wierszu. Powiązanie historyczne można cofnąć i nie zmienia stanu magazynowego. Korekta zużycia jest oddzielną operacją zmieniającą stan. Po przerwaniu w połowie warstwy zobaczysz, w miarę dostępności G-code, zakres przed korektami i doliczeniem strat. Po zważeniu szpuli wprowadź masę brutto wraz z opakowaniem.

W G-code Studio wybieraj tę samą płytę, którą przygotowano w slicerze dla konkretnego modelu. Po zmianie maszyny potnij projekt od nowa. Android offline odczytuje nagłówek G-code lub podsumowanie zapisane w 3MF. Pełna analiza, modyfikacja i wysyłka do drukarki wymagają serwera. Na Pi dostępność lokalnych profili i funkcji uruchamiających slicer zależy od instalacji Bambu Studio lub OrcaSlicer.

## Zgłaszanie błędów

Otwórz [Issues](https://github.com/jakubwichnera87-byte/SpoolPilot/issues) i wybierz **New issue**. Dodaj identyfikator wydania, model i firmware drukarki, tryb połączenia, kroki, oczekiwany i faktyczny wynik. Ukryj numer seryjny, adresy, konta, klucze i QR. Nie dołączaj prywatnych baz ani kopii zapasowych do publicznego zgłoszenia.
