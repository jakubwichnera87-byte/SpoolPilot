# Skąd SpoolPilot bierze masę wydruku

**Masa płyty** to plan z programu do cięcia. **Udział szpuli** zależy od mapowania podajników. **Pozostało** to prognoza uwzględniająca ustawione poprawki. Najlepszym sprawdzeniem stanu szpuli jest ważenie z odjęciem tary. Postęp czasu lub warstw nie jest pomiarem masy. Na przykład płytę o masie 180 g drukowaną z jednej szpuli można odjąć od 800 g, uzyskując 620 g przed korektami. Przy dwóch podajnikach potrzebne są osobne udziały.

## Kiedy pulpit nie pokazuje masy

1. Otwórz profil właściwej drukarki. Ustaw LAN Only tak samo jak na urządzeniu. Do FTPS potrzebne są adres drukarki w sieci domowej i kod dostępu zapisany lokalnie. Sprawdź dostępność pamięci drukarki. Nie przesyłaj kodu w zgłoszeniach.
2. W diagnostyce połączeń sprawdź przesyłanie plików LAN. Test potwierdza odpowiedź TLS na porcie 990. Logowanie, kanał danych i właściwy plik są sprawdzane dopiero podczas pobierania. Połączenie MQTT z chmurą może działać niezależnie od FTPS.
3. Otwórz pulpit podczas druku. SpoolPilot próbuje pobrać 3MF, odczytuje numer płyty i sprawdza liczbę warstw, jeśli jest dostępna. Po nieudanej próbie ponawia pobieranie przy kolejnych raportach po około 15, 30, 60, 120 i następnie 300 sekundach. Przy brakujących ustawieniach i odmowie logowania odstęp wynosi pięć minut. Wykrycie przejścia do drukowania może wywołać wcześniejszą próbę.
4. Jeżeli pełnego pliku nie widać i znany jest numer płyty, SpoolPilot sprawdza też plik `slice_info.config` w katalogach metadanych drukarki. W sekcji **Plan z Bambu Studio** może pojawić się propozycja z FTPS. Sprawdź ją przed przypisaniem. Taki plik może pozostać po wcześniejszym zadaniu.
5. Przy jednej szpuli możesz też wskazać pocięty plik lub wpisać masę płyty w gramach. Potwierdź właściwy slot i materiał. Nie wpisuj sumy wielu filamentów dla jednego slotu. Przy zasilaniu AMS z suszarki przypisz rzeczywistą szpulę ręcznie i po zmianie przywróć poprzednie przypisanie.

### Odmowa logowania lub dostępu

Przy braku kodu lub odmowie logowania FTPS serwer może sprawdzić kod przez aktywną sesję Bambu Cloud. Wymaga włączonej synchronizacji, lokalnego adresu IP i jednego powiązanego urządzenia z pasującym numerem seryjnym. Program sprawdza tylko kod tego urządzenia, bez wpisywania go do raportów. Nową wartość zapisuje po udanym logowaniu, jeśli profil nadal jest ten sam. Przy LAN Only pomija chmurę.

Gdy chmura nie zwróci nowego działającego kodu, porównaj w profilu drukarki adres lokalny i kod z ekranu drukarki. Nie podawaj kodu w zgłoszeniach. W trakcie druku możesz użyć „Pobierz plan ponownie”. Jeśli drukarka zalogowała użytkownika, ale odmówiła operacji na pliku, sprawdź dostęp do pamięci i uprawnienia. Przy dostępnej masie z innego źródła aplikacja może korzystać z niej w międzyczasie. Nie wyjmuj karty podczas druku.


### A1 mini i AMS Lite

A1 mini i AMS Lite mogą korzystać z pliku płyty zapowiedzianego przez Bambu Studio. Jeśli FTPS zawiedzie, a serwer odebrał pasujący komunikat z ważnym podpisanym linkiem Bambu i sumą MD5, spróbuje pobrać plik z chmury. Na pulpicie pojawi się „3MF (Bambu Cloud)”. Uruchom serwer przed wysłaniem wydruku. Tryb LAN Only wyłącza pobieranie z chmury.

