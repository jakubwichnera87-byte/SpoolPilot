#!/usr/bin/env python3
"""Local-only helper for SpoolPilot TEST on a Pi. Uses the system Python stdlib."""
import argparse
import json
import os
from pathlib import Path
import sys
import sqlite3
import tempfile
from contextlib import closing
from shutil import copyfileobj
import time
from urllib.parse import parse_qs, urlsplit
from urllib.request import build_opener, ProxyHandler, Request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["pair", "rotate", "status", "wait", "backup"])
    parser.add_argument("--port", type=int, default=int(os.environ.get("SPOOLPILOT_PORT", "8090")))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.port}"
    local = build_opener(ProxyHandler({}))

    def get(path, method="GET", timeout=10):
        with local.open(Request(base + "/api/" + path, method=method), timeout=timeout) as response:
            return json.load(response)

    deadline = time.monotonic() + (90 if args.command == "wait" else 0)
    while True:
        try:
            health = get("health",timeout=3)
            if not (health.get("pi_server") and health.get("ok")):
                sys.exit("Ten port nie należy do serwera SpoolPilot TEST dla Raspberry Pi.")
            break
        except (OSError,ValueError):
            if time.monotonic() >= deadline:
                sys.exit("Brak odpowiedzi. Sprawdź journalctl -u spoolpilot-test -n 50")
            time.sleep(1)
    if args.command in ("pair","rotate"):
        info = get("mobile/pair-rotate", "POST") if args.command == "rotate" else get("mobile/pair-info")
        print("Adres",info["lan_url"])
        if info.get("tailscale_url"):
            print("Tailscale",info["tailscale_url"])
        print("Klucz parowania (prywatny)", parse_qs(urlsplit(info["pair_url"]).query)["t"][0])
    elif args.command == "backup":
        if not args.out:
            parser.error("backup wymaga --out nazwa.db")
        try:
            # Only publish a fully transferred and verified database. link() is exclusive
            # even if a second process creates the destination during the download.
            with tempfile.TemporaryDirectory(dir=args.out.parent) as work:
                tmp = Path(work) / "snapshot.db"
                with local.open(base + "/api/backup/download", timeout=120) as response:
                    with tmp.open("xb") as output:
                        tmp.chmod(0o600)
                        copyfileobj(response, output)
                        output.flush()
                        os.fsync(output.fileno())
                uri = tmp.resolve().as_uri() + "?mode=ro"
                with closing(sqlite3.connect(uri, uri=True)) as db:
                    if (db.execute("PRAGMA quick_check").fetchall() != [("ok",)]
                            or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='spools'").fetchone()):
                        sys.exit("Błąd weryfikacji kopii SQLite.")
                os.link(tmp, args.out)
        except FileExistsError:
            sys.exit("Plik już istnieje. Podaj inną nazwę kopii.")
        except (OSError, sqlite3.Error) as exc:
            sys.exit(f"Nie zapisano kopii SQLite. {exc}")
        print("SQLite OK",args.out)
    else:
        status = get("dashboard")["pi_server"]
        print("SpoolPilot", health["version"],status["architecture"],"·",status["uptime_seconds"],"s ·",
              status["free_mib"],"MiB wolne ·",status["database_kib"],"KiB SQLite")


if __name__ == "__main__":
    main()
