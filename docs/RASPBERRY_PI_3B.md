# SpoolPilot 24/7 na Raspberry Pi 3B / 4 / 5 (bez LAN Only!)

SpoolPilot potrafi działać **24/7 jako lekki serwer headless na Raspberry Pi 3B (1 GB RAM)** — dzięki temu **Twój komputer PC może być całkowicie wyłączony**, a aplikacja na Androidzie oraz przeglądarka mają stały dostęp do:
- pełnej telemetrii Bambu Cloud **bez włączania trybu LAN Only** (nadal działa Bambu Handy i Bambu Studio w chmurze!),
- automatycznego odejmowania zużycia filamentu i historii wydruków 24/7,
- **G-code Studio Wizard** na telefonie przez LAN lub **Tailscale** nawet przy wyłączonym komputerze PC,
- **Backup-Aware AMS Auto-Refill** (brak fałszywych alarmów, gdy w innym slocie AMS jest zapasowa szpula),
- parowania telefonu jednym skanem kodu QR.

---

## Szybka instalacja (1 komenda na Raspberry Pi OS)

Zaloguj się przez SSH na Raspberry Pi i uruchom:

```bash
curl -fsSL https://raw.githubusercontent.com/jakubwichnera87-byte/SpoolPilot/alpha/scripts/install_pi.sh | bash
```

*(Lub jeśli masz już sklonowane repozytorium: `bash scripts/install_pi.sh`.)*

### Co robi instalator (`scripts/install_pi.sh`)?
1. Wykrywa model Raspberry Pi i sprawdza RAM/Swap (dla Pi 3B z 1 GB RAM podpowiada 1 GB swapu).
2. Instaluje lekkie pakiety z [`requirements-pi.txt`](../requirements-pi.txt) (bez `pywebview`, `pystray` i `PyInstaller`) — zużycie RAM serwera to ok. **70–110 MB**.
3. Używa gotowego, zbudowanego interfejsu `frontend/dist/` — Raspberry Pi **nie musi budować Node.js/Vite**.
4. Tworzy i uruchamia usługę `systemd` (`spoolpilot.service`) z:
   - `SPOOLPILOT_HEADLESS=1`
   - `SPOOLPILOT_HOST=0.0.0.0`, `SPOOLPILOT_PORT=8090`
   - limitem `MemoryMax=512M` i automatycznym restartem po restarcie Pi.
5. Wyświetla adresy **LAN** oraz **Tailscale** (jeśli Tailscale jest zainstalowany).

---

## Konfiguracja po instalacji (2 minuty)

1. Otwórz w przeglądarce adres wyświetlony po instalacji, np. `http://<IP_RASPBERRY>:8090`.
2. Wejdź w **Ustawienia → Bambu Cloud** i zaloguj się na konto Bambu Lab — **nie trzeba włączać LAN Only** na drukarce.
3. W **Ustawienia → Parowanie z telefonem** zeskanuj kod QR w aplikacji **SpoolPilot na Androidzie**.
4. *(Opcjonalnie do dostępu spoza domu)* Zainstaluj [Tailscale](https://tailscale.com/download/linux) na Raspberry Pi i na telefonie, a następnie sparuj adres Tailscale (`100.x.y.z:8090`).

---

## Przydatne komendy administracyjne

```bash
# Status usługi i bieżące zużycie RAM
sudo systemctl status spoolpilot

# Podgląd logów na żywo
journalctl -u spoolpilot -f

# Restart po aktualizacji
sudo systemctl restart spoolpilot

# Szybki test zdrowia i pamięci z API
curl -s http://127.0.0.1:8090/api/system/info | python3 -m json.tool
```

---

## English Quick Summary

Run SpoolPilot 24/7 on a **Raspberry Pi 3B (1 GB RAM)** without enabling LAN Only mode on your Bambu Lab printer:

```bash
curl -fsSL https://raw.githubusercontent.com/jakubwichnera87-byte/SpoolPilot/alpha/scripts/install_pi.sh | bash
```

- Uses minimal `requirements-pi.txt` (~70–110 MB RAM, no GUI packages, no Node.js build on Pi).
- Installs a `systemd` unit (`spoolpilot.service`) with `SPOOLPILOT_HEADLESS=1`, `MemoryMax=512M`, and automatic restart.
- Pair your Android app once via QR code (LAN or Tailscale) to keep live cloud telemetry, 24/7 print tracking, and G-code Studio Wizard available even while your PC is turned off.