- Otwórz SpoolPilot na PC lub uruchom serwer Pi przed wysłaniem zadania. Potrzebna jest aktywna sesja MQTT z właściwą drukarką. Model i firmware decydują o tym, czy urządzenie przekaże komunikat `project_file`. Samo połączenie z Bambu Cloud nie gwarantuje tego komunikatu.
- Przy pliku lokalnym nazwa z komunikatu pomaga znaleźć właściwe 3MF w pamięci drukarki. Przy pliku chmurowym obsługujemy podpisane adresy HTTPS z rozpoznanych domen magazynu Bambu. Aplikacja sprawdza czas ważności, źródło, zgodność zadania, sumę MD5 i płytę. Pobranie wymaga włączonej synchronizacji z chmurą. Aplikacja nie zapisuje adresu w eksporcie ani w historii.
- Gdy plik zostanie zweryfikowany i zapisany, przy wznowieniu tego samego zadania można odczytać lokalną kopię. Jeśli PC wyłączy się wcześniej, proces na PC nie odbierze pominiętego komunikatu. Android bez serwera może skorzystać z danych zadania w Bambu Cloud na zasadach opisanych poniżej.
- Zapas podczas druku jest szacunkiem. AMS Lite nie waży szpuli. Przy ręcznej zmianie materiału z suszarki sprawdź przypisanie fizycznej szpuli do A2. Wartość w pliku może obejmować kilka filamentów i różnić się od końcowego rozliczenia po kalibracji.

## Porównanie źródeł

