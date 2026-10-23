"""
OSM Scanner Database Configuration
Defines connection settings for MySQL database with fallback support.
"""

import os

DB_CONFIG = {
    # MySQL Remote Database Connection (for synchronization)
    "host": os.environ.get("OSM_DB_HOST", "192.168.1.27"),
    "port": int(os.environ.get("OSM_DB_PORT", 3306)),
    "user": os.environ.get("OSM_DB_USER", "VM5"),
    "password": os.environ.get("OSM_DB_PASSWORD", "MARKS@123a"),
    "database": os.environ.get("OSM_DB_NAME", "osm"),

    # SQLite Local Database (Primary Engine)
    "primary_engine": os.environ.get("OSM_PRIMARY_ENGINE", "sqlite"),
    "sqlite_path": os.environ.get("OSM_SQLITE_PATH", os.path.join(os.path.expanduser("~"), ".osm_scanner", "osm_scanner.db")),
    "use_sqlite_fallback": True,

    # Synchronization Settings
    "sync_enabled": os.environ.get("OSM_SYNC_ENABLED", "true").lower() in ("1", "true", "yes"),
    "sync_on_startup": os.environ.get("OSM_SYNC_ON_STARTUP", "true").lower() in ("1", "true", "yes"),
    "sync_interval_seconds": int(os.environ.get("OSM_SYNC_INTERVAL", 300)),  # 5 minutes
}

