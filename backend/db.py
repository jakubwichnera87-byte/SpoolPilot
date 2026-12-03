"""SQLite database schema, safe migrations, and async helpers for SpoolPilot v8.0.0."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import aiosqlite

BASE_DIR = Path(__file__).resolve().parent.parent
_INITIAL_ENV_DIR = os.environ.get("SPOOLPILOT_DATA_DIR") or os.environ.get("BAMBUSPOOL_DATA_DIR")
DATA_DIR = Path(_INITIAL_ENV_DIR) if _INITIAL_ENV_DIR else (BASE_DIR / "data")
THUMBNAILS_DIR = DATA_DIR / "thumbnails"
PHOTOS_DIR = DATA_DIR / "photos"
ARCHIVES_DIR = DATA_DIR / "archives"
DOWNLOADS_DIR = DATA_DIR / "downloads"
LIBRARY_DIR = DATA_DIR / "library"
TEMP_DIR = DATA_DIR / "temp"
LOGS_DIR = DATA_DIR / "logs"
BACKUPS_INTERNAL_DIR = DATA_DIR / "backups"
DB_PATH = DATA_DIR / "bambuspool.db"


def get_data_dir() -> Path:
    env_override = os.environ.get("SPOOLPILOT_DATA_DIR") or os.environ.get("BAMBUSPOOL_DATA_DIR")
    if env_override:
        return Path(env_override)
    return DATA_DIR


def get_db_path() -> Path:
    dd = get_data_dir()
    legacy_db = dd / "bambuspool.db"
    if legacy_db.exists():
        return legacy_db
    sp_db = dd / "spoolpilot.db"
    if sp_db.exists():
        return sp_db
    return legacy_db


def ensure_dirs() -> None:
    dd = get_data_dir()
    if dd != DATA_DIR:
        for sub in ("", "thumbnails", "photos", "archives", "downloads", "library", "temp", "logs", "backups"):
            (dd / sub if sub else dd).mkdir(parents=True, exist_ok=True)
        return
    for d in (
        DATA_DIR,
        THUMBNAILS_DIR,
        PHOTOS_DIR,
        ARCHIVES_DIR,
        DOWNLOADS_DIR,
        LIBRARY_DIR,
        TEMP_DIR,
        LOGS_DIR,
        BACKUPS_INTERNAL_DIR,
    ):
        d.mkdir(parents=True, exist_ok=True)


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS printers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    serial_number TEXT NOT NULL UNIQUE,
    ip_address TEXT NOT NULL,
    access_code TEXT NOT NULL,
    model TEXT DEFAULT 'A1 Mini',
    brand TEXT DEFAULT 'Bambu Lab',
    driver_type TEXT DEFAULT 'bambu',
    port INTEGER DEFAULT 0,
    api_key TEXT DEFAULT '',
    camera_url TEXT DEFAULT '',
    bed_x INTEGER DEFAULT 0,
    bed_y INTEGER DEFAULT 0,
    bed_z INTEGER DEFAULT 0,
    avg_watts INTEGER DEFAULT 0,
    mounted_spool_id INTEGER,
    ams_type TEXT DEFAULT 'ams_lite',
    ams_count INTEGER DEFAULT 1,
    ht_count INTEGER DEFAULT 0,
    is_active INTEGER DEFAULT 1,
    print_hours_offset REAL DEFAULT 0.0,
    runtime_seconds INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS spools (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    brand TEXT DEFAULT 'Bambu Lab',
    material TEXT NOT NULL,
    subtype TEXT DEFAULT '',
    color_name TEXT DEFAULT '',
    rgba TEXT DEFAULT 'FFFFFFFF',
    label_weight REAL DEFAULT 1000.0,
    core_weight REAL DEFAULT 250.0,
    weight_used REAL DEFAULT 0.0,
    cost_per_kg REAL,
    tag_uid TEXT,
    tray_uuid TEXT,
    is_rfid INTEGER DEFAULT 0,
    notes TEXT,
    archived INTEGER DEFAULT 0,
    bambuddy_spool_id INTEGER,
    cloud_spool_id INTEGER,
    spoolman_id INTEGER,
    client_uuid TEXT,
    ean_barcode TEXT,
    nozzle_temp_min INTEGER,
    nozzle_temp_max INTEGER,
    nozzle_temp INTEGER,
    bed_temp INTEGER,
    flow_ratio REAL,
    pa_k REAL,
    diameter_mm REAL DEFAULT 1.75,
    last_used_at TEXT,
    last_dried_at TEXT,
    last_dried_temp INTEGER,
    last_dried_hours REAL,
    dry_interval_days INTEGER,
    drying_snoozed_until TEXT,
    drying_started_at TEXT,
    drying_until TEXT,
    drying_target_temp INTEGER,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS slot_assignments (
    printer_id INTEGER NOT NULL,
    ams_id INTEGER NOT NULL,
    slot_id INTEGER NOT NULL,
    spool_id INTEGER NOT NULL,
    manual_lock INTEGER DEFAULT 0,
    updated_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (printer_id, ams_id, slot_id),
    FOREIGN KEY (spool_id) REFERENCES spools(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS prints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    printer_id INTEGER,
    title TEXT NOT NULL,
    filename TEXT DEFAULT '',
    status TEXT DEFAULT 'completed',
    source TEXT DEFAULT 'lan',
    subtask_id TEXT,
    cloud_task_id TEXT UNIQUE,
    bambuddy_archive_id INTEGER UNIQUE,
    plate_index INTEGER,
    filament_grams REAL DEFAULT 0.0,
    planned_grams REAL DEFAULT 0.0,
    purge_grams REAL DEFAULT 0.0,
    filament_type TEXT,
    filament_color TEXT,
    cost_pln REAL,
    duration_seconds INTEGER,
    thumbnail_file TEXT,
    photo_file TEXT,
    archive_3mf_path TEXT,
    is_favorite INTEGER DEFAULT 0,
    makerworld_url TEXT,
    designer TEXT,
    notes TEXT,
    layer_height REAL,
    total_layers INTEGER,
    energy_kwh REAL,
    energy_cost_pln REAL,
    grams_deducted INTEGER DEFAULT 0,
    slot_breakdown_json TEXT,
    started_at TEXT,
    completed_at TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_prints_subtask_id ON prints(subtask_id);
CREATE INDEX IF NOT EXISTS idx_prints_started_at ON prints(started_at);

CREATE TABLE IF NOT EXISTS spool_usage_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spool_id INTEGER NOT NULL,
    print_id INTEGER,
    printer_id INTEGER,
    print_title TEXT,
    grams_used REAL NOT NULL,
    cost_pln REAL,
    status TEXT DEFAULT 'completed',
    source TEXT DEFAULT 'lan',
    bambuddy_log_id INTEGER UNIQUE,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (spool_id) REFERENCES spools(id) ON DELETE CASCADE,
    FOREIGN KEY (print_id) REFERENCES prints(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS spool_drying_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spool_id INTEGER NOT NULL,
    dried_at TEXT NOT NULL,
    duration_hours REAL NOT NULL,
    temp_c INTEGER,
    notes TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (spool_id) REFERENCES spools(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_drying_spool_id ON spool_drying_logs(spool_id);

CREATE TABLE IF NOT EXISTS maintenance_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    printer_id INTEGER NOT NULL,
    key_code TEXT,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    interval_hours REAL NOT NULL DEFAULT 50.0,
    icon TEXT DEFAULT '🔧',
    enabled INTEGER DEFAULT 1,
    last_performed_at TEXT,
    last_performed_hours REAL DEFAULT 0.0,
    bambuddy_maint_id INTEGER UNIQUE,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS maintenance_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    maintenance_item_id INTEGER NOT NULL,
    printer_id INTEGER,
    item_name TEXT NOT NULL,
    performed_at TEXT NOT NULL,
    hours_at_maintenance REAL NOT NULL,
    notes TEXT,
    bambuddy_hist_id INTEGER UNIQUE,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (maintenance_item_id) REFERENCES maintenance_items(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS color_catalog (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    manufacturer TEXT NOT NULL,
    material TEXT DEFAULT '',
    color_name TEXT NOT NULL,
    hex_color TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_color_catalog_mfr ON color_catalog(manufacturer);

CREATE TABLE IF NOT EXISTS spool_catalog (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    core_weight REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_guard_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    status TEXT NOT NULL,
    engine TEXT DEFAULT 'cv',
    spaghetti_score REAL DEFAULT 0.0,
    blob_score REAL DEFAULT 0.0,
    confidence REAL DEFAULT 0.0,
    summary_pl TEXT NOT NULL,
    photo_file TEXT,
    layer_num INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS model_library (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    platform TEXT DEFAULT 'local',
    source_url TEXT DEFAULT '',
    file_path TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    file_ext TEXT NOT NULL,
    size_bytes INTEGER DEFAULT 0,
    thumbnail_url TEXT DEFAULT '',
    dim_x_mm REAL DEFAULT 0.0,
    dim_y_mm REAL DEFAULT 0.0,
    dim_z_mm REAL DEFAULT 0.0,
    volume_cm3 REAL DEFAULT 0.0,
    triangles INTEGER DEFAULT 0,
    fits_a1_mini TEXT DEFAULT 'ok',
    estimated_grams REAL DEFAULT 0.0,
    estimated_seconds INTEGER DEFAULT 0,
    filament_type TEXT DEFAULT 'PLA',
    tags TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    opened_in_studio_count INTEGER DEFAULT 0,
    is_favorite INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_model_library_created ON model_library(created_at);

CREATE TABLE IF NOT EXISTS print_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    platform TEXT DEFAULT 'local',
    external_url TEXT DEFAULT '',
    file_path TEXT DEFAULT '',
    thumbnail_url TEXT DEFAULT '',
    estimated_grams REAL DEFAULT 0.0,
    estimated_seconds INTEGER DEFAULT 0,
    filament_type TEXT DEFAULT 'PLA',
    spool_id INTEGER,
    library_model_id INTEGER,
    client_name TEXT DEFAULT '',
    quoted_price_pln REAL DEFAULT 0.0,
    night_auto_off INTEGER DEFAULT 0,
    priority INTEGER DEFAULT 0,
    notes TEXT DEFAULT '',
    status TEXT DEFAULT 'queued',
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS client_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_name TEXT NOT NULL DEFAULT 'Znajomy / Klient',
    title TEXT NOT NULL,
    quantity INTEGER DEFAULT 1,
    grams_total REAL DEFAULT 0.0,
    print_seconds INTEGER DEFAULT 0,
    cost_self_pln REAL DEFAULT 0.0,
    price_charged_pln REAL NOT NULL DEFAULT 0.0,
    profit_pln REAL DEFAULT 0.0,
    spool_id INTEGER,
    status TEXT DEFAULT 'wycenione', -- 'wycenione', 'w_druku', 'gotowe', 'rozliczone'
    notes TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    severity TEXT DEFAULT 'info',
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    is_read INTEGER DEFAULT 0,
    meta_json TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_notifications_created ON notifications(created_at);

CREATE TABLE IF NOT EXISTS saved_models (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    author TEXT DEFAULT '',
    thumbnail_url TEXT DEFAULT '',
    web_url TEXT DEFAULT '',
    weight_g REAL DEFAULT 0.0,
    duration_sec INTEGER DEFAULT 0,
    has_3mf INTEGER DEFAULT 0,
    collection_name TEXT DEFAULT 'Ulubione',
    created_at TEXT DEFAULT (datetime('now')),
    UNIQUE(platform, external_id)
);

CREATE INDEX IF NOT EXISTS idx_saved_models_created ON saved_models(created_at);

CREATE TABLE IF NOT EXISTS translation_cache (
    src_text TEXT PRIMARY KEY,
    en_text TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS model_meta_cache (
    cache_key TEXT PRIMARY KEY,
    weight_g REAL DEFAULT 0.0,
    duration_sec INTEGER DEFAULT 0,
    filaments_json TEXT DEFAULT '[]',
    has_3mf INTEGER DEFAULT 0,
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS dismissed_recommendations (
    model_key TEXT PRIMARY KEY,
    platform TEXT DEFAULT '',
    external_id TEXT DEFAULT '',
    title TEXT DEFAULT '',
    reason TEXT DEFAULT 'dismissed',
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS processed_sync_ops (
    op_id TEXT PRIMARY KEY,
    processed_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS deleted_cloud_spools (
    cloud_spool_id INTEGER PRIMARY KEY,
    deleted_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS deleted_cloud_tasks (
    cloud_task_id TEXT PRIMARY KEY,
    deleted_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ams_humidity_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ams_id INTEGER NOT NULL DEFAULT 0,
    humidity_pct REAL,
    humidity_idx INTEGER,
    temp_c REAL,
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ams_hum_ams_id ON ams_humidity_history(ams_id, id DESC);

CREATE TABLE IF NOT EXISTS shopping_list (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    brand TEXT DEFAULT 'Bambu Lab',
    material TEXT DEFAULT 'PLA',
    subtype TEXT DEFAULT '',
    color_name TEXT DEFAULT '',
    rgba TEXT DEFAULT 'FFFFFFFF',
    is_refill INTEGER DEFAULT 0,
    qty INTEGER DEFAULT 1,
    refill_qty INTEGER DEFAULT NULL,
    label_weight REAL DEFAULT 1000.0,
    note TEXT DEFAULT '',
    source_spool_id INTEGER,
    bought INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);
"""

