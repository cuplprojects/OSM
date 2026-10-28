"""
OSM Scanning Machine Identity Service
Provides persistent, one-time MachineId generation, multi-tier storage
(AppData, ProgramData, QSettings, Windows MachineGuid), and database auto-registration.
"""

import json
import logging
import os
import platform
import socket
import sys
import uuid
from typing import Any, Dict, Optional

from database.connection import get_db_connection

logger = logging.getLogger("OSM_Machine_Service")


class MachineService:
    """
    Manages persistent machine identification, one-time generation,
    local storage across reboots/installs, and database heartbeat registration.
    """
    _instance: Optional["MachineService"] = None

    def __init__(self):
        self._machine_id: Optional[str] = None
        self._machine_name: str = socket.gethostname()[:100]
        self._ip_address: str = self._detect_ip_address()
        self._ensure_machine_id()

    @classmethod
    def get_instance(cls) -> "MachineService":
        if cls._instance is None:
            cls._instance = MachineService()
        return cls._instance

    # -------------------------------------------------------------
    # IP & Hostname Detection
    # -------------------------------------------------------------
    @staticmethod
    def _detect_ip_address() -> str:
        """Determines active local/LAN IPv4 address."""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return str(ip)[:45]
        except Exception:
            try:
                return socket.gethostbyname(socket.gethostname())[:45]
            except Exception:
                return "127.0.0.1"

    # -------------------------------------------------------------
    # Persistent Storage Paths
    # -------------------------------------------------------------
    @staticmethod
    def _get_storage_file_paths():
        """Returns list of candidate storage file paths ordered by priority."""
        paths = []
        # 1. System-wide ProgramData on Windows (shared across all user accounts)
        program_data = os.environ.get("PROGRAMDATA")
        if program_data:
            paths.append(os.path.join(program_data, "OSMScanner", "machine_identity.json"))

        # 2. Per-user AppData on Windows
        app_data = os.environ.get("APPDATA")
        if app_data:
            paths.append(os.path.join(app_data, "OSMScanner", "machine_identity.json"))

        # 3. User Home Directory Fallback
        home_dir = os.path.expanduser("~")
        paths.append(os.path.join(home_dir, ".osm_scanner", "machine_identity.json"))

        return paths

    # -------------------------------------------------------------
    # One-Time Machine ID Resolution & Persistence
    # -------------------------------------------------------------
    def _ensure_machine_id(self) -> str:
        """
        Loads existing MachineId from persistent storage or creates and stores a new one.
        Ensures the exact same MachineId is preserved on every run.
        """
        if self._machine_id:
            return self._machine_id

        # Tier 1: Check persistent storage files
        for fpath in self._get_storage_file_paths():
            if os.path.exists(fpath):
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        stored_id = data.get("machine_id", "").strip()
                        if stored_id and len(stored_id) == 36:
                            self._machine_id = stored_id
                            logger.info(f"Loaded existing MachineId from file ({fpath}): {self._machine_id}")
                            return self._machine_id
                except Exception as e:
                    logger.debug(f"Failed to read machine_id from {fpath}: {e}")

        # Tier 2: Check QSettings (Windows Registry / OS store)
        try:
            from PyQt6.QtCore import QSettings
            qsettings = QSettings("OSM", "ScanningMachine")
            stored_qsettings = qsettings.value("machine_id")
            if stored_qsettings and len(str(stored_qsettings).strip()) == 36:
                self._machine_id = str(stored_qsettings).strip()
                logger.info(f"Loaded existing MachineId from QSettings: {self._machine_id}")
                self._persist_machine_id(self._machine_id)
                return self._machine_id
        except Exception:
            pass

        # Tier 3: First-time generation on this device
        # Use Windows MachineGuid if available for deterministic hardware stability
        generated_id = None
        if platform.system() == "Windows":
            try:
                import winreg
                key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography")
                guid, _ = winreg.QueryValueEx(key, "MachineGuid")
                winreg.CloseKey(key)
                if guid and len(str(guid).strip()) == 36:
                    generated_id = str(guid).strip().lower()
            except Exception:
                pass

        if not generated_id:
            generated_id = str(uuid.uuid4()).lower()

        self._machine_id = generated_id
        logger.info(f"Generated new permanent MachineId: {self._machine_id}")

        # Persist across all storage tiers
        self._persist_machine_id(self._machine_id)
        return self._machine_id

    def _persist_machine_id(self, machine_id: str):
        """Saves MachineId across file systems and QSettings registry."""
        payload = {
            "machine_id": machine_id,
            "machine_name": self._machine_name,
            "created_ip": self._ip_address
        }

        # Save to local files
        for fpath in self._get_storage_file_paths():
            try:
                os.makedirs(os.path.dirname(fpath), exist_ok=True)
                with open(fpath, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2)
                logger.debug(f"Saved MachineId to {fpath}")
            except Exception as e:
                logger.debug(f"Could not write MachineId to {fpath}: {e}")

        # Save to QSettings
        try:
            from PyQt6.QtCore import QSettings
            qsettings = QSettings("OSM", "ScanningMachine")
            qsettings.setValue("machine_id", machine_id)
            qsettings.sync()
        except Exception:
            pass

    # -------------------------------------------------------------
    # Properties & Info
    # -------------------------------------------------------------
    @property
    def machine_id(self) -> str:
        return self._ensure_machine_id()

    @property
    def machine_name(self) -> str:
        return self._machine_name

    @property
    def ip_address(self) -> str:
        return self._ip_address

    def get_info(self) -> Dict[str, Any]:
        return {
            "machine_id": self.machine_id,
            "machine_name": self.machine_name,
            "ip_address": self.ip_address
        }

    # -------------------------------------------------------------
    # Database Auto-Registration & Heartbeat
    # -------------------------------------------------------------
    def register_on_startup(self) -> Dict[str, Any]:
        """
        Automatically registers this machine in the database or updates IP and LastSeenAt.
        """
        try:
            db = get_db_connection()
            self._ip_address = self._detect_ip_address()
            record = db.register_or_update_machine(
                machine_id=self.machine_id,
                machine_name=self.machine_name,
                ip_address=self.ip_address
            )
            logger.info(f"Scanning machine registered/heartbeat recorded in DB: {self.machine_id} ({self.machine_name} @ {self.ip_address})")
            return record
        except Exception as e:
            logger.warning(f"Database machine auto-registration warning: {e}")
            return {}

    def send_heartbeat(self) -> bool:
        """Updates LastSeenAt in database."""
        try:
            db = get_db_connection()
            return db.update_machine_last_seen(self.machine_id)
        except Exception as e:
            logger.debug(f"Machine heartbeat error: {e}")
            return False


# Global instance
machine_service = MachineService.get_instance()
