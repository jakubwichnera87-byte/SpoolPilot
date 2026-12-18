# SpoolPilot 20.0.10 · TEST

[Latest stable release](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/latest)

**[Polski](README_PL.md) · English** &nbsp; / &nbsp; [20.0.10 notes](docs/releases/v20.0.10.md) · [Documentation](docs/README.md) · [Raspberry Pi](docs/RASPBERRY_PI_EN.md) · [What changed](docs/releases/v20.0.10.md)

**Find a reel, check if it will last and follow the print from your phone.** SpoolPilot brings Bambu Lab printer status, AMS assignments, filament inventory and job costs together on Windows, Android and Raspberry Pi.

[![SpoolPilot showing print progress, the next colour change, remaining filament and AMS slots](docs/screenshots/dashboard-en.png)](docs/DOCUMENTATION_EN.md)

*SpoolPilot 20 with a simulated P1S. The active reel has an estimated 726 g left now and 712 g after the job. The next colour change is due on layer 4.*

## 20.0.10 downloads after publication

| Where you want to work | Download | Start here |
| --- | --- | --- |
| Windows 10/11 x64 | [Windows installer · EXE](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v20.0.10/SpoolPilot_Setup_v20.0.10.exe) | Run the installer and open SpoolPilot. The desktop window uses WebView2. |
| Android 8 or later | [Android app · APK](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v20.0.10/SpoolPilot-v20.0.10.apk) | Install the APK, then choose standalone use or pair with your PC or Pi. Keep Android System WebView current. |
| Raspberry Pi OS 64-bit | [Server · TAR.GZ](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v20.0.10/SpoolPilot-Raspberry-Pi-v20.0.10.tar.gz) | Follow the [Pi guide](docs/RASPBERRY_PI_EN.md) to install a server that stays on when the PC is off. |

[Offline guide · ZIP](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v20.0.10/SpoolPilot-Guide-v20.0.10.zip) · [SHA-256 checksums](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v20.0.10/SHA256SUMS.txt) · [Verify the download and migrate](docs/DOCUMENTATION_EN.md#install) · [Source and development](CONTRIBUTING.md)

> [!IMPORTANT]
> **Upgrading from 9.5.8 or TEST?** Let the print finish, sync pending phone changes and make a private backup. The TEST Android package and Pi service have separate data. Keep the old copy until you have checked your inventory and history in stable. A backup can contain access codes and account tokens.

## First connection

1. Put the printer and your server on the same trusted network. Find the printer’s IP address, serial number and LAN access code on the printer.
2. Open **Settings → Add Printer**. Choose the model and AMS type. Enter the three values, test the connection where available and save. Cloud sign-in is optional for direct LAN monitoring.
3. On **Dashboard**, look for a fresh reading and compare the reported temperature with the printer display. If the broker responds but readings are missing, check the serial number and [connection guide](docs/DOCUMENTATION_EN.md#connect).
4. In **Spools**, add the actual reel and its empty weight. Assign it to the correct slot, including external feed when used. Check the preview before starting the job in your slicer.

## Will the reel last?

In **Spools → Filters**, enter the slicer estimate including waste and choose a reserve. For a 125 g job with a 45 g reserve, a 608 g reel can cover **four copies**. The reserve is kept once per reel. Switch to metres if you have length instead of grams.

[![Light inventory with location, copy count, remaining length and weight](docs/screenshots/inventory-en.png)](docs/DOCUMENTATION_EN.md#stock)

- **At the shelf** · Print QR labels for A4 or 50 × 25 mm stock. Scan a label, load a photo or type its short code offline.
- **During a print** · See the age of the last report, layer, temperatures, colour changes and estimated remaining stock. Available actions depend on model and firmware.
- **Afterwards** · Review material, electricity and failed prints. Compare two matching periods, save notes, export the selection as CSV and plan maintenance.

### Know the limits

The default desktop and Pi data store is local SQLite. The standalone phone stores its own state. The independent Android client has no desktop slicer. A paired phone can use server features. File access, AMS data, write commands and Cloud history vary by firmware and setup. Estimated grams can differ from scale readings. Use a private LAN or VPN and keep pairing codes private.

| Explore | What you will find |
| --- | --- |
| [User manual](docs/DOCUMENTATION_EN.md) | Five tabs, phone sync, labels, cost calculations, recovery and troubleshooting |
| [Project comparison](docs/COMPARISON.md) | Fourteen reference projects, ten failure scenarios and a three-reel example |
| [Testing and hardware checklist](docs/TESTING.md) | Reproducible checks and the boundary between simulation and physical validation |
| [Troubleshooting](docs/DOCUMENTATION_EN.md#help) · [Report an issue](https://github.com/jakubwichnera87-byte/SpoolPilot/issues/new/choose) | Fix connection, sync, AMS or update problems |
| [Security](SECURITY.md) · [Changelog](CHANGELOG.md) · [MIT license](LICENSE) | Data protection, previous releases and licensing |

SpoolPilot is an independent project. Bambu Lab products and names belong to their respective owners.
