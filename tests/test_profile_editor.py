import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.gcode_studio import engine
from backend.main import app

BASE = "/api/gcode-studio/profiles/editor"
MACHINE = "A1 mini 0.8 nozzle"


def preset(path, **data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def studio(root):
    preset(root / "BambuStudio.conf", presets={"machine": "Daily", "print": "Fast", "filament_01": "PLA"})
    system = root / "system/BBL/machine"
    preset(system / (MACHINE + ".json"), name=MACHINE, include=["startup"], setting_id="GM8")
    preset(system / "startup.json", machine_start_gcode="; 0.8\nG28")
    preset(root / "system/BBL/process/Fast.json", name="Fast", layer_height="0.4", setting_id="GP")
    user = root / "user/123"
    preset(user / "filament/PLA.json", name="PLA", nozzle_temperature=["220"])
    source = preset(user / "machine/Daily.json", name="Daily", inherits=MACHINE, printer_settings_id="Daily",
                    machine_end_gcode="M400", custom={"abc":1})
    source.with_suffix(".info").write_text("setting_id = CloudId\nsync_info = done\nother = value\n")
    return source


@pytest.fixture
def editor(tmp_path, monkeypatch):
    monkeypatch.setenv("BAMBUSPOOL_STUDIO_APPDATA_DIR", str(tmp_path))
    monkeypatch.setenv("SPOOLPILOT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(engine, "is_bambu_studio_running", lambda:False)
    source = studio(tmp_path)
    with TestClient(app) as client:
        yield client, source


def load(client, name="Daily"):
    catalog = client.get(BASE).json()
    item = next(i for i in catalog["items"] if i["name"]==name and i["account"]=="123")
    assert item["current"]
    res = client.post(BASE+"/read",json={"key":item["key"]})
    assert res.is_success, res.text
    return res.json()


def write(client, doc, **changes):
    return client.post(BASE+"/save", json={"key":doc["key"],"revision":doc["revision"],"changes":changes})


def test_account_specific_backup_and_inheritance(editor, tmp_path):
    client, p = editor
    other = preset(tmp_path / "user/42/machine/Daily.json", name="Daily", machine_start_gcode="OTHER")
    original = p.read_bytes()
    doc = load(client)
    assert doc["fields"]["machine_start_gcode"] == "; 0.8\nG28"
    assert write(client,doc,name="Other").status_code == 422
    res = write(client,doc,machine_start_gcode="; zmiana\nG28")
    assert res.is_success, res.text
    assert (p.parent / res.json()["backup"]).read_bytes() == original
    assert json.loads(p.read_bytes()) == {**json.loads(original),"machine_start_gcode":"; zmiana\nG28"}
    assert "OTHER" in other.read_text()
    info = p.with_suffix(".info").read_text()
    assert "CloudId" in info and "other = value" in info and "sync_info = update" in info
    assert write(client,doc,machine_end_gcode="M17").status_code == 409


def test_factory_copy_and_filament_shape(editor, tmp_path):
    client, p = editor
    doc = load(client, "Fast")
    assert doc["factory"]
    res = write(client, doc, layer_height="0.36")
    assert res.is_success, res.text
    new = json.loads((p.parents[1] / "process" / res.json()["saved"]).read_text())
    assert new["inherits"] == "Fast" and new["layer_height"] == "0.36"
    assert json.loads((tmp_path/"system/BBL/process/Fast.json").read_text())["layer_height"]=="0.4"
    assert write(client, doc, layer_height="0.30").status_code == 409
    film = load(client, "PLA")
    assert write(client,film,nozzle_temperature="230").status_code == 422
    assert write(client,film,nozzle_temperature=["230"]).is_success


def test_open_studio_stale_info_and_external_path(editor, tmp_path, monkeypatch):
    client, p = editor
    target = preset(tmp_path/"outside.json", name="Outside")
    (p.parent/"Link.json").symlink_to(target)
    assert all(i["name"]!="Outside" for i in client.get(BASE).json()["items"])
    assert client.post(BASE+"/read",json={"key":str(target)}).status_code==422
    doc = load(client)
    monkeypatch.setattr(engine,"is_bambu_studio_running",lambda:True)
    assert write(client,doc,machine_end_gcode="G28").json()["detail"] == "studio_open"
    monkeypatch.setattr(engine,"is_bambu_studio_running",lambda:False)
    p.with_suffix(".info").write_text("setting_id = changed")
    assert write(client,doc,machine_end_gcode="G28").json()["detail"] == "profile_changed"
    assert not list(p.parent.glob("*.bak"))


def test_android_json_roundtrip():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width":360,"height":740}, offline=True)
        page.set_default_timeout(5000)
        page.add_init_script("""window.NativeBridge = {
            loadState:()=>JSON.stringify({settings:{language:"pl"}}),saveStateAsync:()=>{},
            saveExportViaSafPicker:(file,mime,text)=>{window.exported=JSON.parse(text);}
        };""")
        page.goto(Path("android/assets/www/index.html").resolve().as_uri())
        page.get_by_test_id("mob-nav-gcode").click()
        page.get_by_test_id("studio-profiles").click()
        data = {"name":"My 0.8","inherits":MACHINE,"machine_start_gcode":"G28","custom":{"keep":42}}
        page.get_by_test_id("profile-file").set_input_files({
            "name":"test.json","mimeType":"application/json","buffer":json.dumps(data).encode()})
        page.get_by_label("machine_start_gcode",exact=True).fill("; new\nG28")
        page.get_by_text("Pobierz JSON",exact=True).click()
        assert page.evaluate("window.exported")=={**data,"machine_start_gcode":"; new\nG28"}
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        browser.close()
