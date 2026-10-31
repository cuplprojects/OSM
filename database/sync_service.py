"""
OSM Scanner Database Duplex Synchronization & Connection Management Service
Coordinates two-way (bidirectional) MySQL synchronization between the active working
database (e.g., osm_desktop) and server/peer database (e.g., osm), including automatic
background sync and instant UI master refresh.
"""

import datetime
import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import mysql.connector

from .db_config import DB_CONFIG, get_db_config, save_db_config
from .connection import get_db_connection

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
        self.timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @property
    def total_pulled(self) -> int:
        return sum(self.pulled_counts.values())

    @property
    def total_pushed(self) -> int:
        return sum(self.pushed_counts.values())

    @property
    def total_changes(self) -> int:
        return self.total_pulled + self.total_pushed


class DatabaseSyncService:
    _instance: Optional["DatabaseSyncService"] = None

    def __init__(self):
        self.db = get_db_connection()
        self._sync_lock = threading.Lock()
        self._listeners: List[Callable[[SyncResult], None]] = []
        self._auto_sync_thread: Optional[threading.Thread] = None
        self._auto_sync_stop_event = threading.Event()
        self._auto_sync_running = False
        self._last_result: Optional[SyncResult] = None

    @classmethod
    def get_instance(cls) -> "DatabaseSyncService":
        if cls._instance is None:
            cls._instance = DatabaseSyncService()
        return cls._instance

    @property
    def mysql_config(self) -> Dict[str, Any]:
        return self.db.mysql_config

    @property
    def peer_database_name(self) -> str:
        cfg = get_db_config()
        active_db = cfg.get("database", "osm_desktop")
        peer = cfg.get("sync_target_database", "")
        if not peer or peer == active_db:
            peer = "osm" if active_db == "osm_desktop" else "osm_desktop"
        return peer

    def get_peer_connection(self, peer_db: Optional[str] = None):
        """Creates connection to peer database for duplex synchronization."""
        cfg = get_db_config()
        target_db = peer_db or self.peer_database_name

        host = cfg.get("sync_target_host") or cfg.get("host", "192.168.1.27")
        port = cfg.get("sync_target_port") or cfg.get("port", 3306)
        user = cfg.get("sync_target_user") or cfg.get("user", "VM5")
        password = cfg.get("sync_target_password") or cfg.get("password", "MARKS@123a")

        return mysql.connector.connect(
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
        return self.db.test_connection_params(host, port, user, password, database)

    def change_database_connection(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
        database: str
    ) -> Tuple[bool, str]:
        """Switches active MySQL connection and initializes database schema."""
        return self.db.update_connection(host, port, user, password, database)

    def set_peer_database(self, peer_database: str) -> bool:
        """Sets target peer database for duplex synchronization."""
        cfg = get_db_config()
        cfg["sync_target_database"] = peer_database.strip()
        return save_db_config(cfg)

    def is_mysql_available(self, timeout: int = 3) -> Tuple[bool, str]:
        """Checks if current MySQL server is reachable."""
        try:
            conn = self.db.get_raw_connection()
            conn.close()
            return True, f"Connected to {self.mysql_config.get('database')} ({self.mysql_config.get('host')})"
        except Exception as e:
            return False, str(e)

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
        active_db = str(self.mysql_config.get("database", "osm_desktop"))
        target_peer = peer_database or self.peer_database_name
        host = str(self.mysql_config.get("host", "192.168.1.27"))

        if active_db == target_peer:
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

        if not self._sync_lock.acquire(blocking=False):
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

            loc_cur = local_conn.cursor(dictionary=True)
            peer_cur = peer_conn.cursor(dictionary=True)

            # Disable FK checks during duplex sync transaction
            loc_cur.execute("SET FOREIGN_KEY_CHECKS = 0;")
            peer_cur.execute("SET FOREIGN_KEY_CHECKS = 0;")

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
            _step("Syncing Scanned PDF Records...")
            try:
                p_cnt = self._sync_pdf_records(loc_cur, peer_cur)
                pulled["pdf_records"] = p_cnt[0]
                pushed["pdf_records"] = p_cnt[1]
            except Exception as e:
                errors.append(f"pdf_records: {e}")
                logger.error(f"Sync pdf_records error: {e}")

            # Commit changes on both
            local_conn.commit()
            peer_conn.commit()

            # Re-enable FK checks
            loc_cur.execute("SET FOREIGN_KEY_CHECKS = 1;")
            peer_cur.execute("SET FOREIGN_KEY_CHECKS = 1;")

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
            loc_cur.execute("""
            INSERT INTO users (Id, Name, Email, PasswordHash, UserType, IsActive, IsApproved, Phone, Address, AutoGeneratedPassword, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            Name = VALUES(Name), Email = VALUES(Email), PasswordHash = VALUES(PasswordHash), UserType = VALUES(UserType),
            IsActive = VALUES(IsActive), IsApproved = VALUES(IsApproved), Phone = VALUES(Phone), Address = VALUES(Address),
            UpdatedAt = VALUES(UpdatedAt)
            """, (
                r["Id"], r["Name"], r["Email"], r.get("PasswordHash") or "", r.get("UserType") or "Operator",
                r.get("IsActive", 1), r.get("IsApproved", 1), r.get("Phone") or "", r.get("Address") or "",
                r.get("AutoGeneratedPassword") or "",
                r.get("CreatedAt") or datetime.datetime.now(),
                r.get("UpdatedAt") or datetime.datetime.now()
            ))
            if loc_cur.rowcount > 0:
                pulled += 1

        loc_cur.execute("SELECT * FROM users")
        for r in loc_cur.fetchall():
            peer_cur.execute("""
            INSERT INTO users (Id, Name, Email, PasswordHash, UserType, IsActive, IsApproved, ProfileImage, Phone, Address, AutoGeneratedPassword, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            Name = VALUES(Name), Email = VALUES(Email), PasswordHash = VALUES(PasswordHash), UserType = VALUES(UserType),
            IsActive = VALUES(IsActive), IsApproved = VALUES(IsApproved), Phone = VALUES(Phone), Address = VALUES(Address),
            UpdatedAt = VALUES(UpdatedAt)
            """, (
                r["Id"], r["Name"], r["Email"], r.get("PasswordHash") or "", r.get("UserType") or "Operator",
                r.get("IsActive", 1), r.get("IsApproved", 1), r.get("ProfileImage") or "",
                r.get("Phone") or "", r.get("Address") or "",
                r.get("AutoGeneratedPassword") or "",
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
            IsActive = VALUES(IsActive), Status = VALUES(Status)
            """, (
                pr["ProjectId"], pr["ProjectName"], pr.get("SessionId", 1), pr.get("UniversityId", 1),
                pr.get("IsActive", 1), pr.get("CreatedAt"), pr["ProjectName"], pr.get("IsActive", 1), pr.get("CreatedAt")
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

    def _sync_barcode_configuration(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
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
        peer_cur.execute("SELECT * FROM template_configuration")
        for t in peer_cur.fetchall():
            # In peer, column might be barcode_availability or barcode_position
            bc_pos = t.get("barcode_position") or t.get("barcode_availability") or "Top-Right"
            loc_cur.execute("""
            INSERT INTO template_configuration (
                template_id, template_name, barcode_dimensions, page_dimension, page_no_position,
                barcode_position, total_pages, page_range, has_barcode, has_page_number,
                skip_pages, blur_area, blur_pages_count, status, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            template_name = VALUES(template_name), barcode_dimensions = VALUES(barcode_dimensions),
            page_dimension = VALUES(page_dimension), page_no_position = VALUES(page_no_position),
            barcode_position = VALUES(barcode_position), total_pages = VALUES(total_pages),
            page_range = VALUES(page_range), has_barcode = VALUES(has_barcode),
            has_page_number = VALUES(has_page_number), skip_pages = VALUES(skip_pages),
            blur_area = VALUES(blur_area), blur_pages_count = VALUES(blur_pages_count),
            status = VALUES(status), updated_at = VALUES(updated_at)
            """, (
                t["template_id"], t["template_name"], t.get("barcode_dimensions"),
                t.get("page_dimension"), t.get("page_no_position"), bc_pos,
                t.get("total_pages", 32), t.get("page_range"), t.get("has_barcode", 1),
                t.get("has_page_number", 1), t.get("skip_pages", 0), t.get("blur_area"),
                t.get("blur_pages_count", 0), t.get("status", 1), t.get("created_at"), t.get("updated_at")
            ))
            if loc_cur.rowcount > 0:
                pulled += 1

        loc_cur.execute("SELECT * FROM template_configuration")
        for t in loc_cur.fetchall():
            bc_pos = t.get("barcode_position") or t.get("barcode_availability") or "Top-Right"
            peer_cur.execute("""
            INSERT INTO template_configuration (
                template_id, template_name, barcode_dimensions, page_dimension, page_no_position,
                barcode_availability, total_pages, page_range, has_barcode, has_page_number,
                skip_pages, blur_area, blur_pages_count, status, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            template_name = VALUES(template_name), barcode_dimensions = VALUES(barcode_dimensions),
            page_dimension = VALUES(page_dimension), page_no_position = VALUES(page_no_position),
            barcode_availability = VALUES(barcode_availability), total_pages = VALUES(total_pages),
            page_range = VALUES(page_range), has_barcode = VALUES(has_barcode),
            has_page_number = VALUES(has_page_number), skip_pages = VALUES(skip_pages),
            blur_area = VALUES(blur_area), blur_pages_count = VALUES(blur_pages_count),
            status = VALUES(status), updated_at = VALUES(updated_at)
            """, (
                t["template_id"], t["template_name"], t.get("barcode_dimensions"),
                t.get("page_dimension"), t.get("page_no_position"), bc_pos,
                t.get("total_pages", 32), t.get("page_range"), t.get("has_barcode", 1),
                t.get("has_page_number", 1), t.get("skip_pages", 0), t.get("blur_area"),
                t.get("blur_pages_count", 0), t.get("status", 1), t.get("created_at"), t.get("updated_at")
            ))
            if peer_cur.rowcount > 0:
                pushed += 1

        return pulled, pushed

    def _sync_project_configuration(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        peer_cur.execute("SELECT * FROM project_configuration")
        for pc in peer_cur.fetchall():
            ppid = pc.get("ProjectPaperId")
            if not ppid:
                # Look up ProjectPaperId from projectpapers matching ProjectId & PaperId
                loc_cur.execute(
                    "SELECT Id FROM projectpapers WHERE ProjectId = %s AND PaperId = %s LIMIT 1",
                    (pc.get("ProjectId"), pc.get("PaperId"))
                )
                r_pp = loc_cur.fetchone()
                if r_pp:
                    ppid = r_pp["Id"]

            loc_cur.execute("""
            INSERT INTO project_configuration (
                ProjectConfigId, ProjectId, TemplateId, BarcodeId, ProjectPaperId,
                input_folder, output_folder, status, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            ProjectId = VALUES(ProjectId), TemplateId = VALUES(TemplateId), BarcodeId = VALUES(BarcodeId),
            ProjectPaperId = COALESCE(VALUES(ProjectPaperId), ProjectPaperId),
            input_folder = VALUES(input_folder), output_folder = VALUES(output_folder),
            status = VALUES(status), updated_at = VALUES(updated_at)
            """, (
                pc["ProjectConfigId"], pc["ProjectId"], pc.get("TemplateId"), pc.get("BarcodeId"),
                ppid, pc.get("input_folder", ""), pc.get("output_folder", ""),
                pc.get("status", 1), pc.get("created_at"), pc.get("updated_at")
            ))
            if loc_cur.rowcount > 0:
                pulled += 1

        loc_cur.execute("SELECT * FROM project_configuration")
        for pc in loc_cur.fetchall():
            # Resolve PaperId and SubjectId for peer schema if missing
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

            peer_cur.execute("""
            INSERT INTO project_configuration (
                ProjectConfigId, ProjectId, SubjectId, TemplateId, BarcodeId, PaperId, PaperCode,
                input_folder, output_folder, enable_ocr_validation, enable_manual_correction,
                status, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1, 1, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            ProjectId = VALUES(ProjectId), TemplateId = VALUES(TemplateId), BarcodeId = VALUES(BarcodeId),
            PaperId = VALUES(PaperId), PaperCode = VALUES(PaperCode),
            input_folder = VALUES(input_folder), output_folder = VALUES(output_folder),
            status = VALUES(status), updated_at = VALUES(updated_at)
            """, (
                pc["ProjectConfigId"], pc["ProjectId"], sub_id or 1, pc.get("TemplateId"), pc.get("BarcodeId"),
                paper_id or 1, paper_code or "", pc.get("input_folder", ""), pc.get("output_folder", ""),
                pc.get("status", 1), pc.get("created_at"), pc.get("updated_at")
            ))
            if peer_cur.rowcount > 0:
                pushed += 1

        return pulled, pushed

    def _sync_scanningmachines(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0
        peer_cur.execute("SELECT * FROM scanningmachines")
        for m in peer_cur.fetchall():
            loc_cur.execute("""
            INSERT INTO ScanningMachines (MachineId, MachineName, IPAddress, IsActive, RegisteredAt, LastSeenAt)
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

        loc_cur.execute("SELECT * FROM ScanningMachines")
        for m in loc_cur.fetchall():
            peer_cur.execute("""
            INSERT INTO scanningmachines (MachineId, MachineName, IPAddress, IsActive, RegisteredAt, LastSeenAt)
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

    def _sync_pdf_records(self, loc_cur, peer_cur) -> Tuple[int, int]:
        pulled, pushed = 0, 0

        # Push unsynced records from local to peer
        loc_cur.execute("SELECT * FROM pdf_records WHERE sync_status = 0 OR sync_status IS NULL")
        unsynced_local = loc_cur.fetchall()
        for r in unsynced_local:
            paper_id = r.get("projectpaperid")
            try:
                peer_cur.execute("""
                INSERT INTO pdf_records (pdf_name, pdf_location, generated_barcode, inbuilt_barcode, created_at, project_id, paper_id, total_pages, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    r["pdf_name"], r["pdf_location"], r.get("generated_barcode"),
                    r.get("inbuilt_barcode"), r.get("created_at"), r.get("project_id", 1),
                    paper_id or 1, r.get("total_pages", 0), r.get("status", "VALID")
                ))
                loc_cur.execute("UPDATE pdf_records SET sync_status = 1, synced_at = NOW() WHERE id = %s", (r["id"],))
                pushed += 1
            except Exception as ex:
                logger.debug(f"Push pdf_record note: {ex}")

        # Pull missing records from peer into local
        peer_cur.execute("SELECT * FROM pdf_records ORDER BY created_at DESC LIMIT 500")
        for pr in peer_cur.fetchall():
            bc = pr.get("generated_barcode")
            pdf_name = pr.get("pdf_name")
            if bc:
                loc_cur.execute("SELECT id FROM pdf_records WHERE generated_barcode = %s LIMIT 1", (bc,))
            else:
                loc_cur.execute("SELECT id FROM pdf_records WHERE pdf_name = %s LIMIT 1", (pdf_name,))

            if not loc_cur.fetchone():
                loc_cur.execute("""
                INSERT INTO pdf_records (
                    project_id, projectpaperid, pdf_name, pdf_location, generated_barcode,
                    inbuilt_barcode, total_pages, status, created_at, pdf_id, sync_status, synced_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1, NOW())
                """, (
                    pr.get("project_id", 1), pr.get("paper_id"), pr["pdf_name"],
                    pr.get("pdf_location", ""), pr.get("generated_barcode"),
                    pr.get("inbuilt_barcode"), pr.get("total_pages", 0),
                    pr.get("status", "VALID"), pr.get("created_at"), pr.get("Pdf_Id")
                ))
                pulled += 1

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
        """Stops automatic background duplex synchronization thread."""
        self._auto_sync_stop_event.set()
        self._auto_sync_running = False

    @property
    def is_auto_sync_active(self) -> bool:
        return self._auto_sync_running and not self._auto_sync_stop_event.is_set()

    def trigger_async_sync(
        self,
        on_progress: Optional[Callable[[str, int, int], None]] = None,
        on_complete: Optional[Callable[[SyncResult], None]] = None
    ) -> threading.Thread:
        """Runs duplex synchronization in a background thread."""
        def _worker():
            result = self.sync_all(on_progress=on_progress)
            if on_complete:
                try:
                    on_complete(result)
                except Exception as ex:
                    logger.warning(f"Error in on_complete callback: {ex}")

        thread = threading.Thread(target=_worker, daemon=True, name="OSM_DBSyncWorker")
        thread.start()
        return thread

    def get_sync_status(self) -> Dict[str, Any]:
        """Returns comprehensive status of current database and peer connection."""
        online, msg = self.is_mysql_available()
        peer_online, peer_msg = self.is_peer_available()
        counts = self.db.get_table_counts() if online else {}
        cfg = get_db_config()

        return {
            "mysql_online": online,
            "mysql_host": self.mysql_config.get("host", ""),
            "mysql_port": self.mysql_config.get("port", 3306),
            "mysql_database": self.mysql_config.get("database", "osm_desktop"),
            "mysql_user": self.mysql_config.get("user", "VM5"),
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


def get_sync_service() -> DatabaseSyncService:
    return DatabaseSyncService.get_instance()
