import json
import logging
import os
import re
import sys
from typing import Any, Dict

logger = logging.getLogger("OSM_DB")

# Path to persistent local database configuration (frozen-safe for PyInstaller builds)
IS_FROZEN = bool(getattr(sys, "frozen", False))
if IS_FROZEN:
    EXE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    APPDATA_CONFIG_DIR = os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
        "OSMScannerStudio",
    )
    try:
        os.makedirs(APPDATA_CONFIG_DIR, exist_ok=True)
    except Exception:
        pass
    _portable_cfg = os.path.join(EXE_DIR, "db_config.json")
    CONFIG_DIR = EXE_DIR if os.path.exists(_portable_cfg) else APPDATA_CONFIG_DIR
else:
    EXE_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    APPDATA_CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
    CONFIG_DIR = APPDATA_CONFIG_DIR
CONFIG_FILE = os.path.join(CONFIG_DIR, "db_config.json")


def normalize_output_drive(path_str: str) -> str:
    """Normalizes an output drive/base path while preserving UNC (//server/share) prefixes."""
    if not path_str:
        return ""
    norm = str(path_str).strip().replace("\\", "/").rstrip("/")
    if norm.startswith("//"):
        return "//" + re.sub(r"/+", "/", norm[2:])
    return re.sub(r"/+", "/", norm)


def infer_db_mode(host: str, explicit_mode: str = "") -> str:
    """Determines 'local' vs 'server' mode from explicit config or host address."""
    mode = str(explicit_mode or "").strip().lower()
    if mode in ("local", "server"):
        return mode
    h = str(host or "").strip().lower()
    if h in ("127.0.0.1", "localhost", "::1", "."):
        return "local"
    return "server"

# Automatically load environment variables from project .env if present
def _load_env_file():
    candidates = [
        os.path.join(EXE_DIR, ".env"),
        os.path.join(CONFIG_DIR, ".env"),
        os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")),
    ]
    seen = set()
    for env_path in candidates:
        norm_p = os.path.normcase(os.path.abspath(env_path))
        if norm_p in seen or not os.path.exists(env_path):
            continue
        seen.add(norm_p)
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip("'\"")
                    if k and k not in os.environ:
                        os.environ[k] = v
        except Exception as e:
            logger.debug(f"Could not load .env file ({env_path}): {e}")

_load_env_file()

# Safe defaults without hardcoded values (loaded from database_configurations once connected)
DEFAULT_DB_CONFIG: Dict[str, Any] = {
    "host": os.environ.get("OSM_DB_HOST", ""),
    "port": int(os.environ.get("OSM_DB_PORT", 3306)),
    "user": os.environ.get("OSM_DB_USER", ""),
    "password": os.environ.get("OSM_DB_PASSWORD", ""),
    "database": os.environ.get("OSM_DB_NAME", ""),
    "db_mode": infer_db_mode(os.environ.get("OSM_DB_HOST", ""), os.environ.get("OSM_DB_MODE", "")),
    # Configurable Output Drive / Storage Base Path (persisted in database_configurations)
    "output_drive": normalize_output_drive(
        os.environ.get("OSM_OUTPUT_DRIVE")
        or os.environ.get("OSM_NETWORK_STORAGE_PATH")
        or ""
    ),
    # Duplex Sync Peer Configuration (persisted in database_configurations)
    "sync_target_database": os.environ.get("OSM_SYNC_TARGET_DB", ""),
    "sync_target_host": os.environ.get("OSM_SYNC_TARGET_HOST", ""),
    "sync_target_port": int(os.environ.get("OSM_SYNC_TARGET_PORT", 0)),
    "sync_target_user": os.environ.get("OSM_SYNC_TARGET_USER", ""),
    "sync_target_password": os.environ.get("OSM_SYNC_TARGET_PASSWORD", ""),
    # Automatic Duplex Sync
    "auto_sync_enabled": True,
    "auto_sync_interval_seconds": 60,
}

DB_CONFIG: Dict[str, Any] = dict(DEFAULT_DB_CONFIG)

SERVER_DB_CONFIG: Dict[str, Any] = {
    # Server / Evaluation Database Connection (where the 'scripts' table resides)
    "host": os.environ.get("OSM_SERVER_DB_HOST", ""),
    "port": int(os.environ.get("OSM_SERVER_DB_PORT", 3306)),
    "user": os.environ.get("OSM_SERVER_DB_USER", ""),
    "password": os.environ.get("OSM_SERVER_DB_PASSWORD", ""),
    "database": os.environ.get("OSM_SERVER_DB_NAME", ""),
}


