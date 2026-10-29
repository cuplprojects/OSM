"""
OSM Scanner Database Synchronization Module
Bidirectional synchronization service between:
1. Desktop DB (osm_desktop): Local scan sessions, pdf_records, and cached masters.
2. Server DB (osm): Central evaluation database containing scripts, projects, papers, and projectpapers.

Key Workflows:
- PUSH: Local `pdf_records` -> Server `scripts` table (desktop app does NOT have a local scripts table).
- PULL: Server `projects`, `papers`, `projectpapers` -> Desktop DB (for offline capability and live scanning).
"""

import os
import sys
import time
import logging
import threading
from typing import Any, Dict, List, Optional, Tuple, Callable
import mysql.connector

from .db_config import DB_CONFIG, SERVER_DB_CONFIG

logger = logging.getLogger("OSM_DB_Sync")


class SyncResult:
    def __init__(self, success: bool = True, message: str = ""):
        self.success = success
        self.message = message
        self.pushed_records = 0
        self.failed_push_records = 0
        self.pulled_projects = 0
        self.pulled_papers = 0
        self.pulled_projectpapers = 0
        self.duration_seconds = 0.0
        self.errors = []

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
        self.local_config = DB_CONFIG
        self.server_config = SERVER_DB_CONFIG
        self._sync_lock = threading.Lock()
        self._is_syncing = False
        self._last_sync_time: Optional[str] = None
        self._last_result: Optional[SyncResult] = None

    @classmethod
    def get_instance(cls) -> "DatabaseSyncService":
        if cls._instance is None:
            cls._instance = DatabaseSyncService()
        return cls._instance

    def get_local_connection(self):
        return mysql.connector.connect(**self.local_config, connection_timeout=5)

    def get_server_connection(self):
        return mysql.connector.connect(**self.server_config, connection_timeout=5)

    def is_server_available(self, timeout: int = 3) -> Tuple[bool, str]:
        """Tests whether the server database is reachable."""
        try:
            cfg = dict(self.server_config)
            cfg["connection_timeout"] = timeout
            conn = mysql.connector.connect(**cfg)
            conn.close()
            return True, f"Connected to server database '{self.server_config['database']}' on {self.server_config['host']}"
        except Exception as ex:
            return False, f"Server DB unreachable ({self.server_config['host']}:{self.server_config['port']}): {ex}"

    # -------------------------------------------------------------
    # PULL: Server (projects, papers, projectpapers) -> Desktop DB
    # -------------------------------------------------------------
    def pull_masters_from_server(self) -> SyncResult:
        """
        Pulls master data from server DB (2nd db) to desktop DB (1st db):
        1. projects
        2. papers (and mirrors to paper_codes for backward compatibility)
        3. projectpapers
        """
        start_time = time.time()
        result = SyncResult(success=True)

        server_ok, msg = self.is_server_available(timeout=4)
        if not server_ok:
            result.success = False
            result.message = f"Cannot pull masters: {msg}"
            result.duration_seconds = time.time() - start_time
            return result

        local_conn = None
        server_conn = None
        try:
            local_conn = self.get_local_connection()
            server_conn = self.get_server_connection()

            local_cur = local_conn.cursor(dictionary=True)
            server_cur = server_conn.cursor(dictionary=True)

            # 1. Pull projects
            try:
                server_cur.execute("SELECT ProjectId, ProjectName, SessionId, UniversityId, IsActive, CreatedAt FROM projects")
                projs = server_cur.fetchall()
                for p in projs:
                    local_cur.execute("""
                        INSERT INTO projects (ProjectId, ProjectName, SessionId, UniversityId, IsActive, CreatedAt)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                        ProjectName = VALUES(ProjectName),
                        SessionId = VALUES(SessionId),
                        UniversityId = VALUES(UniversityId),
                        IsActive = VALUES(IsActive)
                    """, (
                        p["ProjectId"],
                        p["ProjectName"],
                        p.get("SessionId", 1),
                        p.get("UniversityId", 1),
                        p.get("IsActive", 1),
                        p.get("CreatedAt")
                    ))
                result.pulled_projects = len(projs)
            except Exception as ex_p:
                logger.warning(f"Error pulling projects: {ex_p}")
                result.errors.append(f"Projects pull: {ex_p}")

            # 2. Pull papers
            try:
                server_cur.execute("""
                    SELECT PaperId, PaperCode, PaperName, PaperNumber, MaxMarks, TotalQuestions, 
                           Description, IsActive, UniversityId, CreatedAt, UpdatedAt 
                    FROM papers
                """)
                papers = server_cur.fetchall()
                for pap in papers:
                    local_cur.execute("""
                        INSERT INTO papers 
                        (PaperId, PaperCode, PaperName, PaperNumber, MaxMarks, TotalQuestions, Description, IsActive, UniversityId, CreatedAt, UpdatedAt)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                        PaperCode = VALUES(PaperCode),
                        PaperName = VALUES(PaperName),
                        PaperNumber = VALUES(PaperNumber),
                        MaxMarks = VALUES(MaxMarks),
                        TotalQuestions = VALUES(TotalQuestions),
                        Description = VALUES(Description),
                        IsActive = VALUES(IsActive),
                        UniversityId = VALUES(UniversityId),
                        UpdatedAt = VALUES(UpdatedAt)
                    """, (
                        pap["PaperId"],
                        pap["PaperCode"],
                        pap["PaperName"],
                        pap.get("PaperNumber", 1),
                        pap.get("MaxMarks", 100.0),
                        pap.get("TotalQuestions", 10),
                        pap.get("Description"),
                        pap.get("IsActive", 1),
                        pap.get("UniversityId", 1),
                        pap.get("CreatedAt"),
                        pap.get("UpdatedAt")
                    ))
                    # Also mirror into local paper_codes if table exists
                    try:
                        local_cur.execute("""
                            INSERT INTO paper_codes (PaperId, PaperCode, PaperName, Status)
                            VALUES (%s, %s, %s, %s)
                            ON DUPLICATE KEY UPDATE
                            PaperCode = VALUES(PaperCode),
                            PaperName = VALUES(PaperName),
                            Status = VALUES(Status)
                        """, (
                            pap["PaperId"],
                            pap["PaperCode"],
                            pap["PaperName"],
                            pap.get("IsActive", 1)
                        ))
                    except Exception:
                        pass
                result.pulled_papers = len(papers)
            except Exception as ex_pap:
                logger.warning(f"Error pulling papers: {ex_pap}")
                result.errors.append(f"Papers pull: {ex_pap}")

            # 3. Pull projectpapers
            try:
                server_cur.execute("""
                    SELECT Id, ProjectId, PaperId, CatchNo, QuestionPaperPdfUrl, IsActive, CreatedAt, UpdatedAt 
                    FROM projectpapers
                """)
                pps = server_cur.fetchall()
                for pp in pps:
                    local_cur.execute("""
                        INSERT INTO projectpapers 
                        (Id, ProjectId, PaperId, CatchNo, QuestionPaperPdfUrl, IsActive, CreatedAt, UpdatedAt)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                        ProjectId = VALUES(ProjectId),
                        PaperId = VALUES(PaperId),
                        CatchNo = VALUES(CatchNo),
                        QuestionPaperPdfUrl = VALUES(QuestionPaperPdfUrl),
                        IsActive = VALUES(IsActive),
                        UpdatedAt = VALUES(UpdatedAt)
                    """, (
                        pp["Id"],
                        pp["ProjectId"],
                        pp["PaperId"],
                        pp.get("CatchNo"),
                        pp.get("QuestionPaperPdfUrl"),
                        pp.get("IsActive", 1),
                        pp.get("CreatedAt"),
                        pp.get("UpdatedAt")
                    ))
                result.pulled_projectpapers = len(pps)
            except Exception as ex_pp:
                logger.warning(f"Error pulling projectpapers: {ex_pp}")
                result.errors.append(f"ProjectPapers pull: {ex_pp}")

            local_conn.commit()
            result.message = (
                f"Masters pulled from server successfully: {result.pulled_projects} projects, "
                f"{result.pulled_papers} papers, {result.pulled_projectpapers} projectpapers."
            )
            logger.info(result.message)

        except Exception as ex:
            result.success = False
            result.message = f"Failed to pull masters: {ex}"
            result.errors.append(str(ex))
            logger.error(result.message)
        finally:
            if local_conn:
                try:
                    local_conn.close()
                except Exception:
                    pass
            if server_conn:
                try:
                    server_conn.close()
                except Exception:
                    pass

        result.duration_seconds = time.time() - start_time
        return result

    # -------------------------------------------------------------
    # PUSH: Desktop DB (pdf_records) -> Server DB (scripts)
    # -------------------------------------------------------------
    def sync_pdf_records_to_scripts(self, limit: int = 100) -> SyncResult:
        """
        Reads unsynced records from the local desktop DB's `pdf_records` table
        and pushes them into the server DB's `scripts` table.
        Updates local records to sync_status = 1 (or 2 if failed).
        """
        start_time = time.time()
        result = SyncResult(success=True, message="Sync completed.")

        server_ok, msg = self.is_server_available(timeout=4)
        if not server_ok:
            result.success = False
            result.message = f"Cannot sync: {msg}"
            result.duration_seconds = time.time() - start_time
            self._last_result = result
            return result

        local_conn = None
        server_conn = None
        try:
            local_conn = self.get_local_connection()
            server_conn = self.get_server_connection()

            local_cur = local_conn.cursor(dictionary=True)
            server_cur = server_conn.cursor(dictionary=True)

            self._ensure_local_sync_columns(local_cur, local_conn)

            # Fetch pending records (sync_status = 0 or NULL)
            local_cur.execute("""
                SELECT id, pdf_id, project_id, paper_id, pdf_name, pdf_location, 
                       generated_barcode, inbuilt_barcode, total_pages, status, created_at
                FROM pdf_records
                WHERE sync_status = 0 OR sync_status IS NULL
                ORDER BY id ASC
                LIMIT %s
            """, (limit,))
            pending_rows = local_cur.fetchall()

            if not pending_rows:
                result.message = "No unsynced pdf_records found. Local DB is up-to-date."
                result.duration_seconds = time.time() - start_time
                self._last_result = result
                return result

            target_table = self._resolve_server_scripts_table(server_cur)
            pp_cache = {}

            for row in pending_rows:
                rec_id = row["id"]
                gen_barcode = row.get("generated_barcode") or ""
                inbuilt_bc = row.get("inbuilt_barcode") or None
                proj_id = row.get("project_id")
                paper_id = row.get("paper_id")
                clean_url = row.get("pdf_location") or ""
                raw_status = (row.get("status") or "VALID").upper()
                script_status = "pending" if raw_status in ["VALID", "SUCCESS", "PENDING"] else raw_status.lower()
                roll_num = inbuilt_bc if inbuilt_bc else None

                # Resolve ProjectPaperId on server DB
                p_paper_id = None
                cache_key = (proj_id, paper_id)
                if cache_key in pp_cache:
                    p_paper_id = pp_cache[cache_key]
                else:
                    try:
                        if proj_id is not None and paper_id is not None:
                            server_cur.execute(
                                "SELECT Id FROM projectpapers WHERE ProjectId = %s AND PaperId = %s LIMIT 1",
                                (proj_id, paper_id)
                            )
                            pp_row = server_cur.fetchone()
                            if pp_row:
                                p_paper_id = pp_row["Id"]
                        if p_paper_id is None and paper_id is not None:
                            p_paper_id = int(paper_id)
                    except Exception:
                        p_paper_id = None

                    if p_paper_id is None:
                        p_paper_id = 1
                    pp_cache[cache_key] = p_paper_id

                # Upsert into server DB's scripts table
                try:
                    server_cur.execute(f"""
                        INSERT INTO {target_table}
                        (InBuiltBarcode, GeneratedBarcode, ProjectPaperId, ProjectId, CleanPdfUrl, Status, 
                         IsReEvaluationRequested, RollNumber, TotalMarks, Percentage, Remarks, CreatedAt, UpdatedAt)
                        VALUES (%s, %s, %s, %s, %s, %s, 0, %s, 0.0, 0.0, NULL, NOW(), NOW())
                        ON DUPLICATE KEY UPDATE
                        CleanPdfUrl = VALUES(CleanPdfUrl),
                        InBuiltBarcode = COALESCE(VALUES(InBuiltBarcode), InBuiltBarcode),
                        RollNumber = COALESCE(VALUES(RollNumber), RollNumber),
                        ProjectPaperId = VALUES(ProjectPaperId),
                        ProjectId = COALESCE(VALUES(ProjectId), ProjectId),
                        Status = VALUES(Status),
                        UpdatedAt = NOW()
                    """, (
                        inbuilt_bc,
                        gen_barcode,
                        p_paper_id,
                        proj_id,
                        clean_url,
                        script_status,
                        roll_num
                    ))
                    server_conn.commit()

                    # Mark record as synced in local DB
                    local_cur.execute("""
                        UPDATE pdf_records 
                        SET sync_status = 1, synced_at = NOW(), sync_error = NULL
                        WHERE id = %s
                    """, (rec_id,))
                    local_conn.commit()

                    result.pushed_records += 1
                    logger.info(f"Synced pdf_record id={rec_id} ({gen_barcode}) to server {target_table}.")
                except Exception as ex_rec:
                    err_msg = str(ex_rec)
                    result.failed_push_records += 1
                    result.errors.append(f"Record {rec_id} ({gen_barcode}): {err_msg}")
                    logger.warning(f"Failed to sync pdf_record id={rec_id}: {err_msg}")

                    try:
                        local_cur.execute("""
                            UPDATE pdf_records 
                            SET sync_status = 2, sync_error = %s
                            WHERE id = %s
                        """, (err_msg[:500], rec_id))
                        local_conn.commit()
                    except Exception:
                        pass

            result.message = f"Push finished: {result.pushed_records} records pushed to server, {result.failed_push_records} failed."
            self._last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")

        except Exception as ex_all:
            result.success = False
            result.message = f"Sync push encountered error: {ex_all}"
            result.errors.append(str(ex_all))
            logger.error(f"Sync push error: {ex_all}")
        finally:
            if local_conn:
                try:
                    local_conn.close()
                except Exception:
                    pass
            if server_conn:
                try:
                    server_conn.close()
                except Exception:
                    pass

        result.duration_seconds = time.time() - start_time
        self._last_result = result
        return result

    # -------------------------------------------------------------
    # Full Bidirectional Synchronization
    # -------------------------------------------------------------
    def sync_all(self, *args, **kwargs) -> SyncResult:
        """
        Executes complete bidirectional synchronization:
        1. PULL: projects, papers, projectpapers from Server DB -> Desktop DB
        2. PUSH: unsynced pdf_records from Desktop DB -> Server DB scripts table
        """
        start_time = time.time()
        combined = SyncResult(success=True)

        # 1. Pull Masters
        pull_res = self.pull_masters_from_server()
        combined.pulled_projects = pull_res.pulled_projects
        combined.pulled_papers = pull_res.pulled_papers
        combined.pulled_projectpapers = pull_res.pulled_projectpapers
        if not pull_res.success:
            combined.errors.extend(pull_res.errors)

        # 2. Push Scanned Records
        push_res = self.sync_pdf_records_to_scripts()
        combined.pushed_records = push_res.pushed_records
        combined.failed_push_records = push_res.failed_push_records
        if not push_res.success:
            combined.errors.extend(push_res.errors)

        combined.success = pull_res.success and push_res.success
        combined.duration_seconds = time.time() - start_time
        combined.message = (
            f"Sync Complete: Pulled {combined.pulled_projects} projects, {combined.pulled_papers} papers, "
            f"{combined.pulled_projectpapers} projectpapers. Pushed {combined.pushed_records} PDF records to server scripts "
            f"({combined.failed_push_records} failed)."
        )
        self._last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
        self._last_result = combined
        return combined

    def trigger_async_sync(self, on_complete: Optional[Callable[[SyncResult], None]] = None) -> Optional[threading.Thread]:
        """Runs full sync_all in a detached background thread."""
        if not self._sync_lock.acquire(blocking=False):
            logger.debug("Sync already running in background, skipping trigger.")
            return None

        def _worker():
            try:
                self._is_syncing = True
                res = self.sync_all()
                if on_complete:
                    try:
                        on_complete(res)
                    except Exception as cb_err:
                        logger.warning(f"Sync callback error: {cb_err}")
            finally:
                self._is_syncing = False
                self._sync_lock.release()

        thread = threading.Thread(target=_worker, daemon=True, name="OSM_BidirectionalSyncWorker")
        thread.start()
        return thread

    def get_sync_status(self) -> Dict[str, Any]:
        """Returns comprehensive status of local desktop DB and remote server DB."""
        is_server_up, server_msg = self.is_server_available(timeout=2)
        total_unsynced = 0
        total_synced = 0
        total_failed = 0
        projects_count = 0
        papers_count = 0
        projectpapers_count = 0
        last_synced_at = self._last_sync_time

        try:
            local_conn = self.get_local_connection()
            cur = local_conn.cursor()
            cur.execute("SELECT COUNT(*) FROM pdf_records WHERE sync_status = 0 OR sync_status IS NULL")
            r0 = cur.fetchone()
            total_unsynced = r0[0] if r0 else 0

            cur.execute("SELECT COUNT(*) FROM pdf_records WHERE sync_status = 1")
            r1 = cur.fetchone()
            total_synced = r1[0] if r1 else 0

            cur.execute("SELECT COUNT(*) FROM pdf_records WHERE sync_status = 2")
            r2 = cur.fetchone()
            total_failed = r2[0] if r2 else 0

            cur.execute("SELECT COUNT(*) FROM projects")
            r_p = cur.fetchone()
            projects_count = r_p[0] if r_p else 0

            cur.execute("SELECT COUNT(*) FROM papers")
            r_pap = cur.fetchone()
            papers_count = r_pap[0] if r_pap else 0

            cur.execute("SELECT COUNT(*) FROM projectpapers")
            r_pp = cur.fetchone()
            projectpapers_count = r_pp[0] if r_pp else 0

            cur.execute("SELECT MAX(synced_at) FROM pdf_records WHERE sync_status = 1")
            r_max = cur.fetchone()
            if r_max and r_max[0]:
                last_synced_at = str(r_max[0])

            cur.close()
            local_conn.close()
        except Exception as ex:
            logger.debug(f"Error fetching sync status stats: {ex}")

        return {
            "server_online": is_server_up,
            "server_host": self.server_config.get("host", ""),
            "server_database": self.server_config.get("database", ""),
            "local_database": self.local_config.get("database", ""),
            "total_unsynced": total_unsynced,
            "total_synced": total_synced,
            "total_failed": total_failed,
            "projects_count": projects_count,
            "papers_count": papers_count,
            "projectpapers_count": projectpapers_count,
            "is_syncing": self._is_syncing,
            "last_synced_at": last_synced_at or "Never",
            "server_status_msg": server_msg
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
