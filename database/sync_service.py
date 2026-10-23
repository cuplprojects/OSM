"""
Database Synchronization Service for OSM Scanner
Enables offline-first SQLite primary storage with resilient, bidirectional sync
against remote MySQL (8.0+) database.
"""

import json
import logging
import os
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from .db_config import DB_CONFIG

logger = logging.getLogger("OSM_DB_SYNC")

try:
    import mysql.connector
    from mysql.connector import Error as MySQLError
except ImportError:
    mysql = None
    MySQLError = Exception

try:
    from PyQt6.QtCore import QObject, pyqtSignal, QThread
    HAS_QT = True
except ImportError:
    HAS_QT = False
    QObject = object
    pyqtSignal = None


@dataclass
class SyncResult:
    success: bool = False
    message: str = ""
    pulled_counts: Dict[str, int] = field(default_factory=dict)
    pushed_counts: Dict[str, int] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "message": self.message,
            "pulled": self.pulled_counts,
            "pushed": self.pushed_counts,
            "errors": self.errors,
            "duration": round(self.duration_seconds, 2),
            "timestamp": self.timestamp,
        }


class DatabaseSyncService:
    _instance: Optional["DatabaseSyncService"] = None

    def __init__(self):
        self.sqlite_path = DB_CONFIG.get(
            "sqlite_path",
            os.path.join(os.path.expanduser("~"), ".osm_scanner", "osm_scanner.db")
        )
        self.mysql_config = {
            "host": DB_CONFIG.get("host", "192.168.1.27"),
            "port": int(DB_CONFIG.get("port", 3306)),
            "user": DB_CONFIG.get("user", "VM5"),
            "password": DB_CONFIG.get("password", "MARKS@123a"),
            "database": DB_CONFIG.get("database", "osm"),
            "connection_timeout": 4,
        }
        self.is_syncing = False
        self._ensure_sqlite_tables_migrated()

    @classmethod
    def get_instance(cls) -> "DatabaseSyncService":
        if cls._instance is None:
            cls._instance = DatabaseSyncService()
        return cls._instance

    # -------------------------------------------------------------
    # Connections & Health
    # -------------------------------------------------------------
    def get_sqlite_connection(self) -> sqlite3.Connection:
        os.makedirs(os.path.dirname(os.path.abspath(self.sqlite_path)), exist_ok=True)
        conn = sqlite3.connect(self.sqlite_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    def get_mysql_connection(self, timeout: int = 4):
        if mysql is None:
            raise RuntimeError("mysql-connector-python is not installed in the python environment.")
        cfg = dict(self.mysql_config)
        cfg["connection_timeout"] = timeout
        return mysql.connector.connect(**cfg)

    def is_mysql_available(self, timeout: int = 6) -> Tuple[bool, str]:
        if mysql is None:
            return False, "mysql-connector not installed"
        try:
            conn = self.get_mysql_connection(timeout=timeout)
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            cursor.fetchone()
            cursor.close()
            conn.close()
            return True, f"Online ({self.mysql_config['host']}:{self.mysql_config['port']})"
        except Exception as e:
            return False, str(e)

    # -------------------------------------------------------------
    # Schema Migration (Ensure SQLite has sync & parity columns)
    # -------------------------------------------------------------
    def _ensure_sqlite_tables_migrated(self):
        conn = self.get_sqlite_connection()
        cur = conn.cursor()
        try:
            def _add_col_if_missing(table: str, col: str, col_def: str):
                try:
                    cur.execute(f"PRAGMA table_info({table})")
                    cols = [r[1] for r in cur.fetchall()]
                    if col not in cols:
                        cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
                except Exception as ex:
                    logger.debug(f"Migration note for {table}.{col}: {ex}")

            # 1. Sync metadata table
            cur.execute("""
            CREATE TABLE IF NOT EXISTS sync_metadata (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_name TEXT UNIQUE NOT NULL,
                last_synced_at DATETIME,
                last_status TEXT,
                records_pulled INTEGER DEFAULT 0,
                records_pushed INTEGER DEFAULT 0,
                notes TEXT
            );
            """)

            # 2. Add sync & timestamp columns across all entities
            _add_col_if_missing("template_configuration", "updated_at", "DATETIME")
            _add_col_if_missing("template_configuration", "blur_area", "TEXT DEFAULT 'FULL'")
            _add_col_if_missing("template_configuration", "blur_pages_count", "INTEGER DEFAULT 1")
            _add_col_if_missing("template_configuration", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("template_configuration", "synced_at", "DATETIME")

            _add_col_if_missing("subjects", "updated_at", "DATETIME")
            _add_col_if_missing("subjects", "UniversityId", "INTEGER DEFAULT 0")
            _add_col_if_missing("subjects", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("subjects", "synced_at", "DATETIME")

            _add_col_if_missing("paper_codes", "updated_at", "DATETIME")
            _add_col_if_missing("paper_codes", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("paper_codes", "synced_at", "DATETIME")

            # SQLite 'papers' table parity
            cur.execute("""
            CREATE TABLE IF NOT EXISTS papers (
                PaperId INTEGER PRIMARY KEY AUTOINCREMENT,
                PaperCode TEXT NOT NULL,
                PaperName TEXT NOT NULL,
                PaperNumber INTEGER DEFAULT 1,
                MaxMarks REAL DEFAULT 100.0,
                TotalQuestions INTEGER DEFAULT 20,
                Description TEXT,
                IsActive INTEGER DEFAULT 1,
                UniversityId INTEGER,
                CreatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                UpdatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                sync_status INTEGER DEFAULT 1,
                synced_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            """)
            _add_col_if_missing("papers", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("papers", "synced_at", "DATETIME")

            _add_col_if_missing("barcode_configurations", "Position", "TEXT DEFAULT 'TOP_RIGHT'")
            _add_col_if_missing("barcode_configurations", "CustomFormat", "TEXT DEFAULT '{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}'")
            _add_col_if_missing("barcode_configurations", "updated_at", "DATETIME")
            _add_col_if_missing("barcode_configurations", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("barcode_configurations", "synced_at", "DATETIME")

            cur.execute("""
            CREATE TABLE IF NOT EXISTS barcode_configuration (
                BarcodeId INTEGER PRIMARY KEY AUTOINCREMENT,
                Barcode TEXT NOT NULL,
                prefix TEXT DEFAULT 'EXAM',
                suffix TEXT DEFAULT '001',
                subject_code TEXT,
                Status INTEGER DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                sync_status INTEGER DEFAULT 1,
                synced_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            """)

            _add_col_if_missing("projects", "IsActive", "INTEGER DEFAULT 1")
            _add_col_if_missing("projects", "SessionId", "INTEGER DEFAULT 1")
            _add_col_if_missing("projects", "UniversityId", "INTEGER DEFAULT 1")
            _add_col_if_missing("projects", "updated_at", "DATETIME")
            _add_col_if_missing("projects", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("projects", "synced_at", "DATETIME")

            _add_col_if_missing("project_configuration", "PaperId", "INTEGER")
            _add_col_if_missing("project_configuration", "PaperCode", "TEXT")
            _add_col_if_missing("project_configuration", "updated_at", "DATETIME")
            _add_col_if_missing("project_configuration", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("project_configuration", "synced_at", "DATETIME")

            _add_col_if_missing("roles", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("roles", "synced_at", "DATETIME")

            _add_col_if_missing("users", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("users", "synced_at", "DATETIME")

            cur.execute("""
            CREATE TABLE IF NOT EXISTS projectpapers (
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                ProjectId INTEGER NOT NULL,
                PaperId INTEGER NOT NULL,
                CatchNo TEXT DEFAULT '',
                QuestionPaperPdfUrl TEXT DEFAULT NULL,
                IsActive INTEGER DEFAULT 1,
                CreatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                UpdatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                sync_status INTEGER DEFAULT 1,
                synced_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            """)
            _add_col_if_missing("projectpapers", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("projectpapers", "synced_at", "DATETIME")

            _add_col_if_missing("pdf_records", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("pdf_records", "synced_at", "DATETIME")

            cur.execute("""
            CREATE TABLE IF NOT EXISTS Scripts (
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                InBuiltBarcode TEXT DEFAULT NULL,
                GeneratedBarcode TEXT NOT NULL,
                ProjectPaperId INTEGER NOT NULL DEFAULT 1,
                CleanPdfUrl TEXT NOT NULL,
                Status TEXT DEFAULT 'pending',
                IsReEvaluationRequested INTEGER DEFAULT 0,
                RollNumber TEXT DEFAULT NULL,
                TotalMarks REAL DEFAULT 0.0,
                Percentage REAL DEFAULT 0.0,
                Remarks TEXT DEFAULT NULL,
                SubmittedAt DATETIME DEFAULT NULL,
                CreatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                UpdatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                sync_status INTEGER DEFAULT 1,
                synced_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            """)
            _add_col_if_missing("Scripts", "sync_status", "INTEGER DEFAULT 1")
            _add_col_if_missing("Scripts", "synced_at", "DATETIME")

            conn.commit()
        except Exception as e:
            logger.error(f"Error checking SQLite tables migration: {e}")
        finally:
            cur.close()
            conn.close()

    # -------------------------------------------------------------
    # Get Sync Status Metrics
    # -------------------------------------------------------------
    def get_sync_status(self) -> Dict[str, Any]:
        online, msg = self.is_mysql_available()
        unsynced_counts = {}
        total_unsynced = 0
        last_sync_time = "Never"

        try:
            conn = self.get_sqlite_connection()
            cur = conn.cursor()

            # Check unsynced records across key entities
            check_tables = [
                ("pdf_records", "id"),
                ("Scripts", "Id"),
                ("template_configuration", "template_id"),
                ("subjects", "SubjectId"),
                ("paper_codes", "PaperId"),
                ("projectpapers", "Id"),
                ("projects", "ProjectId"),
                ("project_configuration", "ProjectConfigId"),
                ("users", "Id"),
                ("roles", "RoleId"),
            ]
            for tbl, pkey in check_tables:
                try:
                    cur.execute(f"SELECT COUNT(*) FROM {tbl} WHERE sync_status = 0")
                    cnt = cur.fetchone()[0]
                    if cnt > 0:
                        unsynced_counts[tbl] = cnt
                        total_unsynced += cnt
                except Exception:
                    pass

            # Last sync timestamp from metadata
            try:
                cur.execute("SELECT MAX(last_synced_at) FROM sync_metadata WHERE last_status = 'SUCCESS'")
                row = cur.fetchone()
                if row and row[0]:
                    last_sync_time = str(row[0])
            except Exception:
                pass

            cur.close()
            conn.close()
        except Exception as ex:
            logger.warning(f"Error checking sync status metrics: {ex}")

        return {
            "mysql_online": online,
            "mysql_message": msg,
            "mysql_host": self.mysql_config["host"],
            "mysql_port": self.mysql_config["port"],
            "mysql_database": self.mysql_config["database"],
            "sqlite_path": self.sqlite_path,
            "total_unsynced": total_unsynced,
            "unsynced_breakdown": unsynced_counts,
            "last_synced_at": last_sync_time,
            "is_syncing": self.is_syncing,
        }

    # -------------------------------------------------------------
    # Pull: MySQL ➔ SQLite
    # -------------------------------------------------------------
    def pull_from_mysql(self, progress_callback: Optional[Callable[[str, int, int], None]] = None) -> SyncResult:
        start_t = time.time()
        result = SyncResult()

        if mysql is None:
            result.message = "MySQL driver not installed"
            result.errors.append(result.message)
            return result

        try:
            my_conn = self.get_mysql_connection(timeout=5)
            my_cur = my_conn.cursor(dictionary=True)
        except Exception as e:
            result.message = f"Cannot connect to MySQL database at {self.mysql_config['host']}: {e}"
            result.errors.append(str(e))
            result.duration_seconds = time.time() - start_t
            return result

        sq_conn = self.get_sqlite_connection()
        sq_cur = sq_conn.cursor()

        steps = [
            ("templates", self._pull_templates),
            ("subjects", self._pull_subjects),
            ("papers", self._pull_papers),
            ("projectpapers", self._pull_projectpapers),
            ("barcodes", self._pull_barcodes),
            ("projects", self._pull_projects),
            ("project_config", self._pull_project_config),
            ("roles", self._pull_roles),
            ("users", self._pull_users),
            ("pdf_records", self._pull_pdf_records),
            ("scripts", self._pull_scripts),
        ]

        total_steps = len(steps)
        for i, (name, fn) in enumerate(steps, start=1):
            if progress_callback:
                progress_callback(f"Pulling {name} from MySQL...", i, total_steps)
            try:
                cnt = fn(my_cur, sq_cur)
                result.pulled_counts[name] = cnt
                self._update_metadata(sq_cur, name, pulled=cnt, status="SUCCESS")
                sq_conn.commit()
            except Exception as ex:
                err_str = f"Error pulling {name}: {ex}"
                logger.error(err_str)
                result.errors.append(err_str)
                self._update_metadata(sq_cur, name, status="ERROR", notes=str(ex))
                sq_conn.rollback()

        my_cur.close()
        my_conn.close()
        sq_cur.close()
        sq_conn.close()

        result.duration_seconds = time.time() - start_t
        result.success = len(result.errors) == 0
        total_p = sum(result.pulled_counts.values())
        result.message = f"Successfully pulled {total_p} records from MySQL across {len(result.pulled_counts)} tables in {round(result.duration_seconds, 2)}s." if result.success else f"Pulled {total_p} records with {len(result.errors)} errors."
        return result

    # -------------------------------------------------------------
    # Push: SQLite ➔ MySQL
    # -------------------------------------------------------------
    def push_to_mysql(self, progress_callback: Optional[Callable[[str, int, int], None]] = None) -> SyncResult:
        start_t = time.time()
        result = SyncResult()

        if mysql is None:
            result.message = "MySQL driver not installed"
            result.errors.append(result.message)
            return result

        try:
            my_conn = self.get_mysql_connection(timeout=5)
            my_cur = my_conn.cursor()
        except Exception as e:
            result.message = f"Cannot connect to MySQL database at {self.mysql_config['host']}: {e}"
            result.errors.append(str(e))
            result.duration_seconds = time.time() - start_t
            return result

        sq_conn = self.get_sqlite_connection()
        sq_cur = sq_conn.cursor()

        steps = [
            ("templates", self._push_templates),
            ("subjects", self._push_subjects),
            ("papers", self._push_papers),
            ("projectpapers", self._push_projectpapers),
            ("barcodes", self._push_barcodes),
            ("projects", self._push_projects),
            ("project_config", self._push_project_config),
            ("roles", self._push_roles),
            ("users", self._push_users),
            ("pdf_records", self._push_pdf_records),
            ("scripts", self._push_scripts),
        ]

        total_steps = len(steps)
        for i, (name, fn) in enumerate(steps, start=1):
            if progress_callback:
                progress_callback(f"Pushing unsynced {name} to MySQL...", i, total_steps)
            try:
                cnt = fn(sq_cur, my_cur, my_conn)
                result.pushed_counts[name] = cnt
                self._update_metadata(sq_cur, name, pushed=cnt, status="SUCCESS")
                sq_conn.commit()
                my_conn.commit()
            except Exception as ex:
                err_str = f"Error pushing {name}: {ex}"
                logger.error(err_str)
                result.errors.append(err_str)
                self._update_metadata(sq_cur, name, status="ERROR", notes=str(ex))
                sq_conn.rollback()
                my_conn.rollback()

        my_cur.close()
        my_conn.close()
        sq_cur.close()
        sq_conn.close()

        result.duration_seconds = time.time() - start_t
        result.success = len(result.errors) == 0
        total_p = sum(result.pushed_counts.values())
        result.message = f"Successfully pushed {total_p} local changes to MySQL in {round(result.duration_seconds, 2)}s." if result.success else f"Pushed {total_p} records with {len(result.errors)} errors."
        return result

    # -------------------------------------------------------------
    # Full Bidirectional Sync
    # -------------------------------------------------------------
    def sync_all(self, progress_callback: Optional[Callable[[str, int, int], None]] = None) -> SyncResult:
        if self.is_syncing:
            # Wait briefly if a background sync is currently finishing
            wait_start = time.time()
            while self.is_syncing and (time.time() - wait_start < 8.0):
                time.sleep(0.1)
            if self.is_syncing:
                return SyncResult(success=False, message="Sync is already in progress.")

        self.is_syncing = True
        start_t = time.time()
        combined = SyncResult()

        try:
            # 1. First push local pending records so local progress is safe in MySQL
            if progress_callback:
                progress_callback("Checking connectivity...", 0, 20)
            push_res = self.push_to_mysql(progress_callback=progress_callback)
            combined.pushed_counts = push_res.pushed_counts
            combined.errors.extend(push_res.errors)

            # 2. Pull remote updates from MySQL into SQLite
            pull_res = self.pull_from_mysql(progress_callback=progress_callback)
            combined.pulled_counts = pull_res.pulled_counts
            combined.errors.extend(pull_res.errors)

            combined.duration_seconds = time.time() - start_t
            combined.success = len(combined.errors) == 0

            pushed_sum = sum(combined.pushed_counts.values())
            pulled_sum = sum(combined.pulled_counts.values())
            if combined.success:
                combined.message = f"Database Sync Complete: {pulled_sum} pulled, {pushed_sum} pushed in {round(combined.duration_seconds, 2)}s."
            else:
                combined.message = f"Sync finished with warnings: {pulled_sum} pulled, {pushed_sum} pushed, {len(combined.errors)} issues."
            return combined
        finally:
            self.is_syncing = False

    # -------------------------------------------------------------
    # Helper: Metadata Logging
    # -------------------------------------------------------------
    def _update_metadata(self, sq_cur, table_name: str, pulled: int = 0, pushed: int = 0, status: str = "SUCCESS", notes: str = ""):
        sq_cur.execute("""
        INSERT INTO sync_metadata (table_name, last_synced_at, last_status, records_pulled, records_pushed, notes)
        VALUES (?, CURRENT_TIMESTAMP, ?, ?, ?, ?)
        ON CONFLICT(table_name) DO UPDATE SET
        last_synced_at = CURRENT_TIMESTAMP,
        last_status = excluded.last_status,
        records_pulled = records_pulled + excluded.records_pulled,
        records_pushed = records_pushed + excluded.records_pushed,
        notes = excluded.notes
        """, (table_name, status, pulled, pushed, notes))

    # =============================================================
    # TABLE PULL IMPLEMENTATIONS
    # =============================================================
    def _pull_templates(self, my_cur, sq_cur) -> int:
        my_cur.execute("SELECT * FROM template_configuration")
        rows = my_cur.fetchall()
        for t in rows:
            sq_cur.execute("""
            INSERT INTO template_configuration 
            (template_id, template_name, barcode_dimensions, page_dimension, page_no_position, barcode_availability, total_pages, page_range, has_barcode, has_page_number, skip_pages, blur_area, blur_pages_count, status, created_at, updated_at, sync_status, synced_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(template_id) DO UPDATE SET
            template_name = excluded.template_name,
            barcode_dimensions = excluded.barcode_dimensions,
            page_dimension = excluded.page_dimension,
            page_no_position = excluded.page_no_position,
            barcode_availability = excluded.barcode_availability,
            total_pages = excluded.total_pages,
            page_range = excluded.page_range,
            has_barcode = excluded.has_barcode,
            has_page_number = excluded.has_page_number,
            skip_pages = excluded.skip_pages,
            blur_area = excluded.blur_area,
            blur_pages_count = excluded.blur_pages_count,
            status = excluded.status,
            created_at = excluded.created_at,
            updated_at = excluded.updated_at,
            sync_status = 1,
            synced_at = CURRENT_TIMESTAMP
            """, (
                t["template_id"],
                t["template_name"],
                t.get("barcode_dimensions"),
                t.get("page_dimension", "A4"),
                t.get("page_no_position"),
                t.get("barcode_availability", "Top-Right"),
                t.get("total_pages", 32),
                t.get("page_range", "1-32"),
                1 if t.get("has_barcode") else 0,
                1 if t.get("has_page_number") else 0,
                t.get("skip_pages", 0),
                t.get("blur_area", "FULL"),
                t.get("blur_pages_count", 1),
                1 if t.get("status") else 0,
                str(t["created_at"]) if t.get("created_at") else None,
                str(t["updated_at"]) if t.get("updated_at") else None
            ))
        return len(rows)

    def _pull_subjects(self, my_cur, sq_cur) -> int:
        my_cur.execute("SELECT * FROM subjects")
        rows = my_cur.fetchall()
        for r in rows:
            sq_cur.execute("""
            INSERT INTO subjects (SubjectId, SubName, SubCode, Status, created_at, updated_at, UniversityId, sync_status, synced_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(SubjectId) DO UPDATE SET
            SubName = excluded.SubName,
            SubCode = excluded.SubCode,
            Status = excluded.Status,
            created_at = excluded.created_at,
            updated_at = excluded.updated_at,
            UniversityId = excluded.UniversityId,
            sync_status = 1,
            synced_at = CURRENT_TIMESTAMP
            """, (
                r["SubjectId"],
                r["SubName"],
                r["SubCode"],
                1 if r.get("Status") else 0,
                str(r["created_at"]) if r.get("created_at") else None,
                str(r["updated_at"]) if r.get("updated_at") else None,
                r.get("UniversityId", 0)
            ))
        return len(rows)

    def _pull_papers(self, my_cur, sq_cur) -> int:
        count = 0
        try:
            my_cur.execute("SELECT * FROM papers")
            rows = my_cur.fetchall()
            for r in rows:
                sq_cur.execute("""
                INSERT INTO papers (PaperId, PaperCode, PaperName, PaperNumber, MaxMarks, TotalQuestions, Description, IsActive, UniversityId, CreatedAt, UpdatedAt, sync_status, synced_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
                ON CONFLICT(PaperId) DO UPDATE SET
                PaperCode = excluded.PaperCode,
                PaperName = excluded.PaperName,
                PaperNumber = excluded.PaperNumber,
                MaxMarks = excluded.MaxMarks,
                TotalQuestions = excluded.TotalQuestions,
                Description = excluded.Description,
                IsActive = excluded.IsActive,
                UniversityId = excluded.UniversityId,
                CreatedAt = excluded.CreatedAt,
                UpdatedAt = excluded.UpdatedAt,
                sync_status = 1,
                synced_at = CURRENT_TIMESTAMP
                """, (
                    r["PaperId"], r["PaperCode"], r["PaperName"],
                    r.get("PaperNumber", 1), float(r.get("MaxMarks", 100.0) or 100.0),
                    r.get("TotalQuestions", 20), r.get("Description"),
                    1 if r.get("IsActive") else 0, r.get("UniversityId"),
                    str(r["CreatedAt"]) if r.get("CreatedAt") else None,
                    str(r["UpdatedAt"]) if r.get("UpdatedAt") else None
                ))
                # Also synchronize into paper_codes
                sq_cur.execute("""
                INSERT INTO paper_codes (PaperId, PaperCode, PaperName, Status, created_at, updated_at, sync_status, synced_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
                ON CONFLICT(PaperId) DO UPDATE SET
                PaperCode = excluded.PaperCode,
                PaperName = excluded.PaperName,
                Status = excluded.Status,
                created_at = excluded.created_at,
                updated_at = excluded.updated_at,
                sync_status = 1,
                synced_at = CURRENT_TIMESTAMP
                """, (
                    r["PaperId"], r["PaperCode"], r["PaperName"],
                    1 if r.get("IsActive") else 0,
                    str(r["CreatedAt"]) if r.get("CreatedAt") else None,
                    str(r["UpdatedAt"]) if r.get("UpdatedAt") else None
                ))
            count += len(rows)
        except Exception as e:
            logger.debug(f"Pull papers note: {e}")

        try:
            my_cur.execute("SELECT * FROM paper_codes")
            pc_rows = my_cur.fetchall()
            for r in pc_rows:
                sq_cur.execute("""
                INSERT INTO paper_codes (PaperId, PaperCode, PaperName, Status, created_at, sync_status, synced_at)
                VALUES (?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
                ON CONFLICT(PaperId) DO UPDATE SET
                PaperCode = excluded.PaperCode,
                PaperName = excluded.PaperName,
                Status = excluded.Status,
                created_at = excluded.created_at,
                sync_status = 1,
                synced_at = CURRENT_TIMESTAMP
                """, (
                    r["PaperId"], r["PaperCode"], r["PaperName"],
                    1 if r.get("Status") else 0,
                    str(r["created_at"]) if r.get("created_at") else None
                ))
            count = max(count, len(pc_rows))
        except Exception as e:
            logger.debug(f"Pull paper_codes note: {e}")

        return count

    def _pull_projectpapers(self, my_cur, sq_cur) -> int:
        count = 0
        try:
            my_cur.execute("SELECT * FROM projectpapers")
            rows = my_cur.fetchall()
            for r in rows:
                sq_cur.execute("""
                INSERT INTO projectpapers (Id, ProjectId, PaperId, CatchNo, QuestionPaperPdfUrl, IsActive, CreatedAt, UpdatedAt, sync_status, synced_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
                ON CONFLICT(Id) DO UPDATE SET
                ProjectId = excluded.ProjectId,
                PaperId = excluded.PaperId,
                CatchNo = excluded.CatchNo,
                QuestionPaperPdfUrl = excluded.QuestionPaperPdfUrl,
                IsActive = excluded.IsActive,
                CreatedAt = excluded.CreatedAt,
                UpdatedAt = excluded.UpdatedAt,
                sync_status = 1,
                synced_at = CURRENT_TIMESTAMP
                """, (
                    r["Id"], r["ProjectId"], r["PaperId"],
                    r.get("CatchNo") or "", r.get("QuestionPaperPdfUrl"),
                    1 if r.get("IsActive", 1) else 0,
                    str(r["CreatedAt"]) if r.get("CreatedAt") else None,
                    str(r["UpdatedAt"]) if r.get("UpdatedAt") else None
                ))
            count += len(rows)
        except Exception as e:
            logger.debug(f"Pull projectpapers note: {e}")
        return count

    def _pull_barcodes(self, my_cur, sq_cur) -> int:
        count = 0
        try:
            my_cur.execute("SELECT * FROM barcode_configurations")
            rows = my_cur.fetchall()
            for r in rows:
                sq_cur.execute("""
                INSERT INTO barcode_configurations (BarcodeId, BarcodeText, BarcodeType, Prefix, Position, CustomFormat, Status, created_at, sync_status, synced_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
                ON CONFLICT(BarcodeId) DO UPDATE SET
                BarcodeText = excluded.BarcodeText,
                BarcodeType = excluded.BarcodeType,
                Prefix = excluded.Prefix,
                Position = excluded.Position,
                CustomFormat = excluded.CustomFormat,
                Status = excluded.Status,
                created_at = excluded.created_at,
                sync_status = 1,
                synced_at = CURRENT_TIMESTAMP
                """, (
                    r["BarcodeId"], r["BarcodeText"], r["BarcodeType"],
                    r.get("Prefix", "EXAM"), r.get("Position", "TOP_RIGHT"),
                    r.get("CustomFormat", "{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}"),
                    1 if r.get("Status") else 0,
                    str(r["created_at"]) if r.get("created_at") else None
                ))
            count += len(rows)
        except Exception as e:
            logger.debug(f"Pull barcode_configurations note: {e}")

        try:
            my_cur.execute("SELECT * FROM barcode_configuration")
            rows2 = my_cur.fetchall()
            for r in rows2:
                sq_cur.execute("""
                INSERT INTO barcode_configuration (BarcodeId, Barcode, prefix, suffix, subject_code, Status, created_at, updated_at, sync_status, synced_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
                ON CONFLICT(BarcodeId) DO UPDATE SET
                Barcode = excluded.Barcode,
                prefix = excluded.prefix,
                suffix = excluded.suffix,
                subject_code = excluded.subject_code,
                Status = excluded.Status,
                created_at = excluded.created_at,
                updated_at = excluded.updated_at,
                sync_status = 1,
                synced_at = CURRENT_TIMESTAMP
                """, (
                    r["BarcodeId"], r["Barcode"], r.get("prefix", "EXAM"),
                    r.get("suffix", "001"), r.get("subject_code"),
                    1 if r.get("Status") else 0,
                    str(r["created_at"]) if r.get("created_at") else None,
                    str(r["updated_at"]) if r.get("updated_at") else None
                ))
            count = max(count, len(rows2))
        except Exception as e:
            logger.debug(f"Pull barcode_configuration note: {e}")

        return count

    def _pull_projects(self, my_cur, sq_cur) -> int:
        my_cur.execute("SELECT * FROM projects")
        rows = my_cur.fetchall()
        for r in rows:
            sq_cur.execute("""
            INSERT INTO projects (ProjectId, ProjectName, Description, Status, IsActive, SessionId, UniversityId, created_at, sync_status, synced_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(ProjectId) DO UPDATE SET
            ProjectName = excluded.ProjectName,
            Description = excluded.Description,
            Status = excluded.Status,
            IsActive = excluded.IsActive,
            SessionId = excluded.SessionId,
            UniversityId = excluded.UniversityId,
            created_at = excluded.created_at,
            sync_status = 1,
            synced_at = CURRENT_TIMESTAMP
            """, (
                r["ProjectId"], r["ProjectName"], r.get("Description", ""),
                1 if r.get("IsActive", 1) else 0,
                1 if r.get("IsActive", 1) else 0,
                r.get("SessionId", 1),
                r.get("UniversityId", 1),
                str(r.get("CreatedAt") or r.get("created_at") or "")
            ))
        return len(rows)

    def _pull_project_config(self, my_cur, sq_cur) -> int:
        my_cur.execute("SELECT * FROM project_configuration")
        rows = my_cur.fetchall()
        for r in rows:
            sq_cur.execute("""
            INSERT INTO project_configuration (ProjectConfigId, ProjectId, SubjectId, TemplateId, BarcodeId, PaperId, PaperCode, input_folder, output_folder, enable_ocr_validation, enable_manual_correction, status, created_at, updated_at, sync_status, synced_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(ProjectConfigId) DO UPDATE SET
            ProjectId = excluded.ProjectId,
            SubjectId = excluded.SubjectId,
            TemplateId = excluded.TemplateId,
            BarcodeId = excluded.BarcodeId,
            PaperId = excluded.PaperId,
            PaperCode = excluded.PaperCode,
            input_folder = excluded.input_folder,
            output_folder = excluded.output_folder,
            enable_ocr_validation = excluded.enable_ocr_validation,
            enable_manual_correction = excluded.enable_manual_correction,
            status = excluded.status,
            created_at = excluded.created_at,
            updated_at = excluded.updated_at,
            sync_status = 1,
            synced_at = CURRENT_TIMESTAMP
            """, (
                r["ProjectConfigId"], r["ProjectId"], r.get("SubjectId"),
                r.get("TemplateId"), r.get("BarcodeId"), r.get("PaperId"),
                r.get("PaperCode"), r.get("input_folder"), r.get("output_folder"),
                1 if r.get("enable_ocr_validation") else 0,
                1 if r.get("enable_manual_correction") else 0,
                1 if r.get("status") else 0,
                str(r.get("created_at") or ""),
                str(r.get("updated_at") or "")
            ))
        return len(rows)

    def _pull_roles(self, my_cur, sq_cur) -> int:
        my_cur.execute("SELECT * FROM roles")
        rows = my_cur.fetchall()
        for r in rows:
            perms = r.get("Permissions")
            if isinstance(perms, (dict, list)):
                perms = json.dumps(perms)
            sq_cur.execute("""
            INSERT INTO roles (RoleId, RoleName, Description, HierarchyLevel, IsActive, Permissions, CreatedAt, UpdatedAt, sync_status, synced_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(RoleId) DO UPDATE SET
            RoleName = excluded.RoleName,
            Description = excluded.Description,
            HierarchyLevel = excluded.HierarchyLevel,
            IsActive = excluded.IsActive,
            Permissions = excluded.Permissions,
            CreatedAt = excluded.CreatedAt,
            UpdatedAt = excluded.UpdatedAt,
            sync_status = 1,
            synced_at = CURRENT_TIMESTAMP
            """, (
                r["RoleId"], r["RoleName"], r.get("Description", ""),
                r.get("HierarchyLevel", 3), 1 if r.get("IsActive") else 0,
                perms or "[]",
                str(r.get("CreatedAt") or ""),
                str(r.get("UpdatedAt") or "")
            ))
        return len(rows)

    def _pull_users(self, my_cur, sq_cur) -> int:
        my_cur.execute("SELECT * FROM users")
        rows = my_cur.fetchall()
        for r in rows:
            sq_cur.execute("""
            INSERT INTO users (Id, Name, Email, PasswordHash, UserType, IsActive, IsApproved, ProfileImage, Phone, Address, AutoGeneratedPassword, CreatedAt, UpdatedAt, sync_status, synced_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(Id) DO UPDATE SET
            Name = excluded.Name,
            Email = excluded.Email,
            PasswordHash = excluded.PasswordHash,
            UserType = excluded.UserType,
            IsActive = excluded.IsActive,
            IsApproved = excluded.IsApproved,
            ProfileImage = excluded.ProfileImage,
            Phone = excluded.Phone,
            Address = excluded.Address,
            AutoGeneratedPassword = excluded.AutoGeneratedPassword,
            CreatedAt = excluded.CreatedAt,
            UpdatedAt = excluded.UpdatedAt,
            sync_status = 1,
            synced_at = CURRENT_TIMESTAMP
            """, (
                r["Id"], r["Name"], r["Email"], r["PasswordHash"],
                r.get("UserType", "operator"),
                1 if r.get("IsActive") else 0,
                1 if r.get("IsApproved") else 0,
                r.get("ProfileImage", ""),
                r.get("Phone", ""),
                r.get("Address", ""),
                r.get("AutoGeneratedPassword", ""),
                str(r.get("CreatedAt") or ""),
                str(r.get("UpdatedAt") or "")
            ))
        return len(rows)

    def _pull_pdf_records(self, my_cur, sq_cur) -> int:
        my_cur.execute("SELECT * FROM pdf_records")
        rows = my_cur.fetchall()
        for r in rows:
            pid = r.get("Pdf_Id") or r.get("id")
            sq_cur.execute("""
            INSERT INTO pdf_records (id, pdf_name, pdf_location, generated_barcode, inbuilt_barcode, total_pages, status, created_at, sync_status, synced_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET
            pdf_name = excluded.pdf_name,
            pdf_location = excluded.pdf_location,
            generated_barcode = excluded.generated_barcode,
            inbuilt_barcode = excluded.inbuilt_barcode,
            total_pages = excluded.total_pages,
            status = excluded.status,
            created_at = excluded.created_at,
            sync_status = 1,
            synced_at = CURRENT_TIMESTAMP
            """, (
                pid, r.get("pdf_name", ""), r.get("pdf_location", ""),
                r.get("generated_barcode", ""), r.get("inbuilt_barcode"),
                r.get("total_pages", 0), r.get("status", "VALID"),
                str(r.get("created_at") or "")
            ))
        return len(rows)

    def _pull_scripts(self, my_cur, sq_cur) -> int:
        count = 0
        try:
            my_cur.execute("SELECT * FROM Scripts")
            rows = my_cur.fetchall()
            for r in rows:
                sq_cur.execute("""
                INSERT INTO Scripts (Id, InBuiltBarcode, GeneratedBarcode, ProjectPaperId, CleanPdfUrl, Status, IsReEvaluationRequested, RollNumber, TotalMarks, Percentage, Remarks, SubmittedAt, CreatedAt, UpdatedAt, sync_status, synced_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
                ON CONFLICT(Id) DO UPDATE SET
                InBuiltBarcode = excluded.InBuiltBarcode,
                GeneratedBarcode = excluded.GeneratedBarcode,
                ProjectPaperId = excluded.ProjectPaperId,
                CleanPdfUrl = excluded.CleanPdfUrl,
                Status = excluded.Status,
                IsReEvaluationRequested = excluded.IsReEvaluationRequested,
                RollNumber = excluded.RollNumber,
                TotalMarks = excluded.TotalMarks,
                Percentage = excluded.Percentage,
                Remarks = excluded.Remarks,
                SubmittedAt = excluded.SubmittedAt,
                CreatedAt = excluded.CreatedAt,
                UpdatedAt = excluded.UpdatedAt,
                sync_status = 1,
                synced_at = CURRENT_TIMESTAMP
                """, (
                    r["Id"], r.get("InBuiltBarcode"), r.get("GeneratedBarcode", ""),
                    r.get("ProjectPaperId", 1), r.get("CleanPdfUrl", ""),
                    r.get("Status", "pending"), 1 if r.get("IsReEvaluationRequested") else 0,
                    r.get("RollNumber"), float(r.get("TotalMarks") or 0.0),
                    float(r.get("Percentage") or 0.0), r.get("Remarks"),
                    str(r.get("SubmittedAt") or "") if r.get("SubmittedAt") else None,
                    str(r.get("CreatedAt") or ""),
                    str(r.get("UpdatedAt") or "")
                ))
            count += len(rows)
        except Exception as e:
            logger.debug(f"Pull scripts note: {e}")
        return count

    # =============================================================
    # TABLE PUSH IMPLEMENTATIONS
    # =============================================================
    def _push_templates(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM template_configuration WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            my_cur.execute("""
            INSERT INTO template_configuration 
            (template_id, template_name, barcode_dimensions, page_dimension, page_no_position, barcode_availability, total_pages, page_range, has_barcode, has_page_number, skip_pages, blur_area, blur_pages_count, status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            ON DUPLICATE KEY UPDATE
            template_name = VALUES(template_name),
            barcode_dimensions = VALUES(barcode_dimensions),
            page_dimension = VALUES(page_dimension),
            page_no_position = VALUES(page_no_position),
            barcode_availability = VALUES(barcode_availability),
            total_pages = VALUES(total_pages),
            page_range = VALUES(page_range),
            has_barcode = VALUES(has_barcode),
            has_page_number = VALUES(has_page_number),
            skip_pages = VALUES(skip_pages),
            blur_area = VALUES(blur_area),
            blur_pages_count = VALUES(blur_pages_count),
            status = VALUES(status),
            updated_at = NOW()
            """, (
                r["template_id"], r["template_name"], r["barcode_dimensions"],
                r["page_dimension"], r["page_no_position"], r["barcode_availability"],
                r["total_pages"], r["page_range"], r["has_barcode"],
                r["has_page_number"], r["skip_pages"], r["blur_area"],
                r["blur_pages_count"], r["status"]
            ))
            sq_cur.execute("UPDATE template_configuration SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE template_id = ?", (r["template_id"],))
        return len(rows)

    def _push_subjects(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM subjects WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            my_cur.execute("""
            INSERT INTO subjects (SubjectId, SubName, SubCode, Status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, NOW(), NOW())
            ON DUPLICATE KEY UPDATE
            SubName = VALUES(SubName),
            SubCode = VALUES(SubCode),
            Status = VALUES(Status),
            updated_at = NOW()
            """, (r["SubjectId"], r["SubName"], r["SubCode"], r["Status"]))
            sq_cur.execute("UPDATE subjects SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE SubjectId = ?", (r["SubjectId"],))
        return len(rows)

    def _push_papers(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM paper_codes WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            try:
                my_cur.execute("""
                INSERT INTO paper_codes (PaperId, PaperCode, PaperName, Status, created_at)
                VALUES (%s, %s, %s, %s, NOW())
                ON DUPLICATE KEY UPDATE
                PaperCode = VALUES(PaperCode),
                PaperName = VALUES(PaperName),
                Status = VALUES(Status)
                """, (r["PaperId"], r["PaperCode"], r["PaperName"], r["Status"]))
            except Exception as e:
                logger.debug(f"Push paper_codes note: {e}")

            try:
                my_cur.execute("""
                INSERT INTO papers (PaperId, PaperCode, PaperName, IsActive, CreatedAt, UpdatedAt)
                VALUES (%s, %s, %s, %s, NOW(), NOW())
                ON DUPLICATE KEY UPDATE
                PaperCode = VALUES(PaperCode),
                PaperName = VALUES(PaperName),
                IsActive = VALUES(IsActive),
                UpdatedAt = NOW()
                """, (r["PaperId"], r["PaperCode"], r["PaperName"], r["Status"]))
            except Exception as e:
                logger.debug(f"Push papers note: {e}")

            sq_cur.execute("UPDATE paper_codes SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE PaperId = ?", (r["PaperId"],))
        return len(rows)

    def _push_projectpapers(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM projectpapers WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            try:
                my_cur.execute("""
                INSERT INTO projectpapers (Id, ProjectId, PaperId, CatchNo, QuestionPaperPdfUrl, IsActive, CreatedAt, UpdatedAt)
                VALUES (%s, %s, %s, %s, %s, %s, NOW(), NOW())
                ON DUPLICATE KEY UPDATE
                ProjectId = VALUES(ProjectId),
                PaperId = VALUES(PaperId),
                CatchNo = VALUES(CatchNo),
                QuestionPaperPdfUrl = VALUES(QuestionPaperPdfUrl),
                IsActive = VALUES(IsActive),
                UpdatedAt = NOW()
                """, (
                    r["Id"], r["ProjectId"], r["PaperId"],
                    r.get("CatchNo") or "", r.get("QuestionPaperPdfUrl"),
                    1 if r.get("IsActive", 1) else 0
                ))
            except Exception as e:
                logger.debug(f"Push projectpapers note: {e}")
            sq_cur.execute("UPDATE projectpapers SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE Id = ?", (r["Id"],))
        return len(rows)

    def _push_barcodes(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM barcode_configurations WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            try:
                my_cur.execute("""
                INSERT INTO barcode_configurations (BarcodeId, BarcodeText, BarcodeType, Prefix, Position, CustomFormat, Status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                ON DUPLICATE KEY UPDATE
                BarcodeText = VALUES(BarcodeText),
                BarcodeType = VALUES(BarcodeType),
                Prefix = VALUES(Prefix),
                Position = VALUES(Position),
                CustomFormat = VALUES(CustomFormat),
                Status = VALUES(Status)
                """, (
                    r["BarcodeId"], r["BarcodeText"], r["BarcodeType"],
                    r["Prefix"], r["Position"], r["CustomFormat"], r["Status"]
                ))
            except Exception as e:
                logger.debug(f"Push barcode_configurations note: {e}")

            try:
                my_cur.execute("""
                INSERT INTO barcode_configuration (BarcodeId, Barcode, prefix, suffix, subject_code, Status, created_at, updated_at)
                VALUES (%s, %s, %s, '001', %s, %s, NOW(), NOW())
                ON DUPLICATE KEY UPDATE
                Barcode = VALUES(Barcode),
                prefix = VALUES(prefix),
                subject_code = VALUES(subject_code),
                Status = VALUES(Status),
                updated_at = NOW()
                """, (
                    r["BarcodeId"], r["BarcodeText"], r["Prefix"],
                    r["BarcodeType"], r["Status"]
                ))
            except Exception as e:
                logger.debug(f"Push barcode_configuration note: {e}")

            sq_cur.execute("UPDATE barcode_configurations SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE BarcodeId = ?", (r["BarcodeId"],))
        return len(rows)

    def _push_projects(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM projects WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            my_cur.execute("""
            INSERT INTO projects (ProjectId, ProjectName, SessionId, UniversityId, IsActive, CreatedAt)
            VALUES (%s, %s, 1, 1, %s, NOW())
            ON DUPLICATE KEY UPDATE
            ProjectName = VALUES(ProjectName),
            IsActive = VALUES(IsActive)
            """, (r["ProjectId"], r["ProjectName"], r.get("IsActive", 1)))
            sq_cur.execute("UPDATE projects SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE ProjectId = ?", (r["ProjectId"],))
        return len(rows)

    def _push_project_config(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM project_configuration WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            my_cur.execute("""
            INSERT INTO project_configuration 
            (ProjectConfigId, ProjectId, SubjectId, TemplateId, BarcodeId, PaperId, PaperCode, input_folder, output_folder, enable_ocr_validation, enable_manual_correction, status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            ON DUPLICATE KEY UPDATE
            ProjectId = VALUES(ProjectId),
            SubjectId = VALUES(SubjectId),
            TemplateId = VALUES(TemplateId),
            BarcodeId = VALUES(BarcodeId),
            PaperId = VALUES(PaperId),
            PaperCode = VALUES(PaperCode),
            input_folder = VALUES(input_folder),
            output_folder = VALUES(output_folder),
            enable_ocr_validation = VALUES(enable_ocr_validation),
            enable_manual_correction = VALUES(enable_manual_correction),
            status = VALUES(status),
            updated_at = NOW()
            """, (
                r["ProjectConfigId"], r["ProjectId"], r["SubjectId"],
                r["TemplateId"], r["BarcodeId"], r["PaperId"],
                r["PaperCode"], r["input_folder"], r["output_folder"],
                r["enable_ocr_validation"], r["enable_manual_correction"],
                r["status"]
            ))
            sq_cur.execute("UPDATE project_configuration SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE ProjectConfigId = ?", (r["ProjectConfigId"],))
        return len(rows)

    def _push_roles(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM roles WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            my_cur.execute("""
            INSERT INTO roles (RoleId, RoleName, Description, HierarchyLevel, IsActive, Permissions, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, NOW(), NOW())
            ON DUPLICATE KEY UPDATE
            RoleName = VALUES(RoleName),
            Description = VALUES(Description),
            HierarchyLevel = VALUES(HierarchyLevel),
            IsActive = VALUES(IsActive),
            Permissions = VALUES(Permissions),
            UpdatedAt = NOW()
            """, (
                r["RoleId"], r["RoleName"], r["Description"],
                r["HierarchyLevel"], r["IsActive"], r["Permissions"]
            ))
            sq_cur.execute("UPDATE roles SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE RoleId = ?", (r["RoleId"],))
        return len(rows)

    def _push_users(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM users WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            my_cur.execute("""
            INSERT INTO users (Id, Name, Email, PasswordHash, UserType, IsActive, IsApproved, ProfileImage, Phone, Address, AutoGeneratedPassword, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            ON DUPLICATE KEY UPDATE
            Name = VALUES(Name),
            Email = VALUES(Email),
            PasswordHash = VALUES(PasswordHash),
            UserType = VALUES(UserType),
            IsActive = VALUES(IsActive),
            IsApproved = VALUES(IsApproved),
            ProfileImage = VALUES(ProfileImage),
            Phone = VALUES(Phone),
            Address = VALUES(Address),
            UpdatedAt = NOW()
            """, (
                r["Id"], r["Name"], r["Email"], r["PasswordHash"],
                r["UserType"], r["IsActive"], r["IsApproved"],
                r["ProfileImage"], r["Phone"], r["Address"],
                r["AutoGeneratedPassword"]
            ))
            sq_cur.execute("UPDATE users SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE Id = ?", (r["Id"],))
        return len(rows)

    def _push_pdf_records(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM pdf_records WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            try:
                my_cur.execute("""
                INSERT INTO pdf_records (pdf_name, pdf_location, generated_barcode, inbuilt_barcode, created_at)
                VALUES (%s, %s, %s, %s, NOW())
                """, (
                    r["pdf_name"], r["pdf_location"],
                    r["generated_barcode"], r["inbuilt_barcode"]
                ))
            except Exception as e:
                logger.debug(f"Push pdf_records insert note: {e}")

            sq_cur.execute("UPDATE pdf_records SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE id = ?", (r["id"],))
        return len(rows)

    def _push_scripts(self, sq_cur, my_cur, my_conn) -> int:
        sq_cur.execute("SELECT * FROM Scripts WHERE sync_status = 0")
        rows = sq_cur.fetchall()
        for r in rows:
            for tbl in ["Scripts", "scripts"]:
                try:
                    my_cur.execute(f"""
                    INSERT INTO {tbl} 
                    (InBuiltBarcode, GeneratedBarcode, ProjectPaperId, CleanPdfUrl, Status, IsReEvaluationRequested, RollNumber, TotalMarks, Percentage, Remarks, CreatedAt, UpdatedAt)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
                    ON DUPLICATE KEY UPDATE
                    CleanPdfUrl = VALUES(CleanPdfUrl),
                    InBuiltBarcode = COALESCE(VALUES(InBuiltBarcode), InBuiltBarcode),
                    RollNumber = COALESCE(VALUES(RollNumber), RollNumber),
                    ProjectPaperId = VALUES(ProjectPaperId),
                    Status = VALUES(Status),
                    UpdatedAt = NOW()
                    """, (
                        r["InBuiltBarcode"], r["GeneratedBarcode"],
                        r["ProjectPaperId"], r["CleanPdfUrl"],
                        r["Status"], r["IsReEvaluationRequested"],
                        r["RollNumber"], r["TotalMarks"],
                        r["Percentage"], r["Remarks"]
                    ))
                    break
                except Exception as ex:
                    logger.debug(f"Push script to {tbl} note: {ex}")

            sq_cur.execute("UPDATE Scripts SET sync_status = 1, synced_at = CURRENT_TIMESTAMP WHERE Id = ?", (r["Id"],))
        return len(rows)

    # -------------------------------------------------------------
    # Async Background Execution
    # -------------------------------------------------------------
    def trigger_async_sync(self, on_complete: Optional[Callable[[SyncResult], None]] = None):
        """Launches sync in a detached background thread to prevent UI freezing."""
        import threading

        def _worker():
            res = self.sync_all()
            if on_complete:
                try:
                    on_complete(res)
                except Exception as ex:
                    logger.warning(f"Sync callback error: {ex}")

        thread = threading.Thread(target=_worker, daemon=True, name="OSM_DBSyncWorker")
        thread.start()
        return thread


def get_sync_service() -> DatabaseSyncService:
    return DatabaseSyncService.get_instance()
