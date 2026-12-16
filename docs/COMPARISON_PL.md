# Jak SpoolPilot 20 rozlicza wydruk

[English](COMPARISON.md) · [Strona główna](../README_PL.md) · [Podręcznik](DOKUMENTACJA_PL.md) · [Testy](TESTING_PL.md)

W małym warsztacie komputer z Windows przygotowuje pliki, Raspberry Pi pilnuje wydruków, a telefon pomaga znaleźć szpulę. Jak zachować prawidłowe przypisanie i zużycie filamentu po zerwaniu połączenia, wymianie szpuli i rozpoczęciu następnego wydruku?

Przegląd z 16 grudnia 2026 r. obejmuje 14 publicznych projektów. Analiza dotyczy dokumentacji, wybranych fragmentów kodu i zgłoszeń użytkowników. Testy wykonaliśmy na SpoolPilot. Nie mierzyliśmy wydajności innych aplikacji na tych samych drukarkach. Przywołane zgłoszenia opisują sytuacje warte sprawdzenia, również te już naprawione przez autorów.

## Dziesięć sytuacji z warsztatu

| Przypadek i źródło | Zachowanie SpoolPilot | Jak sprawdzić |
| --- | --- | --- |
| Broker odpowiada, drukarka milczy. [Bambuddy #3946](https://github.com/maziggy/bambuddy/issues/3946) | Potwierdzenia poleceń i informacje o wersji nie odświeżają czasu ostatniego odczytu. Aplikacja ponawia zapytanie. Rozróżnia przyjęcie kodu LAN i odebranie telemetrii. | [Start i utrata danych](../tests/test_link_v106.py) · [Test LAN](../tests/test_lan_only_emulator_e2e.py) |
| Drukarka jednocześnie zgłasza RUNNING i typ wydruku idle. [ha-bambulab #2446](https://github.com/greghesp/ha-bambulab/issues/2446) | Pulpit zachowuje działający wydruk i uzupełnia tylko te pola, dla których otrzymał dane. | [Diagnostyka](../tests/test_diagnostics20.py) |
| Kolejne zadanie zaczyna się ze starymi licznikami. [SpoolmanSync #83](https://github.com/gibz104/SpoolmanSync/issues/83) | Nowe zadanie zeruje stare liczniki. Identyfikator zadania odróżnia dwa wydruki o tej samej nazwie. W trakcie przygotowania aplikacja pomija stary postęp 99–100%. | [Wspólne raporty](../tests/fixtures/mqtt_ams_telemetry.json) · [Android](../ui/src/standalone/__tests__/offlineParity.test.ts) · [Serwer](../tests/test_golden_fixtures_parity.py) |
| Kończy się materiał, AMS przełącza podajnik, potem wymieniasz kolejną szpulę. [Śledzenie w HaspelSync](https://github.com/Rdiger-36/HaspelSync/blob/main/docs/how-it-works.md) | Łączymy obie zmiany na osi warstw. Dzielimy zużycie według ekstruzji z G-code, a przy braku danych według liczby warstw. Narzut startowy liczymy raz. | [Test trzech szpul](../tests/test_spool_split.py) |
| Darmowa próbka dostała cenę domyślną. [Bambuddy #4011](https://github.com/maziggy/bambuddy/issues/4011) | Statystyki zachowują jawnie wpisaną cenę zero. Przy braku ceny mogą użyć stawki domyślnej. | [Magazyn](../tests/test_restock.py) · [Statystyki](../ui/src/standalone/__tests__/analyticsAndRemoteClient.test.ts) |
| Różne rdzenie i kalibracja zmieniają szacunek zapasu. [Spoolman #1294](https://github.com/Donkie/Spoolman/issues/1294) · [OctoPrint-SpoolManager #342](https://github.com/OllisGit/OctoPrint-SpoolManager/issues/342) | Możesz osobno zapisać tarę, zważyć serię szpul i zachować ostatni rzeczywisty pomiar jako punkt odniesienia. | [Ważenie](../tests/test_weigh_series.py) |
| Porównanie zużycia w czasie. [Spoolman #1352](https://github.com/Donkie/Spoolman/issues/1352) | Wybierz dwie daty i porównaj je z poprzednim okresem tej samej długości. W obu działają te same filtry, m.in. drukarka i status. Przy niepełnych kosztach aplikacja ukrywa różnicę w złotych. | [Daty i CSV](../tests/test_history_range.py) |
| Aktualizacja magazynu w trakcie wpisywania danych. [Spoolman #1307](https://github.com/Donkie/Spoolman/issues/1307) | Formularz wysyła tylko zmienione pola. Jeśli dwa połączone urządzenia zmienią to samo pole, przed zapisem porównasz obie wersje. Równoległe ważenie pozostaje zapisane. | [Dwa formularze i równoczesny zapis](../tests/test_spool_edits20.py) |
| Wielokrotne naliczenie jednego wydruku. [Bambuddy #3947](https://github.com/maziggy/bambuddy/issues/3947) | W naszej próbie znaleźliśmy inną przyczynę podobnego błędu. Przy braku informacji o drukowanej płycie dodanie trzech płyt po 40 g dawało 120 g za jeden wydruk. Program korzysta teraz tylko z masy jednoznacznie wybranej płyty. | [Wybór płyty](../tests/test_active_plate20.py) |
| Przerwany wydruk nadmiernie obciąża materiał podporowy. [Bambuddy #3939](https://github.com/maziggy/bambuddy/issues/3939) | Przy dostępnych danych warstw bazowe zużycie materiału nie przekracza planu. Dla zaplanowanych 0,01 g podpór wynosi zero, gdy druk skończył się przed pierwszym użyciem tego materiału. Rozruch i korekty rozliczamy osobno. | [Przerwanie na każdej warstwie](../tests/test_sliced_partial_progress.py) · [Śladowa ilość podpór](../tests/test_active_plate20.py) |

### Przykład rozliczenia

Slicer przewiduje 100 g jednego koloru. Według zapisów ekstruzji z G-code na trzy szpule przypada odpowiednio 10%, 20% i 70% materiału. Pierwsza szpula się kończy, a zapasową później wymieniasz. Przy dodatku 2% na straty, narzucie 1,50 g na start i bez innych korekt wynik jest następujący.

| Szpula | Udział ze slicera | Start | Odjęto | zł/kg | Koszt |
| --- | ---: | ---: | ---: | ---: | ---: |
| A1 | 10 g | 1,50 g | 11,70 g | 100 | 1,17 zł |
| A2 przed wymianą | 20 g | 0 g | 20,40 g | 0 | 0,00 zł |
| A2 po wymianie | 70 g | 0 g | 71,40 g | 100 | 7,14 zł |
| Razem | 100 g | 1,50 g | 103,50 g | | 8,31 zł |

[Dane testowe](../tests/fixtures/precision_accounting_v2.json) mają różne długości ekstruzji na warstwę. SpoolPilot przyjmuje początek zgłoszonej warstwy jako moment zmiany. Brak raportu, niedostępny plik po cięciu lub zmiana w trakcie długiej warstwy obniżają dokładność. Zważ szpule, jeśli od wyniku zależy następny wydruk.

## Dobierz narzędzie do warsztatu

| Projekt | Kiedy warto go sprawdzić |
| --- | --- |
| [Spoolman](https://github.com/Donkie/Spoolman) · [SpoolmanDB](https://github.com/Donkie/SpoolmanDB) | Potrzebujesz wspólnego API magazynu albo bazy materiałów i producentów. Porównaj [API szpul](https://github.com/Donkie/Spoolman/blob/master/spoolman/api/v1/spool.py) z magazynem i historią w SpoolPilot. |
| [Bambuddy](https://github.com/maziggy/bambuddy) | Zarządzasz flotą i archiwizujesz wydruki. Zobacz też [obsługę MQTT](https://github.com/maziggy/bambuddy/blob/main/backend/app/services/bambu_mqtt.py). |
| [SpoolEase](https://github.com/yanshay/SpoolEase) | Chcesz używać dedykowanego czytnika NFC i [kalibracji wagi](https://github.com/yanshay/SpoolEase/blob/main/core/ui/scale-calibration.slint). SpoolPilot oferuje lokalne etykiety QR, ręczne ważenie i RFID z AMS. |
| [OctoPrint-SpoolManager](https://github.com/OllisGit/OctoPrint-SpoolManager) | Chcesz obsługiwać szpule w OctoPrint. Zobacz [model danych](https://github.com/OllisGit/OctoPrint-SpoolManager/blob/master/octoprint_SpoolManager/models/SpoolModel.py). |
| [SpoolmanSync](https://github.com/gibz104/SpoolmanSync) · [HaspelSync](https://github.com/Rdiger-36/HaspelSync) | Korzystasz już ze Spoolmana. Sprawdź [źródła odczytów](https://github.com/gibz104/SpoolmanSync/blob/main/app/src/lib/usage/printers.ts), [ręczny wybór przy RFID](https://github.com/gibz104/SpoolmanSync/issues/104) oraz [stan zadania](https://github.com/Rdiger-36/HaspelSync/blob/main/src/printstate.js). W SpoolPilot możesz zablokować ręczne przypisanie. |
| [ha-bambulab](https://github.com/greghesp/ha-bambulab) · [Home Assistant flows](https://github.com/WolfwithSword/Bambu-HomeAssistant-Flows) | Tworzysz panel Home Assistant lub automatyzacje Node-RED. Zobacz [klienta drukarki](https://github.com/greghesp/ha-bambulab/blob/main/custom_components/bambu_lab/pybambu/bambu_client.py). |
| [Bambu Filament Tracker](https://github.com/EBTEAM3/Bambu-Filament-Tracker) | Szukasz lokalnej strony śledzącej filament przez MQTT Bambu Cloud. |
| [BambuHelper](https://github.com/Keralots/BambuHelper) · [Bambu Bar](https://github.com/clever-mechanisms/bambu-bar) | Chcesz mieć ekran ESP32 lub mały monitor na pulpicie, również w macOS. |
| [Spooler v2](https://github.com/spooler-v2/spooler-v2) | Masz drukarki Elegoo Centauri Carbon z Canvas i potrzebujesz kolejki. SpoolPilot 20 koncentruje się na Bambu Lab. |
| [Bambu Studio](https://github.com/bambulab/BambuStudio) | Przygotowujesz profile, tniesz model i sprawdzasz ruchy głowicy. Używaj slicera razem ze SpoolPilot i zweryfikuj zmodyfikowany plik przed drukiem. |

Powyższe odnośniki prowadzą do materiałów źródłowych. Obsługiwane integracje znajdziesz w podręczniku. Czas połączenia zależy od firmware, sieci, serwera i ustawień oszczędzania energii w Androidzie.
