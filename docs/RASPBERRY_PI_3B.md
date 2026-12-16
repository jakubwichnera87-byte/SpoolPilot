# SpoolPilot TEST na Raspberry Pi

Pi przechowuje wspólny magazyn, historię, przypisania AMS i minutniki. Możesz zamknąć Windows. Zostaw Raspberry Pi włączone i podłączone do sieci drukarki. Do zdalnego korzystania użyj prywatnej sieci Tailscale. Nie przekierowuj portu na routerze do internetu. Lokalny HTTP przesyła klucz bez szyfrowania. W niezaufanej sieci użyj tunelu SSH albo Tailscale.

## Instalacja na Raspberry Pi OS 64-bit

Przygotuj Raspberry Pi 3B, 4 lub 5 z Pythonem 3.11 lub nowszym, zwykłym kontem z dostępem do sudo i połączeniem internetowym do instalacji bibliotek. Na 32-bitowym ARMv7 mogą być potrzebne dodatkowe biblioteki i kompilator.

Synchronizacja nowych operacji z telefonu wymaga TEST 10.0.5 na serwerze. Użyj paczek z tego samego wydania. Podgląd importu JSON wymaga serwera TEST 10.0.4 lub nowszego. Przed aktualizacją zakończ druk, zsynchronizuj telefon i zapisz prywatną kopię poza Pi. Plik może zawierać dane logowania. Po aktualizacji sprawdź stan magazynu w przeglądarce. Jeżeli dane są aktualne, wystarczy połączyć telefon z Pi bez ponownego importu.

1. W GitHub Releases otwórz wydanie oznaczone TEST. Pobierz na Pi pliki `SpoolPilot-Raspberry-Pi-test.tar.gz` oraz `SHA256SUMS.txt` z tego samego wydania. W terminalu przejdź do katalogu z plikami.
2. Sprawdź sumę, zainstaluj zależności i rozpakuj pakiet do nowego katalogu. Zatrzymaj się, jeżeli suma się nie zgadza.

```bash
grep ' SpoolPilot-Raspberry-Pi-test.tar.gz$' SHA256SUMS.txt | sha256sum --check
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip
mkdir -p "$HOME/spoolpilot-test"
tar -xzf SpoolPilot-Raspberry-Pi-test.tar.gz -C "$HOME/spoolpilot-test"
cd "$HOME/spoolpilot-test/SpoolPilot-Raspberry-Pi-test"
bash scripts/install_pi.sh --check
bash scripts/install_pi.sh
python3 scripts/pi_control.py pair
```

Instalator używa gotowego interfejsu tej samej wersji i tworzy wirtualne środowisko Pythona w katalogu programu. Usługa systemd `spoolpilot-test` uruchamia się po restarcie i ma ustawione limity 512 MiB RAM i 85% jednego rdzenia. Zachowaj katalog programu. Dane trafiają do `~/.local/share/spoolpilot-test`. Domyślny port to 8090. Jeśli jest zajęty, użyj np. `SPOOLPILOT_PORT=8092 bash scripts/install_pi.sh` i dopisuj `--port 8092` do poleceń pi_control.py. Nie uruchamiaj dwóch niezależnych serwerów rozliczających te same wydruki.

## Pierwsze połączenie

- **Przeglądarka** — wejdź na adres podany przez `pair` i wklej prywatny klucz. Zalogowana przeglądarka ma dostęp do danych drukarki i konta. Zamknij sesję w Ustawieniach na współdzielonym komputerze.
- **Android** — wyświetl kod QR w Ustawieniach na stronie Pi, zeskanuj go aplikacją TEST i sprawdź stan w zakładce Szpule. W trybie klienta zdalnego połączenie kieruj na Pi. Nie udostępniaj kodu ani zrzutów z kluczem.
- **Windows** — w Ustawieniach otwórz tryb klienta zdalnego, podaj adres Pi i klucz, przetestuj połączenie, zapisz i uruchom aplikację ponownie. W razie problemu możesz pracować przez przeglądarkę.
- **Drukarka** — skonfiguruj ją na serwerze. Dla połączenia lokalnego podaj adres IP, numer seryjny i kod dostępu z drukarki. Dostępne polecenia zależą od modelu, firmware i ustawień Bambu. Konto Bambu Cloud jest opcjonalne dla pracy w LAN. Masa i harmonogram kolorów wymagają danych zadania, np. z pociętego 3MF. Sam procent postępu nie wystarcza do wyznaczenia gramów.

W Ustawieniach zobaczysz architekturę, czas pracy procesu, rozmiar głównego pliku bazy oraz wolne miejsce. Próg ostrzeżenia wynosi 512 MiB. Minutniki suszenia prowadzą ewidencję czasu. Suszarkę obsługuj osobno.

## Dane, kopia i aktualizacja

Zachowaj kopie zarówno z dotychczasowej aplikacji, jak i z Pi. Przywracaj wybraną kopię w Ustawieniach po zakończeniu wydruku. Import może zastąpić dane na serwerze. Nie zakładaj automatycznego scalenia dwóch magazynów. Po imporcie sprawdź szpule, przypisania i historię. W razie zmiany klucza sparuj urządzenia ponownie.

```bash
python3 scripts/pi_control.py status
python3 scripts/pi_control.py backup --out "$HOME/spoolpilot-$(date +%Y%m%d-%H%M%S).db"
systemctl status spoolpilot-test
journalctl -u spoolpilot-test -n 50
sudo systemctl restart spoolpilot-test
```

Kopia SQLite może zawierać klucze i dane logowania. Zabezpiecz ją i przechowuj również poza kartą SD. Zdjęcia, archiwa i załączniki przechowuj osobno lub użyj pełnego archiwum w aplikacji. Polecenie backup najpierw sprawdza kopię SQLite, a potem zapisuje ją bez nadpisywania pliku. Wybierz katalog na systemie plików obsługującym twarde dowiązania, np. ext4. Gotowy plik możesz skopiować na pendrive. Polecenie `python3 scripts/pi_control.py rotate` zmienia klucz dla kolejnych połączeń. Aby rozłączyć wszystkie dotychczasowe sesje, zrestartuj także usługę.

Przed aktualizacją zrób kopię. Rozpakuj nowy pakiet do **nowego katalogu** i uruchom w nim instalator z tym samym kontem i portem. Sprawdź status i historię, zanim usuniesz poprzedni katalog. Aby wyłączyć usługę bez kasowania danych, użyj `sudo systemctl disable --now spoolpilot-test`.

## Building from the test branch

Build the matching PC frontend first with `cd ui && npm ci && npm run build:pc && cd ..`. Then run `python3 scripts/build_pi_bundle.py` from the repository root. The release archive contains the UI and Python server together. A Pi deployment needs neither Git nor Node.js.
