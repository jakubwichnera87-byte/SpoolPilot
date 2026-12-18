# Zużycie filamentu w SpoolPilot 20.0.11

Opis dotyczy serwera Windows i Raspberry Pi oraz Androida połączonego z tym serwerem. Samodzielny Android korzysta z własnej bazy i osobnej implementacji. [Źródła danych i konfiguracja FTPS](PRINT_DATA_PL.md).

## A1 mini, AMS Lite i dysza 0,8 mm

1. Sprawdź w Bambu Studio profil drukarki, dyszę i mapowanie fizycznych podajników. Masa w pociętym pliku uwzględnia dyszę. Przy przeliczaniu długości podanego materiału na gramy aplikacja używa średnicy filamentu, zwykle 1,75 mm.
2. Na pulpicie sprawdź szpulę w każdym z A1–A4. Jeśli AMS odczyta nowe RFID, otwórz wybór szpuli i połącz tag z istniejącą pozycją lub dodaj nową. Przy braku tagu materiał i kolor służą do uporządkowania podpowiedzi.
3. Przy odmowie FTPS sprawdź adres IP i kod LAN drukarki. Jeśli PC ma pasujący plik z wcześniejszego wysłania lub archiwum, może pokazać prognozę. Dla archiwum porównuje drukarkę, nazwę zadania, warstwy oraz znany numer płyty i średnicę dyszy. Samo podobieństwo nazwy nie wystarcza.
4. Jeśli w slocie brakuje planu, użyj „Wpisz gramy z Bambu Studio”. Podaj łączne zapotrzebowanie z tej szpuli wraz ze stratami. Gdy kilka kolorów projektu trafia na tę samą szpulę, zsumuj ich gramy. Wpisz 0 tylko dla nieużywanego slotu. Ręczna prognoza jest przypisana do konkretnego wydruku i szpuli. Potwierdzenie pliku całej płyty w sekcji „Plan z Bambu Studio” jest osobną czynnością, która może zmienić magazyn.
5. Przy braku pliku i potwierdzonych danych o zużyciu serwer może po ukończeniu policzyć różnicę wiarygodnych wskazań AMS. Spadek z 85% do 80% na szpuli o nominalnej masie 1000 g daje 50 g. Zmiana szpuli, brak odczytów lub wartości 0 i −1 wykluczają takie rozliczenie. AMS Lite często nie przekazuje procentów.

Wersje 7.0.0 GitHub Edition oraz sprawdzone wydania linii 8 i 9 do 9.5.8 mogły wyświetlać prognozę na podstawie 0,42 g/min z minimum 4 g. Nie był to pomiar z dyszy. Od wersji 20.0.5 brak planu i telemetrii pozostawia prognozę nieznaną.

## Telefon po wyłączeniu komputera

Wybierz w ustawieniach telefonu „Auto (PC → LAN lub chmura)”. Przy włączonym PC odśwież pulpit i sprawdź przypisanie szpuli. Po wyłączeniu PC możesz wybrać „Bez PC (LAN lub chmura)”, aby pominąć próby łączenia z komputerem. Otwórz aplikację po wydruku. W sekcji „Bambu Cloud i flota drukarek” możesz użyć „Synchronizuj chmurę”. Wymagane są dostęp do internetu, aktywna sesja Bambu na telefonie, synchronizacja oraz wyłączony LAN Only w urządzeniu i profilu. Profil LAN Only nie pobiera tych danych z chmury.

Jeśli telefon pobrał plan z serwera z danymi G-code, może aktualizować „Teraz” po odłączeniu PC na podstawie warstwy z drukarki. Używa stanu szacowanego w połowie warstwy. W przerwie między użyciami podajnika zachowuje ostatni wynik. Plan jest ograniczony do 4096 punktów, aby ograniczyć obciążenie Pi 3B. Przy zmianie zadania lub niezgodnych danych telefon odrzuca ten szczegółowy plan.

Telefon przechowuje lokalną kopię danych z ostatniego odświeżenia. Prognoza otrzymana z PC nie dowodzi wykonania zadania. Android sprawdza do 15 ostatnich zadań Bambu Cloud. Gdy wynik zgadza się z drukarką i identyfikatorem otwartego zadania, aktualizuje wpis na telefonie. Nie łączy dwóch wydruków na podstawie samej nazwy. Bez otwartego wpisu potrzebna jest wcześniejsza historia chmurowa lub zapis obserwacji tego zadania w czasie pracy.

