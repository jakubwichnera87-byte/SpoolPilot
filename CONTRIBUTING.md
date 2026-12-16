# Contributing · Współpraca

[Polski](#pl) · [English](#en) · [Architecture](AGENTS.md)

<a id="en"></a>
## Run and test a change

Follow [the setup and verification guide](docs/TESTING.md). Use a separate development profile with Python 3.12 and Node.js 22. For the native desktop shell also install `requirements.txt`. After the dual build, run the following in a Bash shell with the virtual environment active and open [the local server](http://127.0.0.1:8090). Keep the temporary directory private.

```bash
export SPOOLPILOT_DATA_DIR="$(mktemp -d)"
export SPOOLPILOT_NO_AUTO_CONNECT=1
python run_server.py
```

1. Reproduce the problem with a small synthetic fixture. Add a regression test for the expected outcome.
2. Keep the two interface languages in sync. For shared accounting, RFID and printer state, run the same fixtures through Python and TypeScript. Keep the Android asset a single classic script bundle.
3. Run the full checks in [AGENTS.md](AGENTS.md). Include the generated Android HTML when the UI changes. Exclude real databases, job files, logs, exports, signing keys, secrets and local seed data.
4. Describe the affected mode, device and before/after result in the pull request. Include sanitized screenshots for UI changes. State which checks used a simulator. Report sensitive problems [privately](SECURITY.md#en).

<a id="pl"></a>
## Jak uruchomić i przetestować zmianę

Skorzystaj z [instrukcji instalacji i testów](docs/TESTING_PL.md). Przygotuj osobny profil roboczy z Pythonem 3.12 i Node.js 22. Do aplikacji okienkowej doinstaluj zależności z `requirements.txt`. Po zbudowaniu obu wariantów interfejsu uruchom poniższe polecenia w powłoce Bash z aktywnym środowiskiem wirtualnym. Otwórz [lokalny serwer](http://127.0.0.1:8090). Chroń katalog tymczasowy.

```bash
export SPOOLPILOT_DATA_DIR="$(mktemp -d)"
export SPOOLPILOT_NO_AUTO_CONNECT=1
python run_server.py
```

1. Odtwórz problem na małym, sztucznym zestawie danych. Dodaj test, który sprawdza oczekiwany wynik.
2. Zachowaj zgodność wersji polskiej i angielskiej. Przy zmianach rozliczeń, RFID i stanu drukarki sprawdź te same dane w Pythonie i TypeScripcie. Android potrzebuje jednego pliku HTML z klasycznym skryptem.
3. Wykonaj pełne testy opisane w [AGENTS.md](AGENTS.md). Po zmianach interfejsu dołącz wygenerowany HTML Androida. Pomiń prawdziwe bazy, pliki wydruków, dzienniki, eksporty, klucze podpisu, hasła i lokalne dane początkowe.
4. W propozycji zmian podaj tryb, urządzenie i wynik przed poprawką oraz po niej. Do zmian wyglądu dołącz zrzuty bez prywatnych danych. Zaznacz, które próby korzystały z symulatora. Problemy z bezpieczeństwem [zgłaszaj prywatnie](SECURITY.md#pl).
