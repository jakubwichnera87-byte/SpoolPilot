"""Read-only, local stdio MCP. No filesystem, shell, URL or printer arguments."""
import http.client
import json
import math
import os
import sys

TOOLS = {
    "printer_status": ("Read live connection and layer counters", {
        "state": ("RUNNING","PAUSE","PREPARE","FINISH","IDLE","FAILED","OFFLINE","UNKNOWN"),
        "route": ("lan","cloud_mqtt","disconnected","cloud_standby","lan_standby"),
        "lan_only": bool, "layer": int, "layers": int, "percent": int, "report_age_s": float,
    }),
    "print_mass": ("Read forecast and its source without names or identifiers", {
        "ftps": ("waiting","reading","missing_ip","missing_code","auth","denied","network","transfer","missing_file","ambiguous","invalid","mismatch","ready","cached"),
        "source": ("3mf","cloud","telemetry","studio","manual","unknown","printer"),
        "plate_g": float, "tray_g": float, "adjusted_g": float, "before_g": float,
        "forecast_after_g": float, "has_task": bool, "has_subtask": bool,
    }),
    "usage_summary": ("Read aggregate accounting checks for the last 100 closed prints", {
        "jobs": int, "with_plan": int, "below_plan": int, "receipt_mismatch": int,
        "waste_percent": float, "samples": int,
    }),
}


def read_tool(name):
    port = int(os.getenv("SPOOLPILOT_PORT") or "8090")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        conn.request("GET", "/api/system/local-diagnostics", headers={"X-SpoolPilot-Local":"1"})
        response = conn.getresponse()
        if response.status != 200:
            raise OSError()
        data = json.loads(response.read(8193))
        raw = data[name]
        result = {}
        for key, kind in TOOLS[name][1].items():
            value = raw[key]
            if value is not None:
                if isinstance(kind, tuple):
                    valid = value in kind
                elif kind is float:
                    valid = type(value) in (float,int) and math.isfinite(value) and abs(value)<1e10
                else:
                    valid = type(value) is kind and (kind is bool or abs(value)<1e10)
                if not valid:
                    raise ValueError()
            result[key] = value
        return result
    finally:
        conn.close()


def handle(req):
    if not isinstance(req,dict) or req.get("jsonrpc") != "2.0":
        return {"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Invalid request"}}
    if "id" not in req:
        return None
    reply={"jsonrpc":"2.0","id":req["id"]}
    method=req.get("method")
    params=req.get("params") or {}
    if not isinstance(params,dict):
        return dict(reply,error={"code":-32602,"message":"Invalid parameters"})
    if method=="initialize":
        version=params.get("protocolVersion")
        if version not in ("2024-11-05","2025-03-26","2025-06-18","2025-11-25"):
            version="2025-06-18"
        result=dict(protocolVersion=version,capabilities={"tools":{"listChanged":False}},
                    serverInfo={"name":"SpoolPilot","version":"1.0.0"})
    elif method=="ping":
        result={}
    elif method=="tools/list":
        result={"tools":[dict(name=name,description=meta[0],
            inputSchema={"type":"object","properties":{},"additionalProperties":False},
            annotations={"readOnlyHint":True,"destructiveHint":False,"openWorldHint":False})
            for name,meta in TOOLS.items()]}
    elif method=="tools/call":
        name=params.get("name")
        if not isinstance(name,str) or name not in TOOLS or params.get("arguments",{}) != {}:
            return dict(reply,error={"code":-32602,"message":"Unknown tool or invalid arguments"})
        try:
            result={"content":[{"type":"text","text":json.dumps(read_tool(name))}],"isError":False}
        except Exception:
            result={"content":[{"type":"text","text":"Local SpoolPilot unavailable. Check the desktop app and port."}],"isError":True}
    else:
        return dict(reply,error={"code":-32601,"message":"Method not found"})
    return dict(reply,result=result)


if __name__=="__main__":
    for line in sys.stdin.buffer:
        try:
            reply=handle(json.loads(line))
        except (ValueError,TypeError,RecursionError):
            reply={"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"Invalid JSON"}}
        if reply is not None:
            print(json.dumps(reply,allow_nan=False),flush=True)
