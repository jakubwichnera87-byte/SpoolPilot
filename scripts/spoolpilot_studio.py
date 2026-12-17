"""Bambu Studio post-processing entry point. The slicer's file stays untouched."""
import http.client
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
from backend.services.desktop_mode import load_desktop_mode_config
from backend.services.studio_plan import inspect_slice, title_key


def submit(path):
    offer=inspect_slice(path)
    if not offer:
        return False
    output=os.environ.get("SLIC3R_PP_OUTPUT_NAME")
    if output:
        offer["name"]=title_key(output)
    headers={"Content-Type":"application/json","X-SpoolPilot-Local":"1"}
    profile=Path(os.environ.get("SPOOLPILOT_DATA_DIR") or os.environ.get("BAMBUSPOOL_DATA_DIR") or
                 (Path(os.environ.get("LOCALAPPDATA",Path.home()))/"SpoolPilotData"/"data"))
    cfg=load_desktop_mode_config(profile)
    if cfg["mode"]=="remote":
        # Use the desktop's paired server only. No project-specified endpoints, proxies or redirects.
        if not cfg["pair_token"] or os.environ.get("SPOOLPILOT_REMOTE_URL") and not os.environ.get("SPOOLPILOT_REMOTE_TOKEN"):
            return False
        url=urlsplit(cfg["remote_url"] or cfg["tailscale_url"])
        transport=http.client.HTTPSConnection if url.scheme=="https" else http.client.HTTPConnection
        conn=transport(url.hostname,url.port,timeout=3)
        headers["Authorization"]="Bearer "+cfg["pair_token"]
    else:
        conn=http.client.HTTPConnection("127.0.0.1",int(os.environ.get("SPOOLPILOT_PORT") or 8090),timeout=3)
    try:
        conn.request("POST","/api/studio/offer",json.dumps(offer),headers)
        return conn.getresponse().status==200
    finally:
        conn.close()


if __name__=="__main__":
    # Bambu Studio aborts the export on nonzero exit. Never block a print on missing metadata.
    try:
        if len(sys.argv)==3 and sys.argv[1]=="--check":
            sys.exit(0 if submit(Path(sys.argv[2])) else 1)
        if len(sys.argv)!=2 or not submit(Path(sys.argv[1])):
            print("SpoolPilot did not receive a single-feed plan.",file=sys.stderr)
    except Exception:
        if len(sys.argv)==3 and sys.argv[1]=="--check":
            sys.exit(1)
        print("SpoolPilot unavailable. Export continues.",file=sys.stderr)