| Źródło | Przydatne dane | Ograniczenia |
|---|---|---|
| [Bambu Studio, odczyt raportu urządzenia](https://github.com/bambulab/BambuStudio/blob/e80c5de18619d4a242c687fe2684c53fe4501ed9/src/slic3r/GUI/DeviceManager.cpp#L3459-L3512) | Identyfikatory zadania i podzadania, płyta, stan, warstwy i mapowanie | Pola bywają częściowe. Sam raport MQTT nie gwarantuje gramów. Kod oficjalnego klienta pokazuje zachowanie tej wersji, bez gwarancji stałego API. |
| [Zadanie w chmurze](https://github.com/bambulab/BambuStudio/blob/e80c5de18619d4a242c687fe2684c53fe4501ed9/src/slic3r/GUI/DeviceManager.cpp#L4340-L4405) | Masa i materiały płyty, dane zadania | SpoolPilot wymaga jednoznacznego powiązania z urządzeniem i zadaniem. Usługa może zwrócić masę z opóźnieniem. |
| Lokalny 3MF / G-code | Metadane płyty, plan na filament, możliwe dane o zmianach i płukaniu | Zwykły projekt bez cięcia może nie zawierać masy. Numer filamentu projektu trzeba przeliczyć na fizyczny slot. |
| [Home Assistant, integracja społecznościowa](https://github.com/greghesp/ha-bambulab/blob/main/custom_components/bambu_lab/pybambu/models.py) | Czujniki masy wydruku i udziałów wykorzystują m.in. dane zadania lub metadane pobrane z drukarki | Czujnik w HA może korzystać z tego samego źródła co SpoolPilot. Nie sumuj tych wartości. |
| [Bambuddy, pamięć drukarki](https://github.com/maziggy/bambuddy/blob/main/backend/app/services/print_storage.py) i [sesja](https://github.com/maziggy/bambuddy/blob/main/backend/app/models/active_print_session.py) | Rozróżnienie pamięci wewnętrznej i karty, zachowanie początkowego podajnika | Dostępność pliku zależy od modelu, firmware i nośnika. Procent RFID jest zgrubny. |
| [HaspelSync, komunikat o pliku](https://github.com/Rdiger-36/HaspelSync/blob/ab788c9c94a1bf2c3f85a2df5dcaf8e1b5a6d010/src/mqtt.js#L474-L498) i [pobieranie planu](https://github.com/Rdiger-36/HaspelSync/blob/ab788c9c94a1bf2c3f85a2df5dcaf8e1b5a6d010/src/gcode.js#L80-L145) | Powiązanie polecenia Bambu Studio z plikiem lokalnym lub podpisanym linkiem i mapą AMS | Wymaga raportu drukarki. Własna obsługa w SpoolPilot ogranicza źródła pobrania i wymaga sumy kontrolnej. |
| [OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer/blob/b493101022c59e4da5475ebd839f932ca2e2c90f/src/slic3r/GUI/PostProcessor.cpp#L283) i [Moonraker](https://github.com/Arksine/moonraker/blob/73e8d797660c157ba5740820bef4238c5537e731/docs/external_api/file_manager.md#L284-L286) | Metadane po cięciu, długość w mm, masa w g, skrypty po cięciu | Długość wymaga prawidłowej średnicy i gęstości materiału. Pola zależą od slicera. |

Tabela porównuje możliwości. Nie wymaga instalacji Home Assistant ani Bambuddy. SpoolPilot nie uruchamia przez nią dodatkowych usług.

## Po wyłączeniu komputera

Na Windows skrypt `SpoolPilot-Studio.exe` odczytuje metadane i przekazuje propozycję do działającego serwera lokalnego lub skonfigurowanego, sparowanego serwera zdalnego. [Bambu Studio może przekazać tymczasową nazwę](https://github.com/bambulab/BambuStudio/blob/e80c5de18619d4a242c687fe2684c53fe4501ed9/src/slic3r/GUI/BackgroundSlicingProcess.cpp#L847-L861). Wtedy sprawdź propozycję na pulpicie. Automatyczne dopasowanie po nazwie i liczbie warstw służy do prognozy. Aby użyć takiego planu jako zapasowego rozliczenia udanego wydruku, potwierdź go. Nie zakładaj pełnego zużycia po przerwaniu druku.

Do ciągłego śledzenia używaj jednej bazy na stale włączonym [Raspberry Pi](RASPBERRY_PI_3B.md). Połącz z nim komputer i telefon. Przed wyłączeniem komputera sprawdź plan na serwerze. Poza domem użyj prywatnej sieci VPN, np. Tailscale. Nie wystawiaj portów drukarki ani serwera do Internetu. Jeśli wyłączysz jedyny serwer, telefon może zachować otrzymaną prognozę dla tego samego zadania i szpuli, ale do aktualizacji potrzebuje własnego połączenia z drukarką. W trybie LAN Only poza domem konieczna jest trasa do sieci lokalnej.

## Diagnostyka i kalibracja

Narzędzie MCP uruchamia lokalny Codex przez standardowe wejście i wyjście. Wymaga aktywnego serwera na tym samym komputerze. [Instrukcja Windows](DOKUMENTACJA_PL.md). Narzędzia `printer_status`, `print_mass` i `usage_summary` zwracają ograniczony zestaw danych bez nazw, adresów, numerów seryjnych i poświadczeń. Otwórz pulpit, aby odświeżyć prognozę. Statystyka dotyczy do 100 ostatnich zamkniętych wpisów. Rozbieżność jest wskazówką do sprawdzenia, nie dowodem obciążenia niewłaściwej szpuli.

Gdy szpula faktycznie się skończy, użyj **Pusta · 0 g** po odłączeniu jej od trwającego wydruku. Ostatnią różnicę zapisujemy przy tej szpuli. Włączona kalibracja uczy się stopniowo, z ograniczeniem skrajnych próbek, po odpowiednim zużyciu od ważenia. Jeżeli wykryje konflikt materiałów, pomija tę próbkę. Nie zmieniaj automatycznie starych odliczeń po późniejszym ważeniu.

[Jak liczymy zużycie, anulowane wydruki i odpady](LICZENIE_PL.md)