TABLE_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "printers": [
        ("brand", "TEXT DEFAULT 'Bambu Lab'"),
        ("driver_type", "TEXT DEFAULT 'bambu'"),
        ("port", "INTEGER DEFAULT 0"),
        ("api_key", "TEXT DEFAULT ''"),
        ("camera_url", "TEXT DEFAULT ''"),
        ("bed_x", "INTEGER DEFAULT 0"),
        ("bed_y", "INTEGER DEFAULT 0"),
        ("bed_z", "INTEGER DEFAULT 0"),
        ("avg_watts", "INTEGER DEFAULT 0"),
        ("mounted_spool_id", "INTEGER"),
        ("ams_type", "TEXT DEFAULT 'ams_lite'"),
        ("ams_count", "INTEGER DEFAULT 1"),
        ("ht_count", "INTEGER DEFAULT 0"),
        ("print_hours_offset", "REAL DEFAULT 0.0"),
        ("runtime_seconds", "INTEGER DEFAULT 0"),
        ("created_at", "TEXT"),
        ("updated_at", "TEXT"),
    ],
    "spools": [
        ("tag_uid", "TEXT"),
        ("tray_uuid", "TEXT"),
        ("rgba", "TEXT DEFAULT 'FFFFFFFF'"),
        ("is_rfid", "INTEGER DEFAULT 0"),
        ("cloud_spool_id", "INTEGER"),
        ("spoolman_id", "INTEGER"),
        ("client_uuid", "TEXT"),
        ("ean_barcode", "TEXT"),
        ("nozzle_temp_min", "INTEGER"),
        ("nozzle_temp_max", "INTEGER"),
        ("nozzle_temp", "INTEGER"),
        ("bed_temp", "INTEGER"),
        ("flow_ratio", "REAL"),
        ("pa_k", "REAL"),
        ("diameter_mm", "REAL DEFAULT 1.75"),
        ("last_dried_at", "TEXT"),
        ("last_dried_temp", "INTEGER"),
        ("last_dried_hours", "REAL"),
        ("dry_interval_days", "INTEGER"),
        ("drying_snoozed_until", "TEXT"),
        ("drying_started_at", "TEXT"),
        ("drying_until", "TEXT"),
        ("drying_target_temp", "INTEGER"),
        ("is_refill", "INTEGER DEFAULT 0"),
    ],
    "prints": [
        ("planned_grams", "REAL DEFAULT 0.0"),
        ("purge_grams", "REAL DEFAULT 0.0"),
        ("photo_file", "TEXT"),
        ("archive_3mf_path", "TEXT"),
        ("is_favorite", "INTEGER DEFAULT 0"),
        ("makerworld_url", "TEXT"),
        ("designer", "TEXT"),
        ("notes", "TEXT"),
        ("layer_height", "REAL"),
        ("total_layers", "INTEGER"),
        ("energy_kwh", "REAL"),
        ("energy_cost_pln", "REAL"),
        ("settings_json", "TEXT"),
        ("objects_json", "TEXT"),
    ],
    "print_queue": [
        ("spool_id", "INTEGER"),
        ("library_model_id", "INTEGER"),
        ("client_name", "TEXT DEFAULT ''"),
        ("quoted_price_pln", "REAL DEFAULT 0.0"),
        ("night_auto_off", "INTEGER DEFAULT 0"),
        ("priority", "INTEGER DEFAULT 0"),
    ],
    "shopping_list": [
        ("refill_qty", "INTEGER DEFAULT NULL"),
    ],
}

