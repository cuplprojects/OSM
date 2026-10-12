"""
OSM Scanner Database Configuration
Defines connection settings for MySQL database with fallback support.
"""

import os

DB_CONFIG = {
    "host": os.environ.get("OSM_DB_HOST", "192.168.1.27"),
    "port": int(os.environ.get("OSM_DB_PORT", 3306)),
    "user": os.environ.get("OSM_DB_USER", "root"),
    "password": os.environ.get("OSM_DB_PASSWORD", "MARKS@123a"),
    "database": os.environ.get("OSM_DB_NAME", "osm"),
    "use_sqlite_fallback": True,
    "sqlite_path": os.environ.get("OSM_SQLITE_PATH", os.path.join(os.path.expanduser("~"), ".osm_scanner", "osm_scanner.db"))
}
