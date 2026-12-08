"""
OSM Scanner Database Duplex Synchronization & Connection Management Service
Coordinates two-way (bidirectional) MySQL synchronization between the active working
database (e.g., osm_desktop) and server/peer database (e.g., osm), including automatic
background sync and instant UI master refresh.
"""

import datetime
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import mysql.connector

from .db_config import DB_CONFIG, get_db_config, save_db_config
from .connection import get_db_connection, safe_mysql_connect

logger = logging.getLogger("OSM_DB")


class SyncResult:
    def __init__(
        self,
        success: bool = True,
        message: str = "Database synchronized successfully",
        database: str = "",
        peer_database: str = "",
        host: str = "",
        table_counts: Optional[Dict[str, int]] = None,
        peer_counts: Optional[Dict[str, int]] = None,
        pulled_counts: Optional[Dict[str, int]] = None,
        pushed_counts: Optional[Dict[str, int]] = None,
        duration_seconds: float = 0.0,
        errors: Optional[List[str]] = None,
        pulled_projects: int = 0,
        pulled_papers: int = 0,
        pulled_projectpapers: int = 0,
        pushed_records: int = 0,
        failed_push_records: int = 0,
    ):
        self.success = success
        self.message = message
        self.database = database
        self.peer_database = peer_database
        self.host = host
        self.table_counts = table_counts or {}
        self.peer_counts = peer_counts or {}
        self.pulled_counts = pulled_counts or {}
        self.pushed_counts = pushed_counts or {}
        self.duration_seconds = duration_seconds
        self.errors = errors or []
        self.pulled_projects = pulled_projects or self.pulled_counts.get("projects", 0)
        self.pulled_papers = pulled_papers or self.pulled_counts.get("papers", 0)
        self.pulled_projectpapers = pulled_projectpapers or self.pulled_counts.get("projectpapers", 0)
        self.pushed_records = pushed_records or self.pushed_counts.get("pdf_records", 0)
        self.failed_push_records = failed_push_records or len(self.errors)
        self.timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @property
    def total_pulled(self) -> int:
        return sum(self.pulled_counts.values()) or (self.pulled_projects + self.pulled_papers + self.pulled_projectpapers)

    @property
    def total_pushed(self) -> int:
        return sum(self.pushed_counts.values()) or self.pushed_records

    @property
    def total_changes(self) -> int:
        return self.total_pulled + self.total_pushed

    @property
    def synced_count(self) -> int:
        return self.pushed_records

    @property
    def failed_count(self) -> int:
        return self.failed_push_records

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "message": self.message,
            "pushed_records": self.pushed_records,
            "failed_push_records": self.failed_push_records,
            "pulled_projects": self.pulled_projects,
            "pulled_papers": self.pulled_papers,
            "pulled_projectpapers": self.pulled_projectpapers,
            "duration_seconds": round(self.duration_seconds, 2),
            "errors": self.errors
        }