DEFAULT_SETTINGS: dict[str, str] = {
    "language": "en",
    "auto_check_updates": "true",
    "update_channel": "stable",
    "preferred_slicer": "auto",
    "export_all_slicers": "true",
    "default_cost_per_kg": "60.0",
    "currency": "PLN",
    "energy_cost_per_kwh": "1.15",
    "energy_night_rate_kwh": "0.75",
    "energy_night_tariff_enabled": "false",
    "energy_night_start": "22:00",
    "energy_night_end": "06:00",
    "printer_avg_watts": "95",
    "machine_depreciation_pln_h": "1.50",
    "labor_rate_pln_h": "40.0",
    "printer_purchase_price_pln": "899.0",
    "voice_tts_enabled": "false",
    "auto_finish_photo": "true",
    "auto_clear_finished_after_cooldown": "true",
    "prints_since_pei_wash": "0",
    "low_spool_threshold_g": "100",
    "notify_low_spool": "true",
    "cloud_sync_enabled": "true",
    "cloud_sync_interval_sec": "60",
    "bambu_cloud_region": "global",
    "auto_create_rfid_spools": "true",
    # 3D Library & Bambu Studio Bridge + v6.5 Filament Preset Sync
    "watch_windows_downloads": "true",
    "auto_open_caught_in_studio": "false",
    "studio_inject_ams_spools": "true",
    "studio_auto_sync_spools": "true",
    "studio_sync_interval_min": "15",
    "studio_weight_in_preset_name": "true",
    "last_studio_sync_at": "",
    "last_studio_filament_sync_at": "",
    "last_studio_sync_count": "0",
    "last_studio_filament_sync_count": "0",
    # Backups, Cloud Sync & CSV Export (v6.5)
    "backup_auto_enabled": "true",
    "backup_interval_hours": "24",
    "backup_after_print": "true",
    "backup_keep_count": "10",
    "backup_include_thumbnails": "false",
    "backup_local_dir": "",
    "backup_sync_documents_local": "true",
    "backup_sync_gdrive_local": "true",
    "backup_sync_onedrive_local": "true",
    "backup_sync_dropbox_local": "false",
    "backup_sync_mega_local": "false",
    "dropbox_access_token": "",
    "webdav_url": "",
    "webdav_user": "",
    "webdav_password": "",
    "last_backup_at": "",
    "last_backup_path": "",
    "csv_delimiter": ";",
    # 6-Engine 3D Meta-Search & v7.1 Personalized Recommendations + RPG MAX + Burn-Rate
    "search_bilingual_enabled": "true",
    "search_default_sort": "smart",
    "thingiverse_api_token": "",
    "rec_preferred_themes": "",
    "gamification_enabled": "true",
    "reorder_lead_days": "5",
    # AI Camera Guard
    "ai_guard_enabled": "true",
    "ai_guard_interval_sec": "150",
    "ai_guard_sensitivity": "72",
    "ai_guard_auto_pause": "false",
    "ai_guard_auto_light": "true",
    "gemini_api_key": "",
    # Smart Plug Wi-Fi
    "smart_plug_enabled": "false",
    "smart_plug_type": "shelly",
    "smart_plug_ip": "",
    "smart_plug_user": "",
    "smart_plug_password": "",
    "smart_plug_device_id": "",
    "smart_plug_local_key": "",
    "smart_plug_auto_off_night": "false",
    "smart_plug_off_nozzle_c": "50",
    # Notifications, Quiet Hours & Alerts
    "quiet_hours_enabled": "false",
    "quiet_hours_start": "22:00",
    "quiet_hours_end": "07:00",
    "notify_windows_toast": "true",
    "notify_browser": "true",
    "notify_sound": "true",
    "notify_print_finish": "true",
    "notify_print_failed": "true",
    "notify_stage_changes": "true",
    "notify_progress_milestones": "true",
    "notify_bed_cooled": "true",
    "bed_cooled_temp_c": "35",
    "notify_drying_reminder": "true",
    "notify_maintenance_due": "true",
    "notify_printer_offline": "true",
    "notify_printer_online": "true",
    "dry_days_pa_tpu": "3",
    "dry_days_petg_abs": "7",
    "dry_days_pla": "30",
    "dry_days_petg_tpu": "14",
    "ntfy_topic": "",
    "discord_webhook_url": "",
}


