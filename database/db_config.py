"""
OSM Scanner Database Configuration
Defines connection settings for MySQL database.
"""

import os

DB_CONFIG = {
    # Desktop App MySQL Database Connection
    "host": os.environ.get("OSM_DB_HOST", "192.168.1.27"),
    "port": int(os.environ.get("OSM_DB_PORT", 3306)),
    "user": os.environ.get("OSM_DB_USER", "VM5"),
    "password": os.environ.get("OSM_DB_PASSWORD", "MARKS@123a"),
    "database": os.environ.get("OSM_DB_NAME", "osm_desktop"),
}

SERVER_DB_CONFIG = {
    # Server / Evaluation Database Connection (where the 'scripts' table resides)
    "host": os.environ.get("OSM_SERVER_DB_HOST", "192.168.1.27"),
    "port": int(os.environ.get("OSM_SERVER_DB_PORT", 3306)),
    "user": os.environ.get("OSM_SERVER_DB_USER", "VM5"),
    "password": os.environ.get("OSM_SERVER_DB_PASSWORD", "MARKS@123a"),
    "database": os.environ.get("OSM_SERVER_DB_NAME", "osm"),
}
