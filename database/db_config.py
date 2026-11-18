import json
import logging
import os
from typing import Any, Dict

logger = logging.getLogger("OSM_DB")

# Path to persistent local database configuration file
CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(CONFIG_DIR, "db_config.json")

# Automatically load environment variables from project .env if present
def _load_env_file():
    env_path = os.path.abspath(os.path.join(CONFIG_DIR, "..", ".env"))
    if os.path.exists(env_path):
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
            logger.debug(f"Could not load .env file: {e}")

_load_env_file()

# Safe defaults without hardcoded secrets (fail closed if not configured)
DEFAULT_DB_CONFIG: Dict[str, Any] = {
    "host": os.environ.get("OSM_DB_HOST", ""),
    "port": int(os.environ.get("OSM_DB_PORT", 3306)),
    "user": os.environ.get("OSM_DB_USER", ""),
    "password": os.environ.get("OSM_DB_PASSWORD", ""),
    "database": os.environ.get("OSM_DB_NAME", "osm_desktop"),
    # Duplex Sync Peer Configuration
    "sync_target_database": os.environ.get("OSM_SYNC_TARGET_DB", "osm"),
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
    "database": os.environ.get("OSM_SERVER_DB_NAME", "osm"),
}


def _update_server_db_config(cfg: Dict[str, Any]):
    SERVER_DB_CONFIG["host"] = cfg.get("sync_target_host") or cfg.get("host", "")
    SERVER_DB_CONFIG["port"] = int(cfg.get("sync_target_port") or cfg.get("port", 3306))
    SERVER_DB_CONFIG["user"] = cfg.get("sync_target_user") or cfg.get("user", "")
    SERVER_DB_CONFIG["password"] = cfg.get("sync_target_password") or cfg.get("password", "")
    SERVER_DB_CONFIG["database"] = cfg.get("sync_target_database") or ("osm" if cfg.get("database") == "osm_desktop" else "osm_desktop")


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
                        "host", "port", "user", "password", "database",
                        "sync_target_database", "sync_target_host", "sync_target_port",
                        "sync_target_user", "sync_target_password",
                        "auto_sync_enabled", "auto_sync_interval_seconds"
                    ):
                        if k in data and data[k] is not None:
                            if k in ("port", "sync_target_port", "auto_sync_interval_seconds"):
                                config[k] = int(data[k])
                            elif k == "auto_sync_enabled":
                                config[k] = bool(data[k])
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
                config["database"] = str(qsettings.value("database", "osm_desktop"))
                config["sync_target_database"] = str(qsettings.value("sync_target_database", "osm"))
                config["auto_sync_enabled"] = bool(qsettings.value("auto_sync_enabled", True))
                config["auto_sync_interval_seconds"] = int(qsettings.value("auto_sync_interval_seconds", 60))
        except Exception:
            pass

    # Dynamic fallback for peer database: if active is osm_desktop, peer is osm; if active is osm, peer is osm_desktop
    if not config.get("sync_target_database") or config["sync_target_database"] == config["database"]:
        config["sync_target_database"] = "osm" if config["database"] == "osm_desktop" else "osm_desktop"

    DB_CONFIG.clear()
    DB_CONFIG.update(config)
    _update_server_db_config(config)
    return dict(DB_CONFIG)


def save_db_config(new_config: Dict[str, Any]) -> bool:
    """Saves updated database connection configuration to disk and updates in-memory DB_CONFIG."""
    try:
        active_db = str(new_config.get("database", DB_CONFIG.get("database", "osm_desktop"))).strip()
        peer_db = str(new_config.get("sync_target_database", DB_CONFIG.get("sync_target_database", "osm"))).strip()
        if not peer_db or peer_db == active_db:
            peer_db = "osm" if active_db == "osm_desktop" else "osm_desktop"

        clean_config = {
            "host": str(new_config.get("host", DB_CONFIG.get("host", ""))).strip(),
            "port": int(new_config.get("port", DB_CONFIG.get("port", 3306))),
            "user": str(new_config.get("user", DB_CONFIG.get("user", ""))).strip(),
            "password": str(new_config.get("password", DB_CONFIG.get("password", ""))),
            "database": active_db,
            "sync_target_database": peer_db,
            "sync_target_host": str(new_config.get("sync_target_host", DB_CONFIG.get("sync_target_host", ""))).strip(),
            "sync_target_port": int(new_config.get("sync_target_port", DB_CONFIG.get("sync_target_port", 0))),
            "sync_target_user": str(new_config.get("sync_target_user", DB_CONFIG.get("sync_target_user", ""))).strip(),
            "sync_target_password": str(new_config.get("sync_target_password", DB_CONFIG.get("sync_target_password", ""))),
            "auto_sync_enabled": bool(new_config.get("auto_sync_enabled", DB_CONFIG.get("auto_sync_enabled", True))),
            "auto_sync_interval_seconds": int(new_config.get("auto_sync_interval_seconds", DB_CONFIG.get("auto_sync_interval_seconds", 60))),
        }

        # Write to JSON file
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
        logger.info(f"Updated database connection settings: database={clean_config['database']} (peer={clean_config['sync_target_database']}) at {clean_config['host']}:{clean_config['port']}")
        return True
    except Exception as e:
        logger.error(f"Failed to save database configuration: {e}")
        return False


def get_db_config() -> Dict[str, Any]:
    """Returns a copy of current database configuration."""
    return dict(DB_CONFIG)


# Initial load
load_db_config()