DEFAULT_COLOR_CATALOG: list[tuple[str, str, str, str]] = [
    ("Bambu Lab", "PLA Basic", "Bambu Green", "#00AE42"),
    ("Bambu Lab", "PLA Basic", "Black", "#000000"),
    ("Bambu Lab", "PLA Basic", "Jade White", "#FFFFFF"),
    ("Bambu Lab", "PLA Basic", "Gold", "#E4BD68"),
    ("Bambu Lab", "PLA Basic", "Silver", "#A6A9AA"),
    ("Bambu Lab", "PLA Basic", "Orange", "#FF6A13"),
    ("Bambu Lab", "PLA Basic", "Sunflower Yellow", "#FEC600"),
    ("Bambu Lab", "PLA Basic", "Cobalt Blue", "#0056B8"),
    ("Bambu Lab", "PLA Basic", "Cyan", "#0086D6"),
    ("Bambu Lab", "PLA Basic", "Magenta", "#EC008C"),
    ("Bambu Lab", "PLA Matte", "Charcoal", "#1E293B"),
    ("Bambu Lab", "PLA Matte", "Ivory White", "#F8FAFC"),
    ("Bambu Lab", "PLA Matte", "Ash Gray", "#9B9EA0"),
    ("Bambu Lab", "PLA Matte", "Scarlet Red", "#DE4343"),
    ("Bambu Lab", "PLA Matte", "Ice Blue", "#A3D8E1"),
    ("Bambu Lab", "PLA Matte", "Sakura Pink", "#E8AFCF"),
    ("Bambu Lab", "PLA Matte", "Latte Brown", "#AE835B"),
    ("Bambu Lab", "PLA Matte", "Lemon Yellow", "#F7D959"),
    ("Bambu Lab", "PLA Matte", "Marine Blue", "#0078BF"),
    ("Bambu Lab", "PLA Matte", "Dark Green", "#2D5A27"),
    ("Bambu Lab", "PLA Silk", "Gold", "#D97706"),
    ("Bambu Lab", "PLA Silk", "Copper", "#B45309"),
    ("Bambu Lab", "PLA Silk", "Silver", "#CBD5E1"),
    ("Bambu Lab", "PETG HF", "Black", "#111827"),
    ("Bambu Lab", "PETG HF", "White", "#F1F5F9"),
    ("Bambu Lab", "PETG HF", "Gray", "#64748B"),
    ("Bambu Lab", "PETG HF", "Blue", "#0056B8"),
    ("Bambu Lab", "PETG HF", "Red", "#DC2626"),
    ("Bambu Lab", "PETG HF", "Green", "#00AE42"),
    ("Bambu Lab", "ASA", "Black", "#18181B"),
    ("Bambu Lab", "ASA", "Gray", "#71717A"),
    ("Bambu Lab", "TPU 95A HF", "Black", "#0F172A"),
    ("Bambu Lab", "TPU 95A HF", "Yellow", "#EAB308"),
    ("Polymaker", "PolyTerra PLA", "Charcoal Black", "#1F2937"),
    ("Polymaker", "PolyTerra PLA", "Cotton White", "#F9FAFB"),
    ("Polymaker", "PolyLite PETG", "Teal", "#14B8A6"),
    ("Polymaker", "PolyLite ASA", "Galaxy Gray", "#6B7280"),
    ("Fiberlogy", "Easy PLA", "Graphite", "#334155"),
    ("Fiberlogy", "Easy PET-G", "Orange", "#F97316"),
    ("Devil Design", "PLA", "Bright Green", "#22C55E"),
    ("Devil Design", "PETG", "Ruby Red", "#B91C1C"),
    ("Prusament", "PLA", "Prusa Orange", "#FA6831"),
    ("Prusament", "PETG", "Galaxy Black", "#1E1E24"),
    ("Sunlu", "PLA+", "Black", "#090D16"),
    ("Sunlu", "PETG", "Pure White", "#FFFFFF"),
    ("eSUN", "PLA+", "Cold White", "#F8FAFC"),
    ("eSUN", "ABS+", "Fire Engine Red", "#EF4444"),
]