def _update_server_db_config(cfg: Dict[str, Any]):
    SERVER_DB_CONFIG["host"] = cfg.get("sync_target_host") or cfg.get("host", "")
    SERVER_DB_CONFIG["port"] = int(cfg.get("sync_target_port") or cfg.get("port", 3306))
    SERVER_DB_CONFIG["user"] = cfg.get("sync_target_user") or cfg.get("user", "")
    SERVER_DB_CONFIG["password"] = cfg.get("sync_target_password") or cfg.get("password", "")
    SERVER_DB_CONFIG["database"] = cfg.get("sync_target_database") or ""


def is_db_configured() -> bool:
    """Returns True if database connection parameters are configured."""
    return bool(DB_CONFIG.get("host") and DB_CONFIG.get("user"))


def load_db_config() -> Dict[str, Any]:
    """Loads database connection configuration from disk, environment, or safe defaults."""
    _load_env_file()
    config = dict(DEFAULT_DB_CONFIG)

    # 1. Try loading from JSON configuration file
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    for k in (
                        "host", "port", "user", "password", "database", "db_mode", "output_drive",
                        "sync_target_database", "sync_target_host", "sync_target_port",
                        "sync_target_user", "sync_target_password",
                        "auto_sync_enabled", "auto_sync_interval_seconds"
                    ):
                        if k in data and data[k] is not None:
                            if k in ("port", "sync_target_port", "auto_sync_interval_seconds"):
                                config[k] = int(data[k])
                            elif k == "auto_sync_enabled":
                                config[k] = bool(data[k])
                            elif k == "output_drive":
                                config[k] = normalize_output_drive(str(data[k])) or DEFAULT_DB_CONFIG["output_drive"]
                            else:
                                config[k] = str(data[k])
        except Exception as e:
            logger.warning(f"Could not load {CONFIG_FILE}: {e}")

    # 2. Try loading from QSettings (registry / system storage) if JSON wasn't present
    elif os.environ.get("OSM_DB_HOST") is None:
        try:
            from PyQt6.QtCore import QSettings
            qsettings = QSettings("OSM", "DatabaseConfig")
            saved_host = qsettings.value("host")
            if saved_host:
                config["host"] = str(saved_host)
                config["port"] = int(qsettings.value("port", 3306))
                config["user"] = str(qsettings.value("user", ""))
                config["password"] = str(qsettings.value("password", ""))
                config["database"] = str(qsettings.value("database", DEFAULT_DB_CONFIG["database"]))
                config["db_mode"] = str(qsettings.value("db_mode", infer_db_mode(str(saved_host))))
                saved_drive = normalize_output_drive(str(qsettings.value("output_drive", "") or ""))
                if saved_drive:
                    config["output_drive"] = saved_drive
                config["sync_target_database"] = str(qsettings.value("sync_target_database", DEFAULT_DB_CONFIG["sync_target_database"]))
                if qsettings.value("sync_target_host"):
                    config["sync_target_host"] = str(qsettings.value("sync_target_host"))
                if qsettings.value("sync_target_port"):
                    config["sync_target_port"] = int(qsettings.value("sync_target_port"))
                if qsettings.value("sync_target_user"):
                    config["sync_target_user"] = str(qsettings.value("sync_target_user"))
                if qsettings.value("sync_target_password") is not None:
                    config["sync_target_password"] = str(qsettings.value("sync_target_password"))
                config["auto_sync_enabled"] = bool(qsettings.value("auto_sync_enabled", True))
                config["auto_sync_interval_seconds"] = int(qsettings.value("auto_sync_interval_seconds", 60))
        except Exception:
            pass

    config["db_mode"] = infer_db_mode(config.get("host", ""), config.get("db_mode", ""))
    config["output_drive"] = normalize_output_drive(config.get("output_drive", "") or "")

    DB_CONFIG.clear()
    DB_CONFIG.update(config)
    _update_server_db_config(config)
    return dict(DB_CONFIG)


