# SpoolPilot 20.0.7 · Podręcznik użytkownika

[English](DOCUMENTATION_EN.md) · [Strona główna](../README_PL.md) · [Pobierz](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/v20.0.7) · [Raspberry Pi](RASPBERRY_PI_3B.md)

[Instalacja i migracja](#install) · [Połączenie](#connect) · [Android](#phone) · [Pulpit](#live) · [Szpule](#stock) · [Historia](#history) · [G-code](#files) · [Ustawienia i kopie](#backup) · [Diagnostyka](#help)

## Wybierz miejsce przechowywania danych

| Konfiguracja | Miejsce zapisu | Co musi działać |
| --- | --- | --- |
| Windows | Lokalna baza SQLite, zwykle `%LOCALAPPDATA%\SpoolPilotData\data` | Komputer, jeśli ma stale monitorować druk lub obsługiwać telefon |
| Raspberry Pi | Domyślnie SQLite w `~/.local/share/spoolpilot-stable` | Pi i jego sieć. Komputer możesz wyłączyć |
| Sparowany telefon lub zdalny klient Windows | Wybrany serwer. Android może zapisywać obsługiwane zmiany do kolejki podczas rozłączenia | Serwer do wspólnego podglądu i funkcji serwerowych |
| Samodzielny Android | Lokalne dane aplikacji, opcjonalnie bezpośrednie połączenie z drukarką lub chmurą | Telefon i usługa w tle, jeśli chcesz monitorować wydruk |

Do wspólnego magazynu wybierz jeden serwer. Dwa niezależne serwery mogą rozliczyć ten sam wydruk. Przy kilku profilach sprawdź aktywną drukarkę przed zmianą przypisań i wysłaniem polecenia. W **Ustawienia → Język** wybierzesz polski lub angielski. Język systemowych okien Androida zależy od urządzenia.

<a id="install"></a>
## Instalacja, weryfikacja i migracja

1. Pobierz właściwy plik i `SHA256SUMS.txt` z [tego samego wydania](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/v20.0.7). Wybieraj pliki z nazwą SpoolPilot. Automatyczne archiwa kodu źródłowego wymagają samodzielnej kompilacji.
2. Sprawdź SHA-256 dla dokładnej nazwy pliku. W PowerShell użyj `Get-FileHash .\SpoolPilot_Setup_v20.0.7.exe -Algorithm SHA256` lub `Get-FileHash .\SpoolPilot-v20.0.7.apk -Algorithm SHA256`. W Linuksie wpisz `sha256sum SpoolPilot-v20.0.7.apk`, a dla Pi podstaw nazwę archiwum. Porównaj wszystkie 64 znaki szesnastkowe. W razie różnicy przerwij instalację.
3. **Windows 10/11 x64** · Zamknij poprzednią instancję również w zasobniku systemowym. Uruchom EXE, wybierz język instalacji i zdecyduj, czy program ma się włączać przy logowaniu. Jeżeli okno nie startuje, sprawdź Microsoft Edge WebView2 Runtime. Przenośna wersja TEST i aplikacja z instalatora mogą korzystać z różnych baz.
4. **Android 8 lub nowszy** · Zaktualizuj Android System WebView. Zezwól na instalowanie APK z wybranego menedżera plików tylko na czas instalacji. Otwórz SpoolPilot i włącz powiadomienia, jeśli potrzebujesz alertów. Dostęp do aparatu jest opcjonalny.
5. **Raspberry Pi** · Skorzystaj z [instrukcji instalacji i aktualizacji](RASPBERRY_PI_3B.md). Instalator Windows nie aktualizuje Pi.

### Przejście z innej wersji

| Poprzednia wersja | Kolejność czynności |
| --- | --- |
| Stabilna 9.5.8 | Zakończ druk, wyeksportuj JSON, zapisz kopię bazy, jeżeli jest dostępna, i zamknij starą wersję. Zaktualizuj istniejącą aplikację. Sprawdź drukarkę, zapas na znanej szpuli i ostatni wydruk. Gdy dane są na miejscu, pomiń import. |
| TEST 10.0.5 | Zsynchronizuj oczekujące zmiany. Wyeksportuj JSON z aktualnej bazy i zatrzymaj TEST. Zainstaluj stable, sprawdź podgląd importu na urządzeniu docelowym i zatwierdź raz. Porównaj sumy przed usunięciem TEST. |
| Android TEST | `app.bambuspool.test` i stabilny `app.bambuspool` to osobne aplikacje. Nie odinstalowuj jedynej kopii nieprzesłanych danych. Jeśli serwer ma wszystkie zmiany, sparuj z nim nową aplikację. |
| Starsza lub własna kompilacja | Zachowaj pełny katalog danych i pasujący program. Wypróbuj migrację na kopii. Jeśli Android odrzuca podpis, sprawdź pakiet i źródło wydania. Odinstalowanie usuwa lokalne dane. |

<a id="connect"></a>
## Połączenie z drukarką

### Bezpośrednio przez LAN

1. Wybudź drukarkę. Na ekranie znajdź adres IP, kod dostępu LAN i numer seryjny. Nazwy menu zależą od firmware. Zachowaj kod w tajemnicy. Rezerwacja adresu DHCP w routerze pomoże uniknąć zmiany IP.
2. W **Ustawienia → Dodaj drukarkę** wpisz nazwę, model, numer seryjny, IP i kod. Wybierz rzeczywisty typ i liczbę jednostek AMS albo szpulę zewnętrzną. Jeżeli dostępne jest wykrywanie, sprawdź tożsamość znalezionej drukarki przed zapisaniem.
3. Na serwerze wybierz test połączenia. Na samodzielnym Androidzie zapisz profil i sprawdź aktualny odczyt. Ustaw drukarkę jako aktywną. MQTT może przyjąć kod przed pierwszym raportem. Porównaj temperatury z drukarką i sprawdź, czy informacje się odświeżają.
4. Wróć do **Pulpitu**, wybierz właściwą drukarkę i sprawdź sloty AMS. Jeżeli podczas wydruku przestają napływać odczyty, aplikacja ponawia zapytanie o stan. Potwierdzenie polecenia i numer firmware nie wystarczają do potwierdzenia aktualności pomiarów.

| Połączenie | Typowy port | Zastosowanie |
| --- | ---: | --- |
| MQTT drukarki przez TLS | 8883 | Stan, dane AMS i dopuszczone polecenia |
| Niejawny FTPS drukarki | 990 | Dostęp do plików. Niektóre zadania są tylko w pamięci wewnętrznej |
| Serwer SpoolPilot | 8090 | Przeglądarka i sparowane urządzenia. Port można zmienić |

Nie wystawiaj portów do internetu. Korzystaj z zaufanej sieci. Firmware może pozwalać na podgląd i blokować sterowanie. Działający pulpit nie gwarantuje dostępu do plików ani uprawnień do zapisu.

### Bambu Cloud

W Ustawieniach wybierz region konta, zaloguj się i w razie potrzeby dokończ weryfikację. Wybierz powiązaną drukarkę, potwierdź numer seryjny i uruchom synchronizację. Tryb tylko LAN może odciąć chmurę. Szczegóły zadania z chmury mogą dotrzeć później niż dane na żywo. Sam procent postępu nie zawsze pozwala wyliczyć masę filamentu.

<a id="phone"></a>
## Parowanie telefonu i praca offline

<img src="screenshots/mobile-pl.png" width="270" alt="Pulpit sparowanego telefonu ze zmianą koloru i sterowaniem drukarką">

1. Na PC lub Pi otwórz sekcję parowania telefonu w **Ustawieniach**. Nie udostępniaj kodu QR ani linku. Na Androidzie otwórz **Ustawienia** i zeskanuj kod parowania lub wklej link.
2. Sprawdź połączony serwer, aktywną drukarkę, magazyn i historię. Przy dostępie zdalnym najpierw sprawdź na telefonie prywatny adres VPN serwera. [Klucz do Pi](RASPBERRY_PI_3B.md) i kod LAN drukarki pełnią różne funkcje.
3. Gdy serwer jest niedostępny, obsługiwane zmiany czekają w kolejce. Po powrocie sieci otwórz sekcję synchronizacji i wybierz **Synchronizuj teraz**. Przejrzyj zapisane, już obsłużone, nowsze na serwerze, odrzucone i oczekujące operacje. Uzupełnij brakujące powiązania przed ponowieniem. Po utracie odpowiedzi nie wpisuj tej samej operacji drugi raz.
4. Samodzielny Android może lokalnie prowadzić magazyn i rejestrować wydruki. Podgląd LAN wymaga dostępnej drukarki. Przetwarzanie plików wymaga serwera. Oszczędzanie energii w Androidzie może opóźniać odświeżanie. Przy nieaktualnych danych widżetu sprawdź uprawnienia do powiadomień i pracy w tle.

Cztery widżety pokazują szczegóły drukarki, kompaktowy postęp, pasek stanu lub cztery sloty AMS. Ikona aparatu na widżecie drukarki otwiera skaner **szpul**. Serwer paruj w Ustawieniach.

<a id="live"></a>
## Pulpit

Po aktualizacji otwórz ten sam profil drukarki. SpoolPilot automatycznie wznawia śledzenie otwartego wydruku. Plan płyty pochodzi z pliku 3MF dostępnego przez FTPS lub z aktywnego zadania Bambu Cloud przy włączonej synchronizacji. Postęp pobierania na drukarce nie potwierdza odczytu pliku przez aplikację. W razie braku planu i telemetrii zużycia aplikacja czeka na dane. W historii filtr „Do sprawdzenia” wskazuje różnice między planem, rozliczeniem i zapisami zużycia. Pominięte obiekty i późniejsze ważenia mogą wyjaśnić różnicę.

- SpoolPilot ponawia pobieranie pliku 3MF przez FTPS podczas druku. Przy braku planu pulpit podaje etap odczytu. SpoolPilot sprawdza oba identyfikatory zadania Bambu Cloud i pomija pliki o jedynie podobnych nazwach.
- W profilu drukarki ustaw LAN Only zgodnie z ekranem urządzenia. Przy wyłączonym LAN Only można nadal pobierać pliki w sieci lokalnej, o ile drukarka je udostępnia. Przełącznik zmienia sposób łączenia aplikacji.
- W sekcji aktywnej szpuli otwórz **Plan z Bambu Studio**. Dla jednej szpuli możesz potwierdzić wykryty plan, wybrać pocięty plik lub wpisać masę płyty przed korektami. Samo przypisanie pozostawia stan szpuli bez zmian.
- Android zachowuje plan odebrany z serwera dla tego samego wydruku i szpuli. Przy pracy z wyłączonym PC zalecamy stale włączony serwer Raspberry Pi. Pulpit telefonu rozpoznaje utratę połączenia z serwerem.
- Przycisk **Pusta · 0 g** pozwala skorygować stan i uczyć współczynnik zużycia. Wykryty konflikt materiału w historii blokuje naukę. Windows zawiera lokalne narzędzia Studio i MCP tylko do odczytu diagnostyki.

W Windows ustaw jako skrypt przetwarzania końcowego w Bambu Studio pełną ścieżkę do `SpoolPilot-Studio.exe` w folderze instalacji. Funkcja zależy od sposobu eksportu. Wybrany plik pozostaje bez zmian. Przed wyłączeniem PC sprawdź, czy plan widać na docelowym serwerze. Telefon musi wcześniej odebrać plan i mieć własny dostęp do stanu drukarki. Sam telefon nie gwarantuje rozliczenia w tle.

W lokalnym Codex na Windows z działającym lokalnym serwerem dodaj narzędzie w PowerShell. Przy niestandardowym folderze popraw ścieżkę.

```powershell
codex mcp add spoolpilot -- "$env:LOCALAPPDATA\Programs\SpoolPilot\SpoolPilot-MCP.exe"
```


- **Aktywny wydruk** pokazuje warstwę, postęp, przewidywany czas, temperatury i wiek ostatniego raportu. Pauzy i zmiana prędkości wpływają na czas zakończenia. Rozwiń oś kolorów, aby sprawdzić kolejne zmiany, jeśli dostępny jest plan.
- **Aktywna szpula** pokazuje stan przed rozpoczęciem, bieżący szacunek i prognozę po wydruku. Końcowe rozliczenie trafia do historii. Przy ostrzeżeniu o niedoborze sprawdź przypisanie, rzeczywistą masę i zgodność zapasowej szpuli.
- **Zasobniki filamentu** obejmują AMS i podajnik zewnętrzny. Ręczna blokada chroni wybór przed automatycznym przypisaniem. Zdejmij ją, gdy znów chcesz korzystać z automatycznego dopasowania lub RFID.
- **Sterowanie** zależy od drukarki i uprawnień. Przed zmianą temperatur, ruchem, załadunkiem, pauzą, zatrzymaniem i pomijaniem obiektu sprawdź urządzenie i otoczenie. Oznaczenie stołu jako opróżnionego zapisuje stan. Wydruk trzeba fizycznie zdjąć. Alert chłodzenia korzysta z raportowanej temperatury stołu.
- **Panel LAN** grupuje zgodne funkcje sterowania i obsługę plików. Przesłanie pliku, rozpoczęcie wydruku i usuwanie pliku to osobne operacje. Przed startem potwierdź drukarkę, płytę i mapowanie materiałów. Gdy polecenie jest niedostępne, sprawdź zalecenia producenta.

<a id="stock"></a>
## Szpule i zapasy

[![Szpule, miejsca przechowywania, metry, ceny i liczba wydruków po 125 g](screenshots/inventory-pl.png)](screenshots/inventory-pl.png)

### Rejestracja i ważenie

1. Wybierz **Szpule → Dodaj szpulę**. Podaj producenta, materiał, linię, kolor, nominalną masę **netto**, tarę, cenę za kg, lokalizację i opcjonalne notatki. Cena 0 oznacza darmowy materiał. W zakupach rozróżniaj wkład i pełną szpulę.
2. W katalogu możesz ponownie użyć koloru lub masy rdzenia. Znana gęstość i średnica poprawiają szacunek długości. Flow Ratio i PA K opisują profil druku. Nie mierzą pozostałej masy.
3. Wyjmij szpulę do ważenia. Ustaw gramy na wadze i podaj masę brutto razem z rdzeniem. Na przykład 792 g brutto minus 184 g tary daje 608 g filamentu. Powtórz pomiar przy wyniku ujemnym, dużej zmianie lub ważeniu z dodatkowymi akcesoriami.
4. W ważeniu seryjnym potwierdź każdą dostępną szpulę przed przejściem do następnej. Ostatnie ważenie daje punkt odniesienia do oceny błędu. Nie ustalaj masy pustego rdzenia na podstawie częściowo zużytej szpuli.
5. Przypisz szpulę do slotu. Sprawdź ostrzeżenia o niezgodnym materiale i szpuli zamontowanej gdzie indziej. Scalaj duplikaty dopiero po upewnieniu się, że dotyczą tej samej szpuli. Puste szpule archiwizuj, aby zachować historię.

### Edycja na dwóch urządzeniach

Formularz wysyła tylko zmienione pola. Jeśli w czasie wpisywania notatki ktoś przeniesie szpulę na inną półkę, obie zmiany zostaną zapisane. Gdy na dwóch urządzeniach połączonych z serwerem zmienisz tę samą notatkę, porównaj oba teksty. **Wczytaj z serwera** odrzuca cały lokalny szkic. **Zachowaj moje zmiany** przenosi wpisane pola do aktualnej wersji szpuli. Sprawdź formularz i ponownie wybierz **Zapisz**. Po zmianie statusu archiwizacji otwórz szpulę od nowa. Dla telefonu pracującego offline sprawdzaj wyniki [synchronizacji](#phone).

### Wyszukaj wystarczający zapas

Wyszukiwarka przyjmuje markę, kolor, półkę, kod kreskowy lub ID. Kliknij lokalizację, aby zawęzić listę. W **Filtrach** wpisz gramy lub metry na kopię oraz zapas w gramach. Uwzględnij czyszczenie, podpory i odpad. Liczba kopii to część całkowita wyniku `max(0, dostępne gramy − zapas) / gramy na kopię`. Przy 608 g, zapasie 45 g i 125 g na kopię cztery wydruki zostawią 108 g. Długość wynika z masy netto, średnicy i gęstości. Przy małym marginesie zważ szpulę.

### Drukuj i odczytuj etykiety

Przefiltruj magazyn, wybierz **Etykiety szpul**, zaznacz do 100 szpul i zapisz HTML. Wybierz A4 lub rolkę 50 × 25 mm. Drukuj w rzeczywistym rozmiarze, bez nagłówków i stopek. Najpierw sprawdź jedną etykietę. QR zawiera krótki identyfikator `SP-…`, a na etykiecie widać też opis materiału. Kod nie zawiera klucza parowania. Aplikacja pomija duplikaty kodów oraz szpule bez stałej tożsamości.

Wybierz **Skanuj etykietę** i użyj aparatu, zdjęcia lub ręcznego kodu. Skan tylko filtruje magazyn. Gdy brak wyniku, sprawdź serwer, synchronizację i archiwum. Po ręcznym zastąpieniu rekordu może być potrzebna nowa etykieta.

### Suszenie i zakupy

Sprawdź bezpieczne parametry zalecane przez producenta filamentu i szpuli, zanim ustawisz minutnik. Suszarkę uruchamiasz osobno. Zapisz zakończenie lub anuluj minutnik. Przed kolejnym cyklem przejrzyj historię. W zakupach sprawdź próg materiału, ilość, wielkość opakowania i liczbę wkładów. Przy częściowej dostawie przenieś do magazynu tylko otrzymane sztuki.

<a id="history"></a>
## Historia, analityka i serwis

- Wyszukuj według nazwy, materiału lub notatki. Filtruj po drukarce, wyniku, ulubionych i datach. Daty odnoszą się do lokalnego kalendarza urządzenia i obejmują dzień końcowy. Wpisy bez daty nie wchodzą do zakresu. Przy informacji o niepełnej historii wczytaj dalsze wpisy.
- Po ustawieniu dwóch dat rozwiń **Porównaj z poprzednim okresem**. Oba okresy mają te same filtry i liczbę dni kalendarzowych. Przy niepełnych kosztach aplikacja ukrywa różnicę w złotych. CSV zawiera tylko wybrany okres. W polskiej wersji separatorem jest średnik, a znakiem dziesiętnym przecinek.
- **Wymiana szpuli podczas druku**. Po ponownym uruchomieniu serwera SpoolPilot pamięta, które szpule podawały filament i na której warstwie zmieniono przypisanie. Gdy wraca do tego samego wydruku z danymi warstw, rozdziela zużycie między poprzednią i nową szpulę. Przy wymianie od razu przypisz nową szpulę do gniazda. Jeśli zmiana nastąpiła przy wyłączonym serwerze lub telefon jeszcze jej nie zsynchronizował, po wydruku porównaj historię z ważeniem i w razie potrzeby popraw zużycie.
- Rozwiń wydruk, aby przejrzeć sloty, gramy bazowe, korektę gęstości, narzut startowy, straty materiału i AMS. Dane warstw mogą pochodzić z pliku po cięciu. Zobacz [przykład wymiany szpul](COMPARISON_PL.md). Dla przerwanego wydruku granica zużycia na ostatniej warstwie jest przybliżona.
- **Popraw gramy** pozwala zmienić zużycie osobno dla każdej szpuli. Jeśli wydruk zużył 30 g z pierwszej szpuli i 15 g z drugiej, a po druku zważono tylko pierwszą, korekta do 32 g i 12 g zmieni oba wpisy w historii. Stan pierwszej szpuli pozostanie zgodny z ważeniem. Na drugiej przybędą 3 g. SpoolPilot porównuje czas zakończenia z czasem ostatniego ważenia. Jeśli w chmurze brakuje czasu zakończenia, sprawdź stan ręcznie.
- Przed powiązaniem zużycia sprawdź ID szpuli i odjętą masę. Ręczny wpis z wybraną szpulą może odjąć materiał również po nieudanym wydruku. Nie dubluj wydruków zarejestrowanych automatycznie. Przed powtórką sprawdź zapas i przypisania.
- **Analityka** wykorzystuje zapisane ceny i szacunki energii. Ustaw stawki w PLN/kWh, godziny dnia i nocy dla G12 oraz reguły weekendowe dla G12w. Wyniki zależą od zapisów i przyjętej mocy. **Serwis** przechowuje interwały, wykonane prace i motogodziny. Oznacz zadanie jako wykonane po rzeczywistym przeglądzie.

<a id="files"></a>
## G-code i 3MF

Przy projekcie z wieloma płytami przed wysłaniem sprawdź, która płyta jest wybrana. Jeśli drukarka nie pozwala jej jednoznacznie ustalić, SpoolPilot pomija łączną masę projektu i ścieżki z innych płyt. Gdy brakuje danych z pliku, sprawdź wydruk w Historii i zweryfikuj masę na wadze.

Korzystaj z PC albo sparowanego klienta z odpowiednimi narzędziami na serwerze. Zacznij od kopii. Wybierz dokładny model drukarki, płytę i materiał. Przejrzyj początkowy i końcowy G-code oraz ostrzeżenia. Dla istniejącego projektu po cięciu wybierz właściwą płytę. Plik 3MF z samą geometrią wymaga wcześniejszego cięcia. Funkcje wywołujące Bambu Studio wymagają skonfigurowanego programu na serwerze.

Zachowaj oryginalny plik i profil. Wynik zapisz pod inną nazwą. Otwórz go ponownie w slicerze, sprawdź ścieżki, temperatury, zdarzenia warstw i przypisania AMS. Sam podgląd nie potwierdzi fizycznej przestrzeni roboczej. Wyślij zadanie dopiero po kontroli urządzenia i pliku. Pi może udostępniać pliki i dane bez funkcji desktopowego slicera.

<a id="backup"></a>
## Ustawienia, kopia i odzyskiwanie danych

1. Zakończ wydruk i zsynchronizuj telefon. W Ustawieniach sprawdź, czy pracujesz na lokalnych danych telefonu, czy na wspólnym serwerze. Wyeksportuj JSON poza instalację. Dla serwera przechowuj także sprawdzoną kopię SQLite oraz osobną kopię zdjęć i archiwów.
2. Wybierz import JSON. Sprawdź miejsce docelowe, szpule aktywne i archiwalne, masę netto, wydruki, ulubione, zakupy i serwis. Przywracanie może zastąpić rekordy. Najpierw rozwiąż oczekujące zmiany. Gdy dane zmienią się w trakcie podglądu, otwórz go ponownie.
3. Zatwierdź raz. Uruchom program ponownie i sprawdź znaną masę, ostatni wydruk i aktywne przypisanie. W razie potrzeby zaloguj się ponownie do usług. Zachowaj źródłową kopię do sprawdzenia wyniku.
4. Używaj **Napraw zużycie** po wykonaniu kopii. Przejrzyj wartości przed i po oraz ostatnie ważenie. CSV służy do analizy. Nie odtworzy ustawień, zdjęć ani całej bazy.

**Kopie i utrata połączenia** · Gdy drukarka straci łączność w trakcie wydruku, serwer nadal chroni dane przed przywróceniem kopii. Połącz drukarkę ponownie i poczekaj na końcowy status wydruku w historii. Następnie otwórz podgląd kopii jeszcze raz.

<a id="help"></a>
## Diagnostyka

| Objaw | Pierwsza czynność |
| --- | --- |
| MQTT połączone, brak świeżych wartości | Wybudź drukarkę, sprawdź numer seryjny i sieć, odśwież status. Samo logowanie MQTT nie potwierdza stanu wydruku. |
| Logowanie LAN odrzucone | Odczytaj ponownie kod LAN z drukarki. Przy osobnym błędzie chmury sprawdź region i sesję. |
| Telefon nie łączy się z serwerem | Sprawdź adres, port, uśpienie komputera i izolację urządzeń w sieci gościnnej. Zweryfikuj VPN i sparuj po zmianie klucza. |
| Stare liczniki po rozpoczęciu kolejnego druku | Porównaj identyfikator, nazwę zadania i warstwę. Poczekaj na aktualny raport. Sprawdź historię przed korektą zapasu. |
| Brak planu lub masy | Sprawdź FTPS, dostępność pliku po cięciu, płytę i miejsce zapisania zadania przez drukarkę. Potwierdź przypisanie szpuli. |
| Brak dźwięku lub alertów | Sprawdź godziny ciszy, mowę, zgodę na powiadomienia, pracę w tle i aktywną drukarkę. |
| Niespodziewany koszt | Sprawdź cenę za kg, materiał, przyjętą moc i taryfę. Brak danych może zaniżyć sumę za okres. |
| Import zablokowany | Zakończ wydruk, połącz właściwy serwer, zsynchronizuj zmiany i ponów podgląd. Nie zmieniaj źródłowej kopii. |

W zgłoszeniu podaj wersję, platformę, model drukarki, firmware, rodzaj połączenia, oczekiwany wynik i zaobserwowane zachowanie. Usuń dane logowania, numery seryjne, kody QR i prywatne nazwy plików. Przeczytaj [zasady bezpieczeństwa](../SECURITY.md#pl) i [listę kontroli](TESTING_PL.md).

## Szczegółowe rozliczenie filamentu

[Jak liczymy przerwania, linię startową, purge, wieżę, pominięcia i poprawki po ważeniu](LICZENIE_PL.md)
