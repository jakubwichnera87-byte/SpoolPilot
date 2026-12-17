# Serwer Raspberry Pi · SpoolPilot 20.0.5

[English](RASPBERRY_PI_EN.md) · [Podręcznik](https://github.com/jakubwichnera87-byte/SpoolPilot/blob/main/docs/DOKUMENTACJA_PL.md) · [Pobierz](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/v20.0.5)

Pi przechowuje bazę, historię wydruków, przypisania AMS i minutniki suszenia. Możesz wyłączyć komputer z Windows. Zostaw Pi włączone i podłączone do sieci drukarki. Ten sam wydruk powinien rozliczać jeden serwer.

## 1. Przygotowanie

Przygotuj Raspberry Pi 3B, 4 lub 5 z 64-bitowym Raspberry Pi OS, systemd, Pythonem 3.11 lub nowszym, wolnym miejscem i zwykłym kontem z dostępem do sudo. Do instalacji pakietów potrzebujesz internetu. Użyj krótkiej ścieżki bez spacji i znaków specjalnych. Zadbaj o zasilanie i nośnik danych. Testy ARM64 wykonano w emulatorze. Inne konfiguracje, w tym 32-bitowy ARM, mogą wymagać dodatkowych narzędzi do kompilacji.

Przed zmianą wersji zakończ druk, zsynchronizuj oczekujące operacje z telefonu i wyeksportuj JSON. Przechowuj prywatną kopię poza kartą SD. Plik JSON lub SQLite może zawierać hasła, tokeny i kody drukarki.

- Wersja stabilna domyślnie używa usługi `spoolpilot-stable` i katalogu `~/.local/share/spoolpilot-stable`. Przy aktualizacji zachowaj to samo konto, port i katalog danych.
- Starsza usługa TEST używa nazwy `spoolpilot-test` i własnego katalogu. Zrób jej kopię. Przed ponownym użyciem portu 8090 zatrzymaj usługę i wyłącz jej autostart poleceniem `sudo systemctl disable --now spoolpilot-test`. Zachowaj stary katalog. Przenieś dane przez podgląd importu JSON w Ustawieniach. Nie uruchamiaj dwóch usług śledzących ten sam wydruk.
- Własny katalog lub port ustaw przed instalacją przez `SPOOLPILOT_DATA_DIR` lub `SPOOLPILOT_PORT`. Podaj pełną ścieżkę do prywatnego katalogu i wolny port z zakresu 1024–65535. W kolejnych sesjach ustaw te same zmienne lub dodaj `--port` do polecenia narzędzia.

## 2. Instalacja

Pobierz `SpoolPilot-Raspberry-Pi-v20.0.5.tar.gz` i `SHA256SUMS.txt` z tego samego wydania. W katalogu z oboma plikami sprawdź archiwum.

```bash
grep ' SpoolPilot-Raspberry-Pi-v20.0.5.tar.gz$' SHA256SUMS.txt | sha256sum --check
```

Kontynuuj wyłącznie po pomyślnej weryfikacji. Poniższe polecenia przygotują nowy katalog z aplikacją. Wykonuj je po kolei w jednym terminalu. W razie błędu zatrzymaj się na tym kroku. Przed ostatnim poleceniem sprawdź wyświetlone ustawienia usługi.

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip
target="$(mktemp -d "$HOME/spoolpilot-20.XXXXXX")"
tar -xzf SpoolPilot-Raspberry-Pi-v20.0.5.tar.gz -C "$target"
cd "$target/SpoolPilot-Raspberry-Pi"
export SPOOLPILOT_LANG=pl
bash scripts/install_pi.sh --check
bash scripts/install_pi.sh --print-unit
bash scripts/install_pi.sh
```

Instalator korzysta z gotowego interfejsu, tworzy środowisko `.venv`, instaluje pakiety Pythona, rejestruje usługę z autostartem i czeka na odpowiedź serwera. Zachowaj katalog z rozpakowanym programem. Usługa systemd uruchamia z niego aplikację.

## 3. Połączenie

W katalogu programu wykonaj poniższe polecenia. Nie udostępniaj wyświetlonego klucza.

```bash
python3 scripts/pi_control.py status
python3 scripts/pi_control.py pair
```

1. Na zaufanym urządzeniu otwórz podany adres, zwykle `http://<IP-Pi>:8090`. Wpisz klucz na stronie logowania. Na współdzielonym urządzeniu wyloguj się w Ustawieniach.
2. W przeglądarce otwórz Ustawienia i dodaj drukarkę. Podaj IP, numer seryjny i kod dostępu LAN. Na Pulpicie sprawdź wiek ostatniego odczytu. Do telemetrii w LAN nie potrzebujesz konta w chmurze.
3. Na Androidzie zeskanuj kod parowania serwera z Ustawień. Na Windows w trybie klienta zdalnego wpisz adres Pi i klucz, przetestuj połączenie, zapisz i uruchom aplikację ponownie. Porównaj aktywną drukarkę i magazyn na obu ekranach.
4. Polecenie `python3 scripts/pi_control.py rotate` unieważnia stary klucz. Zaloguj się ponownie i sparuj zaufane urządzenia nowym kluczem.

Lokalny HTTP przesyła dane bez szyfrowania. Ogranicz dostęp do zaufanych urządzeń. Poza warsztatem użyj prywatnej sieci VPN, np. Tailscale, lub tunelu SSH. Nie przekierowuj portu usługi do publicznego internetu.

## 4. Kopia i aktualizacja

```bash
python3 scripts/pi_control.py backup --out "$HOME/spoolpilot-$(date +%Y%m%d-%H%M%S).db"
```

Polecenie weryfikuje pobrany plik SQLite i odmawia nadpisania istniejącego pliku. Zapisz kopię poza Pi. Osobno zabezpiecz zdjęcia i archiwa z katalogu danych. Do przenoszenia między instalacjami używaj eksportu JSON. Raport CSV nie wystarcza do odtworzenia bazy.

Przy następnym wydaniu stabilnym pobierz odpowiednią paczkę i sumy kontrolne, zmień nazwy plików w kroku 2 i powtórz instalację w nowym katalogu. Jeżeli usługa działa, instalator wykona dodatkową kopię bazy. Po aktualizacji sprawdź wersję, magazyn, przypisania i ostatni wydruk. Aby wrócić do poprzedniej wersji, zatrzymaj usługę, zachowaj bieżące dane i przywróć pasującą kopię sprzed aktualizacji do osobnego katalogu dla starszej wersji.

## 5. Rozwiązywanie problemów

Pierwsze dwa polecenia służą do diagnostyki. Z restartem poczekaj do zakończenia wydruku.

```bash
systemctl status spoolpilot-stable --no-pager
journalctl -u spoolpilot-stable -n 50 --no-pager
sudo systemctl restart spoolpilot-stable
```

| Objaw | Co sprawdzić |
| --- | --- |
| Strona się nie otwiera | Sprawdź usługę, IP, port, zaporę i izolację klientów Wi-Fi. Użyj tego samego portu w narzędziu i na serwerze. |
| Serwer odrzuca klucz | Pobierz klucz parowania działającej usługi. Kod dostępu drukarki to osobne poświadczenie. |
| Niepełne informacje o wydruku | Sprawdź świeżość raportu MQTT i dostępność pliku po cięciu. W modelach z serii H2 i P2 plik może znajdować się tylko w wewnętrznej pamięci drukarki. |
| Mało wolnego miejsca | Ustawienia pokazują wolne miejsce i rozmiar bazy. Poniżej 512 MiB przenieś zabezpieczone archiwa poza kartę SD i sprawdź ponownie. |

Aby wyłączyć usługę i autostart z zachowaniem danych, użyj `sudo systemctl disable --now spoolpilot-stable`. Polecenie `sudo systemctl enable --now spoolpilot-stable` uruchomi ją ponownie.
