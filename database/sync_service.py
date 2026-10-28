"""
OSM Scanner Database Synchronization Module (Deprecated - Direct MySQL Mode Active)
"""

from typing import Any, Dict, Optional
from .db_config import DB_CONFIG


class SyncResult:
    def __init__(self, success: bool = True, message: str = "Direct MySQL mode active"):
        self.success = success
        self.message = message
        self.pulled_counts = {}
        self.pushed_counts = {}
        self.duration_seconds = 0.0
        self.errors = []


class DatabaseSyncService:
    _instance: Optional["DatabaseSyncService"] = None

    def __init__(self):
        self.mysql_config = DB_CONFIG

    @classmethod
    def get_instance(cls) -> "DatabaseSyncService":
        if cls._instance is None:
            cls._instance = DatabaseSyncService()
        return cls._instance

    def trigger_async_sync(self):
        pass

    def sync_all(self, *args, **kwargs) -> SyncResult:
        return SyncResult(True, "Direct MySQL mode active - synchronization not required.")

    def pull_from_mysql(self, *args, **kwargs) -> SyncResult:
        return SyncResult(True, "Direct MySQL mode active.")

    def push_to_mysql(self, *args, **kwargs) -> SyncResult:
        return SyncResult(True, "Direct MySQL mode active.")

    def is_mysql_available(self, timeout: int = 3):
        return True, "Connected directly to MySQL"

    def get_sync_status(self) -> Dict[str, Any]:
        return {
            "mysql_online": True,
            "mysql_host": self.mysql_config.get("host", ""),
            "total_unsynced": 0,
            "pending_push": 0,
            "pending_pull": 0,
            "last_synced_at": "Direct MySQL Connection Active",
            "last_sync": "Direct MySQL Active"
        }


def get_sync_service() -> DatabaseSyncService:
    return DatabaseSyncService.get_instance()