DEFAULT_SPOOL_TARES: list[tuple[str, float]] = [
    ("Bambu Lab — Reusable ABS Spool (High-Temp / Standard)", 250.0),
    ("Bambu Lab — Cardboard Refill Core", 32.0),
    ("Polymaker / eSUN — Cardboard Spool 1 kg", 140.0),
    ("Sunlu / Jayo — Plastic Spool 1 kg", 195.0),
    ("Prusament — Hexagonal PC Spool 1 kg", 200.0),
    ("Fiberlogy — Plastic Spool 0.85 kg", 240.0),
    ("Devil Design — Clear Plastic Spool 1 kg", 230.0),
    ("Spectrum Filaments — Black Plastic Spool 1 kg", 220.0),
    ("Rosa3D — Masterspool / Eco 1 kg", 165.0),
    ("Eryone / Elegoo — Cardboard Spool 1 kg", 150.0),
    ("Creality Hyper PLA — Plastic Spool 1 kg", 185.0),
    ("Overture — Cardboard Spool 1 kg", 145.0),
]


# Official Bambu Lab filament lines & colors added after the initial seed; init_db() inserts any missing rows
# cleanly into existing databases without duplicating user entries.
CATALOG_ADDITIONS: list[tuple[str, str, str, str]] = [
    # Bambu Lab PLA Basic (full core palette)
    ("Bambu Lab", "PLA Basic", "Red", "#C12E1F"),
    ("Bambu Lab", "PLA Basic", "Light Gray", "#D1D3D5"),
    ("Bambu Lab", "PLA Basic", "Gray", "#8E9089"),
    ("Bambu Lab", "PLA Basic", "Dark Gray", "#545454"),
    ("Bambu Lab", "PLA Basic", "Blue", "#0A2CA5"),
    ("Bambu Lab", "PLA Basic", "Blue Gray", "#5B6579"),
    ("Bambu Lab", "PLA Basic", "Indigo Purple", "#482960"),
    ("Bambu Lab", "PLA Basic", "Purple", "#5E43B7"),
    ("Bambu Lab", "PLA Basic", "Pink", "#F55A74"),
    ("Bambu Lab", "PLA Basic", "Hot Pink", "#F5547C"),
    ("Bambu Lab", "PLA Basic", "Beige", "#F7E6DE"),
    ("Bambu Lab", "PLA Basic", "Brown", "#9D432C"),
    ("Bambu Lab", "PLA Basic", "Cocoa Brown", "#6F5034"),
    ("Bambu Lab", "PLA Basic", "Bronze", "#847D48"),
    ("Bambu Lab", "PLA Basic", "Maroon Red", "#9D2235"),
    ("Bambu Lab", "PLA Basic", "Mistletoe Green", "#3F8E43"),
    ("Bambu Lab", "PLA Basic", "Bright Green", "#BECF00"),
    ("Bambu Lab", "PLA Basic", "Turquoise", "#00B1B7"),
    ("Bambu Lab", "PLA Basic", "Yellow", "#F4EE2A"),
    ("Bambu Lab", "PLA Basic", "Pumpkin Orange", "#FF9016"),
    # Bambu Lab PLA Matte (full core palette)
    ("Bambu Lab", "PLA Matte", "Nardo Gray", "#757575"),
    ("Bambu Lab", "PLA Matte", "Bone White", "#CBC6B8"),
    ("Bambu Lab", "PLA Matte", "Desert Tan", "#E8DBB7"),
    ("Bambu Lab", "PLA Matte", "Lilac Purple", "#AE96D4"),
    ("Bambu Lab", "PLA Matte", "Terracotta", "#B15533"),
    ("Bambu Lab", "PLA Matte", "Grass Green", "#61C680"),
    ("Bambu Lab", "PLA Matte", "Plum", "#950051"),
    ("Bambu Lab", "PLA Matte", "Mandarin Orange", "#F99963"),
    ("Bambu Lab", "PLA Matte", "Dark Blue", "#042F56"),
    ("Bambu Lab", "PLA Matte", "Dark Red", "#BB3D43"),
    ("Bambu Lab", "PLA Matte", "Dark Brown", "#7D6556"),
    ("Bambu Lab", "PLA Matte", "Caramel", "#AE835B"),
    # Bambu Lab PLA Silk
    ("Bambu Lab", "PLA Silk", "White", "#F4F5F6"),
    ("Bambu Lab", "PLA Silk", "Blue", "#008BDA"),
    ("Bambu Lab", "PLA Silk", "Candy Red", "#D02727"),
    ("Bambu Lab", "PLA Silk", "Candy Green", "#018814"),
    ("Bambu Lab", "PLA Silk", "Purple", "#8671CB"),
    ("Bambu Lab", "PLA Silk", "Pink", "#F3A1B8"),
    ("Bambu Lab", "PLA Silk", "Rose Gold", "#BA9594"),
    # Bambu Lab PETG HF
    ("Bambu Lab", "PETG HF", "Yellow", "#FFD00B"),
    ("Bambu Lab", "PETG HF", "Orange", "#F75403"),
    ("Bambu Lab", "PETG HF", "Lake Blue", "#1F79E5"),
    ("Bambu Lab", "PETG HF", "Cream", "#F9DFB9"),
    ("Bambu Lab", "PETG HF", "Dark Gray", "#515151"),
    ("Bambu Lab", "PETG HF", "Forest Green", "#39541A"),
    ("Bambu Lab", "PETG HF", "Lime Green", "#6EE53C"),
    ("Bambu Lab", "PETG HF", "Peanut Brown", "#875718"),
    # Bambu Lab PETG Basic
    ("Bambu Lab", "PETG Basic", "Black", "#000000"),
    ("Bambu Lab", "PETG Basic", "White", "#FFFFFF"),
    ("Bambu Lab", "PETG Basic", "Gray", "#8E9089"),
    ("Bambu Lab", "PETG Basic", "Red", "#C12E1F"),
    ("Bambu Lab", "PETG Basic", "Orange", "#F75403"),
    ("Bambu Lab", "PETG Basic", "Yellow", "#F4D53F"),
    ("Bambu Lab", "PETG Basic", "Green", "#00AE42"),
    ("Bambu Lab", "PETG Basic", "Blue", "#0A2CA5"),
    ("Bambu Lab", "PETG Basic", "Reflex Blue", "#1F2A8C"),
    ("Bambu Lab", "PETG Basic", "Navy Blue", "#0C2340"),
    ("Bambu Lab", "PETG Basic", "Misty Blue", "#8AA8C8"),
    ("Bambu Lab", "PETG Basic", "Dark Brown", "#4D3324"),
    # Bambu Lab PETG Translucent
    ("Bambu Lab", "PETG Translucent", "Clear", "#F2F4F7"),
    ("Bambu Lab", "PETG Translucent", "Gray", "#8E8E8E"),
    ("Bambu Lab", "PETG Translucent", "Teal", "#77EDD7"),
    ("Bambu Lab", "PETG Translucent", "Light Blue", "#61B0FF"),
    ("Bambu Lab", "PETG Translucent", "Orange", "#FF911A"),
    ("Bambu Lab", "PETG Translucent", "Olive", "#748C45"),
    ("Bambu Lab", "PETG Translucent", "Brown", "#C9A381"),
    ("Bambu Lab", "PETG Translucent", "Purple", "#D6ABFF"),
    # Bambu Lab ABS & ASA
    ("Bambu Lab", "ABS", "Black", "#000000"),
    ("Bambu Lab", "ABS", "White", "#FFFFFF"),
    ("Bambu Lab", "ABS", "Silver", "#87909A"),
    ("Bambu Lab", "ABS", "Red", "#D32941"),
    ("Bambu Lab", "ABS", "Blue", "#0A2CA5"),
    ("Bambu Lab", "ABS", "Orange", "#FF6A13"),
    ("Bambu Lab", "ABS", "Bambu Green", "#00AE42"),
    ("Bambu Lab", "ABS", "Tangerine Yellow", "#FFC72C"),
    ("Bambu Lab", "ASA", "White", "#FFFFFF"),
    ("Bambu Lab", "ASA", "Blue", "#2140B4"),
    ("Bambu Lab", "ASA", "Red", "#E02928"),
    ("Bambu Lab", "ASA", "Green", "#00A6A0"),
    # Bambu Lab TPU 95A HF
    ("Bambu Lab", "TPU 95A HF", "White", "#FFFFFF"),
    ("Bambu Lab", "TPU 95A HF", "Gray", "#939393"),
    ("Bambu Lab", "TPU 95A HF", "Red", "#EC0000"),
    ("Bambu Lab", "TPU 95A HF", "Blue", "#5EA9FD"),
]


