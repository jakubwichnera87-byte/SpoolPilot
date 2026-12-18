# SpoolPilot 20.0.10 · TEST

[Najnowsza wersja stabilna](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest)

**Polski · [English](README.md)** &nbsp; / &nbsp; [Opis 20.0.10](docs/releases/v20.0.10.md) · [Dokumentacja](docs/README.md) · [Raspberry Pi](docs/RASPBERRY_PI_3B.md) · [Co się zmieniło](docs/releases/v20.0.10.md)

**Znajdź szpulę, sprawdź, czy wystarczy materiału, i obserwuj wydruk na telefonie.** SpoolPilot łączy podgląd drukarek Bambu Lab, przypisania AMS, magazyn filamentu i koszty wydruków na Windows, Androidzie i Raspberry Pi.

[![Postęp wydruku, kolejna zmiana koloru, dostępny filament i sloty AMS](docs/screenshots/dashboard-pl.png)](docs/DOKUMENTACJA_PL.md)

*SpoolPilot 20 z emulowaną drukarką P1S. Na aktywnej szpuli pozostało około 726 g. Po wydruku powinno zostać 712 g. Następna zmiana koloru wypada na czwartej warstwie.*

## Pliki 20.0.10 po publikacji

| Urządzenie | Pobierz | Pierwszy krok |
| --- | --- | --- |
| Windows 10/11 x64 | [Instalator Windows · EXE](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v20.0.10/SpoolPilot_Setup_v20.0.10.exe) | Uruchom instalator i otwórz SpoolPilot. Okno aplikacji korzysta z WebView2. |
| Android 8 lub nowszy | [Aplikacja Android · APK](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v20.0.10/SpoolPilot-v20.0.10.apk) | Zainstaluj APK. Wybierz pracę samodzielną lub sparuj telefon z PC albo Pi. Aktualizuj Android System WebView. |
| Raspberry Pi OS 64-bit | [Serwer · TAR.GZ](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v20.0.10/SpoolPilot-Raspberry-Pi-v20.0.10.tar.gz) | Zainstaluj serwer według [instrukcji dla Pi](docs/RASPBERRY_PI_3B.md). Może działać po wyłączeniu komputera. |

[Podręcznik offline · ZIP](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v20.0.10/SpoolPilot-Guide-v20.0.10.zip) · [Sumy kontrolne SHA-256](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v20.0.10/SHA256SUMS.txt) · [Weryfikacja i migracja](docs/DOKUMENTACJA_PL.md#install) · [Kod i rozwój](CONTRIBUTING.md#pl)

> [!IMPORTANT]
> **Przechodzisz z 9.5.8 lub TEST?** Poczekaj na zakończenie druku, zsynchronizuj oczekujące zmiany z telefonu i zapisz prywatną kopię. Aplikacja Android TEST i usługa Pi TEST mają osobne dane. Zachowaj starą instalację do sprawdzenia magazynu i historii w wersji stabilnej. Kopia może zawierać kody dostępu i tokeny konta.

## Pierwsze połączenie

1. Podłącz drukarkę i serwer do tej samej zaufanej sieci. Odczytaj z drukarki adres IP, numer seryjny i kod dostępu LAN.
2. Otwórz **Ustawienia → Dodaj drukarkę**. Wybierz model i rodzaj AMS. Wpisz trzy odczytane wartości, użyj testu połączenia, jeśli jest dostępny, i zapisz ustawienia. Do lokalnego podglądu nie potrzebujesz konta w chmurze.
3. Na **Pulpicie** sprawdź wiek ostatniego odczytu. Porównaj temperaturę z odczytem na drukarce. Jeśli połączenie działa, a brakuje danych, sprawdź numer seryjny i [instrukcję połączenia](docs/DOKUMENTACJA_PL.md#connect).
4. W zakładce **Szpule** dodaj rzeczywistą szpulę i podaj masę pustego rdzenia. Przypisz ją do właściwego slotu lub podajnika zewnętrznego. Sprawdź podgląd w slicerze przed uruchomieniem druku.

## Na ile wydruków wystarczy szpula?

W **Szpule → Filtry** wpisz zużycie ze slicera razem z odpadem i ustaw zapas. Jeżeli jeden wydruk wymaga 125 g, a chcesz zostawić 45 g zapasu, ze szpuli 608 g wykonasz **cztery kopie**. Zapas liczymy raz na szpulę. Możesz przełączyć jednostkę na metry.

[![Jasny motyw magazynu z miejscem przechowywania, liczbą kopii, długością i masą pozostałego filamentu](docs/screenshots/inventory-pl.png)](docs/DOKUMENTACJA_PL.md#stock)

- **Przy regale** wydrukuj etykiety QR na A4 lub rolce 50 × 25 mm. Zeskanuj etykietę, wczytaj zdjęcie albo wpisz krótki kod. Działa również bez internetu.
- **Podczas druku** obserwuj wiek odczytu, warstwę, temperatury, zmiany koloru i prognozę zapasu. Dostępne polecenia zależą od modelu i firmware.
- **Po zakończeniu** sprawdź zużycie, energię i nieudane wydruki. Porównaj dwa okresy, zapisz notatki, wyeksportuj wyniki do CSV i zaplanuj serwis.

### Ograniczenia

Domyślnie komputer i Pi zapisują dane w lokalnej bazie SQLite. Samodzielna aplikacja na telefonie ma własny magazyn danych. Do funkcji wymagających slicera potrzebuje połączenia z serwerem. Dostęp do plików, danych AMS, poleceń sterujących i historii w chmurze zależy od konfiguracji i firmware. Szacunki zużycia mogą różnić się od wyniku ważenia. Korzystaj z prywatnej sieci LAN lub VPN i chroń kody parowania.

| Czytaj dalej | Zawartość |
| --- | --- |
| [Podręcznik](docs/DOKUMENTACJA_PL.md) | Pięć zakładek, synchronizacja telefonu, etykiety, koszty, odzyskiwanie danych i diagnostyka |
| [Porównanie projektów](docs/COMPARISON_PL.md) | Czternaście projektów, dziesięć przypadków testowych i rozliczenie trzech szpul |
| [Testy i kontrola na sprzęcie](docs/TESTING_PL.md) | Powtarzalne próby i różnice między symulacją a testem fizycznej drukarki |
| [Diagnostyka](docs/DOKUMENTACJA_PL.md#help) · [Zgłoś problem](https://github.com/jakubwichnera87-byte/SpoolPilot/issues/new/choose) | Problemy z połączeniem, synchronizacją, AMS lub aktualizacją |
| [Bezpieczeństwo](SECURITY.md#pl) · [Historia zmian](CHANGELOG_PL.md) · [Licencja MIT](LICENSE) | Ochrona danych, starsze wydania i licencja |

SpoolPilot jest niezależnym projektem. Nazwy i produkty Bambu Lab należą do ich właścicieli.
