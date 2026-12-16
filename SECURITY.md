# Security · Bezpieczeństwo

[Polski](#pl) · [English](#en) · [SpoolPilot](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest)

<a id="en"></a>
## Protect your installation

Use the current stable release. Check the [migration guide](docs/DOCUMENTATION_EN.md#install) before updating older versions. TEST and alpha packages are development builds.

- **Trusted network** · Keep the server on a private network. The local HTTP service does not encrypt traffic. For remote use, connect over an encrypted private VPN. Do not forward the server or printer ports to the internet. On the desktop some read endpoints can be public on the reachable network. The Pi checks remote sessions separately.
- **Access** · Protect the printer access code, pairing QR, URLs, tokens and Pi key as passwords. A paired client can modify records and may be able to control the printer. Revoke lost access and pair again. Protect the OS login and lock shared devices.
- **Data** · Protect the local database, phone, exports, backups, logs, G-code and photos. Use encrypted storage. The optional Cloud connection communicates with Bambu Lab. Release checks contact GitHub. Review a file in a slicer and check the printer before starting a job.
- **Downloads** · Use the [official release](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest) and compare the file hash with `SHA256SUMS.txt`. A matching checksum detects a changed download. Android also checks the signing key during an update. Never uninstall the only copy of your data to bypass a signature warning.

### Report a vulnerability

Use [GitHub private reporting](https://github.com/jakubwichnera87-byte/SpoolPilot/security/advisories/new) when available, or contact the maintainer privately. Include version, platform, impact and minimal steps using fabricated data. Remove credentials, account names, serial numbers, addresses and QR codes. Avoid posting private details in issues, pull requests or public logs.

<a id="pl"></a>
## Jak zabezpieczyć instalację

Korzystaj z bieżącej wersji stabilnej. Przed aktualizacją starszej wersji przeczytaj [opis migracji](docs/DOKUMENTACJA_PL.md#install). Pakiety TEST i alpha są przeznaczone do prac rozwojowych.

- **Zaufana sieć** · Trzymaj serwer w sieci prywatnej. Lokalna usługa HTTP nie szyfruje ruchu. Zdalnie łącz się przez szyfrowany, prywatny VPN. Nie przekierowuj portów serwera ani drukarki do internetu. Część odczytów z wersji komputerowej może być dostępna w sieci. Pi osobno weryfikuje zdalne sesje.
- **Dostęp** · Chroń kod LAN, kod QR i link parowania, tokeny oraz klucz Pi tak jak hasła. Sparowane urządzenie może zmieniać dane i zależnie od konfiguracji sterować drukarką. Po utracie urządzenia unieważnij jego dostęp i powtórz parowanie. Chroń konto systemowe i blokuj współdzielone urządzenia.
- **Dane** · Chroń bazę, telefon, eksporty, kopie, dzienniki, G-code i zdjęcia. Używaj szyfrowanego nośnika. Opcjonalna obsługa chmury łączy się z Bambu Lab. Przy sprawdzaniu aktualizacji aplikacja łączy się z GitHubem. Przed rozpoczęciem zadania obejrzyj plik w programie do cięcia i sprawdź drukarkę.
- **Pliki** · Pobieraj [oficjalne wydanie](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest) i porównuj skrót pliku z `SHA256SUMS.txt`. Suma kontrolna wykrywa zmianę pobranego pliku. Android dodatkowo sprawdza klucz podpisu przy aktualizacji. Nie odinstalowuj jedynej kopii danych w celu obejścia ostrzeżenia o podpisie.

### Zgłoszenie podatności

Jeśli jest dostępny, użyj [prywatnego formularza GitHuba](https://github.com/jakubwichnera87-byte/SpoolPilot/security/advisories/new) lub skontaktuj się prywatnie z opiekunem projektu. Podaj wersję, platformę, możliwe skutki i minimalny przykład ze sztucznymi danymi. Usuń dane logowania, nazwy kont, numery seryjne, adresy i kody QR. Nie publikuj poufnych szczegółów w zgłoszeniach, propozycjach zmian ani publicznych dziennikach.