async def get_db() -> aiosqlite.Connection:
    ensure_dirs()
    conn = await aiosqlite.connect(str(get_db_path()), timeout=15.0)
    try:
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA busy_timeout = 10000;")
        await conn.execute("PRAGMA foreign_keys = ON;")
        return conn
    except Exception:
        await conn.close()
        raise


async def init_db() -> None:
    ensure_dirs()
    conn = await get_db()
    try:
        await conn.execute("PRAGMA journal_mode = WAL;")
        await conn.executescript(SCHEMA_SQL)

        for tbl, cols in TABLE_MIGRATIONS.items():
            cur = await conn.execute(f"PRAGMA table_info({tbl})")
            existing_cols = {r["name"] for r in await cur.fetchall()}
            for col_name, col_def in cols:
                if col_name not in existing_cols:
                    await conn.execute(f"ALTER TABLE {tbl} ADD COLUMN {col_name} {col_def}")

        await conn.execute("CREATE INDEX IF NOT EXISTS idx_spools_tray_uuid ON spools(tray_uuid)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_spools_tag_uid ON spools(tag_uid)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_spools_cloud_id ON spools(cloud_spool_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_spools_spoolman_id ON spools(spoolman_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_spools_client_uuid ON spools(client_uuid)")

        for k, v in DEFAULT_SETTINGS.items():
            await conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, v),
            )

        # Seed built-in color & tare catalogs for clean GitHub installs (zero external DB needed)
        cur_cc = await conn.execute("SELECT COUNT(*) AS cnt FROM color_catalog")
        if int((await cur_cc.fetchone())["cnt"] or 0) == 0:
            await conn.executemany(
                "INSERT INTO color_catalog (manufacturer, material, color_name, hex_color) VALUES (?, ?, ?, ?)",
                DEFAULT_COLOR_CATALOG,
            )

        # Lines added after the first release of the catalog: insert only what an existing install is missing
        for mfr, mat, cname, hx in CATALOG_ADDITIONS:
            cur_ex = await conn.execute(
                "SELECT 1 FROM color_catalog WHERE manufacturer = ? AND material = ? AND color_name = ?", (mfr, mat, cname)
            )
            if await cur_ex.fetchone() is None:
                await conn.execute(
                    "INSERT INTO color_catalog (manufacturer, material, color_name, hex_color) VALUES (?, ?, ?, ?)",
                    (mfr, mat, cname, hx),
                )

        cur_sc = await conn.execute("SELECT COUNT(*) AS cnt FROM spool_catalog")
        if int((await cur_sc.fetchone())["cnt"] or 0) == 0:
            await conn.executemany(
                "INSERT OR IGNORE INTO spool_catalog (name, core_weight) VALUES (?, ?)",
                DEFAULT_SPOOL_TARES,
            )

        # v6.5.0 repair: fix truncated duration_seconds (< 60s) on completed prints caused by mid-print restart
        await conn.execute(
            """
            UPDATE prints
            SET duration_seconds = CAST(strftime('%s', completed_at) - strftime('%s', started_at) AS INTEGER)
            WHERE status = 'completed'
              AND COALESCE(duration_seconds, 0) < 60
              AND started_at IS NOT NULL
              AND completed_at IS NOT NULL
              AND (strftime('%s', completed_at) - strftime('%s', started_at)) > 120
            """
        )
        # v7.0.0 repair: clear any boolean-poisoned backup_local_dir value
        await conn.execute(
            """
            UPDATE settings
            SET value = ''
            WHERE key = 'backup_local_dir'
              AND lower(trim(COALESCE(value, ''))) IN ('true', 'false', '1', '0')
            """
        )
        await conn.commit()
    finally:
        await conn.close()