def save_db_config(new_config: Dict[str, Any], persist_to_db: bool = True) -> bool:
    """Saves updated database and storage configuration to database_configurations table and bootstrap file."""
    try:
        active_host = str(new_config.get("host", DB_CONFIG.get("host", ""))).strip()
        active_db = str(new_config.get("database", DB_CONFIG.get("database", ""))).strip()
        peer_db = str(new_config.get("sync_target_database", DB_CONFIG.get("sync_target_database", ""))).strip()

        raw_mode = new_config.get("db_mode")
        db_mode = infer_db_mode(active_host, str(raw_mode) if raw_mode is not None else "")

        raw_drive = new_config.get("output_drive", DB_CONFIG.get("output_drive", ""))
        clean_drive = normalize_output_drive(str(raw_drive or ""))

        clean_config = {
            "host": active_host,
            "port": int(new_config.get("port", DB_CONFIG.get("port", 3306))),
            "user": str(new_config.get("user", DB_CONFIG.get("user", ""))).strip(),
            "password": str(new_config.get("password", DB_CONFIG.get("password", ""))),
            "database": active_db,
            "db_mode": db_mode,
            "output_drive": clean_drive,
            "sync_target_database": peer_db,
            "sync_target_host": str(new_config.get("sync_target_host", DB_CONFIG.get("sync_target_host", ""))).strip(),
            "sync_target_port": int(new_config.get("sync_target_port", DB_CONFIG.get("sync_target_port", 0))),
            "sync_target_user": str(new_config.get("sync_target_user", DB_CONFIG.get("sync_target_user", ""))).strip(),
            "sync_target_password": str(new_config.get("sync_target_password", DB_CONFIG.get("sync_target_password", ""))),
            "auto_sync_enabled": bool(new_config.get("auto_sync_enabled", DB_CONFIG.get("auto_sync_enabled", True))),
            "auto_sync_interval_seconds": int(new_config.get("auto_sync_interval_seconds", DB_CONFIG.get("auto_sync_interval_seconds", 60))),
        }

        # Write to JSON file (bootstrap cache; fallback to %LOCALAPPDATA% if install folder is read-only)
        global CONFIG_DIR, CONFIG_FILE
        target_cfg = CONFIG_FILE
        try:
            os.makedirs(os.path.dirname(target_cfg), exist_ok=True)
            with open(target_cfg, "w", encoding="utf-8") as f:
                json.dump(clean_config, f, indent=4)
        except PermissionError:
            os.makedirs(APPDATA_CONFIG_DIR, exist_ok=True)
            CONFIG_DIR = APPDATA_CONFIG_DIR
            CONFIG_FILE = os.path.join(CONFIG_DIR, "db_config.json")
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(clean_config, f, indent=4)

        # Also persist to QSettings if available
        try:
            from PyQt6.QtCore import QSettings
            qsettings = QSettings("OSM", "DatabaseConfig")
            for k, v in clean_config.items():
                qsettings.setValue(k, v)
            qsettings.sync()
        except Exception:
            pass

        DB_CONFIG.clear()
        DB_CONFIG.update(clean_config)
        _update_server_db_config(clean_config)

        # Persist to database_configurations table when active DB connection exists
        if persist_to_db:
            try:
                import sys as _sys
                conn_mod = _sys.modules.get("database.connection")
                db_cls = getattr(conn_mod, "DatabaseManager", None) if conn_mod else None
                db_inst = getattr(db_cls, "_instance", None) if db_cls else None
                if db_inst is not None and hasattr(db_inst, "save_database_configuration"):
                    db_inst.save_database_configuration(clean_config, config_name="active")
                    if clean_config.get("host"):
                        preset_key = "local_preset" if db_mode == "local" else "server_preset"
                        db_inst.save_database_configuration(clean_config, config_name=preset_key)
            except Exception as ex_db_cfg:
                logger.debug(f"DB config table persist note: {ex_db_cfg}")

        logger.info(
            f"Updated DB/storage settings: mode={clean_config['db_mode']} "
            f"database={clean_config['database']} at {clean_config['host']}:{clean_config['port']} "
            f"(peer={clean_config['sync_target_database']}@{clean_config['sync_target_host'] or clean_config['host']}) "
            f"output_drive={clean_config['output_drive']}"
        )
        return True
    except Exception as e:
        logger.error(f"Failed to save database configuration: {e}")
        return False


def get_output_drive() -> str:
    """Returns normalized configured output drive / storage root path."""
    return normalize_output_drive(DB_CONFIG.get("output_drive", "") or "")


def has_explicit_output_drive() -> bool:
    """Returns True when output_drive was explicitly saved to db_config.json or QSettings."""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and str(data.get("output_drive") or "").strip():
                return True
        except Exception:
            pass
    try:
        from PyQt6.QtCore import QSettings
        qsettings = QSettings("OSM", "DatabaseConfig")
        if str(qsettings.value("output_drive", "") or "").strip():
            return True
    except Exception:
        pass
    return False


def save_output_drive(output_drive: str) -> bool:
    """Persists updated output drive path to database configuration."""
    cleaned = normalize_output_drive(output_drive) or "OSM"
    return save_db_config({"output_drive": cleaned})


def get_db_config() -> Dict[str, Any]:
    """Returns a copy of current database configuration."""
    return dict(DB_CONFIG)


# Initial load
load_db_config()

