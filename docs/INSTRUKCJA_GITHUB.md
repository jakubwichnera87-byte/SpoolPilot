# 🐙 Instrukcja Publikacji Projektu BambuSpool na GitHubie (Krok po Kroku)

Twoje lokalne repozytorium Git zostało już zainicjalizowane i zabezpieczone tak, aby **żadne prywatne hasła, tokeny Bambu Cloud, numery seryjne ani baza wydruków (`data/bambuspool.db`) nigdy nie trafiły na serwery GitHuba**.

---

## Sposób 1 (Najprostszy — 60 sekund): Automatyczny Kreator PowerShell

W głównym folderze projektu uruchom przygotowany skrypt:

```powershell
cd "C:\Users\jakub\.gemini\antigravity\scratch\bambuspool"
.\Publikuj-Na-GitHub.ps1
```

Co zrobi kreator `Publikuj-Na-GitHub.ps1`?
1. Automatycznie przeskanuje listę plików Git pod kątem braku sekretów, baz `.db` i kluczy `.keystore`.
2. Sprawdzi, czy jesteś zalogowany w narzędziu **GitHub CLI (`gh`)** — jeśli nie, otworzy w przeglądarce bezpieczną stronę logowania GitHub jednym kodem.
3. Zapyta Cię o nazwę repozytorium (domyślnie `BambuSpool-Ultimate`) oraz widoczność:
   - 🔒 **Prywatne (`Private`)** — widoczne tylko dla Ciebie i zaproszonych osób,
   - 🌍 **Publiczne (`Public`)** — świetne jako projekt portfolio / Open Source (kod jest w 100% oczyszczony z Twoich danych prywatnych!).
4. Utworzy repozytorium na Twoim koncie GitHub, wypchnie gałąź `main` i zapyta, czy od razu utworzyć oficjalne wydanie **GitHub Release `v7.0.0`** z instalatorem `BambuSpool-Setup.exe` oraz czystą paczką `BambuSpool-Android.apk`!

---

## Sposób 2 (Ręczny): Przez stronę GitHub.com + terminal Git

1. Wejdź na [https://github.com/new](https://github.com/new), wpisz nazwę np. `BambuSpool-Ultimate`, wybierz **Private** lub **Public** (**nie** zaznaczaj „Add a README file”, ponieważ masz już bogate `README.md` lokalnie!) i kliknij **Create repository**.
2. W oknie PowerShell w folderze projektu wykonaj:
   ```powershell
   cd "C:\Users\jakub\.gemini\antigravity\scratch\bambuspool"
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

## Co jest automatycznie chronione przez `.gitignore`?

| Ignorowana ścieżka | Dlaczego nie trafia na GitHub? |
| :--- | :--- |
| `data/` oraz `*.db*` | Zawiera Twoją prywatną bazę SQLite z tokenem Bambu Cloud, kodem dostępu LAN drukarki i historią wydruków. |
| `android/assets/www/seed_bundle.json` | Plik tymczasowy generowany podczas budowania APK (w repozytorium znajduje się wyłącznie bezpieczny szablon `seed_bundle.example.json`). |
| `build_tools/` oraz `*.keystore` | Narzędzia kompilatora Android SDK/JDK oraz klucz kryptograficzny podpisu aplikacji. |
| `dist/`, `build/*`, `.venv/` | Duże pliki binarne `.exe` / `.apk` (publikuje się je w zakładce **Releases** na GitHubie, a nie bezpośrednio w drzewie kodu). |

> **Wskazówka dotycząca publikacji pliku `BambuSpool-Android.apk` w GitHub Releases:**
> Skrypt `.\build_apk.ps1` w wersji `v7.0.0` domyślnie czyści z paczki `.apk` prywatne tokeny i adresy IP, więc plik `dist\BambuSpool-Android.apk` możesz bezpiecznie dołączyć do publicznego wydania GitHub Release!
