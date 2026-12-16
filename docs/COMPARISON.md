# How SpoolPilot 20 handles a real print

[Polski](COMPARISON_PL.md) · [Home](../README.md) · [Manual](DOCUMENTATION_EN.md) · [Test guide](TESTING.md)

A small workshop might use a Windows PC for slicing, a Pi for continuous monitoring and a phone at the filament shelf. The hard part is keeping the identity of the spool and the amount charged to it consistent through a reconnect, a refill and a second print.

This review covers 14 public projects on 16 December 2026. We read their documentation, selected implementation files and public reports. We ran tests on SpoolPilot. We did not benchmark competing binaries or printers side by side. The linked issues describe scenarios worth testing, including cases already fixed upstream.

## Ten checks that affect a print

| Scenario and reference | SpoolPilot behaviour | Reproduce it |
| --- | --- | --- |
| The broker answers, the printer falls silent. [Bambuddy #3946](https://github.com/maziggy/bambuddy/issues/3946) | Acknowledgements and version messages do not refresh the reading timestamp. The client asks for fresh data again. An accepted LAN login and confirmed telemetry are shown separately. | [Startup and silence](../tests/test_link_v106.py) · [LAN probe](../tests/test_lan_only_emulator_e2e.py) |
| The printer reports RUNNING together with an idle print type. [ha-bambulab #2446](https://github.com/greghesp/ha-bambulab/issues/2446) | Keep the job active and retain valid fields across partial updates. | [Diagnostic tests](../tests/test_diagnostics20.py) |
| A second job starts with old counters. [SpoolmanSync #83](https://github.com/gibz104/SpoolmanSync/issues/83) | Reset old metrics at a job boundary. A positive task ID distinguishes consecutive jobs with the same name. During preparation, stale 99–100% reports do not count as progress. | [Shared frames](../tests/fixtures/mqtt_ams_telemetry.json) · [Android](../ui/src/standalone/__tests__/offlineParity.test.ts) · [Server](../tests/test_golden_fixtures_parity.py) |
| Material runs out, AMS switches trays and a reel is replaced. [HaspelSync tracking](https://github.com/Rdiger-36/HaspelSync/blob/main/docs/how-it-works.md) | Join tray and spool changes along the layer timeline. Use extrusion per layer when available, otherwise a layer estimate. Apply startup once. | [Three-reel test](../tests/test_spool_split.py) |
| A free sample gets charged at the default price. [Bambuddy #4011](https://github.com/maziggy/bambuddy/issues/4011) | An explicit price of zero survives analytics. A missing price can fall back to the default. | [Inventory](../tests/test_restock.py) · [Analytics](../ui/src/standalone/__tests__/analyticsAndRemoteClient.test.ts) |
| Reusable reels and calibration distort remaining stock. [Spoolman #1294](https://github.com/Donkie/Spoolman/issues/1294) · [OctoPrint-SpoolManager #342](https://github.com/OllisGit/OctoPrint-SpoolManager/issues/342) | Record empty weight separately, weigh a series of reels and keep the last physical measurement as a reference. | [Weighing](../tests/test_weigh_series.py) |
| Compare consumption over time. [Spoolman #1352](https://github.com/Donkie/Spoolman/issues/1352) | Select two dates. Compare with the immediately preceding period of equal length using the same printer, search and status filters. Missing prices suppress the cost change. | [Calendar and CSV](../tests/test_history_range.py) |
| Typing while another device refreshes inventory. [Spoolman #1307](https://github.com/Donkie/Spoolman/issues/1307) | Edit only the fields you change. If two connected clients change one field, compare both versions before saving. A simultaneous weigh-in stays intact. | [Two editors and simultaneous writes](../tests/test_spool_edits20.py) |
| One job gets charged several times. [Bambuddy #3947](https://github.com/maziggy/bambuddy/issues/3947) | A different route to overcounting appeared in our own test. If the active plate is unknown, summing three 40 g slices produces 120 g for a single print. SpoolPilot now requires an unambiguous slice before using its weights. | [Active plate selection](../tests/test_active_plate20.py) |
| A failed job charges support material that was barely used. [Bambuddy #3939](https://github.com/maziggy/bambuddy/issues/3939) | With sliced layer data, cap each material’s base estimate at its planned weight. A 0.01 g support tool gets zero base usage if the job stops before that tool starts. Startup and corrections are separate. | [Every stop layer](../tests/test_sliced_partial_progress.py) · [Small support amount](../tests/test_active_plate20.py) |

### Worked example

A single-colour 100 g job uses 10%, 20% and 70% of its measured G-code extrusion on three reels. The first runs out. The backup reel is replaced again. With a 2% material allowance, a 1.50 g startup and no other corrections, the rows should read as follows.

| Reel | Slicer share | Startup | Deduction | PLN/kg | Cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| A1 | 10 g | 1.50 g | 11.70 g | 100 | 1.17 PLN |
| A2, original | 20 g | 0 g | 20.40 g | 0 | 0.00 PLN |
| A2, replacement | 70 g | 0 g | 71.40 g | 100 | 7.14 PLN |
| Total | 100 g | 1.50 g | 103.50 g | | 8.31 PLN |

The [fixture](../tests/fixtures/precision_accounting_v2.json) uses unequal extrusion per layer. SpoolPilot estimates the switch at the start of the reported layer. A missed change, an inaccessible sliced file or a switch during a long layer reduces accuracy. Weigh the affected reels if the estimate matters for the next job.

## Which tool fits your workshop?

| Project | When to look there |
| --- | --- |
| [Spoolman](https://github.com/Donkie/Spoolman) · [SpoolmanDB](https://github.com/Donkie/SpoolmanDB) | A shared inventory API and a reference database of manufacturers and filaments. Compare the [spool API](https://github.com/Donkie/Spoolman/blob/master/spoolman/api/v1/spool.py) with SpoolPilot’s integrated inventory and print record. |
| [Bambuddy](https://github.com/maziggy/bambuddy) | Printer fleet management and print archives. For live monitoring, see its [MQTT implementation](https://github.com/maziggy/bambuddy/blob/main/backend/app/services/bambu_mqtt.py). |
| [SpoolEase](https://github.com/yanshay/SpoolEase) | A dedicated NFC reader and [scale calibration](https://github.com/yanshay/SpoolEase/blob/main/core/ui/scale-calibration.slint). SpoolPilot offers locally generated QR labels, manual weighing and Bambu AMS RFID. |
| [OctoPrint-SpoolManager](https://github.com/OllisGit/OctoPrint-SpoolManager) | Filament handling inside OctoPrint. See its [spool model](https://github.com/OllisGit/OctoPrint-SpoolManager/blob/master/octoprint_SpoolManager/models/SpoolModel.py). |
| [SpoolmanSync](https://github.com/gibz104/SpoolmanSync) · [HaspelSync](https://github.com/Rdiger-36/HaspelSync) | Existing Spoolman setups. Review [usage inputs](https://github.com/gibz104/SpoolmanSync/blob/main/app/src/lib/usage/printers.ts), [manual RFID choice](https://github.com/gibz104/SpoolmanSync/issues/104) and [job state](https://github.com/Rdiger-36/HaspelSync/blob/main/src/printstate.js). Lock an assignment in SpoolPilot to keep a manual selection. |
| [ha-bambulab](https://github.com/greghesp/ha-bambulab) · [Home Assistant flows](https://github.com/WolfwithSword/Bambu-HomeAssistant-Flows) | A Home Assistant dashboard or Node-RED automation. See the [printer client](https://github.com/greghesp/ha-bambulab/blob/main/custom_components/bambu_lab/pybambu/bambu_client.py). |
| [Bambu Filament Tracker](https://github.com/EBTEAM3/Bambu-Filament-Tracker) | A local web dashboard with Bambu Cloud MQTT as its source. |
| [BambuHelper](https://github.com/Keralots/BambuHelper) · [Bambu Bar](https://github.com/clever-mechanisms/bambu-bar) | A dedicated ESP32 display or a compact desktop monitor, including macOS. |
| [Spooler v2](https://github.com/spooler-v2/spooler-v2) | An Elegoo Centauri Carbon setup with Canvas and a print queue. SpoolPilot 20 targets Bambu Lab. |
| [Bambu Studio](https://github.com/bambulab/BambuStudio) | Slicing, material profiles and toolpath inspection. Use the slicer alongside SpoolPilot and inspect modified files before printing. |

Each link is a reference. Check the manual for supported integrations. Live connection speed depends on firmware, network conditions, server and Android power settings.