Przy potwierdzonej masie dla podajnika Android stosuje korektę strat i stały start. Serwer analizujący plik może zamiast tego wyliczyć start z G-code. Po ponownym połączeniu sprawdź wynik z serwera. Nie odejmuj samodzielnie drugi raz. Przerwanie, brak masy, zmiana szpuli i nieznane mapowanie mogą wymagać ręcznej kontroli. Android może zatrzymać synchronizację w tle. Nie ma gwarancji aktualizacji w chwili zakończenia druku.

## Trzy liczby na pulpicie

- **Przed** to stan przypisanej szpuli przed rozliczeniem wydruku. Aplikacja zna jej masę nominalną i sumę rozliczonego zużycia.
- **Teraz** to prognoza. Gdy aplikacja zna długość podanego filamentu lub jego masę z telemetrii, może z nich skorzystać. Przy analizie G-code bierze zakończone warstwy i połowę bieżącej. Przy samym planie może przybliżać udział na podstawie postępu, uwzględniając zarejestrowane pominięcia. Przyrost czasu i ilość plastiku rzadko są proporcjonalne.
- **Po wydruku** uwzględnia plan dla danej szpuli i dostępne korekty. Stan pokazany podczas druku może się zmienić po pobraniu lepszych danych. Ostateczny zapis zużycia powstaje przy rozliczeniu, bez cyklicznego odejmowania każdego odświeżenia.

Po ostatniej warstwie, gdy grzałki są wyłączone i dysza stygnie, pulpit może pokazać „Chłodzenie”. Widać ostatni procent zgłoszony przez drukarkę i prognozę stanu szpuli po wydruku. Samo chłodzenie nie zamyka zadania ani nie zmienia zapasu. Jeśli z drukarki płynie informacja o rzeczywistym zużyciu, aplikacja zachowuje odczyt.

Starsze wersje mogły oszacować całość z czasu przy stałej liczbie gramów na minutę. Od 20.0.5 w razie braku planu użytkownik może zobaczyć informację o braku danych. Zielona ocena zapasu zależy od jakości planu.

## Skąd biorą się gramy i numer szpuli

1. Drukarka raportuje m.in. zadanie, podajnik, etap, postęp i warstwę. Dostępność masy lub długości zależy od urządzenia i protokołu. Działający MQTT nie gwarantuje dostępu do pliku.
2. Dla Bambu aplikacja próbuje pobrać pocięty 3MF przez FTPS i odczytać właściwą płytę. Sprawdza numer płyty i liczbę warstw, jeśli je zna. Przy przejściowym błędzie ponawia próbę na kolejnych raportach po około 15, 30, 60, 120 i następnie 300 s. Brak adresu, kodu lub odmowa logowania powodują dłuższą przerwę. Przy zakończeniu może ponowić odczyt.
   A1 mini i AMS Lite mogą korzystać z pliku płyty zapowiedzianego przez Bambu Studio. Jeśli FTPS zawiedzie, a serwer odebrał pasujący komunikat z ważnym podpisanym linkiem Bambu i sumą MD5, spróbuje pobrać plik z chmury. Na pulpicie pojawi się „3MF (Bambu Cloud)”. Uruchom serwer przed wysłaniem wydruku. Tryb LAN Only wyłącza pobieranie z chmury. Informacje o [źródle i ograniczeniach](PRINT_DATA_PL.md).
