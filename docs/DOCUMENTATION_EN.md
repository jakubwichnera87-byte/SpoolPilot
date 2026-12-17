# SpoolPilot 20.0.7 · Workshop manual

[Polski](DOKUMENTACJA_PL.md) · [Home](../README.md) · [Releases](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/v20.0.7) · [Raspberry Pi](RASPBERRY_PI_EN.md)

[Install and migrate](#install) · [Connect](#connect) · [Android](#phone) · [Dashboard](#live) · [Spools](#stock) · [History](#history) · [G-code](#files) · [Settings and backup](#backup) · [Troubleshooting](#help)

## Choose where your data lives

| Configuration | Where writes go | What must stay on |
| --- | --- | --- |
| Windows desktop | Local SQLite, normally `%LOCALAPPDATA%\SpoolPilotData\data` | The PC for continuous tracking or phone access |
| Raspberry Pi server | SQLite in `~/.local/share/spoolpilot-stable` by default | Pi and its network. Windows may be off |
| Paired Android or remote Windows client | The selected server. Android can queue supported edits while disconnected | Server for live shared data and server-side actions |
| Standalone Android | Local app data, with optional direct printer or Cloud access | Phone and its background service for monitoring |

Choose one server for a shared inventory. Two independent servers can each charge the same print. If you have several printer profiles, verify which one is active before changing slots or issuing commands. Use **Settings → Language** to switch between English and Polish. The language of Android system menus follows device settings.

<a id="install"></a>
## Install, verify and migrate

1. Download your file and `SHA256SUMS.txt` from [the same release](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/v20.0.7). Use the named assets. GitHub’s automatic source archives require a separate build.
2. Check the SHA-256 digest for your exact filename. In PowerShell, run `Get-FileHash .\SpoolPilot_Setup_v20.0.7.exe -Algorithm SHA256` or `Get-FileHash .\SpoolPilot-v20.0.7.apk -Algorithm SHA256`. On Linux, run `sha256sum SpoolPilot-v20.0.7.apk`, substituting the archive name for Pi. Compare all 64 hexadecimal characters. Stop if they differ.
3. **Windows 10/11 x64** · Close the previous instance including the tray icon. Run the EXE, choose the installer language and decide whether to start at sign-in. Install the Microsoft Edge WebView2 Runtime if the window cannot start. A portable TEST folder and the installed app can use different databases.
4. **Android 8+** · Update Android System WebView. Allow APK installation from your chosen file manager only for the installation. Open SpoolPilot and grant notification access if you want alerts. Camera access is optional for QR scanning.
5. **Raspberry Pi** · Follow the [installation and upgrade procedure](RASPBERRY_PI_EN.md). A Windows update cannot upgrade a Pi.

### Switching from another build

| Starting point | Safe sequence |
| --- | --- |
| Stable 9.5.8 | Finish printing, export JSON, save a database backup if available, then close the old app. Upgrade in place. Check the active printer, one known remaining weight and the newest history entry before printing. If everything is present, skip import. |
| TEST 10.0.5 | Sync pending edits and export JSON from the installation holding the current records. Stop TEST. Install stable. Preview the JSON on the intended destination and apply once. Verify the totals before removing TEST. |
| Android TEST | `app.bambuspool.test` and stable `app.bambuspool` are separate. Do not uninstall the only copy of unsynced data. If a server already holds all changes, pair the new client with it. |
| Older or custom build | Keep a full copy of the old data directory with the matching program. Test the migration separately. If Android rejects a signature, check the package and release first. Uninstalling clears local data. |

<a id="connect"></a>
## Connect the printer

### Direct LAN

1. Wake the printer. On its display, find the network IP, LAN access code and serial number. The menu names vary by firmware. Keep the access code private. A DHCP reservation on the router avoids address changes.
2. In **Settings → Add Printer**, enter a name, model, serial, IP and access code. Choose the actual AMS type and unit count or external spool. Where discovery is available, check the discovered identity before saving.
3. On a server, select **Test Connection**. On standalone Android, save the profile and check the live reading. Set the profile active. A successful MQTT login can precede the first printer data. Look for an update to the last reading and compare temperatures with the printer.
4. Return to **Dashboard**, select the correct printer, then confirm the AMS slots. When an active job stops sending readings, SpoolPilot requests a new status. A command acknowledgement or firmware version alone does not count as a measurement.

| Connection | Typical port | What it provides |
| --- | ---: | --- |
| Printer MQTT over TLS | 8883 | Live state, AMS data and permitted controls |
| Printer implicit FTPS | 990 | Access to available files. Some jobs remain in internal storage |
| SpoolPilot server | 8090 | Browser and paired-client access. Can be customized |

Do not forward these ports to the internet. Use a trusted network. Firmware restrictions can allow monitoring while blocking controls. A working live dashboard does not guarantee access to files or permission to write.

### Bambu Cloud

In Settings, select the region matching the account, sign in and complete verification if requested. Pick the bound printer, check its serial and sync. Local-only printer mode may prevent Cloud access. Cloud task details can arrive later than live telemetry. The app cannot always infer filament weight from progress alone.

<a id="phone"></a>
## Pair a phone and work offline

<img src="screenshots/mobile-en.png" width="270" alt="Paired Android dashboard with the next filament change and live controls">

1. On the PC or Pi, open the phone pairing section in **Settings**. Keep the QR and link private. On Android, open **Settings** and scan the pairing QR or paste the pairing link.
2. Check the connected server, active printer, inventory and history. For remote use, test the server’s private VPN address from the phone first. The Pi [pairing key](RASPBERRY_PI_EN.md) and printer LAN access code serve different purposes.
3. If the server is temporarily unavailable, supported edits remain queued. After reconnecting, open the sync section and select **Sync now**. Check applied, duplicate, newer-on-server, rejected and retryable entries. Resolve any missing linked spool before retrying. Do not re-enter an operation just because a reply was lost.
4. In standalone mode you can keep inventory and record jobs locally. Direct LAN monitoring requires the printer on a reachable network. File processing requires a server. Android may delay background updates under battery restrictions. Check notification and background permissions if a widget goes stale.

The four widgets show printer details, compact progress, a single status line or four AMS positions. The camera shortcut on the printer widget opens **spool** scanning. Pair servers only from Settings.

<a id="live"></a>
## Dashboard

After updating, open the same printer profile. SpoolPilot resumes tracking the open print automatically. Plate mass comes from the 3MF file via FTPS or a running Bambu Cloud task when sync is enabled. Printer download progress does not confirm that the app has read the file. With no plan or consumption telemetry, the app waits for data. The history review filter flags differences between the plan, recorded mass and usage logs. Skipped objects and later weighings may explain a difference.

- Live FTPS retries retrieve a sliced 3MF during printing. Missing plans show the transfer stage. Cloud matching considers both task identifiers. Similar filenames alone no longer qualify.
- Set LAN Only in the printer profile to match the device. This selects the app connection route. Local file transfer remains available in Cloud mode when the printer allows it.
- Open **Bambu Studio plan** under the active reel. For a single feed, confirm the detected plan, select a sliced file or enter unadjusted plate grams. Attaching a plan leaves inventory unchanged.
- Android retains a received forecast for the same print and reel and detects a lost server connection. Use an always-on Raspberry Pi server for continuous tracking while the PC is off.
- Use **Empty · 0 g** to reconcile stock and train waste correction. Conflicting material history blocks training. Windows includes a Studio helper and local read-only MCP diagnostics.

Configure the full installed path of `SpoolPilot-Studio.exe` as a Bambu Studio post-processing script. Availability depends on the export route. The helper leaves the file intact. Verify plan arrival on the target server before shutting down the PC. Phone-only monitoring requires an earlier handoff and independent printer connectivity. Background settlement on the phone is not guaranteed.

To use the MCP helper with local Codex and a running local Windows server, run the PowerShell command below. Adjust the path for custom installations.

```powershell
codex mcp add spoolpilot -- "$env:LOCALAPPDATA\Programs\SpoolPilot\SpoolPilot-MCP.exe"
```


- **Active job** shows layer, progress, ETA, temperatures and the age of the last report. ETA can change with printer speed and pauses. Expand the colour timeline for upcoming changes when the print plan is available.
- **Active spool** shows stock before the job, estimated stock now and projected stock after completion. The live estimate is provisional. Final accounting is recorded in history. If a shortage appears, check the assignment, physical stock and backup compatibility.
- **Filament slots** show AMS and external feed. A manual lock protects a deliberate assignment from automatic matching. Unlock only when you want the printer’s RFID or auto-assignment to select a different spool.
- **Controls** depend on the printer and its permissions. Confirm the selected device and inspect the machine before using heat, motion, load/unload, pause, stop or skip-object actions. A cleared-plate marker is a record. Check and clear the plate physically. The cooldown reminder uses the reported bed temperature.
- **LAN panel** groups compatible controls and file actions. File upload, starting a job and deleting a file are distinct operations. Verify the printer, plate and material mapping before any start. Follow the printer manufacturer’s instructions if a control is unavailable.

<a id="stock"></a>
## Spools and stock checks

[![Spools, shelf location, length, price and capacity for a 125 g job](screenshots/inventory-en.png)](screenshots/inventory-en.png)

### Register and weigh

1. Choose **Spools → Add spool**. Enter manufacturer, material, variant, colour, labelled **net** mass, empty core weight, price per kg, location and optional notes. A price of 0 means the material was free. Keep a refill and a full reel distinct in the shopping list.
2. Use the catalogue to reuse a colour or core weight. Enter a known density and diameter for better length estimates. Flow ratio and PA K describe the profile. They do not measure the remaining mass.
3. Remove the spool from the feed for weighing. Set the scale to grams and enter the gross weight including the core. For example, 792 g gross minus 184 g tare gives 608 g net. Recheck a negative value, an unexpected jump or a measurement taken with accessories.
4. In batch weighing, confirm each eligible reel before continuing. Use the latest physical weight as the reference when estimating drift. Do not calibrate an empty core from a partly used reel.
5. Assign the spool to a slot. Check warnings for a conflicting material or a reel mounted elsewhere. Merge duplicates only after confirming they really represent the same reel. Archive empty reels to preserve their history.

### Editing on two devices

Only changed fields are sent. If someone moves a spool to another shelf while you write a note, both edits survive. If two connected clients edit the same note, compare the two versions. **Load server version** discards your whole draft. **Keep my edits** reapplies your changes to the latest spool. Review the form and press **Save** again. Reopen the spool if its archive status has changed. For an offline phone, check the [sync results](#phone).

### Find enough material

Use the search field for brand, colour, shelf, barcode or ID. Click a location to narrow the list. **Filters** can use grams or metres per copy plus a reserve in grams. Include purge, supports and waste in the job estimate. The available number of copies is the whole part of `max(0, available − reserve) / grams per copy`. For 608 g, 45 g reserve and 125 g per copy, four copies leave 108 g. Length is estimated from net mass, diameter and density. A low-confidence estimate is a reason to weigh.

### Print and read labels

Filter the inventory, select **Spool labels**, choose up to 100 reels and save the HTML. Use A4 or a 50 × 25 mm roll. Print at actual size, with headers and footers off. Try one label first. The QR contains a short `SP-…` lookup code. The printed label also shows material details. It contains no pairing key. Duplicate codes and reels without stable identities are skipped.

Use **Scan label** to scan, open a photo or type the code. A scan only filters inventory. If there is no match, check the server, sync and archive. Old labels may need reprinting after a manual record replacement.

### Drying and purchasing

Set a dryer timer only after checking the reel and material manufacturer’s safe limits. Start the physical dryer separately. Record the end or cancel the timer. Review previous cycles before drying again. In Shopping, check the material threshold, planned quantity, package size and how many refills you want. For a partial delivery, add only the units received and leave the rest on the list.

<a id="history"></a>
## History, analytics and service

- Search by name, material or note. Filter by printer, result, favourites and date. Dates use the device’s local calendar and include the end date. Undated jobs do not enter a dated range. Load more rows if the app displays a partial-history notice.
- With both dates set, expand **Compare with the preceding period**. It uses the same filters and the same number of calendar days. With incomplete costs the cost delta is hidden. CSV contains the selected period only. Polish spreadsheets use semicolons and a decimal comma.
- **Changing a reel during a print**. After a server restart, SpoolPilot remembers which reels fed the printer and when their slot assignments changed. When it resumes the same job with layer data, it splits usage between the previous reel and its replacement. Assign the new reel to its slot as you replace it. If the server was off during the change or the phone had yet to sync it, compare history with a scale reading after the print and correct usage if needed.
- Expand a print to review slot usage, base grams, density correction, startup, material allowance and AMS losses. Layer-level evidence may come from the sliced file. See [the refill example](COMPARISON.md). For stopped jobs a layer boundary can be an estimate.
- **Fix Usage (g)** lets you change each reel separately. Suppose a job used 30 g from one reel and 15 g from another. You weighed only the first reel after printing. A correction to 32 g and 12 g changes both history entries. The first reel keeps its measured weight and the second gains 3 g. SpoolPilot compares the finish time with the last weighing. If the cloud record lacks a finish time, check stock manually.
- Link unassigned usage only after checking the reel ID and the amount already deducted. A manual print with a selected spool can deduct material even for a failed job. Avoid duplicating an automatically captured print. For repeat jobs, review the stock and assignments again.
- **Analytics** uses stored prices and energy estimates. Configure PLN/kWh rates and day/night hours for G12 or weekend rules for G12w. These are estimates based on recorded usage and power settings. **Service** tracks intervals, completed work and printer hours. Mark a task done after performing it.

<a id="files"></a>
## G-code and 3MF

For a project with several plates, check the selected plate before sending. If the printer does not identify a unique slice, SpoolPilot skips the combined project weight and the other plates’ toolpaths. Review the print in History and verify the actual weight when file details are missing.

Use the PC or a paired client with the required server tools. Start with a copy. Choose the precise printer model, bed and material, then review the generated start and end code and any warnings. For an existing file, choose the correct plate from a sliced project. A geometry-only 3MF needs slicing first. Operations that invoke Bambu Studio require a configured, installed slicer on the server.

Keep the original file and profile. Save the modified result under a different name. Reopen it in the slicer, review the paths, temperatures, layer events and AMS mapping. A generated preview cannot certify physical clearance. Only send a job after inspecting the machine and the file. A Pi can serve files and data without providing desktop slicer functions.

<a id="backup"></a>
## Settings, backup and recovery

1. End the active print and sync the phone. Check whether Settings points to the local phone or the shared server. Export a JSON backup and store it privately outside the installation. For a server, also keep a verified SQLite snapshot and a separate copy of photos and archived files.
2. To restore, select the JSON import action. Review the destination, active and archived reels, net mass, prints, favourites, shopping list and service records. A restore can replace records. Resolve pending changes before proceeding. If the data changed during preview, reopen the preview.
3. Apply once. Restart and check a known weight, the most recent print and the active assignment. Reconnect any services that require a fresh login. Keep the original backup until you have verified recovery.
4. Use **Repair accounting** only after backup. Review before/after amounts and the last weigh-in. A CSV is for analysis and cannot restore settings, photos or a full database.

**Backups during disconnection** · If a printer disconnects during a job, the server still blocks a restore. Reconnect the printer and wait for the final job status to appear in history, then reopen the backup preview.

<a id="help"></a>
## Troubleshooting

| Symptom | First action |
| --- | --- |
| MQTT connects, no fresh values | Wake the printer, check the exact serial and network, then refresh. A successful handshake alone does not identify a live job. |
| LAN login rejected | Read the LAN code again on the printer. For Cloud authentication, check region and session separately. |
| Paired phone cannot connect | Verify the address and port, whether the server is awake and whether guest Wi-Fi isolates clients. Check VPN routing and pair again after key rotation. |
| Old counts after a new job | Compare job ID, name and current layer. Wait for a fresh report and check history before correcting stock. |
| No layer plan or grams | Verify FTPS access, availability of a sliced file, correct plate and the printer’s file storage mode. Confirm the assigned reel. |
| No sound or alerts | Check quiet hours, speech settings, OS notification permission, background restrictions and whether the correct printer is active. |
| Unexpected cost | Check price per kg, the selected material, estimated power and tariff. A missing entry can make period costs incomplete. |
| Restore blocked | Finish printing, reconnect the intended server, sync pending changes and reopen the preview. Keep the source backup unchanged. |

For a reproducible issue, include the version, platform, printer model, firmware, connection type, expected result and observed behaviour. Remove credentials, serials, QR codes and private filenames. See [security](../SECURITY.md) and [the verification checklist](TESTING.md).
