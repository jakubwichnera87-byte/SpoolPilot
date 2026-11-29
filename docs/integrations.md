# Integrations: Home Assistant, Node-RED, n8n & co.

SpoolPilot talks to other systems in both directions:

| Direction | How | Use it for |
|---|---|---|
| SpoolPilot → you | **Webhook** (Settings → Notifications → *Webhook*) | Every SpoolPilot notification (print finished, low spool, HMS error, unknown usage, cloud conflict…) is POSTed as JSON |
| You → SpoolPilot | **`GET /api/integrations/summary`** | Poll printer state, progress, finish time, active spool and AMS slots |

## Webhook payload

```json
{
  "source": "SpoolPilot",
  "category": "print_finish",
  "severity": "success",
  "title": "✅ Print finished — Benchy",
  "body": "12.4 g from Bambu PLA Basic Black …",
  "at": "2026-11-29T15:04:05Z"
}
```

`severity` is one of `info`, `success`, `warning`, `error`. Quiet hours apply, the same as for phone pushes.

## Summary endpoint

`GET http://<pc>:8090/api/integrations/summary`. **These field names are a public contract.** New fields may be added, but existing ones are never renamed or removed.

```json
{
  "app_version": "8.4.0",
  "printer": {"name": "A1 mini", "model": "A1 Mini", "connected": true, "state": "RUNNING", "printing": true,
              "job": "Benchy", "progress_pct": 42, "remaining_minutes": 37, "finish_at": "2026-11-29T15:41:00Z",
              "current_layer": 61, "total_layers": 145, "nozzle_temp": 220.0, "bed_temp": 65.0, "hms_alerts": 0},
  "active_spool": {"name": "Bambu Lab PLA Basic Black", "color_hex": "#000000", "before_g": 812.0, "now_g": 806.8, "after_g": 799.6},
  "slots": [{"slot": "AMS Lite 1", "ams_id": 0, "slot_id": 0, "material": "PLA", "color_hex": "#000000",
             "spool": "Bambu Lab PLA Black", "remaining_g": 806.8, "active": true}],
  "spools_total": 14, "spools_low": 2, "prints_needing_review": 0
}
```

## Home Assistant

Sensors (`configuration.yaml`):

```yaml
rest:
  - resource: http://192.168.1.20:8090/api/integrations/summary
    scan_interval: 30
    sensor:
      - name: "SpoolPilot printer state"
        value_template: "{{ value_json.printer.state }}"
      - name: "SpoolPilot progress"
        value_template: "{{ value_json.printer.progress_pct }}"
        unit_of_measurement: "%"
      - name: "SpoolPilot finish time"
        value_template: "{{ value_json.printer.finish_at }}"
        device_class: timestamp
      - name: "SpoolPilot active spool left"
        value_template: "{{ value_json.active_spool.now_g if value_json.active_spool else none }}"
        unit_of_measurement: "g"
      - name: "SpoolPilot low spools"
        value_template: "{{ value_json.spools_low }}"
```

Notifications: create an automation with a **Webhook** trigger (webhook ID e.g. `spoolpilot`). Then put `http://homeassistant.local:8123/api/webhook/spoolpilot` into SpoolPilot's Webhook field. `trigger.json.title` and `trigger.json.body` hold the message.

## Other printers

The summary endpoint and webhook work the same for every supported printer family: Bambu Lab, Klipper/Moonraker, PrusaLink and OctoPrint.