3. Dopasowane zadanie Bambu Cloud lub plan z pociętego 3MF albo G-code w Bambu Studio może uzupełnić prognozę. Przy braku pliku i telemetrii potwierdzony plan jednej szpuli może rozliczyć ukończony wydruk, jeśli nadal zgadzają się zadanie, podajnik, materiał i szpula. Sam projekt 3MF bez danych cięcia może nie zawierać masy. Plan z samej liczby gramów nie zawiera ścieżek poszczególnych warstw.
4. Numer filamentu w projekcie, fizyczny podajnik i identyfikator szpuli to trzy różne informacje. Program zestawia mapowanie narzędzi z obserwowanymi podajnikami i zapamiętanymi przypisaniami. Szpula z niezgodnym rodzajem tworzywa nie powinna zostać obciążona na podstawie samego koloru. Przy zasilaniu z suszarki ręcznie przypisz właściwą szpulę w używanym podajniku i sprawdź rodzaj materiału w drukarce. Samo RFID nie potwierdzi drogi rurki.
5. Przy zmianie szpuli w trakcie zadania liczy się moment zmiany. Dostępne dane warstw pomagają podzielić zużycie. Bez pliku rozdział między zarejestrowanymi zmianami może bazować na procencie postępu. Nie można pewnie odtworzyć niezarejestrowanej podmiany.

### Podział masy z Bambu Cloud

Pole `amsDetailMapping` zadania może zawierać masę każdego filamentu projektu. Program sumuje pozycje według fizycznego podajnika i porównuje wynik z masą zadania. To jeden odczyt danych zadania dla drukarki. Jeśli chmura zwraca jedynie sumę, przy kilku podajnikach nie wiadomo, ile przypada na A2.

W trybie chmurowym aplikacja może wtedy sprawdzić profil zadania i pierwsze 256 KiB pliku G-code właściwej płyty. Sprawdza identyfikatory, warstwy oraz znaną dyszę i masę. Taki nagłówek służy wyłącznie do prognozy. Samodzielny Android korzysta z nagłówka przy jednym używanym filamencie. Dla kilku podajników potrzebuje rozbicia z zadania, planu z PC lub wpisów ręcznych. Brak pliku, niejednoznaczne przypisanie lub niezgodność danych może pozostawić wynik nieznany. Po wyłączeniu PC Android zachowuje pobraną prognozę 3MF danego wydruku i szpuli, nawet jeśli chmura podaje pierwotną masę sprzed pominięcia obiektu.

## Co liczy parser G-code

Dla każdego narzędzia parser zbiera dodatni przesuw filamentu E w milimetrach. Obsługuje względny i bezwzględny tryb ekstrudera oraz reset pozycji. Przy zwykłej retrakcji zapamiętuje cofnięcie do 15 mm i odejmuje je od kolejnego podania. Przykładowo cofnięcie 2 mm i podanie 5 mm dają 3 mm nowego filamentu. Sekcje wymiany i płukania mają osobne reguły obsługi cofnięć.

Dane są grupowane według warstwy, narzędzia i, gdy znaczniki to umożliwiają, obiektu. Ścieżki modelu, podpory, obrys, brim, raft i inne ruchy z ekstruzją wpływają na długość. Przejazd bez podawania tworzywa nic nie dodaje. Czas grzania, pauzy i poziomowania sam w sobie zużywa 0 g.

## Ukończenie, anulowanie i pominięcie obiektu

Przy pełnej analizie aplikacja liczy każdy filament osobno.

```text
udział = min(1, uwzględnione mm narzędzia / wszystkie mm narzędzia)
masa bazowa = masa narzędzia z płyty × udział
```

- Ukończenie bez pominięć daje cały plan. Jeśli brakuje długości dla narzędzia, pełny plan można przyjąć tylko dla ukończenia bez pominięć.
- Przy zatrzymaniu program uwzględnia **całą ostatnią zgłoszoną warstwę**. Wylicza też bazę przed tą warstwą. Gdy przed nią zużycie wynosiło 32 g, a po niej 36 g, program przyjmie 36 g przed korektami. Przy zatrzymaniu w połowie ścieżki część tych 4 g mogła pozostać na szpuli. To zakres wynikający z kodu, bez gwarancji fizycznej dokładności.
- Pominięcie obiektu na warstwie 20 usuwa jego rozpoznane ścieżki od warstwy 21. Zostają wcześniej wydrukowane części, inne obiekty i wspólne ruchy. Brak znacznika obiektu albo brak raportu o pominięciu ogranicza dokładność.
- Przy anulowaniu przed pierwszą warstwą bez dowodu ekstruzji wynik może wynieść 0 g, nawet po fizycznym przepłukaniu dyszy.
- Gdy jest 3MF bez pełnej analizy, przy przerwaniu program próbuje zsumować ekstruzję do warstwy zatrzymania. W razie braku danych używa procentu postępu, a przy braku dodatniego procentu może użyć proporcji warstw.
- Bez 3MF serwer może przeliczyć raportowane milimetry na gramy lub skorzystać z raportowanych gramów. Przy przerwaniu może wykorzystać największą zapamiętaną prognozę zużycia, a przy potwierdzeniu rozpoczęcia i braku lepszych danych sam narzut startowy.
- Przy anulowaniu znanym wyłącznie z chmury, bez wiarygodnego miejsca zatrzymania, w historii może widnieć 0 g bez odliczenia. Dostępne są przybliżenia 25/50/75% i własna masa. Zero oznacza tu brak rozliczenia.

