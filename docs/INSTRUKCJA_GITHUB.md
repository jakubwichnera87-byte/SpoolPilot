# 🐙 Instrukcja Publikacji Projektu BambuSpool na GitHubie (Krok po Kroku)

Lokalne repozytorium Git zostało skonfigurowane i zabezpieczone tak, aby **żadne prywatne hasła, tokeny Bambu Cloud, numery seryjne ani baza wydruków (`data/bambuspool.db`) nigdy nie trafiły na serwery GitHuba**.

---

## Sposób 1 (Najprostszy — 60 sekund): Automatyczny Kreator PowerShell

W głównym katalogu projektu uruchom przygotowany skrypt:

```powershell
# Przejdź do katalogu sklonowanego / rozpakowanego projektu BambuSpool:
cd .\bambuspool
.\Publikuj-Na-GitHub.ps1
```

Co zrobi kreator `Publikuj-Na-GitHub.ps1`?
1. Automatycznie przeskanuje listę śledzonych plików Git pod kątem braku sekretów, baz `.db` i kluczy `.keystore`.
2. Przed dołączeniem paczki `dist\BambuSpool-Android.apk` do wydania GitHub Release automatycznie rozpakuje w pamięci archiwum ZIP i sprawdzi `assets/www/seed_bundle.json`, natychmiast blokując publikację, gdyby w środku znajdował się jakikolwiek `token` Bambu Cloud, `access_code`, numer seryjny lub historia wydruków.
3. Sprawdzi autoryzację w narzędziu **GitHub CLI (`gh`)** — w razie potrzeby otworzy w przeglądarce bezpieczną stronę logowania GitHub jednym kodem.
4. Zapyta o nazwę repozytorium (domyślnie `BambuSpool-Ultimate`) oraz widoczność:
   - 🔒 **Prywatne (`Private`)** — widoczne tylko dla właściciela i zaproszonych osób,
   - 🌍 **Publiczne (`Public`)** — gotowe do publikacji jako projekt Open Source / Portfolio (100% bez prywatnych ścieżek i danych!).
5. Utworzy repozytorium na koncie GitHub, wypchnie gałąź `main` i zapyta, czy od razu utworzyć oficjalne wydanie **GitHub Release `v7.0.0`** z instalatorem `BambuSpool-Setup.exe` oraz czystą paczką `BambuSpool-Android.apk`.

---

## Sposób 2 (Ręczny): Przez stronę GitHub.com + terminal Git

1. Wejdź na [https://github.com/new](https://github.com/new), wpisz nazwę np. `BambuSpool-Ultimate`, wybierz **Private** lub **Public** (**nie** zaznaczaj „Add a README file”, ponieważ kompletne `README.md` ze zrzutami ekranu jest już w projekcie) i kliknij **Create repository**.
2. W oknie PowerShell w głównym katalogu projektu wykonaj:
   ```powershell
   git remote add origin https://github.com/TWOJ_LOGIN/BambuSpool-Ultimate.git
   git branch -M main
   git push -u origin main
   ```

---

## Jak zapisywać kolejne zmiany na GitHubie w przyszłości?

Po wprowadzeniu zmian w kodzie wystarczy wykonać 3 komendy:
```powershell
git add .
git commit -m "Opis zmian"
git push
```

---

## Co jest automatycznie chronione przez `.gitignore` oraz kreator Release?

| Chroniony zasób | Mechanizm ochrony |
| :--- | :--- |
| `data/` oraz `*.db*` | Zawiera lokalną bazę SQLite z tokenem Bambu Cloud, kodem dostępu LAN drukarki i historią wydruków — całkowicie ignorowane przez Git. |
| `android/assets/www/seed_bundle.json` | Plik generowany z odizolowanej, pustej bazy tymczasowej podczas `.\build_apk.ps1` i dodatkowo weryfikowany skryptem `Assert-CleanApkForRelease` przed wysyłką na GitHub Releases. |
| `build_tools/` oraz `*.keystore` | Narzędzia kompilatora Android SDK/JDK oraz klucz kryptograficzny podpisu aplikacji. |
| `dist/`, `build/*`, `.venv/` | Duże binaria `.exe` / `.apk` (publikowane w sekcji **GitHub Releases**, a nie w drzewie źródeł). |
