# SpoolPilot v9.0.0 — Skupione Centrum Warsztatu Bambu Lab (PC Windows + Android)

> **Lokalny nadzór drukarek Bambu Lab, precyzyjne liczenie filamentu v2, magazyn szpul AMS, G-code Studio, wyszukiwarka 3D i natywny Android Companion — zero abonamentów, zero zbędnego balastu.**
>
> 📖 **Pełna dokumentacja:** [Instrukcja Obsługi PL (DOKUMENTACJA_PL.md)](docs/DOKUMENTACJA_PL.md) • [English Manual (DOCUMENTATION_EN.md)](docs/DOCUMENTATION_EN.md) • [English README](README.md)

## Co zawiera SpoolPilot v9.0.0
- **Rdzeń Bambu Lab (8 presetów — A1 mini, A1, P1P, P1S, X1C, X1E, H2D, H2D Laser):** LAN MQTT z automatycznym trybem **Cloud-Safe / Pełny LAN**, Bambu Cloud + Cloud Catch-Up, LAN Auto-Discovery, kamera na żywo (TLS 6000 / RTSPS), hybrydowe chłodzenie stołu PEI, oś zmian koloru AMS, mruganie LED i auto-zdjęcie po druku.
- **Precyzyjne Liczenie Filamentu v2 i Magazyn Szpul:** analiza `.gcode.3mf` po FTPS (`dynamic_gcode_overhead` + `M983`), ręczny Load/Purge (`stg_cur==24`), korekta gęstości, samokalibracja EMA per materiał, kalibracja tary 1000 g, moduł suszenia, Lista Zakupów z Burn-Rate oraz importery **Bambuddy** i **Spoolman**.
- **G-code Studio (PC + Android Offline):** 81 presetów G-code/3MF + Combos (na wgranych plikach, bez konfliktujących profili dysz i filamentów), Kreator Start/End G-code + Diff, Menedżer profili, Wieże kalibracyjne, Inspektor X-Ray (10 reguł), Planer warstw, Kompozytor Melodii M1006 + RTTTL, 4 makra serwisowe, ściągawka 25 komend oraz **53 dwujęzyczne poradniki 3D (PL + EN)**.
- **Wyszukiwarka 3D, Rekomendacje, RPG, Serwis i Statystyki:** meta-wyszukiwarka 6+1 silników (otwieranie linków w przeglądarce), spersonalizowane propozycje, 48 kategorii, 264 pomysły, RPG MAX, harmonogram konserwacji z motogodzinami, licznik mycia PEI i heatmapa 7×4.
- **Android Companion (`versionCode 189`):** parowanie QR w 1 sekundę, 4 tryby sieciowe (Wi-Fi LAN / Tailscale / 4G-5G Cloud / Offline Direct LAN MQTT), pasek ekranu blokady, **4 natywne widżety**, 1-klik Bambu Handy, backupy SAF i pełne G-code Studio Offline.
- **Powiadomienia, Kopie Zapasowe i Auto-Updater:** Windows Toast, powiadomienia w aplikacji, `ntfy.sh`, Cisza Nocna, atomowe kopie `.zip` SHA-256 + replikacja do lokalnych folderów chmur (Dokumenty, Google Drive, OneDrive, Dropbox, MEGA) oraz aktualizator GitHub Releases (Stable / Alpha).

## Uruchomienie developerskie
```bash
pip install -r requirements.txt
python run_server.py
```
Otwórz `http://127.0.0.1:8090` (lub uruchom `python desktop_app.py` na Windows).