## Linia startowa, purge, zmiany AMS i wieża

| Sytuacja | Sposób liczenia |
| --- | --- |
| Prime line i inne podania przed pierwszą warstwą | Przy włączonej analizie dynamicznej suma powyżej 0,5 mm jest przeliczana na masę. Rozstrzygają komendy i pozycja względem znaczników warstw. |
| Kalibracja przepływu | Jeśli wykryto etap kalibracji lub przy braku raportów przygotowania rozpoznano M983, do dynamicznego startu dochodzi domyślnie 0,95 g. To współczynnik, nie odczyt z wagi. |
| Koszt startu | Wynik dynamiczny jest ograniczony do 0,15–8 g. Przy braku wystarczających ruchów lub wyłączonej analizie stosowany jest stały narzut, domyślnie 1,5 g bez dodatkowych 0,95 g. Start obciąża raz szpulę narzędzia rozpoczynającego druk. Bez tej informacji przyjmujemy pierwszą dodatnią pozycję planu. |
| Płukanie przy zmianie koloru, wieża czyszcząca | Rozpoznane ruchy z ekstruzją są częścią długości i mają dodatkowe oznaczenie odpadu. Samo oznaczenie nie tworzy kolejnego odpisu. |
| Dodatkowy koszt AMS | Domyślnie 0,10 g za zmianę. Gdy metadane zawierają ponad 0,05 g purge lub parser rozpoznał ponad 0,5 mm odpadu narzędzia do chwili zatrzymania, dodatek jest wyłączany. Dane chmury są traktowane jako uwzględniające flush. |
| Ręczne ładowanie poza wydrukiem | Włączona funkcja obserwuje wejście i wyjście z etapu 24 podczas bezczynności. Po cyklu przypisuje domyślnie 1 g do rozpoznanej szpuli. Kolejne odliczenia dzieli co najmniej 12 s. |

Przelicznik długości to `mm × π × (średnica w mm / 2)² × gęstość w g/cm³ / 1000`. Dynamiczny start używa średnicy 1,75 mm i gęstości pierwszego materiału. Odczyt długości bez pliku może używać średnicy i gęstości przypisanej szpuli.

**Granice dokładności.** Ruchy przed warstwą pierwszą uczestniczą także w proporcji długości. Dodatkowy start zakłada, że masa podana przez slicer wymaga uzupełnienia. Jeśli własny profil już wlicza ten sam start lub umieszcza linię w innym miejscu, wynik może być zawyżony. Warunkowe makra i faktyczna długość odpadów również mogą odbiegać od analizy pliku. Przy wymianie materiału wykonanej poza obserwacją serwera sprawdź historię.

## Końcowy zapis i autokalibracja

```text
odpis = baza × współczynnik gęstości × (1 + straty % / 100)
        + start + dodatkowe zmiany AMS
```

Współczynnik gęstości to stosunek gęstości szpuli do gęstości slicera, ograniczony do 0,80–1,25. Gdy brak wiarygodnej gęstości slicera lub różnica jest pomijalna, wynosi 1. Domyślne straty to 2%. Ustawienie materiału i odmiany może zastąpić globalne. Dla 120 g, współczynnika 1, strat 2%, stałego startu 1,5 g i braku zmian wychodzi 123,90 g. Kwoty masy są zaokrąglane do setnych grama. Taka precyzja zapisu nie określa dokładności fizycznej.

