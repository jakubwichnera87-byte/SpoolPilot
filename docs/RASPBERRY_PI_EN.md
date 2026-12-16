# Raspberry Pi server · SpoolPilot 20.0.3

[Polski](RASPBERRY_PI_3B.md) · [Manual](https://github.com/jakubwichnera87-byte/SpoolPilot/blob/main/docs/DOCUMENTATION_EN.md) · [Download](https://github.com/jakubwichnera87-byte/SpoolPilot/releases/tag/v20.0.3)

The Pi keeps the database, print history, AMS assignments and drying timers available when the Windows PC is off. Leave the Pi powered and on the printer’s network. One server should account for a given print.

## 1. Prepare

Use a Pi 3B, 4 or 5 with 64-bit Raspberry Pi OS, systemd, Python 3.11 or later, free storage and a regular account with sudo. Allow internet access for package installation. Use a short path with no spaces or special characters. A stable power supply and reliable storage matter more than CPU speed. ARM64 is tested under emulation. Other hardware, including 32-bit ARM, may require extra build tools.

Before switching versions, finish the active job, sync pending phone changes, export JSON and keep a private copy off the SD card. A JSON export or SQLite file may contain passwords, tokens and printer codes.

- An existing stable service uses `spoolpilot-stable` and `~/.local/share/spoolpilot-stable` by default. Keep the same account, port and data directory on updates.
- The previous TEST service uses `spoolpilot-test` and its own directory. Back it up first. Stop and disable that service with `sudo systemctl disable --now spoolpilot-test` before reusing port 8090. Keep the old directory intact. Transfer the data using the JSON preview in Settings. Do not have both services track the same job.
- For a custom location or port, export `SPOOLPILOT_DATA_DIR` or `SPOOLPILOT_PORT` before installing. Choose an absolute private directory and a free port in 1024–65535. Keep those variables set or pass `--port` to the CLI in other shells.

## 2. Install

Download `SpoolPilot-Raspberry-Pi-v20.0.3.tar.gz` and `SHA256SUMS.txt` from the same release. In the directory containing both files, verify the archive.

```bash
grep ' SpoolPilot-Raspberry-Pi-v20.0.3.tar.gz$' SHA256SUMS.txt | sha256sum --check
```

Continue only if the archive passes. The following commands create a fresh installation folder. Run them in one shell, one line at a time. Stop if a command fails. Check the service settings printed before the final command.

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip
target="$(mktemp -d "$HOME/spoolpilot-20.XXXXXX")"
tar -xzf SpoolPilot-Raspberry-Pi-v20.0.3.tar.gz -C "$target"
cd "$target/SpoolPilot-Raspberry-Pi"
export SPOOLPILOT_LANG=en
bash scripts/install_pi.sh --check
bash scripts/install_pi.sh --print-unit
bash scripts/install_pi.sh
```

The installer uses the bundled web UI, creates `.venv`, installs Python packages, registers the service, enables it at boot and waits for a successful health check. Keep the unpacked program directory. The systemd unit points to it.

## 3. Connect

Run the following inside the program directory. Keep the displayed pairing key private.

```bash
python3 scripts/pi_control.py status
python3 scripts/pi_control.py pair
```

1. Open the printed address from a trusted device, typically `http://<Pi-IP>:8090`. Enter the key on the sign-in page. Log out in Settings on a shared device.
2. In the browser, open Settings and add the printer using its IP, serial and LAN access code. Check the age of the last report in Dashboard. Cloud access is optional for LAN telemetry.
3. For Android, scan the server pairing QR in Settings. For Windows in remote client mode, enter the Pi address and pairing key, test the connection, save and restart. Check the active printer and inventory on both screens.
4. To revoke old pairing details use `python3 scripts/pi_control.py rotate`. Sign in again and pair each trusted client with the new key.

HTTP on a local network is unencrypted. Restrict access to trusted devices. For access outside the workshop, use a private VPN such as Tailscale or an SSH tunnel. Do not forward the service port to the public internet.

## 4. Back up and update

```bash
python3 scripts/pi_control.py backup --out "$HOME/spoolpilot-$(date +%Y%m%d-%H%M%S).db"
```

This command checks the downloaded SQLite file and refuses to overwrite an existing destination. Copy it off the Pi. Keep a separate copy of photos and archived files from the data directory. Export JSON for portable transfer between installations. A CSV report cannot restore the database.

For a new stable release, download the matching package and checksum, update the filenames in step 2 and repeat the procedure in a fresh folder. The installer takes an additional database backup when the service is active. Verify the version, inventory, assignments and last job. For rollback, stop the service, keep the current data intact and restore a matching pre-update backup to a separate directory for the earlier program version.

## 5. Troubleshoot

Use the first two commands for diagnosis. Restart only after the active job ends.

```bash
systemctl status spoolpilot-stable --no-pager
journalctl -u spoolpilot-stable -n 50 --no-pager
sudo systemctl restart spoolpilot-stable
```

| Symptom | Check |
| --- | --- |
| Address will not open | Verify the service and IP, port, firewall and Wi-Fi client isolation. Use the same port for the CLI and the server. |
| Key rejected | Use the pairing key from the running service. The printer’s access code is a different credential. |
| Missing print information | Confirm a fresh MQTT report. Sliced file analysis requires an accessible file. An H2 or P2 series job may only exist in internal printer storage. |
| Low storage | Settings reports free space and database size. Below 512 MiB, move backed-up archives off the SD card and check free space again. |

To stop autostart without deleting data, run `sudo systemctl disable --now spoolpilot-stable`. To resume, run `sudo systemctl enable --now spoolpilot-stable`.