async def get_setting(conn: aiosqlite.Connection, key: str, default: str | None = None) -> str | None:
    cur = await conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = await cur.fetchone()
    if row is None or row["value"] is None:
        return default
    return str(row["value"])


async def set_setting(conn: aiosqlite.Connection, key: str, value: str | None) -> None:
    if value is None:
        await conn.execute("DELETE FROM settings WHERE key = ?", (key,))
    else:
        await conn.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now')
            """,
            (key, str(value)),
        )


async def get_all_settings(conn: aiosqlite.Connection) -> dict[str, Any]:
    cur = await conn.execute("SELECT key, value FROM settings")
    rows = await cur.fetchall()
    return {r["key"]: r["value"] for r in rows}


def _spool_field(spool: Any, key: str) -> str:
    if spool is None:
        return ""
    try:
        val = spool[key]
    except (KeyError, IndexError, TypeError):
        val = getattr(spool, key, "") if not isinstance(spool, dict) else spool.get(key, "")
    return str(val or "").strip()


def format_spool_filament_label(spool: Any) -> str:
    """Return canonical filament label including subtype, e.g. 'PLA Matte Ash Gray'."""
    material = _spool_field(spool, "material")
    subtype = _spool_field(spool, "subtype")
    color_name = _spool_field(spool, "color_name")
    parts: list[str] = []
    if material:
        parts.append(material)
    if subtype:
        sub_low = subtype.lower()
        mat_low = material.lower()
        if mat_low and sub_low.startswith(mat_low + " "):
            subtype = subtype[len(material):].strip()
        elif mat_low and (sub_low == mat_low or mat_low.endswith(" " + sub_low)):
            subtype = ""
        if subtype:
            parts.append(subtype)
    prefix = " ".join(parts).strip()
    if color_name:
        col_low = color_name.lower()
        if prefix and (col_low == prefix.lower() or col_low.startswith(prefix.lower() + " ")):
            return color_name
        if subtype and (col_low == subtype.lower() or col_low.startswith(subtype.lower() + " ")):
            color_name = color_name[len(subtype):].strip()
        if color_name:
            parts.append(color_name)
    return " ".join(p for p in parts if p).strip()


def format_spool_display_name(spool: Any) -> str:
    """Return full display name including brand, material, subtype, and color, e.g. 'Bambu Lab PLA Matte Ash Gray'."""
    brand = _spool_field(spool, "brand")
    label = format_spool_filament_label(spool)
    if brand and label:
        if label.lower().startswith(brand.lower() + " "):
            return label
        return f"{brand} {label}".strip()
    return brand or label