Domyślnie od wersji 20.0.11 aplikacja rozdziela korekty dla dysz 0,2, 0,4, 0,6 i 0,8 mm. Przy włączonym podziale materiałów PLA Matte na 0,8 mm ma osobny współczynnik. Jeśli go brakuje, aplikacja korzysta z poprzedniej wartości materiału lub wartości ogólnej. Oznaczenie pustej szpuli ani ważenie nie nadpisze współczynników innej dyszy. Historia musi pokrywać zużycie od poprzedniego pomiaru dla jednej średnicy. Przy zmianie dyszy zważ najpierw szpulę. Pomiar po mieszanym okresie rozpocznie nową próbkę bez przypisania różnicy do ostatniej użytej dyszy.

Po ważeniu podaj masę samego filamentu, odejmując tarę szpuli. Przy fizycznym końcu użyj funkcji oznaczenia pustej szpuli. Przy włączonym uczeniu mechanizm porównuje stan teoretyczny przed ograniczeniem do zera z pomiarem. Domyślnie wymaga co najmniej 150 g próbki, odrzuca odchylenie ponad 15% próbki i uwzględnia 30% obserwowanej różnicy procentowej. Dla 970 g naliczonego zużycia i 30 g brakujących do faktycznego zera współczynnik 2% wzrośnie do około 2,93%, o ile próbka kwalifikuje się do uczenia. Przy sprzeczności przypisań najpierw popraw szpulę. Kalibracja wpływa na przyszłe wydruki.

### Przykład kontroli V2 dla A1 mini 0,8 mm

W teście bez dodatkowych strat procentowych drugi filament projektu zaczyna druk na A2. Slicer podaje 50 g przy gęstości 1,10 g/cm³, a szpula ma 1,21 g/cm³. Wynik to 50 × 1,10 + 1,50 za start + 0,10 za powrót na A2, czyli **56,60 g**. Na A4 z pierwotnych 40 g odpada 25% po pominięciu obiektu. Płukanie jest już w masie slicera. Wychodzi **30,00 g**. Historia po ukończeniu zawiera łącznie 86,60 g. To kontrolowany przykład z testu, a nie odczyt z wagi.

## Restart i potwierdzanie wyniku

Od 20.0.7 serwer zachowuje prawidłowo odczytany 3MF w trakcie druku. Przy ponownym uruchomieniu sprawdza wpis, drukarkę, dostępne identyfikatory zadania, płytę, liczbę warstw i sumę SHA-256. Sama nazwa pliku nie wystarcza do wczytania kopii. Starsze zadanie wymaga udanego odczytu pliku w nowej wersji.

- Przy kontynuacji tego samego zadania aplikacja może wznowić obserwację. Dopasowany FINISH pozwala rozliczyć wydruk. Przy ciągłej obserwacji przejście do IDLE z postępem co najmniej 99% może oznaczać ukończenie. Przy pierwszym raporcie po przerwie samo IDLE nawet z ostatnią warstwą wymaga weryfikacji.
- Przy samym IDLE bez wystarczających przesłanek po restarcie plan zostaje do weryfikacji. Rozwiń wpis w Historii, wybierz wynik, użyte szpule i końcową masę dla każdej. Przy anulowaniu bez zużycia wybierz odpowiednią opcję. Podajesz ostateczne gramy bez dodatkowych automatycznych procentów. Jeśli zapas został ręcznie skorygowany, wyłącz jego zmianę.
- Przy potwierdzaniu wyniku po przerwie serwer sprawdza poprzedni stan i zapisane odpisy, a także chroni późniejsze ważenie. Jeżeli ważenie było w środku druku, sprawdź stan po jego zakończeniu.
- Gdy komputer jest wyłączony, sparowany telefon traci połączenie z tym serwerem. Dla ciągłej obserwacji można używać stale działającego Raspberry Pi jako głównego serwera. Wykonaj kopię przed przejściem i unikaj równoległego księgowania tego samego wydruku w dwóch niezależnych bazach.

Kod źródłowy opisanych reguł znajduje się w [analizie G-code](../backend/gcode_analysis.py), [odczycie 3MF](../backend/threemf.py), [obsłudze drukarki](../backend/printer_hub.py), [pulpicie](../backend/core.py), [chmurze](../backend/bambu_cloud.py) oraz [obsłudze historii](../backend/routers/prints.py).