class DatabaseSyncService:
    _instance: Optional["DatabaseSyncService"] = None

    def __init__(self):
        try:
            self.db = get_db_connection()
        except Exception as ex:
            logger.warning(f"DatabaseSyncService initialized without active DB connection: {ex}")
            self.db = None
        self._sync_lock = threading.Lock()
        self._listeners: List[Callable[[SyncResult], None]] = []
        self._auto_sync_thread: Optional[threading.Thread] = None
        self._auto_sync_stop_event = threading.Event()
        self._auto_sync_running = False
        self._last_result: Optional[SyncResult] = None
        self._async_worker_thread: Optional[threading.Thread] = None
        self._worker_lock = threading.Lock()

    def _ensure_db_handle(self):
        if self.db is not None:
            return self.db
        try:
            self.db = get_db_connection()
            return self.db
        except Exception:
            from .connection import DatabaseManager
            cfg = get_db_config()
            stub = DatabaseManager.__new__(DatabaseManager)
            stub.is_mysql = True
            stub.mysql_config = {
                "host": cfg.get("host", ""),
                "port": int(cfg.get("port", 3306) or 3306),
                "user": cfg.get("user", ""),
                "password": cfg.get("password", ""),
                "database": cfg.get("database", ""),
            }
            return stub

    def _get_effective_config(self) -> Dict[str, Any]:
        """Reads active configuration from database_configurations when connected, falling back to get_db_config()."""
        cfg = dict(get_db_config() or {})
        try:
            getter = getattr(self.db, "get_database_configuration", None) if self.db else None
            if callable(getter):
                db_cfg = getter("active")
                if isinstance(db_cfg, dict) and db_cfg:
                    for k in (
                        "host", "port", "user", "password", "database", "db_mode",
                        "output_drive", "sync_target_database", "sync_target_host",
                        "sync_target_port", "sync_target_user", "sync_target_password",
                        "auto_sync_enabled", "auto_sync_interval_seconds",
                    ):
                        val = db_cfg.get(k)
                        if val not in (None, "", 0) or k == "password":
                            cfg[k] = val
        except Exception:
            pass
        return cfg

    @classmethod
    def get_instance(cls) -> "DatabaseSyncService":
        if cls._instance is None:
            cls._instance = DatabaseSyncService()
        return cls._instance

    @property
    def mysql_config(self) -> Dict[str, Any]:
        if self.db is not None:
            return self.db.mysql_config
        cfg = get_db_config()
        return {
            "host": cfg.get("host", ""),
            "port": int(cfg.get("port", 3306) or 3306),
            "user": cfg.get("user", ""),
            "password": cfg.get("password", ""),
            "database": cfg.get("database", ""),
        }

    @property
    def peer_database_name(self) -> str:
        cfg = self._get_effective_config()
        return str(cfg.get("sync_target_database") or "").strip()

    def get_peer_connection(self, peer_db: Optional[str] = None):
        """Creates connection to peer database for duplex synchronization."""
        cfg = self._get_effective_config()
        target_db = (peer_db or self.peer_database_name or "").strip()
        if not target_db:
            raise ValueError("Peer sync target database is not configured in database_configurations.")

        host = cfg.get("sync_target_host") or cfg.get("host", "")
        port = cfg.get("sync_target_port") or cfg.get("port", 3306)
        user = cfg.get("sync_target_user") or cfg.get("user", "")
        password = cfg.get("sync_target_password") or cfg.get("password", "")

        return safe_mysql_connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=target_db,
            connection_timeout=7,
        )

    def test_connection(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
        database: Optional[str] = None
    ) -> Tuple[bool, str, List[str]]:
        """Tests connecting to MySQL server and retrieves available databases."""
        return self._ensure_db_handle().test_connection_params(host, port, user, password, database)

    def change_database_connection(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
        database: str
    ) -> Tuple[bool, str]:
        """Switches active MySQL connection and initializes database schema."""
        handle = self._ensure_db_handle()
        ok, msg = handle.update_connection(host, port, user, password, database)
        if ok:
            from .connection import DatabaseManager
            DatabaseManager._instance = handle
            self.db = handle
        return ok, msg

    def set_peer_database(self, peer_database: str) -> bool:
        """Sets target peer database for duplex synchronization."""
        cfg = get_db_config()
        cfg["sync_target_database"] = peer_database.strip()
        return save_db_config(cfg)

    def set_sync_peer_config(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
        peer_database: str,
    ) -> bool:
        """Saves remote/peer sync MySQL server configuration independently from active local DB."""
        cfg = get_db_config()
        cfg["sync_target_host"] = str(host).strip()
        cfg["sync_target_port"] = int(port or 3306)
        cfg["sync_target_user"] = str(user).strip()
        cfg["sync_target_password"] = str(password)
        if peer_database and str(peer_database).strip():
            cfg["sync_target_database"] = str(peer_database).strip()
        return save_db_config(cfg)

    def is_mysql_available(self, timeout: int = 3) -> Tuple[bool, str]:
        """Checks if current MySQL server is reachable."""
        try:
            conn = self._ensure_db_handle().get_raw_connection()
            conn.close()
            self.db = self._ensure_db_handle()
            return True, f"Connected to {self.mysql_config.get('database')} ({self.mysql_config.get('host')})"
        except Exception as e:
            return False, str(e)

    @property
    def local_config(self) -> Dict[str, Any]:
        return self.mysql_config

    @property
    def server_config(self) -> Dict[str, Any]:
        cfg = get_db_config()
        return {
            "host": cfg.get("sync_target_host") or cfg.get("host", ""),
            "port": int(cfg.get("sync_target_port") or cfg.get("port", 3306)),
            "user": cfg.get("sync_target_user") or cfg.get("user", ""),
            "password": cfg.get("sync_target_password") or cfg.get("password", ""),
            "database": self.peer_database_name,
        }

    def get_local_connection(self):
        """Creates connection to local working database."""
        return self.db.get_raw_connection()

    def get_server_connection(self, peer_db: Optional[str] = None):
        """Creates connection to peer / server database."""
        return self.get_peer_connection(peer_db)

    def is_server_available(self, timeout: int = 3) -> Tuple[bool, str]:
        """Checks if server database is reachable."""
        return self.is_peer_available()

    def is_peer_available(self, peer_db: Optional[str] = None) -> Tuple[bool, str]:
        """Checks if peer database is reachable."""
        try:
            conn = self.get_peer_connection(peer_db)
            conn.close()
            return True, f"Connected to peer database '{peer_db or self.peer_database_name}'"
        except Exception as e:
            return False, str(e)

    def add_sync_listener(self, callback: Callable[[SyncResult], None]):
        """Registers a listener callback for sync events (manual or auto-sync)."""
        if callback not in self._listeners:
            self._listeners.append(callback)

    def remove_sync_listener(self, callback: Callable[[SyncResult], None]):
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _notify_listeners(self, result: SyncResult):
        for cb in list(self._listeners):
            try:
                cb(result)
            except Exception as e:
                logger.warning(f"Error in sync listener callback: {e}")

    # =========================================================================
    # DUPLEX SYNCHRONIZATION ENGINE
    # =========================================================================
    def sync_all(
        self,
        peer_database: Optional[str] = None,
        on_progress: Optional[Callable[[str, int, int], None]] = None
    ) -> SyncResult:
        """
        Executes full bidirectional (duplex) synchronization between active DB and peer DB.
        Pulls newly created/updated projects, papers, templates, users, roles from peer into local.
        Pushes locally scanned pdf_records, barcodes, and configurations to peer.
        """
        t0 = time.time()
        active_db = str(self.mysql_config.get("database", "") or "")
        target_peer = (peer_database or self.peer_database_name or "").strip()
        host = str(self.mysql_config.get("host", "") or "")

        if not target_peer:
            return SyncResult(
                success=False,
                message="Peer sync database is not configured. Set Database Name under Peer Sync Server Connection.",
                database=active_db,
                peer_database="",
                host=host,
                duration_seconds=round(time.time() - t0, 3),
                errors=["Peer sync target database not configured"],
            )

        if active_db and active_db == target_peer:
            # Nothing to sync if same database
            return SyncResult(
                success=True,
                message=f"Active database '{active_db}' is identical to peer database. Schema verified.",
                database=active_db,
                peer_database=target_peer,
                host=host,
                table_counts=self.db.get_table_counts(),
                peer_counts=self.db.get_table_counts(),
                duration_seconds=round(time.time() - t0, 3)
            )

        if not self._sync_lock.acquire(timeout=10):
            return SyncResult(
                success=False,
                message="Synchronization is already running in background.",
                database=active_db,
                peer_database=target_peer,
                host=host
            )

        pulled: Dict[str, int] = {}
        pushed: Dict[str, int] = {}
        errors: List[str] = []

        local_conn = None
        peer_conn = None

        total_steps = 15
        cur_step = 1

        def _step(msg: str):
            nonlocal cur_step
            if on_progress:
                on_progress(msg, cur_step, total_steps)
            cur_step += 1

        try:
            _step("Connecting to active and peer databases...")
            local_conn = self.db.get_raw_connection()
            peer_conn = self.get_peer_connection(target_peer)

            # Ensure peer database has all core tables & columns
            self._ensure_peer_tables(peer_conn)

            loc_cur = local_conn.cursor(dictionary=True)
            peer_cur = peer_conn.cursor(dictionary=True)

            # -------------------------------------------------------------
            # 1. ROLES (PK: RoleId)
            # -------------------------------------------------------------
            _step("Syncing Roles & Security Permissions...")
            try:
                p_cnt = self._sync_roles(loc_cur, peer_cur)
                pulled["roles"] = p_cnt[0]
                pushed["roles"] = p_cnt[1]
            except Exception as e:
                errors.append(f"roles: {e}")
                logger.error(f"Sync roles error: {e}")

            # -------------------------------------------------------------
            # 2. USERS (PK: Id)
            # -------------------------------------------------------------
            _step("Syncing System Users Directory...")
            try:
                p_cnt = self._sync_users(loc_cur, peer_cur)
                pulled["users"] = p_cnt[0]
                pushed["users"] = p_cnt[1]
            except Exception as e:
                errors.append(f"users: {e}")
                logger.error(f"Sync users error: {e}")

            # -------------------------------------------------------------
            # 3. SUBJECTS (PK: SubjectId)
            # -------------------------------------------------------------
            _step("Syncing Subject Master...")
            try:
                p_cnt = self._sync_subjects(loc_cur, peer_cur)
                pulled["subjects"] = p_cnt[0]
                pushed["subjects"] = p_cnt[1]
            except Exception as e:
                errors.append(f"subjects: {e}")
                logger.error(f"Sync subjects error: {e}")

            # -------------------------------------------------------------
            # 4. PAPERS (PK: PaperId)
            # -------------------------------------------------------------
            _step("Syncing Question Papers & Codes...")
            try:
                p_cnt = self._sync_papers(loc_cur, peer_cur)
                pulled["papers"] = p_cnt[0]
                pushed["papers"] = p_cnt[1]
            except Exception as e:
                errors.append(f"papers: {e}")
                logger.error(f"Sync papers error: {e}")

            # -------------------------------------------------------------
            # 5. PROJECTS (PK: ProjectId)
            # -------------------------------------------------------------
            _step("Syncing Projects Directory...")
            try:
                p_cnt = self._sync_projects(loc_cur, peer_cur)
                pulled["projects"] = p_cnt[0]
                pushed["projects"] = p_cnt[1]
            except Exception as e:
                errors.append(f"projects: {e}")
                logger.error(f"Sync projects error: {e}")

            # -------------------------------------------------------------
            # 6. PROJECTPAPERS (PK: Id)
            # -------------------------------------------------------------
            _step("Syncing Project-Paper Associations...")
            try:
                p_cnt = self._sync_projectpapers(loc_cur, peer_cur)
                pulled["projectpapers"] = p_cnt[0]
                pushed["projectpapers"] = p_cnt[1]
            except Exception as e:
                errors.append(f"projectpapers: {e}")
                logger.error(f"Sync projectpapers error: {e}")

            # -------------------------------------------------------------
            # 7. BARCODE_CONFIGURATION (PK: BarcodeId)
            # -------------------------------------------------------------
            _step("Syncing Barcode Verification Rules...")
            try:
                p_cnt = self._sync_barcode_configuration(loc_cur, peer_cur)
                pulled["barcode_configuration"] = p_cnt[0]
                pushed["barcode_configuration"] = p_cnt[1]
            except Exception as e:
                errors.append(f"barcode_configuration: {e}")
                logger.error(f"Sync barcode_configuration error: {e}")

            # -------------------------------------------------------------
            # 8. TEMPLATE_CONFIGURATION (PK: template_id)
            # -------------------------------------------------------------
            _step("Syncing Layouts & OCR Templates...")
            try:
                p_cnt = self._sync_template_configuration(loc_cur, peer_cur)
                pulled["template_configuration"] = p_cnt[0]
                pushed["template_configuration"] = p_cnt[1]
            except Exception as e:
                errors.append(f"template_configuration: {e}")
                logger.error(f"Sync template_configuration error: {e}")

            # -------------------------------------------------------------
            # 9. PROJECT_CONFIGURATION (PK: ProjectConfigId)
            # -------------------------------------------------------------
            _step("Syncing Project Configurations...")
            try:
                p_cnt = self._sync_project_configuration(loc_cur, peer_cur)
                pulled["project_configuration"] = p_cnt[0]
                pushed["project_configuration"] = p_cnt[1]
            except Exception as e:
                errors.append(f"project_configuration: {e}")
                logger.error(f"Sync project_configuration error: {e}")

            # -------------------------------------------------------------
            # 10. SCANNINGMACHINES (PK: MachineId)
            # -------------------------------------------------------------
            _step("Syncing Scanning Machines Registry...")
            try:
                p_cnt = self._sync_scanningmachines(loc_cur, peer_cur)
                pulled["ScanningMachines"] = p_cnt[0]
                pushed["ScanningMachines"] = p_cnt[1]
            except Exception as e:
                errors.append(f"ScanningMachines: {e}")
                logger.error(f"Sync ScanningMachines error: {e}")

            # -------------------------------------------------------------
            # 11. OPERATORS (PK: id)
            # -------------------------------------------------------------
            _step("Syncing Operator Records...")
            try:
                p_cnt = self._sync_operators(loc_cur, peer_cur)
                pulled["operators"] = p_cnt[0]
                pushed["operators"] = p_cnt[1]
            except Exception as e:
                errors.append(f"operators: {e}")
                logger.error(f"Sync operators error: {e}")

            # -------------------------------------------------------------
            # 12. PDF_RECORDS
            # -------------------------------------------------------------
            _step("Syncing Scanned PDF Records (Local pdf_records ⇄ Server scripts)...")
            try:
                p_cnt = self._sync_pdf_records(loc_cur, peer_cur)
                pulled["pdf_records"] = p_cnt[0]
                pushed["pdf_records"] = p_cnt[1]
            except Exception as e:
                errors.append(f"pdf_records: {e}")
                logger.error(f"Sync pdf_records error: {e}")

            # Roll back transactions if any table sync failed to preserve database consistency
            if errors:
                local_conn.rollback()
                peer_conn.rollback()
                logger.error(f"Duplex sync encountered table errors; transactions rolled back: {errors}")
            else:
                # Commit clean changes on both databases
                local_conn.commit()
                peer_conn.commit()

            _step("Verifying record counts and integrity...")
            table_counts = self.db.get_table_counts()
            peer_counts = self._query_peer_table_counts(peer_cur)

            duration = round(time.time() - t0, 3)
            tot_pulled = sum(pulled.values())
            tot_pushed = sum(pushed.values())

            msg = (
                f"Duplex sync completed with '{target_peer}' in {duration}s: "
                f"[Pulled: {tot_pulled} record(s), Pushed: {tot_pushed} record(s)]."
            )
            if errors:
                msg += f" (Encountered {len(errors)} warning(s))."

            _step("Duplex synchronization finished.")

            res = SyncResult(
                success=len(errors) == 0,
                message=msg,
                database=active_db,
                peer_database=target_peer,
                host=host,
                table_counts=table_counts,
                peer_counts=peer_counts,
                pulled_counts=pulled,
                pushed_counts=pushed,
                pulled_projects=pulled.get("projects", 0),
                pulled_papers=pulled.get("papers", 0),
                pulled_projectpapers=pulled.get("projectpapers", 0),
                pushed_records=pushed.get("pdf_records", 0),
                failed_push_records=len(errors),
                duration_seconds=duration,
                errors=errors
            )
            self._last_result = res
            self._notify_listeners(res)
            return res

        except Exception as e:
            duration = round(time.time() - t0, 3)
            logger.error(f"Duplex sync fatal error: {e}")
            res = SyncResult(
                success=False,
                message=f"Duplex synchronization failed: {e}",
                database=active_db,
                peer_database=target_peer,
                host=host,
                duration_seconds=duration,
                errors=[str(e)]
            )
            self._last_result = res
            return res

        finally:
            if local_conn:
                try:
                    local_conn.close()
                except Exception:
                    pass
            if peer_conn:
                try:
                    peer_conn.close()
                except Exception:
                    pass
            self._sync_lock.release()

    def pull_masters_from_server(self) -> SyncResult:
        """
        Pulls master entities (projects, papers, projectpapers) from peer/server database.
        Backward-compatible with test suites and external integrations.
        """
        t0 = time.time()
        active_db = str(self.mysql_config.get("database", "") or "")
        target_peer = self.peer_database_name
        host = str(self.mysql_config.get("host", "") or "")

        server_ok, msg = self.is_peer_available()
        if not server_ok:
            return SyncResult(
                success=False,
                message=f"Cannot pull masters: {msg}",
                database=active_db,
                peer_database=target_peer,
                host=host,
                duration_seconds=round(time.time() - t0, 3),
                errors=[msg]
            )

        local_conn = None
        peer_conn = None
        pulled: Dict[str, int] = {}
        try:
            local_conn = self.get_local_connection()
            peer_conn = self.get_peer_connection()
            loc_cur = local_conn.cursor(dictionary=True)
            peer_cur = peer_conn.cursor(dictionary=True)

            loc_cur.execute("SET FOREIGN_KEY_CHECKS = 0;")
            peer_cur.execute("SET FOREIGN_KEY_CHECKS = 0;")

            p_cnt = self._sync_projects(loc_cur, peer_cur)
            pulled["projects"] = p_cnt[0]

            pap_cnt = self._sync_papers(loc_cur, peer_cur)
            pulled["papers"] = pap_cnt[0]

            pp_cnt = self._sync_projectpapers(loc_cur, peer_cur)
            pulled["projectpapers"] = pp_cnt[0]

            local_conn.commit()
            peer_conn.commit()

            loc_cur.execute("SET FOREIGN_KEY_CHECKS = 1;")
            peer_cur.execute("SET FOREIGN_KEY_CHECKS = 1;")

            res = SyncResult(
                success=True,
                message=f"Pulled {pulled.get('projects', 0)} projects, {pulled.get('papers', 0)} papers, {pulled.get('projectpapers', 0)} projectpapers from {target_peer}.",
                database=active_db,
                peer_database=target_peer,
                host=host,
                pulled_counts=pulled,
                pulled_projects=pulled.get("projects", 0),
                pulled_papers=pulled.get("papers", 0),
                pulled_projectpapers=pulled.get("projectpapers", 0),
                duration_seconds=round(time.time() - t0, 3)
            )
            self._notify_listeners(res)
            return res
        except Exception as ex:
            logger.error(f"Error in pull_masters_from_server: {ex}")
            return SyncResult(
                success=False,
                message=f"Failed to pull masters: {ex}",
                database=active_db,
                peer_database=target_peer,
                host=host,
                duration_seconds=round(time.time() - t0, 3),
                errors=[str(ex)]
            )
        finally:
            if local_conn:
                try:
                    local_conn.close()
                except Exception:
                    pass
            if peer_conn:
                try:
                    peer_conn.close()
                except Exception:
                    pass

    def sync_pdf_records_to_scripts(self, limit: int = 100) -> SyncResult:
        """
        Pushes unsynced pdf_records into server/peer database scripts tables.
        """
        t0 = time.time()
        active_db = str(self.mysql_config.get("database", "") or "")
        target_peer = self.peer_database_name
        host = str(self.mysql_config.get("host", "") or "")

        server_ok, msg = self.is_peer_available()
        if not server_ok:
            return SyncResult(
                success=False,
                message=f"Cannot sync pdf_records: {msg}",
                database=active_db,
                peer_database=target_peer,
                host=host,
                duration_seconds=round(time.time() - t0, 3),
                errors=[msg]
            )

        local_conn = None
        peer_conn = None
        try:
            local_conn = self.get_local_connection()
            peer_conn = self.get_peer_connection()
            loc_cur = local_conn.cursor(dictionary=True)
            peer_cur = peer_conn.cursor(dictionary=True)

            self._ensure_local_sync_columns(loc_cur, local_conn)
            p_cnt = self._sync_pdf_records(loc_cur, peer_cur)
            local_conn.commit()
            peer_conn.commit()

            res = SyncResult(
                success=True,
                message=f"Pushed {p_cnt[1]} records to server scripts table.",
                database=active_db,
                peer_database=target_peer,
                host=host,
                pushed_counts={"pdf_records": p_cnt[1]},
                pushed_records=p_cnt[1],
                duration_seconds=round(time.time() - t0, 3)
            )
            self._notify_listeners(res)
            return res
        except Exception as ex:
            logger.error(f"Error in sync_pdf_records_to_scripts: {ex}")
            return SyncResult(
                success=False,
                message=f"Sync error: {ex}",
                database=active_db,
                peer_database=target_peer,
                host=host,
                duration_seconds=round(time.time() - t0, 3),
                errors=[str(ex)]
            )
        finally:
            if local_conn:
                try:
                    local_conn.close()
                except Exception:
                    pass
            if peer_conn:
                try:
                    peer_conn.close()
                except Exception:
                    pass

    def push_single_record_to_scripts(self, record_id: int) -> bool:
        """
        Immediately pushes a single local pdf_record to server scripts table in osm DB.
        Updates local sync_status = 1 and synced_at ONLY AFTER peer commit succeeds.
        Leaves sync_status = 0 on failure so background sync can retry.
        """
        local_conn = None
        peer_conn = None
        try:
            local_conn = self.get_local_connection()
            loc_cur = local_conn.cursor(dictionary=True)
            self._ensure_local_sync_columns(loc_cur, local_conn)
            loc_cur.execute("SELECT * FROM pdf_records WHERE id = %s LIMIT 1", (record_id,))
            r = loc_cur.fetchone()
            if not r:
                return False

            # When sync_status is 1 then don't update the table
            if int(r.get("sync_status") or 0) == 1:
                logger.debug(f"push_single_record_to_scripts: record {record_id} already has sync_status=1; skipping update.")
                return True

            peer_conn = self.get_peer_connection()
            peer_cur = peer_conn.cursor(dictionary=True)
            scripts_tbl = self._resolve_server_scripts_table(peer_cur)
            self._ensure_non_unique_barcode_index(peer_cur, scripts_tbl, "GeneratedBarcode")

            gen_bc = (r.get("generated_unique_code") or r.get("generated_barcode") or "").strip()
            if not gen_bc:
                return False

            inbuilt_val = r.get("inbuilt_unique_code") if "inbuilt_unique_code" in r else r.get("inbuilt_barcode")
            new_script_id = self._insert_script_row(
                peer_cur,
                scripts_tbl,
                inbuilt_barcode=inbuilt_val,
                generated_barcode=gen_bc,
                project_paper_id=r.get("projectpaperid") or r.get("paper_id") or 1,
                project_id=r.get("project_id", 1),
                clean_pdf_url=r.get("pdf_location", ""),
                raw_status=r.get("status"),
                created_at=r.get("created_at") or datetime.datetime.now(),
                local_record_id=record_id,
            )
            peer_conn.commit()

            # Mark local record as synced ONLY after peer commit succeeded
            loc_cur.execute(
                "UPDATE pdf_records SET sync_status = 1, synced_at = NOW(), sync_error = NULL WHERE id = %s",
                (record_id,),
            )
            local_conn.commit()
            return True
        except Exception as e:
            logger.warning(f"Immediate push to scripts failed for record {record_id} ({e}); queued for background sync.")
            try:
                if local_conn:
                    loc_cur = local_conn.cursor()
                    loc_cur.execute("UPDATE pdf_records SET sync_status = 0, sync_error = %s WHERE id = %s", (str(e), record_id))
                    local_conn.commit()
            except Exception:
                pass
            return False
        finally:
            if local_conn:
                try:
                    local_conn.close()
                except Exception:
                    pass
            if peer_conn:
                try:
                    peer_conn.close()
                except Exception:
                    pass

    # =========================================================================
    # TABLE SYNC IMPLEMENTATIONS (BIDIRECTIONAL)
    # =========================================================================
    def _sync_roles(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        peer_cur.execute("SELECT * FROM roles")
        for r in peer_cur.fetchall():
            loc_cur.execute("""
            INSERT INTO roles (RoleId, RoleName, Description, HierarchyLevel, IsActive, Permissions, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            RoleName = VALUES(RoleName), Description = VALUES(Description), HierarchyLevel = VALUES(HierarchyLevel),
            IsActive = VALUES(IsActive), Permissions = VALUES(Permissions), UpdatedAt = VALUES(UpdatedAt)
            """, (
                r["RoleId"], r["RoleName"], r.get("Description"), r.get("HierarchyLevel", 1),
                r.get("IsActive", 1), r.get("Permissions", ""), r.get("CreatedAt"), r.get("UpdatedAt")
            ))
            if loc_cur.rowcount > 0:
                pulled += 1

        loc_cur.execute("SELECT * FROM roles")
        for r in loc_cur.fetchall():
            peer_cur.execute("""
            INSERT INTO roles (RoleId, RoleName, Description, HierarchyLevel, IsActive, Permissions, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            RoleName = VALUES(RoleName), Description = VALUES(Description), HierarchyLevel = VALUES(HierarchyLevel),
            IsActive = VALUES(IsActive), Permissions = VALUES(Permissions), UpdatedAt = VALUES(UpdatedAt)
            """, (
                r["RoleId"], r["RoleName"], r.get("Description"), r.get("HierarchyLevel", 1),
                r.get("IsActive", 1), r.get("Permissions", ""), r.get("CreatedAt"), r.get("UpdatedAt")
            ))
            if peer_cur.rowcount > 0:
                pushed += 1

        return pulled, pushed

    def _sync_users(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        peer_cur.execute("SELECT * FROM users")
        for r in peer_cur.fetchall():
            # Check local record to resolve timestamp conflicts (H2 & C2)
            loc_cur.execute("SELECT UpdatedAt FROM users WHERE Id = %s", (r["Id"],))
            loc_row = loc_cur.fetchone()
            if loc_row:
                loc_upd = loc_row.get("UpdatedAt")
                peer_upd = r.get("UpdatedAt")
                if loc_upd and peer_upd and loc_upd >= peer_upd:
                    continue  # Local record is newer or equal; do not overwrite
                loc_cur.execute("""
                UPDATE users SET
                    Name = %s, Email = %s, PasswordHash = %s, UserType = %s,
                    IsActive = %s, IsApproved = %s, Phone = %s, Address = %s,
                    UpdatedAt = %s
                WHERE Id = %s
                """, (
                    r["Name"], r["Email"], r.get("PasswordHash") or "", r.get("UserType") or "Operator",
                    r.get("IsActive", 1), r.get("IsApproved", 1), r.get("Phone") or "", r.get("Address") or "",
                    r.get("UpdatedAt") or datetime.datetime.now(),
                    r["Id"]
                ))
                if loc_cur.rowcount > 0:
                    pulled += 1
            else:
                loc_cur.execute("""
                INSERT INTO users (Id, Name, Email, PasswordHash, UserType, IsActive, IsApproved, Phone, Address, CreatedAt, UpdatedAt)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    r["Id"], r["Name"], r["Email"], r.get("PasswordHash") or "", r.get("UserType") or "Operator",
                    r.get("IsActive", 1), r.get("IsApproved", 1), r.get("Phone") or "", r.get("Address") or "",
                    r.get("CreatedAt") or datetime.datetime.now(),
                    r.get("UpdatedAt") or datetime.datetime.now()
                ))
                if loc_cur.rowcount > 0:
                    pulled += 1

        loc_cur.execute("SELECT * FROM users")
        for r in loc_cur.fetchall():
            peer_cur.execute("SELECT UpdatedAt FROM users WHERE Id = %s", (r["Id"],))
            peer_row = peer_cur.fetchone()
            if peer_row:
                peer_upd = peer_row.get("UpdatedAt")
                loc_upd = r.get("UpdatedAt")
                if peer_upd and loc_upd and peer_upd >= loc_upd:
                    continue  # Peer record is newer or equal; do not overwrite
                peer_cur.execute("""
                UPDATE users SET
                    Name = %s, Email = %s, PasswordHash = %s, UserType = %s,
                    IsActive = %s, IsApproved = %s, ProfileImage = %s, Phone = %s, Address = %s,
                    UpdatedAt = %s
                WHERE Id = %s
                """, (
                    r["Name"], r["Email"], r.get("PasswordHash") or "", r.get("UserType") or "Operator",
                    r.get("IsActive", 1), r.get("IsApproved", 1), r.get("ProfileImage") or "",
                    r.get("Phone") or "", r.get("Address") or "",
                    r.get("UpdatedAt") or datetime.datetime.now(),
                    r["Id"]
                ))
                if peer_cur.rowcount > 0:
                    pushed += 1
            else:
                peer_cur.execute("""
                INSERT INTO users (Id, Name, Email, PasswordHash, UserType, IsActive, IsApproved, ProfileImage, Phone, Address, CreatedAt, UpdatedAt)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    r["Id"], r["Name"], r["Email"], r.get("PasswordHash") or "", r.get("UserType") or "Operator",
                    r.get("IsActive", 1), r.get("IsApproved", 1), r.get("ProfileImage") or "",
                    r.get("Phone") or "", r.get("Address") or "",
                    r.get("CreatedAt") or datetime.datetime.now(),
                    r.get("UpdatedAt") or datetime.datetime.now()
                ))
                if peer_cur.rowcount > 0:
                    pushed += 1

        return pulled, pushed

    def _sync_subjects(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        peer_cur.execute("SELECT * FROM subjects")
        for r in peer_cur.fetchall():
            loc_cur.execute("""
            INSERT INTO subjects (SubjectId, SubName, SubCode, UniversityId, Status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            SubName = VALUES(SubName), SubCode = VALUES(SubCode), UniversityId = VALUES(UniversityId),
            Status = VALUES(Status), updated_at = VALUES(updated_at)
            """, (
                r["SubjectId"], r["SubName"], r["SubCode"], r.get("UniversityId", 1),
                r.get("Status", 1), r.get("created_at"), r.get("updated_at")
            ))
            if loc_cur.rowcount > 0:
                pulled += 1

        loc_cur.execute("SELECT * FROM subjects")
        for r in loc_cur.fetchall():
            peer_cur.execute("""
            INSERT INTO subjects (SubjectId, SubName, SubCode, UniversityId, Status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            SubName = VALUES(SubName), SubCode = VALUES(SubCode), UniversityId = VALUES(UniversityId),
            Status = VALUES(Status), updated_at = VALUES(updated_at)
            """, (
                r["SubjectId"], r["SubName"], r["SubCode"], r.get("UniversityId", 1),
                r.get("Status", 1), r.get("created_at"), r.get("updated_at")
            ))
            if peer_cur.rowcount > 0:
                pushed += 1

        return pulled, pushed

    def _sync_papers(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        peer_cur.execute("SELECT * FROM papers")
        for p in peer_cur.fetchall():
            loc_cur.execute("""
            INSERT INTO papers (PaperId, PaperCode, PaperName, PaperNumber, MaxMarks, TotalQuestions, Description, IsActive, UniversityId, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            PaperCode = VALUES(PaperCode), PaperName = VALUES(PaperName), PaperNumber = VALUES(PaperNumber),
            MaxMarks = VALUES(MaxMarks), TotalQuestions = VALUES(TotalQuestions), Description = VALUES(Description),
            IsActive = VALUES(IsActive), UniversityId = VALUES(UniversityId), UpdatedAt = VALUES(UpdatedAt)
            """, (
                p["PaperId"], p["PaperCode"], p["PaperName"], p.get("PaperNumber", 1),
                p.get("MaxMarks", 100), p.get("TotalQuestions", 20), p.get("Description", ""),
                p.get("IsActive", 1), p.get("UniversityId", 1), p.get("CreatedAt"), p.get("UpdatedAt")
            ))
            if loc_cur.rowcount > 0:
                pulled += 1

        loc_cur.execute("SELECT * FROM papers")
        for p in loc_cur.fetchall():
            peer_cur.execute("""
            INSERT INTO papers (PaperId, PaperCode, PaperName, PaperNumber, MaxMarks, TotalQuestions, Description, IsActive, UniversityId, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            PaperCode = VALUES(PaperCode), PaperName = VALUES(PaperName), PaperNumber = VALUES(PaperNumber),
            MaxMarks = VALUES(MaxMarks), TotalQuestions = VALUES(TotalQuestions), Description = VALUES(Description),
            IsActive = VALUES(IsActive), UniversityId = VALUES(UniversityId), UpdatedAt = VALUES(UpdatedAt)
            """, (
                p["PaperId"], p["PaperCode"], p["PaperName"], p.get("PaperNumber", 1),
                p.get("MaxMarks", 100), p.get("TotalQuestions", 20), p.get("Description", ""),
                p.get("IsActive", 1), p.get("UniversityId", 1), p.get("CreatedAt"), p.get("UpdatedAt")
            ))
            if peer_cur.rowcount > 0:
                pushed += 1

        return pulled, pushed

    def _sync_projects(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        peer_cur.execute("SELECT * FROM projects")
        for pr in peer_cur.fetchall():
            loc_cur.execute("""
            INSERT INTO projects (ProjectId, ProjectName, SessionId, UniversityId, IsActive, CreatedAt, Description, Status, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            ProjectName = VALUES(ProjectName), SessionId = VALUES(SessionId), UniversityId = VALUES(UniversityId),
            IsActive = VALUES(IsActive), Description = VALUES(Description), Status = VALUES(Status)
            """, (
                pr["ProjectId"], pr["ProjectName"], pr.get("SessionId", 1), pr.get("UniversityId", 1),
                pr.get("IsActive", 1), pr.get("CreatedAt"), pr.get("Description", "") or "", pr.get("IsActive", 1), pr.get("CreatedAt")
            ))
            if loc_cur.rowcount > 0:
                pulled += 1

        loc_cur.execute("SELECT * FROM projects")
        for pr in loc_cur.fetchall():
            peer_cur.execute("""
            INSERT INTO projects (ProjectId, ProjectName, SessionId, UniversityId, IsActive, CreatedAt)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            ProjectName = VALUES(ProjectName), SessionId = VALUES(SessionId), UniversityId = VALUES(UniversityId),
            IsActive = VALUES(IsActive)
            """, (
                pr["ProjectId"], pr["ProjectName"], pr.get("SessionId", 1), pr.get("UniversityId", 1),
                pr.get("IsActive", 1), pr.get("CreatedAt") or pr.get("created_at")
            ))
            if peer_cur.rowcount > 0:
                pushed += 1

        return pulled, pushed

    def _sync_projectpapers(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        peer_cur.execute("SELECT * FROM projectpapers")
        for pp in peer_cur.fetchall():
            loc_cur.execute("""
            INSERT INTO projectpapers (Id, ProjectId, PaperId, CatchNo, QuestionPaperPdfUrl, IsActive, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            ProjectId = VALUES(ProjectId), PaperId = VALUES(PaperId), CatchNo = VALUES(CatchNo),
            QuestionPaperPdfUrl = VALUES(QuestionPaperPdfUrl), IsActive = VALUES(IsActive), UpdatedAt = VALUES(UpdatedAt)
            """, (
                pp["Id"], pp["ProjectId"], pp["PaperId"], pp.get("CatchNo", ""),
                pp.get("QuestionPaperPdfUrl", ""), pp.get("IsActive", 1), pp.get("CreatedAt"), pp.get("UpdatedAt")
            ))
            if loc_cur.rowcount > 0:
                pulled += 1

        loc_cur.execute("SELECT * FROM projectpapers")
        for pp in loc_cur.fetchall():
            peer_cur.execute("""
            INSERT INTO projectpapers (Id, ProjectId, PaperId, CatchNo, QuestionPaperPdfUrl, IsActive, CreatedAt, UpdatedAt, IsSectionConfigured, IsExaminerAssigned)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 0, 0)
            ON DUPLICATE KEY UPDATE
            ProjectId = VALUES(ProjectId), PaperId = VALUES(PaperId), CatchNo = VALUES(CatchNo),
            QuestionPaperPdfUrl = VALUES(QuestionPaperPdfUrl), IsActive = VALUES(IsActive), UpdatedAt = VALUES(UpdatedAt)
            """, (
                pp["Id"], pp["ProjectId"], pp["PaperId"], pp.get("CatchNo", ""),
                pp.get("QuestionPaperPdfUrl", ""), pp.get("IsActive", 1), pp.get("CreatedAt"), pp.get("UpdatedAt")
            ))
            if peer_cur.rowcount > 0:
                pushed += 1

        return pulled, pushed

    def _ensure_peer_tables(self, peer_conn):
        """Ensures that peer database has the required core tables and modern columns."""
        if not peer_conn:
            return
        try:
            with peer_conn.cursor() as cur:
                cur.execute("""
                CREATE TABLE IF NOT EXISTS barcode_configuration (
                    BarcodeId INT AUTO_INCREMENT PRIMARY KEY,
                    Barcode VARCHAR(255) NOT NULL,
                    prefix VARCHAR(50) DEFAULT '',
                    suffix VARCHAR(50) DEFAULT '',
                    subject_code VARCHAR(50) DEFAULT '',
                    Status TINYINT(1) DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """)
                cur.execute("""
                CREATE TABLE IF NOT EXISTS template_configuration (
                    template_id INT AUTO_INCREMENT PRIMARY KEY,
                    template_name VARCHAR(255) NOT NULL,
                    barcode_dimensions VARCHAR(100),
                    page_dimension VARCHAR(100),
                    page_no_position VARCHAR(100),
                    barcode_position VARCHAR(100) DEFAULT 'Top-Right',
                    total_pages INT DEFAULT 32,
                    page_range VARCHAR(50),
                    has_barcode TINYINT(1) DEFAULT 1,
                    has_page_number TINYINT(1) DEFAULT 1,
                    skip_pages INT DEFAULT 0,
                    blur_area VARCHAR(100),
                    blur_pages_count INT DEFAULT 0,
                    dpi INT DEFAULT 300,
                    quality INT DEFAULT 90,
                    brightness INT DEFAULT 0,
                    brightness_pages VARCHAR(100) DEFAULT 'ALL',
                    status TINYINT(1) DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """)
                cur.execute("""
                CREATE TABLE IF NOT EXISTS project_configuration (
                    ProjectConfigId INT AUTO_INCREMENT PRIMARY KEY,
                    ProjectId INT NOT NULL,
                    TemplateId INT,
                    BarcodeId INT,
                    ProjectPaperId INT,
                    input_folder VARCHAR(500) DEFAULT '',
                    output_folder VARCHAR(500) DEFAULT '',
                    status TINYINT(1) DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """)
                cur.execute("""
                CREATE TABLE IF NOT EXISTS ScanningMachines (
                    MachineId INT AUTO_INCREMENT PRIMARY KEY,
                    MachineName VARCHAR(255) NOT NULL,
                    IPAddress VARCHAR(100),
                    IsActive TINYINT(1) DEFAULT 1,
                    RegisteredAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                    LastSeenAt DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """)
                cur.execute("""
                CREATE TABLE IF NOT EXISTS operators (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    name VARCHAR(255) NOT NULL,
                    email VARCHAR(255) UNIQUE NOT NULL,
                    role VARCHAR(50) DEFAULT 'Operator',
                    is_active TINYINT(1) DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """)
                peer_conn.commit()
        except Exception as e:
            logger.debug(f"Peer table verification notice: {e}")

    def _get_table_case(self, cur, table_name: str) -> Optional[str]:
        """Returns the actual case of table_name if it exists in the database, else None."""
        try:
            cur.execute("SHOW TABLES")
            for r in cur.fetchall():
                val = list(r.values())[0] if isinstance(r, dict) else r[0]
                if str(val).lower() == table_name.lower():
                    return str(val)
        except Exception:
            pass
        return None

    def _peer_table_exists(self, cur, table_name: str) -> bool:
        return self._get_table_case(cur, table_name) is not None

    def _get_column_names(self, cur, table_name: str) -> Set[str]:
        try:
            actual_tbl = self._get_table_case(cur, table_name) or table_name
            cur.execute(f"DESCRIBE `{actual_tbl}`")
            return {r["Field"] if isinstance(r, dict) else r[0] for r in cur.fetchall()}
        except Exception:
            return set()

    def _sync_barcode_configuration(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        if not self._peer_table_exists(peer_cur, "barcode_configuration"):
            return 0, 0

        peer_cur.execute("SELECT * FROM barcode_configuration")
        for b in peer_cur.fetchall():
            loc_cur.execute("""
            INSERT INTO barcode_configuration (BarcodeId, Barcode, prefix, suffix, subject_code, Status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            Barcode = VALUES(Barcode), prefix = VALUES(prefix), suffix = VALUES(suffix),
            subject_code = VALUES(subject_code), Status = VALUES(Status), updated_at = VALUES(updated_at)
            """, (
                b["BarcodeId"], b["Barcode"], b.get("prefix", ""), b.get("suffix", ""),
                b.get("subject_code", ""), b.get("Status", 1), b.get("created_at"), b.get("updated_at")
            ))
            if loc_cur.rowcount > 0:
                pulled += 1

        loc_cur.execute("SELECT * FROM barcode_configuration")
        for b in loc_cur.fetchall():
            peer_cur.execute("""
            INSERT INTO barcode_configuration (BarcodeId, Barcode, prefix, suffix, subject_code, Status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            Barcode = VALUES(Barcode), prefix = VALUES(prefix), suffix = VALUES(suffix),
            subject_code = VALUES(subject_code), Status = VALUES(Status), updated_at = VALUES(updated_at)
            """, (
                b["BarcodeId"], b["Barcode"], b.get("prefix", ""), b.get("suffix", ""),
                b.get("subject_code", ""), b.get("Status", 1), b.get("created_at"), b.get("updated_at")
            ))
            if peer_cur.rowcount > 0:
                pushed += 1

        return pulled, pushed

    def _sync_template_configuration(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        if not self._peer_table_exists(peer_cur, "template_configuration"):
            return 0, 0

        extra_cols = [
            ("brightness_pages", "VARCHAR(100) DEFAULT 'ALL'"),
            ("pages_per_image", "TINYINT(1) DEFAULT 1"),
            ("page_layout", "VARCHAR(32) DEFAULT 'single'"),
            ("auto_split_facing", "TINYINT(1) DEFAULT 0"),
            ("first_spread_inside_cover", "TINYINT(1) DEFAULT 0"),
            ("ocr_validation_mode", "VARCHAR(32) DEFAULT 'on_scan'"),
            ("right_page_no_position", "VARCHAR(100) DEFAULT NULL"),
            ("sample_images", "TEXT DEFAULT NULL"),
        ]
        for cur in (loc_cur, peer_cur):
            for col_name, col_def in extra_cols:
                try:
                    cur.execute(f"SHOW COLUMNS FROM template_configuration LIKE '{col_name}'")
                    if not cur.fetchone():
                        cur.execute(f"ALTER TABLE template_configuration ADD COLUMN {col_name} {col_def}")
                except Exception:
                    pass

        loc_cols = self._get_column_names(loc_cur, "template_configuration")
        peer_cols = self._get_column_names(peer_cur, "template_configuration")

        peer_cur.execute("SELECT * FROM template_configuration")
        peer_rows = peer_cur.fetchall()
        loc_cur.execute("SELECT * FROM template_configuration")
        loc_rows = loc_cur.fetchall()

        peer_by_id = {t["template_id"]: t for t in peer_rows}
        loc_by_id = {t["template_id"]: t for t in loc_rows}

        def _ts_val(row: Optional[Dict[str, Any]]) -> datetime.datetime:
            if not row:
                return datetime.datetime.min
            v = row.get("updated_at") or row.get("created_at")
            if isinstance(v, datetime.datetime):
                return v
            return datetime.datetime.min

        # Pull peer -> local only when local doesn't have the row or peer is strictly newer
        for t in peer_rows:
            tid = t["template_id"]
            existing_loc = loc_by_id.get(tid)
            if existing_loc and _ts_val(t) <= _ts_val(existing_loc):
                continue

            bc_pos = t.get("barcode_position") or t.get("barcode_availability") or "Top-Right"
            pages_per_img = int(t.get("pages_per_image") or 1)
            layout_str = str(t.get("page_layout") or ("facing_spread" if pages_per_img == 2 else "single"))
            ocr_mode = str(t.get("ocr_validation_mode") or ("on_scan" if t.get("has_page_number", 1) else "off"))
            loc_cur.execute("""
            INSERT INTO template_configuration (
                template_id, template_name, barcode_dimensions, page_dimension, page_no_position,
                barcode_position, total_pages, page_range, has_barcode, has_page_number,
                skip_pages, blur_area, blur_pages_count, dpi, quality, brightness, brightness_pages,
                pages_per_image, page_layout, auto_split_facing, first_spread_inside_cover,
                ocr_validation_mode, right_page_no_position, sample_images,
                status, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            template_name = VALUES(template_name), barcode_dimensions = VALUES(barcode_dimensions),
            page_dimension = VALUES(page_dimension), page_no_position = VALUES(page_no_position),
            barcode_position = VALUES(barcode_position), total_pages = VALUES(total_pages),
            page_range = VALUES(page_range), has_barcode = VALUES(has_barcode),
            has_page_number = VALUES(has_page_number), skip_pages = VALUES(skip_pages),
            blur_area = VALUES(blur_area), blur_pages_count = VALUES(blur_pages_count),
            dpi = VALUES(dpi), quality = VALUES(quality), brightness = VALUES(brightness),
            brightness_pages = VALUES(brightness_pages),
            pages_per_image = VALUES(pages_per_image), page_layout = VALUES(page_layout),
            auto_split_facing = VALUES(auto_split_facing),
            first_spread_inside_cover = VALUES(first_spread_inside_cover),
            ocr_validation_mode = VALUES(ocr_validation_mode),
            right_page_no_position = VALUES(right_page_no_position),
            sample_images = COALESCE(VALUES(sample_images), sample_images),
            status = VALUES(status), updated_at = VALUES(updated_at)
            """, (
                tid, t["template_name"], t.get("barcode_dimensions"),
                t.get("page_dimension"), t.get("page_no_position"), bc_pos,
                t.get("total_pages", 32), t.get("page_range"), t.get("has_barcode", 1),
                t.get("has_page_number", 1), t.get("skip_pages", 0), t.get("blur_area"),
                t.get("blur_pages_count", 0), t.get("dpi", 300), t.get("quality", 90),
                t.get("brightness", 0), t.get("brightness_pages", "ALL"),
                pages_per_img, layout_str, 1 if t.get("auto_split_facing") else 0,
                1 if t.get("first_spread_inside_cover") else 0, ocr_mode,
                t.get("right_page_no_position"), t.get("sample_images"),
                t.get("status", 1), t.get("created_at"), t.get("updated_at")
            ))
            if loc_cur.rowcount > 0:
                pulled += 1
                loc_by_id[tid] = t

        pos_col = "barcode_position" if "barcode_position" in peer_cols else "barcode_availability"
        optional_sync_cols = [
            "pages_per_image", "page_layout", "auto_split_facing",
            "first_spread_inside_cover", "ocr_validation_mode",
            "right_page_no_position", "sample_images"
        ]
        avail_extra = [c for c in optional_sync_cols if (not peer_cols or c in peer_cols) and (not loc_cols or c in loc_cols)]

        # Push local -> peer when peer doesn't have the row or local is strictly newer
        for t in loc_rows:
            tid = t["template_id"]
            existing_peer = peer_by_id.get(tid)
            if existing_peer and _ts_val(t) <= _ts_val(existing_peer):
                continue

            bc_pos = t.get("barcode_position") or t.get("barcode_availability") or "Top-Right"
            cols = [
                "template_id", "template_name", "barcode_dimensions", "page_dimension", "page_no_position",
                pos_col, "total_pages", "page_range", "has_barcode", "has_page_number",
                "skip_pages", "blur_area", "blur_pages_count", "dpi", "quality", "brightness", "brightness_pages",
            ] + avail_extra + ["status", "created_at", "updated_at"]

            vals = [
                tid, t["template_name"], t.get("barcode_dimensions"),
                t.get("page_dimension"), t.get("page_no_position"), bc_pos,
                t.get("total_pages", 32), t.get("page_range"), t.get("has_barcode", 1),
                t.get("has_page_number", 1), t.get("skip_pages", 0), t.get("blur_area"),
                t.get("blur_pages_count", 0), t.get("dpi", 300), t.get("quality", 90),
                t.get("brightness", 0), t.get("brightness_pages", "ALL"),
            ]
            for c in avail_extra:
                if c in ("auto_split_facing", "first_spread_inside_cover"):
                    vals.append(1 if t.get(c) else 0)
                elif c == "pages_per_image":
                    vals.append(int(t.get(c) or 1))
                else:
                    vals.append(t.get(c))
            vals.extend([t.get("status", 1), t.get("created_at"), t.get("updated_at")])

            placeholders = ", ".join(["%s"] * len(cols))
            upd_clause = ", ".join(f"{c} = VALUES({c})" for c in cols if c not in ("template_id", "created_at"))
            peer_cur.execute(
                f"INSERT INTO template_configuration ({', '.join(cols)}) VALUES ({placeholders}) "
                f"ON DUPLICATE KEY UPDATE {upd_clause}",
                tuple(vals)
            )
            if peer_cur.rowcount > 0:
                pushed += 1

        return pulled, pushed

    def _sync_project_configuration(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        if not self._peer_table_exists(peer_cur, "project_configuration"):
            return 0, 0

        peer_cols = self._get_column_names(peer_cur, "project_configuration")
        loc_cols = self._get_column_names(loc_cur, "project_configuration")

        def _ts_val(row: Optional[Dict[str, Any]]) -> str:
            if not row:
                return ""
            val = row.get("updated_at") or row.get("created_at") or ""
            return str(val)

        loc_cur.execute("SELECT * FROM project_configuration")
        loc_rows = loc_cur.fetchall()
        loc_by_id = {r["ProjectConfigId"]: r for r in loc_rows if r.get("ProjectConfigId") is not None}
        loc_by_proj = {r["ProjectId"]: r for r in loc_rows if r.get("ProjectId") is not None}

        peer_cur.execute("SELECT * FROM project_configuration")
        peer_rows = peer_cur.fetchall()
        peer_by_id = {r["ProjectConfigId"]: r for r in peer_rows if r.get("ProjectConfigId") is not None}
        peer_by_proj = {r["ProjectId"]: r for r in peer_rows if r.get("ProjectId") is not None}

        has_loc_ocr = (not loc_cols) or ("ocr_validation_mode" in loc_cols)
        has_peer_ocr = "ocr_validation_mode" in peer_cols
        loc_uc_col = "UniqueCodeId" if ("UniqueCodeId" in loc_cols or not loc_cols or "BarcodeId" not in loc_cols) else "BarcodeId"
        peer_uc_col = "BarcodeId" if ("BarcodeId" in peer_cols or not peer_cols) else "UniqueCodeId"

        for pc in peer_rows:
            cid = pc["ProjectConfigId"]
            pid = pc.get("ProjectId")
            existing_loc = loc_by_id.get(cid) or (loc_by_proj.get(pid) if pid is not None else None)
            if existing_loc and _ts_val(pc) <= _ts_val(existing_loc):
                continue

            ppid = pc.get("ProjectPaperId")
            if not ppid and pc.get("PaperId") and pid:
                loc_cur.execute(
                    "SELECT Id FROM projectpapers WHERE ProjectId = %s AND PaperId = %s LIMIT 1",
                    (pid, pc.get("PaperId"))
                )
                r_pp = loc_cur.fetchone()
                if r_pp:
                    ppid = r_pp["Id"]

            target_cid = existing_loc["ProjectConfigId"] if existing_loc else cid
            peer_uc_val = pc.get("BarcodeId") if pc.get("BarcodeId") is not None else pc.get("UniqueCodeId")
            if has_loc_ocr and has_peer_ocr:
                loc_cur.execute(f"""
                INSERT INTO project_configuration (
                    ProjectConfigId, ProjectId, TemplateId, {loc_uc_col}, ProjectPaperId,
                    input_folder, output_folder, ocr_validation_mode, status, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                ProjectId = VALUES(ProjectId), TemplateId = VALUES(TemplateId), {loc_uc_col} = VALUES({loc_uc_col}),
                ProjectPaperId = COALESCE(VALUES(ProjectPaperId), ProjectPaperId),
                input_folder = VALUES(input_folder), output_folder = VALUES(output_folder),
                ocr_validation_mode = COALESCE(VALUES(ocr_validation_mode), ocr_validation_mode),
                status = VALUES(status), updated_at = VALUES(updated_at)
                """, (
                    target_cid, pid, pc.get("TemplateId"), peer_uc_val,
                    ppid, pc.get("input_folder", ""), pc.get("output_folder", ""),
                    pc.get("ocr_validation_mode") or "on_scan",
                    pc.get("status", 1), pc.get("created_at"), pc.get("updated_at")
                ))
            else:
                loc_cur.execute(f"""
                INSERT INTO project_configuration (
                    ProjectConfigId, ProjectId, TemplateId, {loc_uc_col}, ProjectPaperId,
                    input_folder, output_folder, status, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                ProjectId = VALUES(ProjectId), TemplateId = VALUES(TemplateId), {loc_uc_col} = VALUES({loc_uc_col}),
                ProjectPaperId = COALESCE(VALUES(ProjectPaperId), ProjectPaperId),
                input_folder = VALUES(input_folder), output_folder = VALUES(output_folder),
                status = VALUES(status), updated_at = VALUES(updated_at)
                """, (
                    target_cid, pid, pc.get("TemplateId"), peer_uc_val,
                    ppid, pc.get("input_folder", ""), pc.get("output_folder", ""),
                    pc.get("status", 1), pc.get("created_at"), pc.get("updated_at")
                ))
            if loc_cur.rowcount > 0:
                pulled += 1
                updated_copy = dict(pc)
                updated_copy["ProjectConfigId"] = target_cid
                updated_copy["ProjectPaperId"] = ppid
                loc_by_id[target_cid] = updated_copy
                if pid is not None:
                    loc_by_proj[pid] = updated_copy

        loc_cur.execute("SELECT * FROM project_configuration")
        all_loc_configs = loc_cur.fetchall()

        if "ProjectPaperId" in peer_cols:
            for pc in all_loc_configs:
                cid = pc["ProjectConfigId"]
                pid = pc.get("ProjectId")
                existing_peer = peer_by_id.get(cid) or (peer_by_proj.get(pid) if pid is not None else None)
                if existing_peer and _ts_val(pc) <= _ts_val(existing_peer):
                    continue
                target_peer_cid = existing_peer["ProjectConfigId"] if existing_peer else cid
                loc_uc_val = pc.get("UniqueCodeId") if pc.get("UniqueCodeId") is not None else pc.get("BarcodeId")
                if has_peer_ocr and has_loc_ocr:
                    peer_cur.execute(f"""
                    INSERT INTO project_configuration (
                        ProjectConfigId, ProjectId, TemplateId, {peer_uc_col}, ProjectPaperId,
                        input_folder, output_folder, ocr_validation_mode, status, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                    ProjectId = VALUES(ProjectId), TemplateId = VALUES(TemplateId), {peer_uc_col} = VALUES({peer_uc_col}),
                    ProjectPaperId = COALESCE(VALUES(ProjectPaperId), ProjectPaperId),
                    input_folder = VALUES(input_folder), output_folder = VALUES(output_folder),
                    ocr_validation_mode = COALESCE(VALUES(ocr_validation_mode), ocr_validation_mode),
                    status = VALUES(status), updated_at = VALUES(updated_at)
                    """, (
                        target_peer_cid, pid, pc.get("TemplateId"), loc_uc_val,
                        pc.get("ProjectPaperId"), pc.get("input_folder", ""), pc.get("output_folder", ""),
                        pc.get("ocr_validation_mode") or "on_scan",
                        pc.get("status", 1), pc.get("created_at"), pc.get("updated_at")
                    ))
                else:
                    peer_cur.execute(f"""
                    INSERT INTO project_configuration (
                        ProjectConfigId, ProjectId, TemplateId, {peer_uc_col}, ProjectPaperId,
                        input_folder, output_folder, status, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                    ProjectId = VALUES(ProjectId), TemplateId = VALUES(TemplateId), {peer_uc_col} = VALUES({peer_uc_col}),
                    ProjectPaperId = COALESCE(VALUES(ProjectPaperId), ProjectPaperId),
                    input_folder = VALUES(input_folder), output_folder = VALUES(output_folder),
                    status = VALUES(status), updated_at = VALUES(updated_at)
                    """, (
                        target_peer_cid, pid, pc.get("TemplateId"), loc_uc_val,
                        pc.get("ProjectPaperId"), pc.get("input_folder", ""), pc.get("output_folder", ""),
                        pc.get("status", 1), pc.get("created_at"), pc.get("updated_at")
                    ))
                if peer_cur.rowcount > 0:
                    pushed += 1
        else:
            for pc in all_loc_configs:
                cid = pc["ProjectConfigId"]
                pid = pc.get("ProjectId")
                existing_peer = peer_by_id.get(cid) or (peer_by_proj.get(pid) if pid is not None else None)
                if existing_peer and _ts_val(pc) <= _ts_val(existing_peer):
                    continue
                target_peer_cid = existing_peer["ProjectConfigId"] if existing_peer else cid
                loc_uc_val = pc.get("UniqueCodeId") if pc.get("UniqueCodeId") is not None else pc.get("BarcodeId")
                # Resolve PaperId and SubjectId for legacy peer schema if missing
                paper_id = pc.get("PaperId")
                sub_id = pc.get("SubjectId")
                paper_code = pc.get("PaperCode")

                if not paper_id and pc.get("ProjectPaperId"):
                    loc_cur.execute("SELECT PaperId FROM projectpapers WHERE Id = %s", (pc["ProjectPaperId"],))
                    row_pp = loc_cur.fetchone()
                    if row_pp:
                        paper_id = row_pp["PaperId"]

                if paper_id and (not sub_id or not paper_code):
                    loc_cur.execute("SELECT PaperCode FROM papers WHERE PaperId = %s", (paper_id,))
                    row_p = loc_cur.fetchone()
                    if row_p:
                        paper_code = row_p.get("PaperCode")

                peer_cur.execute(f"""
                INSERT INTO project_configuration (
                    ProjectConfigId, ProjectId, SubjectId, TemplateId, {peer_uc_col}, PaperId, PaperCode,
                    input_folder, output_folder, enable_ocr_validation, enable_manual_correction,
                    status, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1, 1, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                ProjectId = VALUES(ProjectId), TemplateId = VALUES(TemplateId), {peer_uc_col} = VALUES({peer_uc_col}),
                PaperId = VALUES(PaperId), PaperCode = VALUES(PaperCode),
                input_folder = VALUES(input_folder), output_folder = VALUES(output_folder),
                status = VALUES(status), updated_at = VALUES(updated_at)
                """, (
                    target_peer_cid, pid, sub_id or 1, pc.get("TemplateId"), loc_uc_val,
                    paper_id or 1, paper_code or "", pc.get("input_folder", ""), pc.get("output_folder", ""),
                    pc.get("status", 1), pc.get("created_at"), pc.get("updated_at")
                ))
                if peer_cur.rowcount > 0:
                    pushed += 1

        return pulled, pushed

    def _sync_scanningmachines(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        peer_table = self._get_table_case(peer_cur, "ScanningMachines")
        loc_table = self._get_table_case(loc_cur, "ScanningMachines")
        if not peer_table or not loc_table:
            return 0, 0

        peer_cur.execute(f"SELECT * FROM `{peer_table}`")
        for m in peer_cur.fetchall():
            loc_cur.execute(f"""
            INSERT INTO `{loc_table}` (MachineId, MachineName, IPAddress, IsActive, RegisteredAt, LastSeenAt)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            MachineName = VALUES(MachineName), IPAddress = VALUES(IPAddress),
            IsActive = VALUES(IsActive), LastSeenAt = VALUES(LastSeenAt)
            """, (
                m["MachineId"], m.get("MachineName", ""), m.get("IPAddress", ""),
                m.get("IsActive", 1), m.get("RegisteredAt"), m.get("LastSeenAt")
            ))
            if loc_cur.rowcount > 0:
                pulled += 1

        loc_cur.execute(f"SELECT * FROM `{loc_table}`")
        for m in loc_cur.fetchall():
            peer_cur.execute(f"""
            INSERT INTO `{peer_table}` (MachineId, MachineName, IPAddress, IsActive, RegisteredAt, LastSeenAt)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            MachineName = VALUES(MachineName), IPAddress = VALUES(IPAddress),
            IsActive = VALUES(IsActive), LastSeenAt = VALUES(LastSeenAt)
            """, (
                m["MachineId"], m.get("MachineName", ""), m.get("IPAddress", ""),
                m.get("IsActive", 1), m.get("RegisteredAt"), m.get("LastSeenAt")
            ))
            if peer_cur.rowcount > 0:
                pushed += 1

        return pulled, pushed

    def _sync_operators(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        if not self._peer_table_exists(peer_cur, "operators"):
            return 0, 0
        try:
            peer_cur.execute("SELECT * FROM operators")
            for op in peer_cur.fetchall():
                loc_cur.execute("""
                INSERT INTO operators (id, name, email, role, is_active, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                name = VALUES(name), email = VALUES(email), role = VALUES(role),
                is_active = VALUES(is_active), updated_at = VALUES(updated_at)
                """, (
                    op["id"], op["name"], op["email"], op.get("role", "Operator"),
                    op.get("is_active", 1), op.get("created_at"), op.get("updated_at")
                ))
                if loc_cur.rowcount > 0:
                    pulled += 1

            loc_cur.execute("SELECT * FROM operators")
            for op in loc_cur.fetchall():
                peer_cur.execute("""
                INSERT INTO operators (id, name, email, role, is_active, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                name = VALUES(name), email = VALUES(email), role = VALUES(role),
                is_active = VALUES(is_active), updated_at = VALUES(updated_at)
                """, (
                    op["id"], op["name"], op["email"], op.get("role", "Operator"),
                    op.get("is_active", 1), op.get("created_at"), op.get("updated_at")
                ))
                if peer_cur.rowcount > 0:
                    pushed += 1
        except Exception as e:
            logger.debug(f"Operators sync note: {e}")

        return pulled, pushed

    def _ensure_non_unique_barcode_index(self, cur, table_name: str, column_name: str):
        """Drops any UNIQUE index on column_name (keeping non-unique index) so duplicate barcodes insert as new rows."""
        try:
            cur.execute(f"SHOW INDEX FROM `{table_name}`")
            rows = cur.fetchall() or []
            col_lower = column_name.lower()
            unique_keys = []
            has_non_unique = False
            for idx_row in rows:
                if isinstance(idx_row, dict):
                    k_name = idx_row.get("Key_name")
                    col_name = str(idx_row.get("Column_name") or "").lower()
                    non_uniq = int(idx_row.get("Non_unique") if idx_row.get("Non_unique") is not None else 1)
                else:
                    k_name = idx_row[2]
                    col_name = str(idx_row[4] or "").lower()
                    non_uniq = int(idx_row[1])
                if col_name != col_lower or not k_name or k_name.upper() == "PRIMARY":
                    continue
                if non_uniq == 0:
                    unique_keys.append(k_name)
                else:
                    has_non_unique = True

            if unique_keys:
                if not has_non_unique:
                    idx_fallback = f"idx_{table_name.lower()}_{col_lower}"[:60]
                    try:
                        cur.execute(f"CREATE INDEX `{idx_fallback}` ON `{table_name}` (`{column_name}`)")
                    except Exception:
                        pass
                for uk in unique_keys:
                    try:
                        cur.execute(f"ALTER TABLE `{table_name}` DROP INDEX `{uk}`")
                    except Exception as ex_drop:
                        logger.debug(f"Could not drop unique index {uk} on {table_name}: {ex_drop}")
        except Exception as ex_idx:
            logger.debug(f"Barcode index check note on {table_name}.{column_name}: {ex_idx}")

    def _insert_script_row(
        self,
        peer_cur,
        scripts_tbl: str,
        inbuilt_barcode: Any,
        generated_barcode: str,
        project_paper_id: Any,
        project_id: Any,
        clean_pdf_url: str,
        raw_status: Any,
        created_at: Any,
        local_record_id: Optional[Any] = None,
    ) -> int:
        """Inserts a brand-new row into peer Scripts without overwriting existing entries sharing GeneratedBarcode."""
        r_status = (raw_status or "").strip() if isinstance(raw_status, str) else str(raw_status or "").strip()
        status_to_push = "pending" if (not r_status or r_status.upper() == "VALID") else r_status
        paper_id = project_paper_id or 1
        sql_insert = f"""
        INSERT INTO `{scripts_tbl}` (
            InBuiltBarcode, GeneratedBarcode, ProjectPaperId, ProjectId, CleanPdfUrl,
            Status, CreatedAt, UpdatedAt
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
        """
        try:
            peer_cur.execute(
                sql_insert,
                (
                    inbuilt_barcode,
                    generated_barcode,
                    paper_id,
                    project_id if project_id is not None else 1,
                    clean_pdf_url or "",
                    status_to_push,
                    created_at or datetime.datetime.now(),
                ),
            )
            return int(getattr(peer_cur, "lastrowid", 0) or 0)
        except Exception as ex_ins:
            # If peer enforces an un-droppable unique constraint on GeneratedBarcode (MySQL 1062),
            # insert under a distinct suffixed barcode rather than overwriting the existing record.
            if getattr(ex_ins, "errno", None) == 1062 or "1062" in str(ex_ins):
                suffix = f"_{local_record_id}" if local_record_id else f"_{int(time.time() * 1000)}"
                alt_bc = f"{generated_barcode[:max(1, 255 - len(suffix))]}{suffix}"
                peer_cur.execute(
                    sql_insert,
                    (
                        inbuilt_barcode,
                        alt_bc,
                        paper_id,
                        project_id if project_id is not None else 1,
                        clean_pdf_url or "",
                        status_to_push,
                        created_at or datetime.datetime.now(),
                    ),
                )
                return int(getattr(peer_cur, "lastrowid", 0) or 0)
            raise

    def _sync_pdf_records(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        scripts_tbl = self._resolve_server_scripts_table(peer_cur)
        loc_pdf_cols = self._get_column_names(loc_cur, "pdf_records") if hasattr(self, "_get_column_names") else set()
        loc_gen_col = "generated_barcode" if ("generated_barcode" in loc_pdf_cols and "generated_unique_code" not in loc_pdf_cols) else "generated_unique_code"
        loc_inbuilt_col = "inbuilt_barcode" if ("inbuilt_barcode" in loc_pdf_cols and "inbuilt_unique_code" not in loc_pdf_cols) else "inbuilt_unique_code"
        self._ensure_non_unique_barcode_index(loc_cur, "pdf_records", loc_gen_col)
        self._ensure_non_unique_barcode_index(peer_cur, scripts_tbl, "GeneratedBarcode")

        # -------------------------------------------------------------
        # 1. Pull missing or updated records from peer Scripts table into local pdf_records
        #    Match strictly by exact (unique code + clean_url)
        #    so multiple PDFs with the same unique code remain distinct entries and unsynced local rows aren't clobbered.
        # -------------------------------------------------------------
        try:
            peer_cur.execute(f"SELECT * FROM `{scripts_tbl}` ORDER BY Id ASC")
            for sc in peer_cur.fetchall():
                gen_bc = (sc.get("GeneratedBarcode") or "").strip()
                inbuilt_bc = (sc.get("InBuiltBarcode") or "").strip()
                clean_url = sc.get("CleanPdfUrl") or ""
                pdf_name = os.path.basename(clean_url) if clean_url else (f"{gen_bc}.pdf" if gen_bc else f"script_{sc.get('Id')}.pdf")
                proj_id = sc.get("ProjectId") or 1
                ppid = sc.get("ProjectPaperId") or 1
                raw_status = (sc.get("Status") or "").strip()
                status = "pending" if (not raw_status or raw_status.upper() == "VALID") else raw_status
                total_pages = sc.get("TotalPages") or 0
                created_at = sc.get("CreatedAt") or datetime.datetime.now()

                row_match = None
                if gen_bc and clean_url:
                    loc_cur.execute(
                        f"SELECT id, sync_status, status FROM pdf_records WHERE {loc_gen_col} = %s AND pdf_location = %s LIMIT 1",
                        (gen_bc, clean_url),
                    )
                    row_match = loc_cur.fetchone()
                if not row_match and inbuilt_bc and not gen_bc and clean_url:
                    loc_cur.execute(
                        f"SELECT id, sync_status, status FROM pdf_records WHERE {loc_inbuilt_col} = %s AND pdf_location = %s LIMIT 1",
                        (inbuilt_bc, clean_url),
                    )
                    row_match = loc_cur.fetchone()

                if not row_match:
                    loc_cur.execute(f"""
                    INSERT INTO pdf_records (
                        project_id, projectpaperid, pdf_name, pdf_location, {loc_gen_col},
                        {loc_inbuilt_col}, total_pages, status, created_at, sync_status, synced_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1, NOW())
                    """, (
                        proj_id, ppid, pdf_name, clean_url, gen_bc,
                        inbuilt_bc, total_pages, status, created_at
                    ))
                    if loc_cur.rowcount > 0:
                        pulled += 1
                else:
                    # When sync_status is 1 then don't update the table
                    if int(row_match.get("sync_status") or 0) == 1:
                        logger.debug(f"Skipping update for pdf_records id={row_match['id']}: sync_status is 1")
                        continue

                    # Update status, clean url, project id, etc. ONLY when sync_status != 1
                    loc_cur.execute("""
                    UPDATE pdf_records
                    SET project_id = COALESCE(%s, project_id),
                        projectpaperid = COALESCE(%s, projectpaperid),
                        pdf_location = COALESCE(NULLIF(%s, ''), pdf_location),
                        status = COALESCE(%s, status, 'pending'),
                        sync_status = 1,
                        synced_at = NOW()
                    WHERE id = %s
                    """, (proj_id, ppid, clean_url, status, row_match["id"]))
        except Exception as ex_sc_pull:
            logger.warning(f"Error pulling from Scripts table: {ex_sc_pull}")

        # -------------------------------------------------------------
        # 2. Historical safety migration: If peer DB (e.g. osm) has any records
        #    in legacy pdf_records table, ensure they are migrated into peer Scripts table as new entries
        # -------------------------------------------------------------
        try:
            peer_cur.execute("SHOW TABLES LIKE 'pdf_records'")
            if peer_cur.fetchone():
                peer_cur.execute("SELECT * FROM `pdf_records`")
                for pr in peer_cur.fetchall():
                    bc = (pr.get("generated_unique_code") or pr.get("generated_barcode") or "").strip()
                    pr_loc = pr.get("pdf_location", "") or ""
                    if not bc:
                        continue
                    peer_cur.execute(
                        f"SELECT Id FROM `{scripts_tbl}` WHERE GeneratedBarcode = %s AND CleanPdfUrl = %s LIMIT 1",
                        (bc, pr_loc),
                    )
                    if not peer_cur.fetchone():
                        pr_inbuilt = pr.get("inbuilt_unique_code") if "inbuilt_unique_code" in pr else pr.get("inbuilt_barcode")
                        self._insert_script_row(
                            peer_cur,
                            scripts_tbl,
                            inbuilt_barcode=pr_inbuilt,
                            generated_barcode=bc,
                            project_paper_id=pr.get("projectpaperid") or pr.get("paper_id") or 1,
                            project_id=pr.get("project_id", 1),
                            clean_pdf_url=pr_loc,
                            raw_status=pr.get("status"),
                            created_at=pr.get("created_at") or datetime.datetime.now(),
                            local_record_id=pr.get("id"),
                        )
        except Exception as ex_pr_mig:
            logger.debug(f"Peer legacy pdf_records migration note: {ex_pr_mig}")

        # -------------------------------------------------------------
        # 3. Push local unsynced pdf_records strictly as NEW entries into peer Scripts table
        #    (even if GeneratedBarcode already exists in peer Scripts — never overwrite existing rows)
        # -------------------------------------------------------------
        loc_cur.execute("SELECT * FROM pdf_records")
        all_local = loc_cur.fetchall()
        # Strictly ignore records where sync_status is 1: when sync_status is 1 don't update or push
        unsynced_local = [
            r for r in all_local
            if int(r.get("sync_status") or 0) != 1
        ]

        for r in unsynced_local:
            gen_bc = (r.get("generated_unique_code") or r.get("generated_barcode") or "").strip()
            if not gen_bc:
                continue

            rec_pushed = False
            new_script_id = 0

            # Push strictly as a new INSERT into Scripts table in peer database (e.g. osm)
            try:
                r_inbuilt = r.get("inbuilt_unique_code") if "inbuilt_unique_code" in r else r.get("inbuilt_barcode")
                new_script_id = self._insert_script_row(
                    peer_cur,
                    scripts_tbl,
                    inbuilt_barcode=r_inbuilt,
                    generated_barcode=gen_bc,
                    project_paper_id=r.get("projectpaperid") or r.get("paper_id") or 1,
                    project_id=r.get("project_id", 1),
                    clean_pdf_url=r.get("pdf_location", ""),
                    raw_status=r.get("status"),
                    created_at=r.get("created_at") or datetime.datetime.now(),
                    local_record_id=r.get("id"),
                )
                rec_pushed = True
            except Exception as ex_sc:
                logger.warning(f"Push to server scripts error for barcode '{gen_bc}': {ex_sc}")

            if rec_pushed:
                loc_cur.execute(
                    "UPDATE pdf_records SET sync_status = 1, synced_at = NOW(), sync_error = NULL WHERE id = %s",
                    (r["id"],),
                )
                pushed += 1

        return pulled, pushed

    def _query_peer_table_counts(self, peer_cur) -> Dict[str, int]:
        tables = [
            "template_configuration", "subjects", "papers", "barcode_configuration",
            "projects", "project_configuration", "roles", "users", "pdf_records",
            "ScanningMachines"
        ]
        counts = {}
        for tbl in tables:
            try:
                if tbl == "pdf_records":
                    # Check peer scripts table (counterpart for local pdf_records on server osm DB)
                    scripts_tbl = self._resolve_server_scripts_table(peer_cur)
                    cnt_sc = 0
                    try:
                        peer_cur.execute(f"SELECT COUNT(*) FROM `{scripts_tbl}`")
                        r_sc = peer_cur.fetchone()
                        cnt_sc = int(list(r_sc.values())[0]) if r_sc else 0
                    except Exception:
                        pass
                    counts[tbl] = cnt_sc
                else:
                    peer_cur.execute(f"SELECT COUNT(*) FROM `{tbl}`")
                    row = peer_cur.fetchone()
                    counts[tbl] = int(list(row.values())[0]) if row else 0
            except Exception:
                counts[tbl] = 0
        return counts

    # =========================================================================
    # AUTOMATIC BACKGROUND DUPLEX SYNC DAEMON
    # =========================================================================
    def start_auto_sync(self):
        """Starts automatic background duplex synchronization thread."""
        cfg = get_db_config()
        if not cfg.get("auto_sync_enabled", True):
            logger.info("Auto-sync is disabled in configuration.")
            return

        if self._auto_sync_running and self._auto_sync_thread and self._auto_sync_thread.is_alive():
            return

        self._auto_sync_stop_event.clear()
        self._auto_sync_running = True

        def _loop():
            logger.info("Automatic duplex synchronization daemon started.")
            # Initial sync after a short delay on startup (4 seconds)
            time.sleep(4)
            while not self._auto_sync_stop_event.is_set():
                try:
                    res = self.sync_all()
                    if res.total_changes > 0:
                        logger.info(f"Auto-sync completed with changes: {res.message}")
                except Exception as ex:
                    logger.debug(f"Auto-sync error in background loop: {ex}")

                # Sleep until next interval (checking stop event every 1s)
                interval = int(get_db_config().get("auto_sync_interval_seconds", 60))
                for _ in range(max(interval, 10)):
                    if self._auto_sync_stop_event.is_set():
                        break
                    time.sleep(1)

            self._auto_sync_running = False
            logger.info("Automatic duplex synchronization daemon stopped.")

        self._auto_sync_thread = threading.Thread(target=_loop, daemon=True, name="OSM_AutoDuplexSync")
        self._auto_sync_thread.start()

    def stop_auto_sync(self):
        """Stops automatic background duplex synchronization thread safely, joining worker."""
        self._auto_sync_stop_event.set()
        if self._auto_sync_thread and self._auto_sync_thread.is_alive() and threading.current_thread() != self._auto_sync_thread:
            try:
                self._auto_sync_thread.join(timeout=3.0)
            except Exception:
                pass
        self._auto_sync_running = False

    @property
    def is_auto_sync_active(self) -> bool:
        return self._auto_sync_running and not self._auto_sync_stop_event.is_set()

    def trigger_async_sync(
        self,
        on_progress: Optional[Callable[[str, int, int], None]] = None,
        on_complete: Optional[Callable[[SyncResult], None]] = None
    ) -> threading.Thread:
        """Runs duplex synchronization in a background thread with single-worker bounded guard."""
        with self._worker_lock:
            if self._async_worker_thread and self._async_worker_thread.is_alive():
                logger.debug("Duplex sync background worker is already active; returning existing worker.")
                return self._async_worker_thread

            def _worker():
                try:
                    result = self.sync_all(on_progress=on_progress)
                    if on_complete:
                        try:
                            on_complete(result)
                        except Exception as ex:
                            logger.warning(f"Error in on_complete callback: {ex}")
                except Exception as ex:
                    logger.error(f"Duplex sync background thread encountered unexpected error: {ex}")

            thread = threading.Thread(target=_worker, daemon=True, name="OSM_DBSyncWorker")
            self._async_worker_thread = thread
            thread.start()
            return thread

    def get_sync_status(self) -> Dict[str, Any]:
        """Returns comprehensive status of current database and peer connection."""
        online, msg = self.is_mysql_available()
        peer_online, peer_msg = self.is_peer_available()
        counts = self._ensure_db_handle().get_table_counts() if (online and self.db is not None) else {}
        cfg = self._get_effective_config()

        return {
            "mysql_online": online,
            "mysql_host": self.mysql_config.get("host", ""),
            "mysql_port": self.mysql_config.get("port", 3306),
            "mysql_database": self.mysql_config.get("database", ""),
            "mysql_user": self.mysql_config.get("user", ""),
            "peer_online": peer_online,
            "peer_database": self.peer_database_name,
            "peer_host": cfg.get("sync_target_host") or self.mysql_config.get("host", ""),
            "peer_message": peer_msg,
            "auto_sync_enabled": cfg.get("auto_sync_enabled", True),
            "auto_sync_running": self.is_auto_sync_active,
            "auto_sync_interval": cfg.get("auto_sync_interval_seconds", 60),
            "status_message": msg,
            "table_counts": counts,
            "total_records": sum(counts.values()),
            "last_synced_at": self._last_result.timestamp if self._last_result else (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S") if online else "Offline"),
            "last_sync": "Duplex Synchronization Active",
            "last_result": self._last_result
        }

    def _resolve_server_scripts_table(self, server_cur) -> str:
        """Determines if the table is 'scripts' or 'Scripts' on the server DB."""
        try:
            server_cur.execute("SHOW TABLES LIKE 'Scripts'")
            if server_cur.fetchone():
                return "Scripts"
            server_cur.execute("SHOW TABLES LIKE 'scripts'")
            if server_cur.fetchone():
                return "scripts"
        except Exception:
            pass
        return "scripts"

    def _ensure_local_sync_columns(self, cur, conn):
        """Ensures sync_status, synced_at, sync_error columns exist in local pdf_records."""
        try:
            cur.execute("SHOW COLUMNS FROM pdf_records LIKE 'sync_status'")
            if not cur.fetchone():
                cur.execute("ALTER TABLE pdf_records ADD COLUMN sync_status INT DEFAULT 0")
            cur.execute("SHOW COLUMNS FROM pdf_records LIKE 'synced_at'")
            if not cur.fetchone():
                cur.execute("ALTER TABLE pdf_records ADD COLUMN synced_at DATETIME DEFAULT NULL")
            cur.execute("SHOW COLUMNS FROM pdf_records LIKE 'sync_error'")
            if not cur.fetchone():
                cur.execute("ALTER TABLE pdf_records ADD COLUMN sync_error TEXT DEFAULT NULL")
            conn.commit()
        except Exception as ex:
            logger.debug(f"Local sync columns check note: {ex}")


def get_sync_service() -> DatabaseSyncService:
    return DatabaseSyncService.get_instance()
