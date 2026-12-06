"""
Database Connection & Entity Manager for OSM Scanner
Connects directly to MySQL 8.0+ database.
Includes full schema for Subjects, Templates, Barcodes, Paper Codes, Projects, Configurations, and PDF Records.
"""

import datetime
import logging
import os
from typing import Any, Dict, List, Optional, Tuple, Union

from .db_config import DB_CONFIG, save_db_config

logger = logging.getLogger("OSM_DB")

try:
    import mysql.connector
    from mysql.connector import Error as MySQLError
except ImportError:
    mysql = None
    MySQLError = Exception


class DatabaseManager:
    _instance: Optional["DatabaseManager"] = None

    def __init__(self):
        self.is_mysql = True
        self.mysql_config = {
            "host": DB_CONFIG["host"],
            "port": DB_CONFIG["port"],
            "user": DB_CONFIG["user"],
            "password": DB_CONFIG["password"],
            "database": DB_CONFIG["database"],
        }
        self._init_connection()
        self._create_tables()

    @classmethod
    def get_instance(cls) -> "DatabaseManager":
        if cls._instance is None:
            cls._instance = DatabaseManager()
        return cls._instance

    def _trigger_background_sync(self):
        """Triggers background synchronization of unsynced pdf_records to the server Scripts table."""
        try:
            from .sync_service import get_sync_service
            get_sync_service().trigger_async_sync()
        except Exception as ex:
            logger.debug(f"Background sync trigger note: {ex}")


    def _init_connection(self):
        """Initializes direct connection to MySQL database."""
        if mysql is None:
            raise RuntimeError("mysql-connector-python is not installed. Please install mysql-connector-python.")

        try:
            # 1. Try connecting directly to existing target database
            try:
                test_conn = mysql.connector.connect(**self.mysql_config, connection_timeout=5)
                test_conn.close()
                self.is_mysql = True
                logger.info(f"Connected successfully to MySQL Database: {self.mysql_config['database']} ({self.mysql_config['host']}:{self.mysql_config['port']})")
                return
            except Exception as e_direct:
                logger.debug(f"Direct connection to {self.mysql_config['database']} note: {e_direct}")

            # 2. If not found, ensure database exists on MySQL server
            conn = mysql.connector.connect(
                host=self.mysql_config["host"],
                port=self.mysql_config["port"],
                user=self.mysql_config["user"],
                password=self.mysql_config["password"],
                connection_timeout=5
            )
            cursor = conn.cursor()
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{self.mysql_config['database']}`")
            cursor.close()
            conn.close()

            # Now connect to target database to verify
            test_conn = mysql.connector.connect(**self.mysql_config, connection_timeout=5)
            test_conn.close()
            self.is_mysql = True
            logger.info(f"Connected successfully to MySQL Database: {self.mysql_config['database']} ({self.mysql_config['host']}:{self.mysql_config['port']})")
        except Exception as e:
            logger.error(f"Failed to connect to MySQL database: {e}")
            raise

    def get_raw_connection(self):
        if mysql is None:
            raise RuntimeError("mysql-connector-python is not installed.")
        return mysql.connector.connect(**self.mysql_config)

    def sync_with_mysql(self):
        """Performs database synchronization and returns status."""
        return self.sync_database()

    def get_sync_status(self) -> Dict[str, Any]:
        """Returns direct MySQL connection status."""
        return {
            "mysql_online": True,
            "mysql_host": self.mysql_config.get("host", ""),
            "mysql_port": self.mysql_config.get("port", 3306),
            "mysql_database": self.mysql_config.get("database", ""),
            "mysql_user": self.mysql_config.get("user", ""),
            "total_unsynced": 0,
            "pending_push": 0,
            "pending_pull": 0,
            "last_sync": "Direct MySQL Connection Active"
        }

    def test_connection_params(
        self, host: str, port: int, user: str, password: str, database: Optional[str] = None
    ) -> Tuple[bool, str, List[str]]:
        """Tests connectivity to MySQL server and returns available databases."""
        if mysql is None:
            return False, "mysql-connector-python is not installed.", []

        try:
            # 1. Connect without selecting database to discover databases & test credentials
            conn = mysql.connector.connect(
                host=str(host).strip(),
                port=int(port),
                user=str(user).strip(),
                password=str(password),
                connection_timeout=5
            )
            cursor = conn.cursor()
            cursor.execute("SHOW DATABASES")
            raw_dbs = [row[0] for row in cursor.fetchall()]
            cursor.close()
            conn.close()

            # Filter out internal administrative schemas for convenience
            system_dbs = {"information_schema", "performance_schema", "mysql", "sys"}
            user_dbs = [db for db in raw_dbs if db.lower() not in system_dbs]
            all_sorted_dbs = sorted(user_dbs) + sorted(list(system_dbs))

            if database and str(database).strip():
                db_name = str(database).strip()
                try:
                    target_conn = mysql.connector.connect(
                        host=str(host).strip(),
                        port=int(port),
                        user=str(user).strip(),
                        password=str(password),
                        database=db_name,
                        connection_timeout=5
                    )
                    target_conn.close()
                    return True, f"Successfully connected to database '{db_name}' on {host}:{port}.", all_sorted_dbs
                except Exception as e_db:
                    return False, f"Server reachable, but cannot connect to database '{db_name}': {e_db}", all_sorted_dbs

            return True, f"Successfully connected to MySQL server on {host}:{port}. Found {len(all_sorted_dbs)} database(s).", all_sorted_dbs

        except Exception as e:
            logger.warning(f"test_connection_params error: {e}")
            return False, f"Connection failed: {e}", []

    def update_connection(
        self, host: str, port: int, user: str, password: str, database: str
    ) -> Tuple[bool, str]:
        """Switches active MySQL connection, creates database/tables if needed, and saves config."""
        if mysql is None:
            return False, "mysql-connector-python is not installed."

        clean_host = str(host).strip()
        clean_port = int(port)
        clean_user = str(user).strip()
        clean_pass = str(password)
        clean_db = str(database).strip()

        if not clean_host or not clean_user or not clean_db:
            return False, "Host, user, and database name cannot be empty."

        try:
            # 1. Ensure server is reachable and target database exists
            conn = mysql.connector.connect(
                host=clean_host,
                port=clean_port,
                user=clean_user,
                password=clean_pass,
                connection_timeout=5
            )
            cursor = conn.cursor()
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{clean_db}`")
            cursor.close()
            conn.close()

            # 2. Update config (preserve previous config on failure)
            prev_cfg = dict(self.mysql_config)
            new_cfg = {
                "host": clean_host,
                "port": clean_port,
                "user": clean_user,
                "password": clean_pass,
                "database": clean_db
            }
            self.mysql_config = new_cfg

            try:
                # 3. Test connecting directly to the database
                test_conn = self.get_raw_connection()
                test_conn.close()

                # 4. Initialize schema / create tables on this database
                self._create_tables()
            except Exception:
                self.mysql_config = prev_cfg
                raise

            # 5. Persist to disk configuration
            save_db_config(new_cfg)

            logger.info(f"Switched active database connection to '{clean_db}' at {clean_host}:{clean_port}")
            return True, f"Successfully connected to '{clean_db}' at {clean_host}:{clean_port}."

        except Exception as e:
            logger.error(f"Failed to update database connection: {e}")
            return False, f"Failed to connect to database: {e}"

    def get_table_counts(self) -> Dict[str, int]:
        """Returns row counts for core system tables."""
        tables = [
            "template_configuration",
            "subjects",
            "papers",
            "barcode_configuration",
            "projects",
            "project_configuration",
            "roles",
            "users",
            "pdf_records",
            "scripts",
            "ScanningMachines"
        ]
        counts = {}
        try:
            conn = self.get_raw_connection()
            cursor = conn.cursor()
            for tbl in tables:
                try:
                    cursor.execute(f"SELECT COUNT(*) FROM `{tbl}`")
                    row = cursor.fetchone()
                    counts[tbl] = int(row[0]) if row else 0
                except Exception:
                    # Also try Scripts with capital S if scripts failed
                    if tbl == "scripts":
                        try:
                            cursor.execute("SELECT COUNT(*) FROM `Scripts`")
                            row = cursor.fetchone()
                            counts[tbl] = int(row[0]) if row else 0
                            continue
                        except Exception:
                            pass
                    counts[tbl] = 0
            cursor.close()
            conn.close()
        except Exception as e:
            logger.warning(f"Error fetching table counts: {e}")
        return counts

    def sync_database(self) -> Dict[str, Any]:
        """Runs database verification, ensures all tables exist, and returns sync statistics."""
        try:
            # 1. Verify connection
            conn = self.get_raw_connection()
            conn.close()

            # 2. Run table creations / migrations check
            self._create_tables()

            # 3. Query table counts
            counts = self.get_table_counts()
            now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            return {
                "success": True,
                "database": self.mysql_config.get("database", ""),
                "host": self.mysql_config.get("host", ""),
                "port": self.mysql_config.get("port", 3306),
                "user": self.mysql_config.get("user", ""),
                "table_counts": counts,
                "message": f"Database '{self.mysql_config.get('database')}' synchronized and verified successfully.",
                "last_synced_at": now_str,
                "errors": []
            }
        except Exception as e:
            logger.error(f"sync_database failed: {e}")
            return {
                "success": False,
                "database": self.mysql_config.get("database", ""),
                "host": self.mysql_config.get("host", ""),
                "port": self.mysql_config.get("port", 3306),
                "user": self.mysql_config.get("user", ""),
                "table_counts": {},
                "message": f"Synchronization failed: {e}",
                "last_synced_at": "Failed",
                "errors": [str(e)]
            }


    def _create_tables(self):
        """Initializes database schema according to the OSM Scanner specifications."""
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS subjects (
                SubjectId INT PRIMARY KEY AUTO_INCREMENT,
                SubName VARCHAR(255) NOT NULL,
                SubCode VARCHAR(50) NOT NULL UNIQUE,
                UniversityId INT DEFAULT 1,
                Status BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS papers (
                PaperId INT PRIMARY KEY AUTO_INCREMENT,
                PaperCode VARCHAR(255) NOT NULL,
                PaperName TEXT NOT NULL,
                PaperNumber INT DEFAULT 1,
                MaxMarks DECIMAL(10, 2) DEFAULT 100.00,
                TotalQuestions INT DEFAULT 10,
                Description TEXT,
                IsActive BOOLEAN DEFAULT TRUE,
                UniversityId INT DEFAULT 1,
                CreatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                UpdatedAt DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_papers_code (PaperCode)
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS barcode_configuration (
                BarcodeId INT PRIMARY KEY AUTO_INCREMENT,
                Barcode VARCHAR(255) NOT NULL,
                prefix VARCHAR(50) DEFAULT 'EXAM',
                suffix VARCHAR(50) DEFAULT '001',
                subject_code VARCHAR(50) DEFAULT 'CS-201',
                Status BOOLEAN DEFAULT TRUE,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_bc_barcode (Barcode)
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS barcode_configurations (
                id INT AUTO_INCREMENT PRIMARY KEY,
                paper_code TINYINT(1) NOT NULL DEFAULT 1,
                bundle_number TINYINT(1) NOT NULL DEFAULT 1,
                barcode_rule_name VARCHAR(255) NOT NULL,
                barcode_symbology VARCHAR(50) NOT NULL DEFAULT 'Code 128',
                serial_digit INT NOT NULL DEFAULT 3,
                serial_start INT NOT NULL DEFAULT 1,
                stamp_position VARCHAR(50) NOT NULL DEFAULT 'TOP_RIGHT',
                page_stamping_pattern VARCHAR(255) NOT NULL DEFAULT '{PAPER_CODE}-{BUNDLE_NO}-{SERIAL}-P{PAGE:02d}'
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS template_configuration (
                template_id INT PRIMARY KEY AUTO_INCREMENT,
                template_name VARCHAR(255) NOT NULL,
                barcode_dimensions VARCHAR(100),
                page_dimension VARCHAR(100) DEFAULT 'A4',
                page_no_position VARCHAR(100),
                barcode_position VARCHAR(100) DEFAULT 'Top-Right',
                total_pages INT NOT NULL DEFAULT 32,
                page_range VARCHAR(100) DEFAULT '1-32',
                has_barcode BOOLEAN DEFAULT TRUE,
                has_page_number BOOLEAN DEFAULT TRUE,
                skip_pages INT DEFAULT 0,
                blur_area VARCHAR(100) DEFAULT NULL,
                blur_pages_count INT DEFAULT 1,
                dpi INT DEFAULT 300,
                quality INT DEFAULT 90,
                brightness INT DEFAULT 0,
                brightness_pages VARCHAR(100) DEFAULT 'ALL',
                status BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                ProjectId INT PRIMARY KEY AUTO_INCREMENT,
                ProjectName VARCHAR(255) NOT NULL,
                Description TEXT,
                SessionId INT DEFAULT 1,
                UniversityId INT DEFAULT 1,
                IsActive TINYINT(1) DEFAULT 1,
                Status BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                CreatedAt DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS project_configuration (
                ProjectConfigId INT PRIMARY KEY AUTO_INCREMENT,
                ProjectId INT NOT NULL,
                TemplateId INT,
                BarcodeId INT,
                ProjectPaperId INT,
                input_folder VARCHAR(500),
                output_folder VARCHAR(500),
                status BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                FOREIGN KEY (ProjectId) REFERENCES projects(ProjectId) ON DELETE CASCADE,
                FOREIGN KEY (TemplateId) REFERENCES template_configuration(template_id) ON DELETE SET NULL
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS ScanningMachines (
                MachineId CHAR(36) PRIMARY KEY,
                MachineName VARCHAR(100),
                IPAddress VARCHAR(45),
                IsActive BOOLEAN DEFAULT TRUE,
                RegisteredAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                LastSeenAt DATETIME NULL
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS operators (
                id CHAR(36) PRIMARY KEY,
                name VARCHAR(255) NOT NULL,
                email VARCHAR(255) NULL,
                workstation_id VARCHAR(100) DEFAULT 'OPERATOR',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)

            # Local scanned booklet records table (pdf_records).
            # Note: In central server database (osm), records reside in 'scripts' table, so pdf_records is not created on osm.
            if str(self.mysql_config.get("database", "")).lower() != "osm":
                cursor.execute("""
                CREATE TABLE IF NOT EXISTS pdf_records (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    pdf_id VARCHAR(36) DEFAULT NULL,
                    project_id INT DEFAULT NULL,
                    projectpaperid INT DEFAULT NULL,
                    pdf_name VARCHAR(255) NOT NULL,
                    pdf_location TEXT NOT NULL,
                    generated_barcode VARCHAR(255) NOT NULL,
                    inbuilt_barcode VARCHAR(255) DEFAULT NULL,
                    bundle_no VARCHAR(100) DEFAULT NULL,
                    user_id INT DEFAULT NULL,
                    total_pages INT DEFAULT 0,
                    status VARCHAR(50) DEFAULT 'pending',
                    sync_status INT DEFAULT 0,
                    synced_at DATETIME DEFAULT NULL,
                    sync_error TEXT DEFAULT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_pdf_generated_barcode (generated_barcode),
                    INDEX idx_pdf_inbuilt_barcode (inbuilt_barcode),
                    INDEX idx_pdf_project_id (project_id),
                    INDEX idx_pdf_projectpaperid (projectpaperid)
                );
                """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS projectpapers (
                Id INT AUTO_INCREMENT PRIMARY KEY,
                ProjectId INT NOT NULL,
                PaperId INT NOT NULL,
                CatchNo LONGTEXT,
                QuestionPaperPdfUrl LONGTEXT,
                IsActive TINYINT(1) DEFAULT 1,
                CreatedAt DATETIME(6) DEFAULT CURRENT_TIMESTAMP(6),
                UpdatedAt DATETIME(6) DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
                INDEX idx_pp_project (ProjectId),
                INDEX idx_pp_paper (PaperId)
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS roles (
                RoleId INT PRIMARY KEY AUTO_INCREMENT,
                RoleName VARCHAR(100) NOT NULL UNIQUE,
                Description VARCHAR(255) DEFAULT '',
                HierarchyLevel INT DEFAULT 4,
                IsActive BOOLEAN DEFAULT TRUE,
                Permissions JSON,
                CreatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                UpdatedAt DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                Id INT PRIMARY KEY AUTO_INCREMENT,
                Name VARCHAR(255) NOT NULL,
                Email VARCHAR(255) NOT NULL UNIQUE,
                PasswordHash VARCHAR(255) NOT NULL,
                UserType VARCHAR(50) DEFAULT 'Operator',
                Phone VARCHAR(50) DEFAULT '',
                Address TEXT,
                IsActive BOOLEAN DEFAULT TRUE,
                IsApproved BOOLEAN DEFAULT TRUE,
                CreatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                UpdatedAt DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS candidate_roster (
                roster_id INT PRIMARY KEY AUTO_INCREMENT,
                project_id INT DEFAULT NULL,
                paper_id INT DEFAULT NULL,
                roll_number VARCHAR(100) NOT NULL,
                candidate_name VARCHAR(255) DEFAULT '',
                exam_center_code VARCHAR(100) DEFAULT '',
                subject_code VARCHAR(100) DEFAULT '',
                category VARCHAR(50) DEFAULT 'REGULAR',
                attendance_status VARCHAR(50) DEFAULT 'PRESENT',
                scanned_barcode VARCHAR(100) DEFAULT NULL,
                is_scanned BOOLEAN DEFAULT FALSE,
                pdf_record_id INT DEFAULT NULL,
                scanned_at DATETIME DEFAULT NULL,
                status INT DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_roster_roll (roll_number),
                INDEX idx_roster_bc (scanned_barcode),
                INDEX idx_roster_proj (project_id)
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS master_question_papers (
                id INT PRIMARY KEY AUTO_INCREMENT,
                paper_id INT NOT NULL,
                paper_code VARCHAR(100) NOT NULL,
                subject_id INT DEFAULT NULL,
                question_paper_path VARCHAR(500) DEFAULT NULL,
                answer_key_path VARCHAR(500) DEFAULT NULL,
                marking_scheme_path VARCHAR(500) DEFAULT NULL,
                max_marks INT DEFAULT 100,
                total_questions INT DEFAULT 10,
                notes TEXT DEFAULT NULL,
                uploaded_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_mqp_paper (paper_id)
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS copy_receipts (
                id INT AUTO_INCREMENT PRIMARY KEY,
                project_id INT NOT NULL,
                projectpaperid INT DEFAULT NULL,
                paper_id INT DEFAULT NULL,
                paper_code VARCHAR(100) NOT NULL,
                paper_name VARCHAR(255) DEFAULT '',
                copies_received INT NOT NULL,
                create_bundles TINYINT(1) NOT NULL DEFAULT 1,
                bundle_quantity INT DEFAULT NULL,
                bundles_created INT NOT NULL DEFAULT 0,
                user_id INT DEFAULT NULL,
                remarks VARCHAR(255) DEFAULT '',
                received_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_cr_project (project_id),
                INDEX idx_cr_paper_code (paper_code),
                INDEX idx_cr_projectpaperid (projectpaperid)
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS copy_bundles (
                id INT AUTO_INCREMENT PRIMARY KEY,
                receipt_id INT NOT NULL,
                project_id INT NOT NULL,
                projectpaperid INT DEFAULT NULL,
                paper_code VARCHAR(100) NOT NULL,
                bundle_no VARCHAR(100) NOT NULL,
                bundle_sequence INT NOT NULL,
                copies_count INT NOT NULL,
                status VARCHAR(50) DEFAULT 'PENDING',
                user_id INT DEFAULT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_cb_receipt (receipt_id),
                INDEX idx_cb_project (project_id),
                INDEX idx_cb_paper_code (paper_code),
                INDEX idx_cb_bundle_no (bundle_no)
            );
            """)

            # Ensure new columns exist on existing tables (Non-destructive additive migration check)
            try:
                # Ensure ProjectPaperId exists (migrating from PaperId if needed)
                cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'ProjectPaperId'")
                if not cursor.fetchone():
                    cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'PaperId'")
                    if cursor.fetchone():
                        cursor.execute("ALTER TABLE project_configuration CHANGE COLUMN PaperId ProjectPaperId INT DEFAULT NULL")
                    else:
                        cursor.execute("ALTER TABLE project_configuration ADD COLUMN ProjectPaperId INT AFTER BarcodeId")
                cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'status'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE project_configuration ADD COLUMN status BOOLEAN DEFAULT TRUE")
                cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'updated_at'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE project_configuration ADD COLUMN updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP")
                cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'ocr_validation_mode'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE project_configuration ADD COLUMN ocr_validation_mode VARCHAR(50) DEFAULT 'on_scan'")

                # Check projects columns
                cursor.execute("SHOW COLUMNS FROM projects LIKE 'SessionId'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE projects ADD COLUMN SessionId INT DEFAULT 1")
                cursor.execute("SHOW COLUMNS FROM projects LIKE 'UniversityId'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE projects ADD COLUMN UniversityId INT DEFAULT 1")
                cursor.execute("SHOW COLUMNS FROM projects LIKE 'IsActive'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE projects ADD COLUMN IsActive TINYINT(1) DEFAULT 1")
                cursor.execute("SHOW COLUMNS FROM projects LIKE 'CreatedAt'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE projects ADD COLUMN CreatedAt DATETIME DEFAULT CURRENT_TIMESTAMP")

                # Check template_configuration
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'updated_at'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'blur_area'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN blur_area VARCHAR(100) DEFAULT NULL")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'blur_pages_count'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN blur_pages_count INT DEFAULT 1")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'barcode_position'")
                if not cursor.fetchone():
                    cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'barcode_availability'")
                    if cursor.fetchone():
                        cursor.execute("ALTER TABLE template_configuration CHANGE COLUMN barcode_availability barcode_position VARCHAR(100) DEFAULT 'Top-Right'")
                    else:
                        cursor.execute("ALTER TABLE template_configuration ADD COLUMN barcode_position VARCHAR(100) DEFAULT 'Top-Right'")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'dpi'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN dpi INT DEFAULT 300")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'quality'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN quality INT DEFAULT 90")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'brightness'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN brightness INT DEFAULT 0")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'brightness_pages'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN brightness_pages VARCHAR(100) DEFAULT 'ALL'")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'pages_per_image'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN pages_per_image INT DEFAULT 1")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'page_layout'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN page_layout VARCHAR(50) DEFAULT 'single'")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'auto_split_facing'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN auto_split_facing BOOLEAN DEFAULT FALSE")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'first_spread_inside_cover'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN first_spread_inside_cover BOOLEAN DEFAULT FALSE")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'ocr_validation_mode'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN ocr_validation_mode VARCHAR(50) DEFAULT 'on_scan'")
                cursor.execute("SHOW COLUMNS FROM template_configuration LIKE 'right_page_no_position'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE template_configuration ADD COLUMN right_page_no_position VARCHAR(255) DEFAULT NULL")

                # Check barcode_configuration for syntax mask, checksum algorithm, and roster cross-matching
                cursor.execute("SHOW COLUMNS FROM barcode_configuration LIKE 'barcode_mask'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE barcode_configuration ADD COLUMN barcode_mask VARCHAR(100) DEFAULT NULL")
                cursor.execute("SHOW COLUMNS FROM barcode_configuration LIKE 'checksum_algorithm'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE barcode_configuration ADD COLUMN checksum_algorithm VARCHAR(50) DEFAULT 'NONE'")
                cursor.execute("SHOW COLUMNS FROM barcode_configuration LIKE 'validate_roster'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE barcode_configuration ADD COLUMN validate_roster BOOLEAN DEFAULT TRUE")
                for legacy_col in (
                    "barcode_type", "stamp_position", "custom_format",
                    "include_paper_code", "include_bundle_no", "serial_start",
                    "serial_digits", "barcode_separator",
                ):
                    try:
                        cursor.execute(f"SHOW COLUMNS FROM barcode_configuration LIKE '{legacy_col}'")
                        if cursor.fetchone():
                            cursor.execute(f"ALTER TABLE barcode_configuration DROP COLUMN `{legacy_col}`")
                    except Exception:
                        pass

                # Ensure barcode_configurations has initial rows seeded from barcode_configuration if empty
                try:
                    cursor.execute("SELECT COUNT(*) FROM barcode_configurations")
                    bc_new_cnt_row = cursor.fetchone()
                    if (bc_new_cnt_row[0] if bc_new_cnt_row else 0) == 0:
                        cursor.execute("SELECT BarcodeId, Barcode, subject_code FROM barcode_configuration WHERE Status = 1 ORDER BY BarcodeId ASC")
                        legacy_bcs = cursor.fetchall()
                        for lbc in legacy_bcs:
                            lid, l_name, l_subj = lbc[0], lbc[1], lbc[2]
                            sym = l_subj if l_subj in ("Code 128", "QR Code", "Code 39", "EAN-13") else "Code 128"
                            cursor.execute(
                                "INSERT INTO barcode_configurations "
                                "(id, paper_code, bundle_number, barcode_rule_name, barcode_symbology, serial_digit, serial_start, stamp_position, page_stamping_pattern) "
                                "VALUES (%s, 1, 1, %s, %s, 3, 1, 'TOP_RIGHT', '{PAPER_CODE}-{BUNDLE_NO}-{SERIAL}-P{PAGE:02d}')",
                                (lid, l_name or f"RULE_{lid}", sym),
                            )
                except Exception as ex_seed_bc:
                    logger.debug(f"Seed barcode_configurations notice: {ex_seed_bc}")

                # Check subjects and paper_codes for updated_at and UniversityId
                cursor.execute("SHOW COLUMNS FROM subjects LIKE 'updated_at'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE subjects ADD COLUMN updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP")
                cursor.execute("SHOW COLUMNS FROM subjects LIKE 'UniversityId'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE subjects ADD COLUMN UniversityId VARCHAR(50) DEFAULT NULL")
                # Check operators
                cursor.execute("SHOW COLUMNS FROM operators LIKE 'workstation_id'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE operators ADD COLUMN workstation_id VARCHAR(100) DEFAULT 'OPERATOR'")

                # Check pdf_records for project_id, projectpaperid, total_pages, status, pdf_id (skip on osm server db)
                if str(self.mysql_config.get("database", "")).lower() != "osm":
                    cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'project_id'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE pdf_records ADD COLUMN project_id INT DEFAULT NULL")
                    cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'projectpaperid'")
                    if not cursor.fetchone():
                        cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'paper_id'")
                        if cursor.fetchone():
                            cursor.execute("ALTER TABLE pdf_records CHANGE COLUMN paper_id projectpaperid INT DEFAULT NULL")
                        else:
                            cursor.execute("ALTER TABLE pdf_records ADD COLUMN projectpaperid INT DEFAULT NULL")
                    else:
                        cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'paper_id'")
                        if cursor.fetchone():
                            try:
                                cursor.execute("UPDATE pdf_records SET projectpaperid = paper_id WHERE projectpaperid IS NULL AND paper_id IS NOT NULL")
                                cursor.execute("ALTER TABLE pdf_records DROP COLUMN paper_id")
                            except Exception as e_drop:
                                logger.warning(f"Could not drop legacy paper_id from pdf_records: {e_drop}")
                    try:
                        cursor.execute("SHOW INDEX FROM pdf_records WHERE Key_name = 'idx_pdf_projectpaperid'")
                        if not cursor.fetchone():
                            cursor.execute("SHOW INDEX FROM pdf_records WHERE Key_name = 'idx_pdf_paper_id'")
                            if cursor.fetchone():
                                cursor.execute("ALTER TABLE pdf_records RENAME INDEX idx_pdf_paper_id TO idx_pdf_projectpaperid")
                            else:
                                cursor.execute("ALTER TABLE pdf_records ADD INDEX idx_pdf_projectpaperid (projectpaperid)")
                    except Exception as e_idx:
                        logger.debug(f"Index migration check for pdf_records: {e_idx}")
                    cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'total_pages'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE pdf_records ADD COLUMN total_pages INT DEFAULT 0")
                    cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'status'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE pdf_records ADD COLUMN status VARCHAR(50) DEFAULT 'pending'")
                    else:
                        try:
                            cursor.execute("ALTER TABLE pdf_records MODIFY COLUMN status VARCHAR(50) DEFAULT 'pending'")
                        except Exception:
                            pass
                    cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'pdf_id'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE pdf_records ADD COLUMN pdf_id VARCHAR(36) DEFAULT NULL")
                    cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'sha256_hash'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE pdf_records ADD COLUMN sha256_hash VARCHAR(64) DEFAULT NULL")
                    cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'glare_score'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE pdf_records ADD COLUMN glare_score FLOAT DEFAULT 0.0")
                    cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'roster_matched'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE pdf_records ADD COLUMN roster_matched BOOLEAN DEFAULT FALSE")
                    cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'bundle_no'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE pdf_records ADD COLUMN bundle_no VARCHAR(100) DEFAULT NULL")
                    cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'user_id'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE pdf_records ADD COLUMN user_id INT DEFAULT NULL")
                    for drop_col in ("paper_code", "serial_no"):
                        try:
                            cursor.execute(f"SHOW COLUMNS FROM pdf_records LIKE '{drop_col}'")
                            if cursor.fetchone():
                                cursor.execute(f"ALTER TABLE pdf_records DROP COLUMN `{drop_col}`")
                        except Exception:
                            pass
            except Exception as e:
                logger.warning(f"Migration column check: {e}")

            conn.commit()
            self._seed_default_data(cursor, conn)
        except Exception as e:
            logger.error(f"Error creating tables: {e}")
        finally:
            cursor.close()
            conn.close()

    def _seed_default_data(self, cursor, conn):
        """Seeds initial standard data across all entities if not present."""
        try:
            # 1. Templates
            cursor.execute("SELECT COUNT(*) FROM template_configuration")
            row = cursor.fetchone()
            if (row[0] if row else 0) == 0:
                tpl_sql = """
                INSERT INTO template_configuration 
                (template_name, barcode_dimensions, page_dimension, page_no_position, barcode_position, total_pages, page_range, has_barcode, has_page_number, skip_pages, blur_area, blur_pages_count)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
                defaults_tpl = [
                    ("Test (Pages: 34, Range: 1-32)", "1200,100,600,200", "A4", "1850,120,350,160", "Top-Right", 34, "1-32", 1, 1, 1, "FULL", 1),
                    ("Standard 32-Page Booklet (Top-Right Page No)", "1200,100,600,200", "A4", "1850,120,350,160", "Top-Right", 32, "1-32", 1, 1, 1, "FULL", 1),
                    ("Standard 16-Page Booklet (Top-Right Page No)", "1200,100,600,200", "A4", "1850,120,350,160", "Top-Right", 16, "1-16", 1, 1, 1, "FULL", 1),
                    ("Standard 8-Page Booklet (Top-Center Page No)", "1000,100,600,200", "A4", "1000,120,350,160", "Top-Center", 8, "1-8", 1, 1, 0, "FULL", 1),
                ]
                for item in defaults_tpl:
                    cursor.execute(tpl_sql, item)
                conn.commit()
            else:
                cursor.execute("UPDATE template_configuration SET blur_area = 'FULL', blur_pages_count = 1 WHERE blur_area IS NULL OR blur_area = ''")
                conn.commit()

            # 2. Subjects
            cursor.execute("SELECT COUNT(*) FROM subjects")
            row = cursor.fetchone()
            if (row[0] if row else 0) == 0:
                sub_sql = "INSERT INTO subjects (SubName, SubCode, Status) VALUES (%s, %s, %s)"
                defaults_sub = [
                    ("TestSubject_C382BBEC", "TSTE85F", 1),
                    ("Computer Science & Engineering", "CS-201", 1),
                    ("Engineering Mathematics IV", "MATH-401", 1),
                    ("Physics & Thermodynamics", "PHY-102", 1),
                    ("Electrical Circuit Analysis", "EE-302", 1),
                ]
                for item in defaults_sub:
                    cursor.execute(sub_sql, item)
                conn.commit()

            # 3. Papers Master
            cursor.execute("SELECT COUNT(*) FROM papers")
            row = cursor.fetchone()
            if (row[0] if row else 0) == 0:
                paper_sql = "INSERT INTO papers (PaperCode, PaperName, IsActive) VALUES (%s, %s, %s)"
                defaults_papers = [
                    ("1R1194", "Monitored didactic knowledge user", 1),
                    ("2K9041", "Advanced Engineering & Analysis", 1),
                    ("3M7720", "Applied Sciences Standard Sheet", 1),
                    ("4X8832", "Computer Science General Theory", 1),
                ]
                for item in defaults_papers:
                    cursor.execute(paper_sql, item)
                conn.commit()

            # 4. Barcodes
            cursor.execute("SELECT COUNT(*) FROM barcode_configuration")
            row = cursor.fetchone()
            if (row[0] if row else 0) == 0:
                bc_sql = "INSERT INTO barcode_configuration (Barcode, subject_code, prefix, suffix, Status) VALUES (%s, %s, %s, %s, %s)"
                defaults_bc = [
                    ("123", "CS-201", "EXAM", "001", 1),
                    ("456", "MATH-401", "MATH", "001", 1),
                    ("789", "PHY-102", "PHY", "001", 1),
                    ("101", "EE-302", "ENG", "001", 1),
                ]
                for item in defaults_bc:
                    cursor.execute(bc_sql, item)
                conn.commit()

            # 5. Projects
            cursor.execute("SELECT COUNT(*) FROM projects")
            row = cursor.fetchone()
            if (row[0] if row else 0) == 0:
                prj_sql = "INSERT INTO projects (ProjectName, Description, Status) VALUES (%s, %s, %s)"
                defaults_prj = [
                    ("TestProject_2A098090", "OSM Examination Digitization Project", 1),
                    ("EXAM_EVAL_2026", "Semester End Examination 2026", 1),
                ]
                for item in defaults_prj:
                    cursor.execute(prj_sql, item)
                conn.commit()

            # 6. Project Configuration
            cursor.execute("SELECT COUNT(*) FROM project_configuration")
            row = cursor.fetchone()
            if (row[0] if row else 0) == 0:
                cursor.execute("SELECT ProjectId FROM projects ORDER BY ProjectId ASC LIMIT 1")
                p_row = cursor.fetchone()
                p_id = p_row[0] if p_row else 1

                cursor.execute("SELECT template_id FROM template_configuration ORDER BY template_id ASC LIMIT 1")
                t_row = cursor.fetchone()
                t_id = t_row[0] if t_row else 1

                cursor.execute("SELECT BarcodeId FROM barcode_configuration ORDER BY BarcodeId ASC LIMIT 1")
                b_row = cursor.fetchone()
                b_id = b_row[0] if b_row else 1

                cursor.execute("SELECT Id FROM projectpapers ORDER BY Id ASC LIMIT 1")
                pp_row = cursor.fetchone()
                pp_id = pp_row[0] if pp_row else 1

                default_in = os.path.join(os.path.expanduser("~"), "Documents", "CzurDoc", "sources").replace("\\", "/")
                default_out = f"OSM/{p_id}/{pp_id}/copies"
                cfg_sql = """
                INSERT INTO project_configuration 
                (ProjectId, TemplateId, BarcodeId, ProjectPaperId, input_folder, output_folder, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """
                cursor.execute(cfg_sql, (p_id, t_id, b_id, pp_id, default_in, default_out, 1))
                conn.commit()

            # 7. Seed Roles & Users if empty
            cursor.execute("SELECT COUNT(*) FROM roles")
            r_count = cursor.fetchone()[0]
            if r_count == 0:
                import json
                all_perms = [
                    "CREATE_PROJECT", "READ_PROJECT", "UPDATE_PROJECT", "DELETE_PROJECT",
                    "CREATE_PAPER", "READ_PAPER", "UPDATE_PAPER", "DELETE_PAPER",
                    "CREATE_SUBJECT", "READ_SUBJECT", "UPDATE_SUBJECT", "DELETE_SUBJECT",
                    "CREATE_SCRIPT", "READ_SCRIPT", "UPDATE_SCRIPT", "DELETE_SCRIPT",
                    "MANAGE_TEMPLATES", "MANAGE_BARCODES", "SCANNER_CONTROL", "HOTFOLDER_AUTOMATION",
                    "MANAGE_SETTINGS", "CREATE_USER", "READ_USER", "UPDATE_USER", "DELETE_USER",
                    "CREATE_ROLE", "READ_ROLE", "UPDATE_ROLE", "DELETE_ROLE", "VIEW_REPORTS", "EXPORT_REPORTS", "VIEW_LOGS"
                ]
                op_perms = [
                    "READ_PROJECT", "READ_PAPER", "READ_SUBJECT", "CREATE_SCRIPT", "READ_SCRIPT",
                    "UPDATE_SCRIPT", "MANAGE_TEMPLATES", "MANAGE_BARCODES", "SCANNER_CONTROL", "HOTFOLDER_AUTOMATION",
                    "VIEW_REPORTS"
                ]
                coord_perms = [
                    "CREATE_PROJECT", "READ_PROJECT", "UPDATE_PROJECT", "CREATE_PAPER", "READ_PAPER",
                    "CREATE_SUBJECT", "READ_SUBJECT", "CREATE_SCRIPT", "READ_SCRIPT", "UPDATE_SCRIPT",
                    "VIEW_REPORTS", "EXPORT_REPORTS", "READ_USER", "CREATE_USER"
                ]
                roles_to_seed = [
                    (1, "Admin", "Full system access and administrator privileges", 1, 1, json.dumps(all_perms)),
                    (2, "Coordinator", "Manages exam evaluations, scripts, and examiner allocations", 2, 1, json.dumps(coord_perms)),
                    (3, "Examiner", "Evaluates assigned answer scripts and submits marks", 3, 1, json.dumps(["READ_SCRIPT", "VIEW_REPORTS"])),
                    (4, "Operator", "Scans answer booklets, manages queues, and handles document ingestion", 4, 1, json.dumps(op_perms)),
                    (5, "Viewer", "Read-only access to view exam reports and statistics", 5, 1, json.dumps(["READ_PAPER", "READ_SCRIPT", "VIEW_REPORTS"]))
                ]
                r_sql = "INSERT INTO roles (RoleId, RoleName, Description, HierarchyLevel, IsActive, Permissions) VALUES (%s, %s, %s, %s, %s, %s)"
                cursor.executemany(r_sql, roles_to_seed)
                conn.commit()

            cursor.execute("SELECT COUNT(*) FROM users")
            u_count = cursor.fetchone()[0]
            if u_count == 0:
                logger.info("No users found in database. Initial administrator creation required on setup.")

            conn.commit()
            logger.info("Database initialized & seeded with standard OSM Masters and Roles.")
        except Exception as e:
            logger.warning(f"Could not seed default data: {e}")

    # -------------------------------------------------------------
    # Generic Helpers
    # -------------------------------------------------------------
    def _fetch_all(self, query: str, params: Tuple = ()) -> List[Dict[str, Any]]:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        results = []
        try:
            cursor.execute(query, params)
            rows = cursor.fetchall()
            cols = [desc[0] for desc in cursor.description]
            for r in rows:
                results.append(dict(zip(cols, r)))
        finally:
            cursor.close()
            conn.close()
        return results

    def _fetch_one(self, query: str, params: Tuple = ()) -> Optional[Dict[str, Any]]:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(query, params)
            row = cursor.fetchone()
            if not row:
                return None
            cols = [desc[0] for desc in cursor.description]
            return dict(zip(cols, row))
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # Template CRUD
    # -------------------------------------------------------------
    def get_templates(self) -> List[Dict[str, Any]]:
        rows = self._fetch_all("SELECT * FROM template_configuration WHERE status = 1 ORDER BY template_id DESC")
        for r in rows:
            if "barcode_position" in r and "barcode_availability" not in r:
                r["barcode_availability"] = r["barcode_position"]
            if r.get("dpi") is None:
                r["dpi"] = 300
            if r.get("quality") is None:
                r["quality"] = 90
            if r.get("brightness") is None:
                r["brightness"] = 0
            if not r.get("brightness_pages"):
                r["brightness_pages"] = "ALL"
            if r.get("pages_per_image") is None:
                r["pages_per_image"] = 1
            if not r.get("page_layout"):
                r["page_layout"] = "facing_spread" if r.get("pages_per_image") == 2 else "single"
            if r.get("auto_split_facing") is None:
                r["auto_split_facing"] = (r.get("pages_per_image") == 2)
            if r.get("first_spread_inside_cover") is None:
                r["first_spread_inside_cover"] = False
            if not r.get("ocr_validation_mode"):
                r["ocr_validation_mode"] = "on_scan" if r.get("has_page_number", 1) else "off"
            if not r.get("right_page_no_position"):
                r["right_page_no_position"] = None
        return rows

    def get_template_by_id(self, template_id: int) -> Optional[Dict[str, Any]]:
        r = self._fetch_one("SELECT * FROM template_configuration WHERE template_id = %s", (template_id,))
        if r:
            if "barcode_position" in r and "barcode_availability" not in r:
                r["barcode_availability"] = r["barcode_position"]
            if r.get("dpi") is None:
                r["dpi"] = 300
            if r.get("quality") is None:
                r["quality"] = 90
            if r.get("brightness") is None:
                r["brightness"] = 0
            if not r.get("brightness_pages"):
                r["brightness_pages"] = "ALL"
            if r.get("pages_per_image") is None:
                r["pages_per_image"] = 1
            if not r.get("page_layout"):
                r["page_layout"] = "facing_spread" if r.get("pages_per_image") == 2 else "single"
            if r.get("auto_split_facing") is None:
                r["auto_split_facing"] = (r.get("pages_per_image") == 2)
            if r.get("first_spread_inside_cover") is None:
                r["first_spread_inside_cover"] = False
            if not r.get("ocr_validation_mode"):
                r["ocr_validation_mode"] = "on_scan" if r.get("has_page_number", 1) else "off"
            if not r.get("right_page_no_position"):
                r["right_page_no_position"] = None
        return r

    def save_template(self, data: Dict[str, Any]) -> int:
        tpl_id = data.get("template_id")
        if tpl_id and int(tpl_id) > 0:
            self.update_template(int(tpl_id), data)
            return int(tpl_id)

        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            sql = """
            INSERT INTO template_configuration 
            (template_name, barcode_dimensions, page_dimension, page_no_position, barcode_position, total_pages, page_range, has_barcode, has_page_number, skip_pages, blur_area, blur_pages_count, dpi, quality, brightness, brightness_pages, pages_per_image, page_layout, auto_split_facing, first_spread_inside_cover, ocr_validation_mode, right_page_no_position, sample_images, status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            """
            pages_per_img = int(data.get("pages_per_image", 1) or 1)
            layout_str = str(data.get("page_layout") or ("facing_spread" if pages_per_img == 2 else "single"))
            ocr_mode = str(data.get("ocr_validation_mode") or ("on_scan" if data.get("has_page_number", True) else "off"))
            values = (
                data.get("template_name", "Untitled Template"),
                data.get("barcode_dimensions", "1200,100,600,200"),
                data.get("page_dimension", "A4"),
                data.get("page_no_position", "1850,150,300,150"),
                data.get("barcode_position") or data.get("barcode_availability", "Top-Right"),
                int(data.get("total_pages", 32)),
                data.get("page_range", "1-32"),
                1 if (data.get("has_barcode", True) and ocr_mode != "off") else (1 if data.get("has_barcode", True) else 0),
                1 if (ocr_mode != "off" and data.get("has_page_number", True)) else 0,
                int(data.get("skip_pages", 0)),
                data.get("blur_area"),
                int(data.get("blur_pages_count", 1)),
                int(data.get("dpi", 300) or 300),
                int(data.get("quality", 90) or 90),
                int(data.get("brightness", 0) or 0),
                str(data.get("brightness_pages", "ALL") or "ALL"),
                pages_per_img,
                layout_str,
                1 if data.get("auto_split_facing", False) else 0,
                1 if data.get("first_spread_inside_cover", False) else 0,
                ocr_mode,
                data.get("right_page_no_position"),
                data.get("sample_images"),
                1
            )
            cursor.execute(sql, values)
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()



    def update_template(self, template_id: int, data: Dict[str, Any]) -> bool:
        # Preserve existing template columns when callers pass partial update payloads
        existing = self.get_template_by_id(int(template_id))
        if existing:
            merged = dict(existing)
            merged.update(data or {})
            data = merged

        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            sql = """
            UPDATE template_configuration SET
                template_name = %s,
                barcode_dimensions = %s,
                page_dimension = %s,
                page_no_position = %s,
                barcode_position = %s,
                total_pages = %s,
                page_range = %s,
                has_barcode = %s,
                has_page_number = %s,
                skip_pages = %s,
                blur_area = %s,
                blur_pages_count = %s,
                dpi = %s,
                quality = %s,
                brightness = %s,
                brightness_pages = %s,
                pages_per_image = %s,
                page_layout = %s,
                auto_split_facing = %s,
                first_spread_inside_cover = %s,
                ocr_validation_mode = %s,
                right_page_no_position = %s,
                sample_images = COALESCE(%s, sample_images),
                updated_at = NOW()
            WHERE template_id = %s
            """
            pages_per_img = int(data.get("pages_per_image", 1) or 1)
            layout_str = str(data.get("page_layout") or ("facing_spread" if pages_per_img == 2 else "single"))
            ocr_mode = str(data.get("ocr_validation_mode") or ("on_scan" if data.get("has_page_number", True) else "off"))
            values = (
                data.get("template_name", "Untitled Template"),
                data.get("barcode_dimensions", "1200,100,600,200"),
                data.get("page_dimension", "A4"),
                data.get("page_no_position", "1850,150,300,150"),
                data.get("barcode_position") or data.get("barcode_availability", "Top-Right"),
                int(data.get("total_pages", 32)),
                data.get("page_range", "1-32"),
                1 if data.get("has_barcode", True) else 0,
                1 if (ocr_mode != "off" and data.get("has_page_number", True)) else 0,
                int(data.get("skip_pages", 0)),
                data.get("blur_area"),
                int(data.get("blur_pages_count", 1)),
                int(data.get("dpi", 300) or 300),
                int(data.get("quality", 90) or 90),
                int(data.get("brightness", 0) or 0),
                str(data.get("brightness_pages", "ALL") or "ALL"),
                pages_per_img,
                layout_str,
                1 if data.get("auto_split_facing", False) else 0,
                1 if data.get("first_spread_inside_cover", False) else 0,
                ocr_mode,
                data.get("right_page_no_position"),
                data.get("sample_images"),
                int(template_id)
            )
            cursor.execute(sql, values)
            conn.commit()
            return cursor.rowcount > 0
        finally:
            cursor.close()
            conn.close()

    def delete_template(self, template_id: int) -> bool:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("UPDATE template_configuration SET status = 0 WHERE template_id = %s", (int(template_id),))
            conn.commit()
            return cursor.rowcount > 0
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # Subjects Master CRUD
    # -------------------------------------------------------------
    def get_subjects(self) -> List[Dict[str, Any]]:
        return self._fetch_all("SELECT * FROM subjects WHERE Status = 1 ORDER BY SubjectId ASC")

    def save_subject(self, sub_name: str, sub_code: str) -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            try:
                cursor.execute(
                    "INSERT INTO subjects (SubName, SubCode, Status, created_at, updated_at) VALUES (%s, %s, 1, NOW(), NOW())",
                    (sub_name, sub_code)
                )
            except Exception:
                cursor.execute(
                    "INSERT INTO subjects (SubName, SubCode, Status) VALUES (%s, %s, 1)",
                    (sub_name, sub_code)
                )
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()



    # -------------------------------------------------------------
    # Paper Codes Master CRUD
    # -------------------------------------------------------------
    def get_paper_codes(self) -> List[Dict[str, Any]]:
        return self._fetch_all("SELECT PaperId, PaperCode, PaperName, IsActive as Status FROM papers WHERE IsActive = 1 ORDER BY PaperId ASC")

    def get_project_papers(self, project_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Retrieves project papers joined with papers to map PaperId to PaperCode and PaperName.
        First gets the paper id by which project is selected in projectpapers (where ProjectId matches),
        then gets the PaperName and PaperCode from papers table.
        The dropdown binds ProjectPaperId (Id from projectpapers).
        If project_id is provided, filters strictly for that specific project.
        """
        try:
            if project_id is not None and int(project_id) > 0:
                q = """
                SELECT 
                    pp.Id AS ProjectPaperId,
                    pp.Id,
                    pp.ProjectId,
                    pp.PaperId,
                    pp.CatchNo,
                    COALESCE(p.PaperCode, '') AS PaperCode,
                    COALESCE(p.PaperName, '') AS PaperName,
                    pp.IsActive AS Status
                FROM projectpapers pp
                INNER JOIN papers p ON pp.PaperId = p.PaperId
                WHERE pp.IsActive = 1 AND pp.ProjectId = %s
                ORDER BY pp.Id ASC
                """
                return self._fetch_all(q, (int(project_id),))
            else:
                q = """
                SELECT 
                    pp.Id AS ProjectPaperId,
                    pp.Id,
                    pp.ProjectId,
                    pp.PaperId,
                    pp.CatchNo,
                    COALESCE(p.PaperCode, '') AS PaperCode,
                    COALESCE(p.PaperName, '') AS PaperName,
                    pp.IsActive AS Status
                FROM projectpapers pp
                INNER JOIN papers p ON pp.PaperId = p.PaperId
                WHERE pp.IsActive = 1
                ORDER BY pp.Id ASC
                """
                return self._fetch_all(q)
        except Exception as ex:
            logger.error(f"get_project_papers error: {ex}")
            return []

    def save_project_paper(self, project_id: int, paper_id: int, catch_no: str = "") -> int:
        """Adds a project-paper mapping to projectpapers."""
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            q = """
            INSERT INTO projectpapers (ProjectId, PaperId, CatchNo, IsActive, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, 1, NOW(), NOW())
            """
            cursor.execute(q, (project_id, paper_id, catch_no))
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()



    def save_paper_code(self, paper_code: str, paper_name: str, project_id: Optional[int] = None) -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO papers (PaperCode, PaperName, IsActive, CreatedAt, UpdatedAt) VALUES (%s, %s, 1, NOW(), NOW())",
                (paper_code, paper_name)
            )
            paper_id = cursor.lastrowid

            # Link into projectpapers if project_id is given
            proj_paper_id = paper_id
            if project_id and int(project_id) > 0:
                try:
                    cursor.execute(
                        "INSERT INTO projectpapers (ProjectId, PaperId, CatchNo, IsActive, CreatedAt, UpdatedAt) VALUES (%s, %s, '', 1, NOW(), NOW())",
                        (int(project_id), paper_id)
                    )
                    proj_paper_id = cursor.lastrowid
                except Exception as ex_pp:
                    logger.warning(f"Could not link new paper to projectpapers: {ex_pp}")

            conn.commit()
            return proj_paper_id
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # Barcodes Master CRUD
    # -------------------------------------------------------------
    def get_barcodes(self) -> List[Dict[str, Any]]:
        try:
            bcs_raw = self._fetch_all(
                "SELECT id AS BarcodeId, "
                "barcode_rule_name AS BarcodeText, "
                "barcode_symbology AS BarcodeType, "
                "'' AS Prefix, "
                "stamp_position AS Position, "
                "page_stamping_pattern AS CustomFormat, "
                "paper_code AS IncludePaperCode, "
                "bundle_number AS IncludeBundleNo, "
                "serial_digit AS SerialDigits, "
                "serial_start AS SerialStart, "
                "1 AS Status "
                "FROM barcode_configurations ORDER BY id ASC"
            )
            if bcs_raw:
                return bcs_raw
        except Exception:
            pass
        return []

    def save_barcode(
        self,
        barcode_text: str,
        barcode_type: str,
        prefix: str = "",
        position: str = "TOP_RIGHT",
        custom_format: str = "{PAPER_CODE}-{BUNDLE_NO}-{SERIAL}-P{PAGE:02d}",
        barcode_id: Optional[int] = None,
        include_paper_code: bool = True,
        include_bundle_no: bool = True,
        serial_start: int = 1,
        serial_digits: int = 3,
        separator: str = "-"
    ) -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        s_digits = max(1, min(8, int(serial_digits or 3)))
        s_start = max(1, int(serial_start or 1))
        inc_pc = 1 if include_paper_code else 0
        inc_bn = 1 if include_bundle_no else 0
        try:
            if barcode_id:
                cursor.execute(
                    "UPDATE barcode_configurations SET "
                    "paper_code=%s, bundle_number=%s, barcode_rule_name=%s, barcode_symbology=%s, "
                    "serial_digit=%s, serial_start=%s, stamp_position=%s, page_stamping_pattern=%s "
                    "WHERE id=%s",
                    (
                        inc_pc, inc_bn, barcode_text, barcode_type,
                        s_digits, s_start, position, custom_format, int(barcode_id)
                    )
                )
                conn.commit()
                return int(barcode_id)

            cursor.execute(
                "INSERT INTO barcode_configurations "
                "(paper_code, bundle_number, barcode_rule_name, barcode_symbology, serial_digit, serial_start, stamp_position, page_stamping_pattern) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    inc_pc, inc_bn, barcode_text, barcode_type,
                    s_digits, s_start, position, custom_format
                )
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()



    # -------------------------------------------------------------
    # Projects CRUD
    # -------------------------------------------------------------
    def get_projects(self, active_only: bool = True) -> List[Dict[str, Any]]:
        where_clause = "WHERE (COALESCE(IsActive, 1) = 1 AND COALESCE(Status, 1) = 1)" if active_only else ""
        try:
            return self._fetch_all(f"SELECT ProjectId, ProjectName, COALESCE(IsActive, Status, 1) as IsActive, COALESCE(Status, IsActive, 1) as Status FROM projects {where_clause} ORDER BY ProjectId ASC")
        except Exception:
            return self._fetch_all(f"SELECT * FROM projects {where_clause} ORDER BY ProjectId ASC")

    def get_all_projects_with_details(self) -> List[Dict[str, Any]]:
        query = """
        SELECT p.ProjectId, p.ProjectName,
               COALESCE(p.IsActive, p.Status, 1) AS IsActive,
               COALESCE(p.Status, p.IsActive, 1) AS Status,
               pc.ProjectConfigId, pc.input_folder, pc.output_folder,
               COALESCE(pap.PaperCode, '') AS PaperCode,
               COALESCE(pap.PaperName, '') AS PaperName,
               t.template_name, t.total_pages,
               COALESCE(bc.barcode_rule_name, '') AS BarcodeText
        FROM projects p
        LEFT JOIN (
            SELECT pc1.*
            FROM project_configuration pc1
            INNER JOIN (
                SELECT ProjectId, MAX(ProjectConfigId) as max_id
                FROM project_configuration
                GROUP BY ProjectId
            ) pc2 ON pc1.ProjectId = pc2.ProjectId AND pc1.ProjectConfigId = pc2.max_id
        ) pc ON p.ProjectId = pc.ProjectId
        LEFT JOIN projectpapers pp ON pc.ProjectPaperId = pp.Id
        LEFT JOIN papers pap ON pp.PaperId = pap.PaperId
        LEFT JOIN template_configuration t ON pc.TemplateId = t.template_id
        LEFT JOIN barcode_configurations bc ON pc.BarcodeId = bc.id
        ORDER BY p.ProjectId ASC
        """
        try:
            return self._fetch_all(query)
        except Exception as e:
            logger.warning(f"get_all_projects_with_details fallback: {e}")
            try:
                simple_q = """
                SELECT p.ProjectId, p.ProjectName,
                       COALESCE(p.IsActive, p.Status, 1) AS IsActive,
                       COALESCE(p.Status, p.IsActive, 1) AS Status,
                       pc.ProjectConfigId, pc.input_folder, pc.output_folder,
                       t.template_name, t.total_pages
                FROM projects p
                LEFT JOIN project_configuration pc ON p.ProjectId = pc.ProjectId
                LEFT JOIN template_configuration t ON pc.TemplateId = t.template_id
                ORDER BY p.ProjectId ASC
                """
                return self._fetch_all(simple_q)
            except Exception as e2:
                logger.warning(f"get_all_projects_with_details simple fallback: {e2}")
                return self.get_projects()

    def get_project_by_id(self, project_id: int) -> Optional[Dict[str, Any]]:
        return self._fetch_one("SELECT * FROM projects WHERE ProjectId = %s", (project_id,))

    def update_project_status(self, project_id: int, is_active: bool) -> bool:
        """Updates project status (Active / Inactive) in projects table."""
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        val = 1 if is_active else 0
        try:
            cursor.execute(
                "UPDATE projects SET IsActive = %s, Status = %s WHERE ProjectId = %s",
                (val, val, project_id)
            )
            conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error updating project status for ProjectId {project_id}: {e}")
            return False
        finally:
            cursor.close()
            conn.close()

    def save_project(self, project_name: str, description: str = "", is_active: bool = True) -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        val = 1 if is_active else 0
        try:
            try:
                cursor.execute(
                    "INSERT INTO projects (ProjectName, Description, SessionId, UniversityId, IsActive, Status, CreatedAt) VALUES (%s, %s, 1, 1, %s, %s, NOW())",
                    (project_name, description, val, val)
                )
            except Exception:
                try:
                    cursor.execute(
                        "INSERT INTO projects (ProjectName, SessionId, UniversityId, IsActive, Status, CreatedAt) VALUES (%s, 1, 1, %s, %s, NOW())",
                        (project_name, val, val)
                    )
                except Exception:
                    cursor.execute(
                        "INSERT INTO projects (ProjectName, Description, Status, IsActive) VALUES (%s, %s, %s, %s)",
                        (project_name, description, val, val)
                    )
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()

    def update_project(self, project_id: int, project_name: str, description: str = "", is_active: bool = True) -> bool:
        """Updates project details in projects table."""
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        val = 1 if is_active else 0
        try:
            try:
                cursor.execute(
                    "UPDATE projects SET ProjectName = %s, Description = %s, IsActive = %s, Status = %s WHERE ProjectId = %s",
                    (project_name, description, val, val, project_id)
                )
            except Exception:
                cursor.execute(
                    "UPDATE projects SET ProjectName = %s, IsActive = %s, Status = %s WHERE ProjectId = %s",
                    (project_name, val, val, project_id)
                )
            conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error updating project {project_id}: {e}")
            return False
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # Project Configuration CRUD
    # -------------------------------------------------------------
    def get_project_configuration(self, project_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        base_q = """
        SELECT pc.ProjectConfigId, pc.ProjectId, pc.TemplateId, pc.BarcodeId, pc.ProjectPaperId,
               pc.input_folder, pc.output_folder, pc.ocr_validation_mode,
               pc.status, pc.created_at, pc.updated_at,
               p.ProjectName,
               t.template_name, t.total_pages, t.page_range, COALESCE(t.ocr_validation_mode, 'on_scan') AS template_ocr_mode,
               COALESCE(b.barcode_rule_name, 'PAPER_BUNDLE_SERIAL_STD') AS BarcodeText,
               COALESCE(b.barcode_symbology, 'Code 128') AS BarcodeType,
               '' AS BarcodePrefix,
               COALESCE(b.stamp_position, 'TOP_RIGHT') AS BarcodePosition,
               COALESCE(b.page_stamping_pattern, '{PAPER_CODE}-{BUNDLE_NO}-{SERIAL}-P{PAGE:02d}') AS BarcodeFormat,
               COALESCE(pap.PaperCode, '') AS PaperCode,
               COALESCE(pap.PaperName, '') AS PaperName
        FROM project_configuration pc
        LEFT JOIN projects p ON pc.ProjectId = p.ProjectId
        LEFT JOIN template_configuration t ON pc.TemplateId = t.template_id
        LEFT JOIN barcode_configurations b ON pc.BarcodeId = b.id
        LEFT JOIN projectpapers pp ON pc.ProjectPaperId = pp.Id
        LEFT JOIN papers pap ON pp.PaperId = pap.PaperId
        """
        def _enrich(row_dict):
            if not row_dict:
                return row_dict
            ppid = row_dict.get("ProjectPaperId")
            row_dict["PaperId"] = ppid
            row_dict["paper_id"] = ppid
            row_dict["project_paper_id"] = ppid
            mode = row_dict.get("ocr_validation_mode") or row_dict.get("template_ocr_mode") or "on_scan"
            row_dict["ocr_validation_mode"] = mode
            row_dict["enable_ocr_validation"] = (mode != "off")
            row_dict["enable_manual_correction"] = True
            return row_dict

        if project_id is not None:
            where_clause = "WHERE pc.ProjectId = %s"
            q = f"{base_q} {where_clause} ORDER BY pc.ProjectConfigId DESC LIMIT 1"
            res = self._fetch_one(q, (project_id,))
            if res:
                return _enrich(res)
            return None
        
        # Fallback to most recently saved/updated configuration only if project_id was not provided
        q = f"{base_q} ORDER BY COALESCE(pc.updated_at, pc.created_at) DESC, pc.ProjectConfigId DESC LIMIT 1"
        res = self._fetch_one(q)
        if res:
            return _enrich(res)

        fallback = self._fetch_one("SELECT * FROM project_configuration ORDER BY COALESCE(updated_at, created_at) DESC, ProjectConfigId DESC LIMIT 1")
        return _enrich(fallback)

    def save_project_configuration(self, data: Dict[str, Any]) -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            project_id = int(data.get("project_id", 1))
            cursor.execute("SELECT ProjectConfigId FROM project_configuration WHERE ProjectId = %s", (project_id,))
            row = cursor.fetchone()

            proj_paper_id = data.get("project_paper_id") or data.get("ProjectPaperId") or data.get("paper_id") or data.get("PaperId")
            
            raw_out = (data.get("output_folder") or "").strip().replace("\\", "/").rstrip("/")
            if raw_out.startswith("//"):
                import re as _re
                raw_out = "//" + _re.sub(r"/+", "/", raw_out[2:])
            db_output_folder = raw_out if raw_out else f"OSM/{project_id}/{proj_paper_id}/copies"
            ocr_mode = data.get("ocr_validation_mode")
            if not ocr_mode:
                ocr_mode = "on_scan" if data.get("enable_ocr_validation", True) else "off"

            if row:
                config_id = row[0]
                upd_q = """
                UPDATE project_configuration
                SET TemplateId = %s, BarcodeId = %s, ProjectPaperId = %s,
                    input_folder = %s, output_folder = %s, ocr_validation_mode = %s, updated_at = NOW()
                WHERE ProjectConfigId = %s
                """
                cursor.execute(upd_q, (
                    data.get("template_id"),
                    data.get("barcode_id"),
                    proj_paper_id,
                    data.get("input_folder"),
                    db_output_folder,
                    ocr_mode,
                    config_id
                ))
                conn.commit()
                self._trigger_background_sync()
                return config_id
            else:
                ins_q = """
                INSERT INTO project_configuration
                (ProjectId, TemplateId, BarcodeId, ProjectPaperId, input_folder, output_folder, ocr_validation_mode, status, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 1, NOW(), NOW())
                """
                cursor.execute(ins_q, (
                    project_id,
                    data.get("template_id"),
                    data.get("barcode_id"),
                    proj_paper_id,
                    data.get("input_folder"),
                    db_output_folder,
                    ocr_mode
                ))
                conn.commit()
                saved_id = cursor.lastrowid
                self._trigger_background_sync()
                return saved_id
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # PDF Records & Audit Trail
    # -------------------------------------------------------------

    @staticmethod
    def format_relative_db_path(path_str: str) -> str:
        """
        Normalizes a full output path to a database relative path starting from 'OSM/'.
        """
        if not path_str:
            return ""
        norm = str(path_str).replace("\\", "/").rstrip("/")
        lower_norm = norm.lower()
        idx = lower_norm.find("osm/")
        if idx >= 0:
            return "OSM/" + norm[idx + 4:].lstrip("/")
        if lower_norm.endswith("/osm") or lower_norm == "osm":
            return "OSM"
        if lower_norm.startswith("osm/"):
            return "OSM/" + norm[4:].lstrip("/")
        if norm.startswith("//") or norm.startswith("/"):
            return norm
        return norm

    def _resolve_project_paper_id(self, candidate_id: Any = None, project_id: Any = None) -> int:
        """
        Resolves candidate paper id to a valid ProjectPaperId (Id from the projectpapers table).
        """
        c_int = None
        if candidate_id is not None and str(candidate_id).strip() != "":
            try:
                c_int = int(candidate_id)
            except Exception:
                pass

        p_int = None
        if project_id is not None and str(project_id).strip() != "":
            try:
                p_int = int(project_id)
            except Exception:
                pass

        # 1. Does candidate_id exist directly as an Id in projectpapers?
        if c_int is not None and c_int > 0:
            try:
                row = self._fetch_one("SELECT Id FROM projectpapers WHERE Id = %s LIMIT 1", (c_int,))
                if row:
                    return int(row["Id"] if isinstance(row, dict) else row[0])
            except Exception:
                pass

            # 2. Was candidate_id passed as PaperId from papers table? Map to projectpapers.Id
            try:
                if p_int is not None and p_int > 0:
                    row = self._fetch_one("SELECT Id FROM projectpapers WHERE PaperId = %s AND ProjectId = %s ORDER BY Id ASC LIMIT 1", (c_int, p_int))
                    if row:
                        return int(row["Id"] if isinstance(row, dict) else row[0])

                row = self._fetch_one("SELECT Id FROM projectpapers WHERE PaperId = %s ORDER BY Id ASC LIMIT 1", (c_int,))
                if row:
                    return int(row["Id"] if isinstance(row, dict) else row[0])
            except Exception:
                pass

        # 3. Check project configuration
        try:
            cfg = self.get_project_configuration(p_int) if p_int else self.get_project_configuration()
            if cfg and (cfg.get("ProjectPaperId") or cfg.get("PaperId")):
                cfg_p_id = int(cfg.get("ProjectPaperId") or cfg.get("PaperId"))
                row = self._fetch_one("SELECT Id FROM projectpapers WHERE Id = %s LIMIT 1", (cfg_p_id,))
                if row:
                    return int(row["Id"] if isinstance(row, dict) else row[0])

                row = self._fetch_one("SELECT Id FROM projectpapers WHERE PaperId = %s ORDER BY Id ASC LIMIT 1", (cfg_p_id,))
                if row:
                    return int(row["Id"] if isinstance(row, dict) else row[0])
        except Exception:
            pass

        # 4. If project_id is given, pick first projectpaper of this project
        if p_int is not None and p_int > 0:
            try:
                row = self._fetch_one("SELECT Id FROM projectpapers WHERE ProjectId = %s ORDER BY Id ASC LIMIT 1", (p_int,))
                if row:
                    return int(row["Id"] if isinstance(row, dict) else row[0])
            except Exception:
                pass

        # 5. First row in projectpapers
        try:
            row = self._fetch_one("SELECT Id FROM projectpapers ORDER BY Id ASC LIMIT 1")
            if row:
                return int(row["Id"] if isinstance(row, dict) else row[0])
        except Exception:
            pass

        return c_int or 1

    def get_paper_code_for_project_paper(self, candidate_id: Any = None, project_id: Any = None) -> str:
        """Resolves PaperCode (e.g. 'CS101') from papers via projectpapers.Id or PaperId."""
        if candidate_id is None or str(candidate_id).strip() == "":
            return ""
        try:
            cid = int(candidate_id)
        except Exception:
            return str(candidate_id).strip()
        try:
            if project_id is not None and str(project_id).strip().isdigit():
                row = self._fetch_one(
                    "SELECT p.PaperCode FROM projectpapers pp "
                    "INNER JOIN papers p ON pp.PaperId = p.PaperId "
                    "WHERE pp.Id = %s AND pp.ProjectId = %s LIMIT 1",
                    (cid, int(project_id)),
                )
                if row and row.get("PaperCode"):
                    return str(row["PaperCode"]).strip()
            row = self._fetch_one(
                "SELECT p.PaperCode FROM projectpapers pp "
                "INNER JOIN papers p ON pp.PaperId = p.PaperId "
                "WHERE pp.Id = %s OR pp.PaperId = %s LIMIT 1",
                (cid, cid),
            )
            if row and row.get("PaperCode"):
                return str(row["PaperCode"]).strip()
            row2 = self._fetch_one("SELECT PaperCode FROM papers WHERE PaperId = %s LIMIT 1", (cid,))
            if row2 and row2.get("PaperCode"):
                return str(row2["PaperCode"]).strip()
        except Exception as ex:
            logger.debug(f"Could not resolve PaperCode for candidate={candidate_id}: {ex}")
        return ""

    def is_generated_barcode_unique(self, generated_barcode: str) -> bool:
        """Returns True if generated_barcode does not already exist in pdf_records."""
        clean = str(generated_barcode or "").strip()
        if not clean:
            return False
        try:
            row = self._fetch_one(
                "SELECT id FROM pdf_records WHERE generated_barcode = %s LIMIT 1",
                (clean,),
            )
            return row is None
        except Exception:
            return True

    def generate_unique_composite_barcode(
        self,
        paper_code: str = "",
        bundle_no: str = "",
        barcode_config: Optional[Dict[str, Any]] = None,
        fallback_id: str = "BOOKLET",
        output_dir: Optional[str] = None,
    ) -> Tuple[str, int]:
        """
        Generates a guaranteed unique composite barcode from (Paper Code + Bundle No + Serial Number),
        advancing the serial number until it does not collide in pdf_records (or output_dir PDF files).
        """
        from services.barcode_reader import BarcodeReader

        cfg = barcode_config or {}
        start_serial = max(1, int(cfg.get("SerialStart") or 1))
        serial = self.get_next_barcode_serial(
            paper_code=paper_code,
            bundle_no=bundle_no,
            start_serial=start_serial,
        )
        for _ in range(10000):
            candidate = BarcodeReader.format_composite_barcode(
                paper_code=paper_code,
                bundle_no=bundle_no,
                serial_no=serial,
                barcode_config=cfg,
                fallback_id=fallback_id,
            )
            db_unique = self.is_generated_barcode_unique(candidate)
            file_unique = True
            if output_dir:
                stem = BarcodeReader.sanitize_barcode_filename(candidate)
                if os.path.exists(os.path.join(output_dir, f"{stem}.pdf")):
                    file_unique = False
            if db_unique and file_unique:
                return candidate, serial
            serial += 1

        ts_ser = int(datetime.datetime.now().strftime("%H%M%S"))
        candidate = BarcodeReader.format_composite_barcode(
            paper_code=paper_code,
            bundle_no=bundle_no,
            serial_no=ts_ser,
            barcode_config=cfg,
            fallback_id=fallback_id,
        )
        return candidate, ts_ser

    def get_next_barcode_serial(
        self,
        paper_code: Optional[str] = None,
        bundle_no: Optional[str] = None,
        start_serial: int = 1
    ) -> int:
        """
        Computes the next sequential serial number by inspecting existing pdf_records
        for the matching bundle_no and paper_code prefix in generated_barcode.
        """
        import re as _re
        base_start = max(1, int(start_serial or 1))
        pc = str(paper_code or "").strip()
        bn = str(bundle_no or "").strip()
        try:
            rows = self._fetch_all(
                "SELECT generated_barcode FROM pdf_records WHERE COALESCE(bundle_no, '') = %s",
                (bn,),
            )
            max_ser = 0
            for r in rows or []:
                gbc = str(r.get("generated_barcode") or "").strip()
                if not gbc:
                    continue
                if pc and pc.lower() not in gbc.lower():
                    continue
                m = _re.search(r"(\d+)$", gbc)
                if m:
                    max_ser = max(max_ser, int(m.group(1)))
            if max_ser > 0:
                return max(base_start, max_ser + 1)
            matching_cnt = sum(1 for r in (rows or []) if not pc or pc.lower() in str(r.get("generated_barcode") or "").lower())
            if matching_cnt > 0:
                return max(base_start, matching_cnt + 1)
        except Exception as ex:
            logger.debug(f"Next barcode serial lookup notice: {ex}")
        return base_start

    def insert_pdf_record(
        self,
        pdf_name: str,
        pdf_location: str,
        generated_barcode: str,
        inbuilt_barcode: Optional[str] = None,
        total_pages: int = 0,
        status: str = "pending",
        project_id: Optional[Union[int, str]] = None,
        paper_id: Optional[Union[int, str]] = None,
        project_paper_id: Optional[int] = None,
        projectpaperid: Optional[int] = None,
        roll_number: Optional[str] = None,
        remarks: Optional[str] = None,
        sha256_hash: Optional[str] = None,
        glare_score: Optional[float] = None,
        roster_matched: Optional[int] = None,
        bundle_no: Optional[str] = None,
        user_id: Optional[int] = None
    ) -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        rec_id = 0
        db_pdf_location = self.format_relative_db_path(pdf_location)
        if not status or str(status).strip().upper() == "VALID":
            status = "pending"

        clean_bundle = str(bundle_no).strip() if bundle_no is not None and str(bundle_no).strip() else None

        resolved_user_id: Optional[int] = None
        if user_id is not None and str(user_id).strip():
            try:
                resolved_user_id = int(user_id)
            except Exception:
                resolved_user_id = None
        if resolved_user_id is None:
            try:
                from services.auth_manager import auth_manager
                cu = auth_manager.current_user
                if isinstance(cu, dict) and cu.get("Id") is not None:
                    resolved_user_id = int(cu.get("Id"))
            except Exception:
                resolved_user_id = None

        try:
            # Resolve ProjectId and ProjectPaperId
            p_id = None
            if project_id is not None and str(project_id).strip():
                try:
                    p_id = int(project_id)
                except Exception:
                    p_id = None

            # Candidate project paper ID: could be passed as projectpaperid, project_paper_id, or paper_id
            cand_paper_id = projectpaperid
            if cand_paper_id is None:
                cand_paper_id = project_paper_id if project_paper_id is not None else paper_id

            if p_id is None or cand_paper_id is None:
                try:
                    active_cfg = self.get_project_configuration()
                    if active_cfg:
                        if p_id is None and active_cfg.get("ProjectId"):
                            p_id = int(active_cfg.get("ProjectId"))
                        if cand_paper_id is None and (active_cfg.get("ProjectPaperId") or active_cfg.get("PaperId")):
                            cand_paper_id = int(active_cfg.get("ProjectPaperId") or active_cfg.get("PaperId"))
                except Exception:
                    pass

            # Apply same logic as in project configuration: resolve candidate to projectpapers.Id
            resolved_projectpaperid = self._resolve_project_paper_id(cand_paper_id, project_id=p_id)

            if clean_bundle and p_id is not None and resolved_projectpaperid is not None:
                conflict_msg = self.validate_bundle_number_for_project_paper(
                    clean_bundle, p_id, resolved_projectpaperid, cursor=cursor
                )
                if conflict_msg:
                    raise ValueError(conflict_msg)

            # 1. Insert into pdf_records with project_id, projectpaperid, bundle_no, and user_id
            try:
                sql = """
                INSERT INTO pdf_records
                (project_id, projectpaperid, pdf_name, pdf_location, generated_barcode, inbuilt_barcode, bundle_no, user_id, total_pages, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                """
                cursor.execute(sql, (p_id, resolved_projectpaperid, pdf_name, db_pdf_location, generated_barcode, inbuilt_barcode, clean_bundle, resolved_user_id, total_pages, status))
            except Exception:
                try:
                    sql = """
                    INSERT INTO pdf_records 
                    (project_id, paper_id, pdf_name, pdf_location, generated_barcode, inbuilt_barcode, total_pages, status, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
                    """
                    cursor.execute(sql, (p_id, resolved_projectpaperid, pdf_name, db_pdf_location, generated_barcode, inbuilt_barcode, total_pages, status))
                except Exception:
                    sql = """
                    INSERT INTO pdf_records 
                    (pdf_name, pdf_location, generated_barcode, inbuilt_barcode, total_pages, status, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, NOW())
                    """
                    cursor.execute(sql, (pdf_name, db_pdf_location, generated_barcode, inbuilt_barcode, total_pages, status))

            conn.commit()
            rec_id = cursor.lastrowid

            # Update cryptographic hash, telemetry, and optional bundle/user metadata if needed
            if rec_id and (sha256_hash or glare_score is not None or roster_matched is not None):
                try:
                    cursor.execute("""
                        UPDATE pdf_records 
                        SET sha256_hash = COALESCE(%s, sha256_hash),
                            glare_score = COALESCE(%s, glare_score),
                            roster_matched = COALESCE(%s, roster_matched)
                        WHERE id = %s
                    """, (sha256_hash, glare_score, roster_matched, rec_id))
                    conn.commit()
                except Exception as e_up:
                    logger.debug(f"Telemetry update skipped: {e_up}")

            # Decouple PDF generation hot path from synchronous network I/O: trigger async sync
            self._trigger_background_sync()

            return rec_id

        except ValueError:
            raise
        except Exception:
            try:
                sql = "INSERT INTO pdf_records (pdf_name, pdf_location, generated_barcode, inbuilt_barcode, created_at) VALUES (%s, %s, %s, %s, NOW())"
                cursor.execute(sql, (pdf_name, db_pdf_location, generated_barcode, inbuilt_barcode))
                conn.commit()
                rec_id = cursor.lastrowid
                return rec_id
            except Exception as e:
                logger.error(f"Error saving pdf record: {e}")
                return 0
        finally:
            cursor.close()
            conn.close()

    def get_pdf_records(
        self,
        limit: int = 100,
        search_query: Optional[str] = None,
        project_id: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        records = []
        try:
            conditions = ["1=1"]
            params: List[Any] = []
            if project_id and int(project_id) > 0:
                conditions.append("project_id = %s")
                params.append(int(project_id))
            if search_query:
                conditions.append("(generated_barcode LIKE %s OR pdf_name LIKE %s OR COALESCE(bundle_no, '') LIKE %s)")
                params.extend([f"%{search_query}%", f"%{search_query}%", f"%{search_query}%"])
            where_clause = " WHERE " + " AND ".join(conditions)
            q = (
                "SELECT id, pdf_id, project_id, projectpaperid, pdf_name, pdf_location, "
                "generated_barcode, inbuilt_barcode, bundle_no, user_id, total_pages, status, sync_status, synced_at, sync_error "
                f"FROM pdf_records{where_clause} ORDER BY 1 DESC LIMIT %s"
            )
            params.append(limit)
            cursor.execute(q, tuple(params))

            rows = cursor.fetchall()
            cols = [desc[0] for desc in cursor.description]
            for r in rows:
                rec_dict = dict(zip(cols, r))
                ppid = rec_dict.get("projectpaperid") or rec_dict.get("paper_id") or rec_dict.get("ProjectPaperId")
                rec_dict["projectpaperid"] = ppid
                rec_dict["paper_id"] = ppid
                rec_dict["project_paper_id"] = ppid
                rec_dict["ProjectPaperId"] = ppid
                records.append(rec_dict)
        finally:
            cursor.close()
            conn.close()
        return records

    # -------------------------------------------------------------
    # Server Scripts Query Helpers (Queries Server Evaluation DB)
    # -------------------------------------------------------------
    def get_scripts(self, limit: int = 100, search_query: Optional[str] = None) -> List[Dict[str, Any]]:
        # Query pdf_records for backwards compatibility
        records = self.get_pdf_records(limit=limit, search_query=search_query)
        scripts = []
        for r in records:
            scripts.append({
                "Id": r.get("id"),
                "GeneratedBarcode": r.get("generated_barcode"),
                "InBuiltBarcode": r.get("inbuilt_barcode"),
                "CleanPdfUrl": r.get("pdf_location"),
                "Status": r.get("status"),
                "TotalPages": r.get("total_pages")
            })
        return scripts

    def get_script_by_barcode(self, barcode: str) -> Optional[Dict[str, Any]]:
        """Queries the server evaluation database for a script record by barcode, with local fallback."""
        try:
            from .sync_service import get_sync_service
            server_conn = get_sync_service().get_server_connection()
            if server_conn:
                cursor = server_conn.cursor(dictionary=True)
                try:
                    tbl = get_sync_service()._resolve_server_scripts_table(cursor)
                    q = f"SELECT * FROM {tbl} WHERE GeneratedBarcode = %s OR InBuiltBarcode = %s LIMIT 1"
                    cursor.execute(q, (barcode, barcode))
                    row = cursor.fetchone()
                    if row:
                        return row
                finally:
                    cursor.close()
                    server_conn.close()
        except Exception as ex:
            logger.debug(f"Server scripts lookup note: {ex}")

        # Fallback to local pdf_records table
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            q = "SELECT * FROM pdf_records WHERE generated_barcode = %s OR inbuilt_barcode = %s ORDER BY id DESC LIMIT 1"
            cursor.execute(q, (barcode, barcode))
            row = cursor.fetchone()
            if not row:
                return None
            cols = [desc[0] for desc in cursor.description]
            r = dict(zip(cols, row))
            ppid = r.get("projectpaperid") or r.get("paper_id") or r.get("ProjectPaperId")
            return {
                "Id": r.get("id"),
                "ProjectId": r.get("project_id"),
                "ProjectPaperId": ppid,
                "projectpaperid": ppid,
                "PaperId": ppid,
                "GeneratedBarcode": r.get("generated_barcode"),
                "InBuiltBarcode": r.get("inbuilt_barcode"),
                "CleanPdfUrl": r.get("pdf_location"),
                "Status": r.get("status"),
                "TotalPages": r.get("total_pages")
            }
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # User Authentication, Authorization & Role Security
    # -------------------------------------------------------------
    def _enforce_permission(self, permission: str):
        """
        Enforces least-privilege server-side authorization:
        If an active user session exists, checks that the user holds the required permission.
        """
        try:
            from services.auth_manager import AuthManager
            auth = AuthManager.get_instance()
            if auth.is_authenticated and not auth.has_permission(permission):
                raise PermissionError(f"Access Denied: Action requires '{permission}' permission.")
        except ImportError:
            pass

    @staticmethod
    def hash_password(password: str, iterations: int = 260000) -> str:
        """
        Computes salted PBKDF2-HMAC-SHA256 password hash (260,000 rounds, 16-byte random salt).
        Format: pbkdf2:sha256:<iterations>$<salt_hex>$<key_hex>
        """
        import hashlib, os
        salt = os.urandom(16)
        key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return f"pbkdf2:sha256:{iterations}${salt.hex()}${key.hex()}"

    @classmethod
    def verify_password(cls, password: str, stored_hash: str) -> Tuple[bool, bool]:
        """
        Verifies password against stored hash.
        Supports both modern PBKDF2-HMAC-SHA256 and legacy SHA-256 for backward compatibility.
        Returns (is_valid, needs_rehash).
        Strictly prohibits plaintext fallback matching.
        """
        import hashlib, hmac, base64
        if not stored_hash or not password:
            return False, False

        stored_hash = str(stored_hash).strip()

        # Modern PBKDF2-HMAC-SHA256 verification
        if stored_hash.startswith("pbkdf2:sha256:"):
            try:
                parts = stored_hash.split("$")
                if len(parts) == 3:
                    meta, salt_hex, key_hex = parts
                    iter_str = meta.split(":")[2]
                    iterations = int(iter_str)
                    salt = bytes.fromhex(salt_hex)
                    computed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
                    valid = hmac.compare_digest(computed.hex(), key_hex)
                    return valid, False
            except Exception as e:
                logger.error(f"Error parsing PBKDF2 hash: {e}")
                return False, False

        # ASP.NET Core Identity PBKDF2 verification (Base64-encoded binary payload starting with AQAAAA...)
        try:
            raw_bytes = base64.b64decode(stored_hash)
            if len(raw_bytes) >= 13 and raw_bytes[0] == 0x01:
                import struct
                prf, iter_count, salt_len = struct.unpack(">III", raw_bytes[1:13])
                salt = raw_bytes[13:13 + salt_len]
                sub = raw_bytes[13 + salt_len:]
                hash_name = "sha512" if prf == 2 else ("sha256" if prf == 1 else "sha1")
                computed = hashlib.pbkdf2_hmac(hash_name, password.encode("utf-8"), salt, iter_count, dklen=len(sub))
                if hmac.compare_digest(computed, sub):
                    return True, False
            elif len(raw_bytes) == 49 and raw_bytes[0] == 0x00:
                salt = raw_bytes[1:17]
                sub = raw_bytes[17:]
                computed = hashlib.pbkdf2_hmac("sha1", password.encode("utf-8"), salt, 1000, dklen=32)
                if hmac.compare_digest(computed, sub):
                    return True, False
        except Exception:
            pass

        # Legacy Base64-encoded SHA-256 verification (allows transparent upgrade)
        try:
            legacy_hash = base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest()).decode("utf-8")
            if hmac.compare_digest(legacy_hash, stored_hash):
                return True, True
        except Exception:
            pass

        return False, False

    def has_users(self) -> bool:
        """Checks if any active users exist in the database."""
        try:
            res = self._fetch_one("SELECT COUNT(*) AS cnt FROM users WHERE IsActive = 1")
            return bool(res and res.get("cnt", 0) > 0)
        except Exception:
            return False

    def create_initial_admin(self, name: str, email: str, password: str, phone: str = "") -> int:
        """
        Creates the first administrator account when no users exist.
        Safe against subsequent invocations once users exist.
        """
        if self.has_users():
            raise PermissionError("Initial administrator account can only be created when no active users exist.")
        if not password or len(password) < 8:
            raise ValueError("Admin password must be at least 8 characters long.")
        return self._create_user_internal(name, email, password, user_type="admin", phone=phone, is_active=1)

    def authenticate_user(self, email_or_username: str, password: str) -> Optional[Dict[str, Any]]:
        """
        Authenticates a user against the database and returns user profile with roles & permissions.
        Seamlessly upgrades legacy SHA-256 password hashes to salted PBKDF2-HMAC-SHA256 upon successful login.
        """
        import json
        clean_input = email_or_username.strip()
        if not clean_input or not password:
            return None

        # Fetch matching active users (disambiguate if duplicates exist)
        users = self._fetch_all(
            "SELECT * FROM users WHERE (LOWER(Email) = LOWER(%s) OR LOWER(Name) = LOWER(%s)) AND IsActive = 1",
            (clean_input, clean_input)
        )
        if not users:
            return None

        # Prefer exact email match if multiple records found
        user = None
        for u in users:
            if str(u.get("Email", "")).lower() == clean_input.lower():
                user = u
                break
        if not user:
            user = users[0]

        stored_hash = user.get("PasswordHash") or ""
        is_valid, needs_rehash = self.verify_password(password, stored_hash)

        if not is_valid:
            return None

        # Transparent upgrade of legacy hash to PBKDF2-HMAC-SHA256
        if needs_rehash:
            try:
                new_hash = self.hash_password(password)
                u_id = user.get("Id")
                conn = self.get_raw_connection()
                cur = conn.cursor()
                try:
                    cur.execute("UPDATE users SET PasswordHash = %s, UpdatedAt = NOW() WHERE Id = %s", (new_hash, u_id))
                    conn.commit()
                    logger.info(f"User '{clean_input}' password hash upgraded to salted PBKDF2-HMAC-SHA256.")
                finally:
                    cur.close()
                    conn.close()
            except Exception as ex:
                logger.warning(f"Could not upgrade user password hash: {ex}")

        user_type = str(user.get("UserType", "operator")).strip()
        role = self.get_role_by_name(user_type)
        if not role and user.get("RoleId"):
            role = self.get_role_by_id(user.get("RoleId"))

        permissions: List[str] = []
        role_name = user_type.capitalize()
        hierarchy_level = 4
        if role:
            role_name = role.get("RoleName", role_name)
            hierarchy_level = role.get("HierarchyLevel", 4)
            perms_raw = role.get("Permissions")
            if isinstance(perms_raw, list):
                permissions = perms_raw
            elif isinstance(perms_raw, str) and perms_raw:
                try:
                    permissions = json.loads(perms_raw)
                except Exception:
                    permissions = [p.strip() for p in perms_raw.split(",") if p.strip()]

        return {
            "Id": user.get("Id"),
            "Name": user.get("Name"),
            "Email": user.get("Email"),
            "UserType": user_type,
            "RoleName": role_name,
            "RoleId": role.get("RoleId") if role else None,
            "HierarchyLevel": hierarchy_level,
            "Permissions": permissions,
            "Phone": user.get("Phone", ""),
            "Address": user.get("Address", ""),
            "IsActive": bool(user.get("IsActive", 1))
        }

    def get_users(self) -> List[Dict[str, Any]]:
        """Returns all registered users with role details."""
        users = self._fetch_all("SELECT Id, Name, Email, UserType, Phone, IsActive, IsApproved, CreatedAt FROM users ORDER BY Id ASC")
        roles = {r["RoleName"].lower(): r for r in self.get_roles()}
        for u in users:
            ut = str(u.get("UserType", "")).lower()
            u["RoleName"] = roles.get(ut, {}).get("RoleName", u.get("UserType", "Operator"))
        return users

    def get_user_by_id(self, user_id: int) -> Optional[Dict[str, Any]]:
        rows = self._fetch_all("SELECT * FROM users WHERE Id = %s LIMIT 1", (user_id,))
        return rows[0] if rows else None

    def create_user(
        self,
        name: str,
        email: str,
        password: str,
        user_type: str = "Operator",
        phone: str = "",
        address: str = "",
        is_active: int = 1
    ) -> int:
        """Registers a new user in the system with permission verification and PBKDF2 hashing."""
        self._enforce_permission("CREATE_USER")
        return self._create_user_internal(name, email, password, user_type, phone, address, is_active)

    def _create_user_internal(
        self,
        name: str,
        email: str,
        password: str,
        user_type: str = "Operator",
        phone: str = "",
        address: str = "",
        is_active: int = 1
    ) -> int:
        pw_hash = self.hash_password(password)
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            sql = """
            INSERT INTO users (Name, Email, PasswordHash, UserType, Phone, Address, IsActive, IsApproved, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            """
            cursor.execute(sql, (name, email, pw_hash, user_type, phone, address, is_active, 1))
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()



    def update_user(self, user_id: int, data: Dict[str, Any]) -> bool:
        """Updates user profile information and credentials with permission enforcement."""
        self._enforce_permission("UPDATE_USER")
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            fields = []
            params = []
            if "Name" in data:
                fields.append("Name = %s")
                params.append(data["Name"])
            if "Email" in data:
                fields.append("Email = %s")
                params.append(data["Email"])
            if "Password" in data and data["Password"]:
                fields.append("PasswordHash = %s")
                params.append(self.hash_password(data["Password"]))
            if "UserType" in data:
                fields.append("UserType = %s")
                params.append(data["UserType"])
            if "Phone" in data:
                fields.append("Phone = %s")
                params.append(data["Phone"])
            if "IsActive" in data:
                fields.append("IsActive = %s")
                params.append(1 if data["IsActive"] else 0)

            if not fields:
                return False

            sql = f"UPDATE users SET {', '.join(fields)}, UpdatedAt = NOW() WHERE Id = %s"
            params.append(user_id)
            cursor.execute(sql, tuple(params))
            conn.commit()
            return True
        finally:
            cursor.close()
            conn.close()

    def delete_user(self, user_id: int) -> bool:
        """Deactivates / deletes a user by ID with permission enforcement."""
        self._enforce_permission("DELETE_USER")
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM users WHERE Id = %s", (user_id,))
            conn.commit()
            return True
        finally:
            cursor.close()
            conn.close()

    def get_roles(self) -> List[Dict[str, Any]]:
        """Returns all roles with parsed permissions."""
        import json
        roles = self._fetch_all("SELECT * FROM roles ORDER BY HierarchyLevel ASC, RoleId ASC")
        for r in roles:
            perms_raw = r.get("Permissions")
            if isinstance(perms_raw, str) and perms_raw:
                try:
                    r["Permissions"] = json.loads(perms_raw)
                except Exception:
                    r["Permissions"] = [p.strip() for p in perms_raw.split(",") if p.strip()]
            elif not isinstance(perms_raw, list):
                r["Permissions"] = []
        return roles

    def get_role_by_id(self, role_id: int) -> Optional[Dict[str, Any]]:
        import json
        rows = self._fetch_all("SELECT * FROM roles WHERE RoleId = %s LIMIT 1", (role_id,))
        if not rows:
            return None
        r = rows[0]
        perms_raw = r.get("Permissions")
        if isinstance(perms_raw, str) and perms_raw:
            try:
                r["Permissions"] = json.loads(perms_raw)
            except Exception:
                r["Permissions"] = []
        return r

    def get_role_by_name(self, role_name: str) -> Optional[Dict[str, Any]]:
        import json
        clean = role_name.strip().lower()
        rows = self._fetch_all("SELECT * FROM roles WHERE LOWER(RoleName) = %s LIMIT 1", (clean,))
        if not rows:
            return None
        r = rows[0]
        perms_raw = r.get("Permissions")
        if isinstance(perms_raw, str) and perms_raw:
            try:
                r["Permissions"] = json.loads(perms_raw)
            except Exception:
                r["Permissions"] = []
        return r

    def update_role_permissions(self, role_id: int, permissions: List[str]) -> bool:
        """Updates permissions JSON for a given role with permission enforcement."""
        self._enforce_permission("UPDATE_ROLE")
        import json
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            perms_json = json.dumps(permissions)
            cursor.execute("UPDATE roles SET Permissions = %s, UpdatedAt = NOW() WHERE RoleId = %s", (perms_json, role_id))
            conn.commit()
            return True
        finally:
            cursor.close()
            conn.close()

    def update_role(
        self,
        role_id: int,
        role_name: str,
        is_active: int,
        permissions: List[str],
        description: Optional[str] = None
    ) -> bool:
        """Updates role name, active status, description, and permissions with permission enforcement."""
        self._enforce_permission("UPDATE_ROLE")
        import json
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            perms_json = json.dumps(permissions)
            sql = """
            UPDATE roles 
            SET RoleName = %s, IsActive = %s, Permissions = %s, Description = COALESCE(%s, Description), UpdatedAt = NOW()
            WHERE RoleId = %s
            """
            cursor.execute(sql, (role_name, is_active, perms_json, description, role_id))
            conn.commit()
            return True
        finally:
            cursor.close()
            conn.close()

    def delete_role(self, role_id: int) -> bool:
        """Deletes a role by ID with permission enforcement (protected for core Admin role)."""
        self._enforce_permission("DELETE_ROLE")
        if role_id == 1:
            return False
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM roles WHERE RoleId = %s", (role_id,))
            conn.commit()
            return True
        finally:
            cursor.close()
            conn.close()

    def create_role(
        self,
        role_name: str,
        description: str = "",
        hierarchy_level: int = 3,
        permissions: Optional[List[str]] = None,
        is_active: int = 1
    ) -> int:
        """Creates a new user role with specific permissions and permission enforcement."""
        self._enforce_permission("CREATE_ROLE")
        import json
        permissions = permissions or []
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            perms_json = json.dumps(permissions)
            sql = """
            INSERT INTO roles (RoleName, Description, HierarchyLevel, IsActive, Permissions, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, NOW(), NOW())
            """
            cursor.execute(sql, (role_name, description, hierarchy_level, is_active, perms_json))
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()



    def get_all_system_permissions(self) -> List[str]:
        """
        Retrieves all distinct permissions available across all roles in the database,
        supplemented with the CZUR OSM Desktop Scanner application permissions.
        """
        import json
        perms_set = set()
        roles = self.get_roles()
        for r in roles:
            perms = r.get("Permissions", [])
            if isinstance(perms, list):
                perms_set.update(perms)
            elif isinstance(perms, str) and perms:
                try:
                    perms_set.update(json.loads(perms))
                except Exception:
                    pass

        # Only desktop application modules
        desktop_perms = [
            # 1. Live Scanner & Camera Capture
            "SCANNER_CONTROL", "SCAN_PREVIEW",
            # 2. OSM Booklet Engine & Batch Digitization
            "CREATE_SCRIPT", "HOTFOLDER_AUTOMATION", "LIVE_ASSISTANT",
            # 3. Scanned Pages & Gallery Review
            "READ_SCRIPT", "UPDATE_SCRIPT", "EXPORT_PDF",
            # 4. Project & Examination Masters
            "READ_PROJECT", "CREATE_PROJECT", "UPDATE_PROJECT", "READ_PAPER", "CREATE_PAPER", "CREATE_SUBJECT",
            # 6. Template & Barcode Configuration
            "MANAGE_TEMPLATES", "MANAGE_BARCODES",
            # 7. Audit Records & Reports
            "VIEW_REPORTS", "EXPORT_REPORTS",
            # 8. User Accounts & Role Security
            "READ_ROLE", "CREATE_ROLE", "UPDATE_ROLE", "DELETE_ROLE",
            "READ_USER", "CREATE_USER", "UPDATE_USER", "DELETE_USER",
            # 9. Settings & Hardware Diagnostics
            "MANAGE_SETTINGS", "VIEW_LOGS"
        ]
        perms_set.update(desktop_perms)
        
        # Filter out web-only modules that don't belong to the desktop app
        web_only_keywords = ["UNIVERSITY", "COLLEGE", "DEPARTMENT", "COURSE", "SESSION", "ALLOCATION", "MARKING", "ATTENDANCE", "INVITE", "ANALYTICS"]
        filtered = [p for p in perms_set if not any(k in p for k in web_only_keywords)]
        return sorted(filtered)

    def get_modules_and_permissions(self) -> Dict[str, List[Tuple[str, str]]]:
        """
        Returns the structured modules and permissions available in this desktop application.
        """
        DESKTOP_MODULES: Dict[str, List[Tuple[str, str]]] = {
            "Live Scanner & Camera Capture": [
                ("SCANNER_CONTROL", "Operate CZUR Camera & Trigger Scans"),
                ("SCAN_PREVIEW", "Live Camera Preview & Settings Control"),
            ],
            "OSM Booklet Engine": [
                ("CREATE_SCRIPT", "Digitize & Ingest Booklet Scans to PDF"),
                ("HOTFOLDER_AUTOMATION", "Run Automated Hot-Folder Watcher Daemon"),
                ("LIVE_ASSISTANT", "Use Live Page-by-Page Scan Assistant"),
            ],
            "Gallery & Scanned Pages": [
                ("READ_SCRIPT", "View Scanned Pages & Generated PDFs"),
                ("UPDATE_SCRIPT", "Rotate, Reorder & Delete Scanned Images"),
                ("EXPORT_PDF", "Assemble & Export Multi-Page Booklet PDFs"),
            ],
            "Project & Paper Masters": [
                ("READ_PROJECT", "View Projects & Storage Paths"),
                ("CREATE_PROJECT", "Create New Examination Project"),
                ("UPDATE_PROJECT", "Modify Project Configuration & Paths"),
                ("READ_PAPER", "View Paper Codes & Subject Directory"),
                ("CREATE_PAPER", "Add New Paper Codes & Subject Mappings"),
                ("CREATE_SUBJECT", "Add Examination Subjects"),
            ],
            "Template & Barcode Designer": [
                ("MANAGE_TEMPLATES", "Create & Visually Edit Booklet Templates & ROIs"),
                ("MANAGE_BARCODES", "Configure Barcode Stamp Rules & Prefix"),
            ],
            "Audit Trail & Reports": [
                ("VIEW_REPORTS", "View PDF Generation Audit Log & History"),
                ("EXPORT_REPORTS", "Export Audit Records to CSV / Excel"),
            ],
            "User & Role Management": [
                ("READ_ROLE", "View Roles & Permissions Matrix"),
                ("CREATE_ROLE", "Create Custom User Roles"),
                ("UPDATE_ROLE", "Modify Role Permissions & Status"),
                ("DELETE_ROLE", "Delete Custom Roles"),
                ("READ_USER", "View User Accounts Directory"),
                ("CREATE_USER", "Create New User Accounts"),
                ("UPDATE_USER", "Modify User Profiles & Passwords"),
                ("DELETE_USER", "Deactivate / Delete User Accounts"),
            ],
            "Settings & Diagnostics": [
                ("MANAGE_SETTINGS", "Modify CZUR SDK Daemon & Directory Settings"),
                ("VIEW_LOGS", "View SDK Diagnostic Console & Event Logs"),
            ]
        }
        return DESKTOP_MODULES

    # -------------------------------------------------------------
    # Scanning Machines Registration & Identity
    # -------------------------------------------------------------
    def register_or_update_machine(self, machine_id: str, machine_name: str, ip_address: str) -> Dict[str, Any]:
        """
        Registers a scanning machine on first run/install or updates its IP, name, and LastSeenAt.
        Returns the registered machine record.
        """
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            check_sql = "SELECT MachineId, MachineName, IPAddress, IsActive, RegisteredAt, LastSeenAt FROM ScanningMachines WHERE MachineId = %s"
            cursor.execute(check_sql, (machine_id,))
            row = cursor.fetchone()

            if row:
                upd_sql = """
                UPDATE ScanningMachines 
                SET MachineName = %s, IPAddress = %s, LastSeenAt = %s 
                WHERE MachineId = %s
                """
                cursor.execute(upd_sql, (machine_name, ip_address, now, machine_id))
            else:
                ins_sql = """
                INSERT INTO ScanningMachines (MachineId, MachineName, IPAddress, IsActive, RegisteredAt, LastSeenAt)
                VALUES (%s, %s, %s, 1, %s, %s)
                """
                cursor.execute(ins_sql, (machine_id, machine_name, ip_address, now, now))

            conn.commit()
            return self.get_machine_by_id(machine_id) or {}
        except Exception as e:
            logger.error(f"Error registering scanning machine: {e}")
            return {}
        finally:
            cursor.close()
            conn.close()

    def get_machine_by_id(self, machine_id: str) -> Optional[Dict[str, Any]]:
        """Fetches scanning machine details by MachineId."""
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            sql = "SELECT MachineId, MachineName, IPAddress, IsActive, RegisteredAt, LastSeenAt FROM ScanningMachines WHERE MachineId = %s"
            cursor.execute(sql, (machine_id,))
            row = cursor.fetchone()
            if not row:
                return None
            return {
                "MachineId": row[0],
                "MachineName": row[1],
                "IPAddress": row[2],
                "IsActive": bool(row[3]),
                "RegisteredAt": str(row[4]),
                "LastSeenAt": str(row[5]) if row[5] else None
            }
        except Exception as e:
            logger.error(f"Error fetching machine by id: {e}")
            return None
        finally:
            cursor.close()
            conn.close()

    def update_machine_last_seen(self, machine_id: str) -> bool:
        """Updates the LastSeenAt timestamp for a registered scanning machine."""
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            sql = "UPDATE ScanningMachines SET LastSeenAt = %s WHERE MachineId = %s"
            cursor.execute(sql, (now, machine_id))
            conn.commit()
            return True
        except Exception as e:
            logger.debug(f"Error updating machine last seen: {e}")
            return False
        finally:
            cursor.close()
            conn.close()

    def get_all_scanning_machines(self) -> List[Dict[str, Any]]:
        """Retrieves all registered scanning machines."""
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT MachineId, MachineName, IPAddress, IsActive, RegisteredAt, LastSeenAt FROM ScanningMachines ORDER BY RegisteredAt DESC")
            rows = cursor.fetchall()
            machines = []
            for r in rows:
                machines.append({
                    "MachineId": r[0],
                    "MachineName": r[1],
                    "IPAddress": r[2],
                    "IsActive": bool(r[3]),
                    "RegisteredAt": str(r[4]),
                    "LastSeenAt": str(r[5]) if r[5] else None
                })
            return machines
        except Exception as e:
            logger.error(f"Error fetching scanning machines: {e}")
            return []
        finally:
            cursor.close()
            conn.close()


    # -------------------------------------------------------------
    # Candidate Rosters & Center Attendance Logs (Centralized Ingestion)
    # -------------------------------------------------------------
    def get_candidate_roster(
        self,
        project_id: Optional[int] = None,
        paper_id: Optional[int] = None,
        search: Optional[str] = None,
        attendance_filter: Optional[str] = None,
        scanned_filter: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        conditions = ["status = 1"]
        params = []
        if project_id:
            conditions.append("(project_id = %s OR project_id IS NULL)")
            params.append(int(project_id))
        if paper_id:
            conditions.append("(paper_id = %s OR paper_id IS NULL)")
            params.append(int(paper_id))
        if attendance_filter and attendance_filter != "ALL":
            conditions.append("attendance_status = %s")
            params.append(attendance_filter)
        if scanned_filter == "SCANNED":
            conditions.append("is_scanned = 1")
        elif scanned_filter == "PENDING":
            conditions.append("is_scanned = 0")
        if search:
            conditions.append("(roll_number LIKE %s OR candidate_name LIKE %s OR exam_center_code LIKE %s OR scanned_barcode LIKE %s)")
            p_s = f"%{search}%"
            params.extend([p_s, p_s, p_s, p_s])

        where_clause = " WHERE " + " AND ".join(conditions)
        sql = f"SELECT * FROM candidate_roster {where_clause} ORDER BY exam_center_code, roll_number"
        return self._fetch_all(sql, tuple(params) if params else None)

    def import_candidate_roster(self, records: List[Dict[str, Any]]) -> int:
        """Batch inserts or updates candidate roster enrollment & attendance records."""
        if not records:
            return 0
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        count = 0
        try:
            sql = """
            INSERT INTO candidate_roster 
            (project_id, paper_id, roll_number, candidate_name, exam_center_code, subject_code, category, attendance_status, status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1, NOW(), NOW())
            """
            for r in records:
                roll = str(r.get("roll_number") or r.get("RollNumber") or r.get("roll") or "").strip()
                if not roll:
                    continue
                proj_id = r.get("project_id") or r.get("ProjectId")
                paper_id = r.get("paper_id") or r.get("PaperId")
                name = str(r.get("candidate_name") or r.get("Name") or "").strip()
                center = str(r.get("exam_center_code") or r.get("Center") or "").strip()
                subj = str(r.get("subject_code") or r.get("Subject") or "").strip()
                cat = str(r.get("category") or "REGULAR").strip()
                att = str(r.get("attendance_status") or r.get("Attendance") or "PRESENT").strip().upper()
                if att not in ("PRESENT", "ABSENT", "MALPRACTICE", "EXPELLED"):
                    att = "PRESENT"
                cursor.execute(sql, (proj_id, paper_id, roll, name, center, subj, cat, att))
                count += 1
            conn.commit()
            return count
        finally:
            cursor.close()
            conn.close()

    def update_candidate_attendance(self, roster_id: int, attendance_status: str) -> bool:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("UPDATE candidate_roster SET attendance_status = %s, updated_at = NOW() WHERE roster_id = %s", (attendance_status, int(roster_id)))
            conn.commit()
            return cursor.rowcount > 0
        finally:
            cursor.close()
            conn.close()

    def lookup_candidate_by_barcode(self, barcode_or_roll: str, project_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        clean_code = str(barcode_or_roll or "").strip()
        if not clean_code:
            return None
        conds = ["(roll_number = %s OR scanned_barcode = %s)", "status = 1"]
        params = [clean_code, clean_code]
        if project_id:
            conds.append("(project_id = %s OR project_id IS NULL)")
            params.append(int(project_id))
        sql = f"SELECT * FROM candidate_roster WHERE {' AND '.join(conds)} LIMIT 1"
        return self._fetch_one(sql, tuple(params))

    def mark_candidate_scanned(self, barcode_or_roll: str, pdf_record_id: Optional[int] = None, project_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        cand = self.lookup_candidate_by_barcode(barcode_or_roll, project_id=project_id)
        if not cand:
            return None
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            sql = """
            UPDATE candidate_roster SET
                is_scanned = 1,
                scanned_barcode = %s,
                pdf_record_id = %s,
                scanned_at = NOW(),
                updated_at = NOW()
            WHERE roster_id = %s
            """
            cursor.execute(sql, (barcode_or_roll, pdf_record_id, cand["roster_id"]))
            conn.commit()
            cand["is_scanned"] = True
            cand["scanned_barcode"] = barcode_or_roll
            cand["pdf_record_id"] = pdf_record_id
            return cand
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # Missing Booklet Triangulation Audit
    # -------------------------------------------------------------
    def get_triangulation_audit_metrics(self, project_id: Optional[int] = None, paper_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Calculates Pre-Marking Triangulation reconciliation between:
        1. Registered candidate enrollment roster
        2. Center attendance logs (Present / Absent)
        3. Scanned answer booklets
        """
        roster_items = self.get_candidate_roster(project_id=project_id, paper_id=paper_id)
        total_registered = len(roster_items)
        present_count = sum(1 for r in roster_items if str(r.get("attendance_status", "")).upper() == "PRESENT")
        absent_count = sum(1 for r in roster_items if str(r.get("attendance_status", "")).upper() == "ABSENT")
        malpractice_count = sum(1 for r in roster_items if str(r.get("attendance_status", "")).upper() in ("MALPRACTICE", "EXPELLED"))
        scanned_present = sum(1 for r in roster_items if r.get("is_scanned") and str(r.get("attendance_status", "")).upper() == "PRESENT")
        missing_count = sum(1 for r in roster_items if not r.get("is_scanned") and str(r.get("attendance_status", "")).upper() == "PRESENT")

        # Check proxy / unregistered scripts in pdf_records
        proxy_count = 0
        try:
            conds = ["status != 'deleted'"]
            params = []
            if project_id:
                conds.append("project_id = %s")
                params.append(int(project_id))
            sql = f"SELECT barcode FROM pdf_records WHERE {' AND '.join(conds)}"
            rows = self._fetch_all(sql, tuple(params) if params else None)
            roster_rolls = set(str(r.get("roll_number", "")).strip() for r in roster_items)
            roster_bcs = set(str(r.get("scanned_barcode", "")).strip() for r in roster_items if r.get("scanned_barcode"))
            for r in rows:
                bc = str(r.get("barcode") or "").strip()
                if bc and (bc not in roster_rolls and bc not in roster_bcs):
                    proxy_count += 1
        except Exception:
            pass

        rec_rate = (float(scanned_present) / float(max(1, present_count))) * 100.0 if present_count > 0 else 0.0
        return {
            "total_registered": total_registered,
            "registered": total_registered,
            "marked_present": present_count,
            "present": present_count,
            "marked_absent": absent_count,
            "absent": absent_count,
            "marked_malpractice": malpractice_count,
            "malpractice": malpractice_count,
            "scanned_count": scanned_present,
            "scanned": scanned_present,
            "missing_count": missing_count,
            "missing": missing_count,
            "proxy_unregistered_count": proxy_count,
            "proxy_conflict": proxy_count,
            "proxy_conflicts": proxy_count,
            "reconciliation_rate": round(rec_rate, 1)
        }

    def get_missing_booklets(self, project_id: Optional[int] = None, paper_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Returns list of candidate physical booklets marked Present but not yet scanned."""
        roster_items = self.get_candidate_roster(project_id=project_id, paper_id=paper_id)
        return [r for r in roster_items if not r.get("is_scanned") and str(r.get("attendance_status", "")).upper() == "PRESENT"]

    # -------------------------------------------------------------
    # Master Question Papers & Model Marking Schemes
    # -------------------------------------------------------------
    def get_master_question_papers(self, paper_id: Optional[int] = None) -> List[Dict[str, Any]]:
        sql = """
        SELECT m.*, p.PaperName, p.PaperCode as course_code
        FROM master_question_papers m
        LEFT JOIN papers p ON m.paper_id = p.PaperId
        """
        params = None
        if paper_id:
            sql += " WHERE m.paper_id = %s"
            params = (int(paper_id),)
        sql += " ORDER BY m.uploaded_at DESC"
        return self._fetch_all(sql, params)

    def save_master_question_paper(self, data: Dict[str, Any]) -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            sql = """
            INSERT INTO master_question_papers
            (paper_id, paper_code, subject_id, question_paper_path, answer_key_path, marking_scheme_path, max_marks, total_questions, notes, uploaded_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            """
            cursor.execute(sql, (
                int(data.get("paper_id", 0)),
                str(data.get("paper_code", "")),
                data.get("subject_id"),
                data.get("question_paper_path"),
                data.get("answer_key_path"),
                data.get("marking_scheme_path"),
                int(data.get("max_marks", 100)),
                int(data.get("total_questions", 10)),
                data.get("notes")
            ))
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()



    # -------------------------------------------------------------
    # Backend Paginated Queries (Search, Filter, Sort, Limit/Offset)
    # -------------------------------------------------------------
    def get_paginated_papers(
        self,
        project_id: Optional[int] = None,
        page: int = 1,
        page_size: int = 10,
        search: str = "",
        sort_field: str = "",
        sort_order: str = "asc",
        filters: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Retrieves paginated papers directly from the database with SQL search, filtering, and sorting.
        Returns dict: {"items": List[Dict], "total_count": int}
        """
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 10), 200))
        offset = (page - 1) * page_size
        filters = filters or {}

        conditions = ["1=1"]
        params: List[Any] = []

        if project_id and int(project_id) > 0:
            conditions.append("(pp.ProjectId = %s OR pp.ProjectId IS NULL)")
            params.append(int(project_id))

        if search:
            search_pattern = f"%{search.strip()}%"
            conditions.append("(p.PaperCode LIKE %s OR p.PaperName LIKE %s OR pp.CatchNo LIKE %s OR s.SubName LIKE %s)")
            params.extend([search_pattern, search_pattern, search_pattern, search_pattern])

        if filters.get("status") is not None and str(filters.get("status")).lower() not in ("all", "none", ""):
            st = 1 if str(filters.get("status")).lower() in ("1", "true", "active") else 0
            conditions.append("COALESCE(pp.IsActive, p.IsActive, 1) = %s")
            params.append(st)

        if filters.get("subject_id") and str(filters.get("subject_id")).isdigit():
            conditions.append("s.SubjectId = %s")
            params.append(int(filters.get("subject_id")))

        # Granular Column Filters from Backend
        paper_filter_cols = {
            "paperCode": "p.PaperCode",
            "paperName": "p.PaperName",
            "catchNo": "pp.CatchNo",
            "paperNumber": "p.PaperNumber",
            "subjectName": "s.SubName"
        }
        for f_key, col_expr in paper_filter_cols.items():
            f_val = filters.get(f_key)
            if f_val and str(f_val).strip() and str(f_val).lower() not in ("all", "none"):
                conditions.append(f"{col_expr} LIKE %s")
                params.append(f"%{str(f_val).strip()}%")

        where_clause = " WHERE " + " AND ".join(conditions)

        # Count total records matching criteria
        count_sql = f"""
        SELECT COUNT(DISTINCT pp.Id)
        FROM projectpapers pp
        INNER JOIN papers p ON pp.PaperId = p.PaperId
        LEFT JOIN subjects s ON (s.SubCode = p.PaperCode OR s.SubCode = REPLACE(p.PaperCode, '-', '') OR s.SubCode = CONCAT(SUBSTRING(p.PaperCode, 1, 2), '-', SUBSTRING(p.PaperCode, 3)))
        {where_clause}
        """
        total_count = 0
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(count_sql, tuple(params))
            row = cursor.fetchone()
            total_count = row[0] if row else 0
        except Exception as e:
            logger.debug(f"Error in count query get_paginated_papers: {e}")
            total_count = 0
        finally:
            cursor.close()
            conn.close()

        # Whitelist sorting columns to prevent SQL injection
        sort_map = {
            "paperCode": "p.PaperCode",
            "paperName": "p.PaperName",
            "catchNo": "pp.CatchNo",
            "paperNumber": "p.PaperNumber",
            "subjectName": "s.SubName",
            "totalQuestions": "p.TotalQuestions",
            "maxMarks": "p.MaxMarks",
            "status": "p.IsActive",
            "id": "pp.Id"
        }
        order_col = sort_map.get(sort_field, "pp.Id")
        order_dir = "DESC" if str(sort_order).lower() == "desc" else "ASC"

        query_sql = f"""
        SELECT 
            pp.Id AS ProjectPaperId,
            pp.Id,
            pp.ProjectId,
            pp.PaperId,
            COALESCE(pp.CatchNo, CONCAT('CATCH-', LPAD(pp.Id, 3, '0'))) AS CatchNo,
            COALESCE(p.PaperCode, '') AS PaperCode,
            COALESCE(p.PaperName, '') AS PaperName,
            COALESCE(p.PaperNumber, '1') AS PaperNumber,
            COALESCE(p.TotalQuestions, 25) AS TotalQuestions,
            COALESCE(p.MaxMarks, 100) AS MaxMarks,
            COALESCE(s.SubName, 'Chemistry') AS SubjectName,
            COALESCE(pp.IsActive, p.IsActive, 1) AS Status
        FROM projectpapers pp
        INNER JOIN papers p ON pp.PaperId = p.PaperId
        LEFT JOIN subjects s ON (s.SubCode = p.PaperCode OR s.SubCode = REPLACE(p.PaperCode, '-', '') OR s.SubCode = CONCAT(SUBSTRING(p.PaperCode, 1, 2), '-', SUBSTRING(p.PaperCode, 3)))
        {where_clause}
        ORDER BY {order_col} {order_dir}
        LIMIT %s OFFSET %s
        """
        query_params = list(params) + [page_size, offset]
        items = self._fetch_all(query_sql, tuple(query_params))

        # Fallback if projectpapers is empty: query directly from papers
        if total_count == 0:
            count_p = "SELECT COUNT(*) FROM papers" + (" WHERE PaperCode LIKE %s OR PaperName LIKE %s" if search else "")
            p_params = [f"%{search}%", f"%{search}%"] if search else []
            try:
                cnt_row = self._fetch_one(count_p, tuple(p_params) if p_params else None)
                total_count = list(cnt_row.values())[0] if cnt_row else 0
            except Exception:
                total_count = 0

            fallback_sql = f"""
            SELECT 
                p.PaperId AS ProjectPaperId,
                p.PaperId AS Id,
                1 AS ProjectId,
                p.PaperId,
                CONCAT('CATCH-', LPAD(p.PaperId, 3, '0')) AS CatchNo,
                p.PaperCode,
                p.PaperName,
                COALESCE(p.PaperNumber, '1') AS PaperNumber,
                COALESCE(p.TotalQuestions, 25) AS TotalQuestions,
                COALESCE(p.MaxMarks, 100) AS MaxMarks,
                'Chemistry' AS SubjectName,
                p.IsActive AS Status
            FROM papers p
            {"WHERE p.PaperCode LIKE %s OR p.PaperName LIKE %s" if search else ""}
            ORDER BY p.PaperId {order_dir}
            LIMIT %s OFFSET %s
            """
            fb_params = p_params + [page_size, offset]
            items = self._fetch_all(fallback_sql, tuple(fb_params))

        return {"items": items, "total_count": total_count}

    def get_paginated_projects(
        self,
        page: int = 1,
        page_size: int = 10,
        search: str = "",
        sort_field: str = "",
        sort_order: str = "asc",
        filters: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Backend paginated query for projects table."""
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 10), 200))
        offset = (page - 1) * page_size

        conditions = ["1=1"]
        params: List[Any] = []

        if search:
            search_pat = f"%{search.strip()}%"
            conditions.append("(p.ProjectName LIKE %s OR COALESCE(pap.PaperCode, '') LIKE %s OR COALESCE(t.template_name, '') LIKE %s)")
            params.extend([search_pat, search_pat, search_pat])

        # Backend Column Filters
        filters = filters or {}
        proj_filter_cols = {
            "ProjectName": "p.ProjectName",
            "PaperCode": "COALESCE(pap.PaperCode, '')",
            "template_name": "COALESCE(t.template_name, '')",
            "BarcodeText": "COALESCE(bc.barcode_rule_name, '')",
            "output_folder": "COALESCE(pc.output_folder, '')"
        }
        for f_key, col_expr in proj_filter_cols.items():
            f_val = filters.get(f_key)
            if f_val and str(f_val).strip() and str(f_val).lower() not in ("all", "none"):
                conditions.append(f"{col_expr} LIKE %s")
                params.append(f"%{str(f_val).strip()}%")

        if filters.get("Status") is not None and str(filters.get("Status")).lower() not in ("all", "none", ""):
            st = 1 if str(filters.get("Status")).lower() in ("1", "true", "active") else 0
            conditions.append("COALESCE(p.IsActive, p.Status, 1) = %s")
            params.append(st)

        if filters.get("ProjectId") and str(filters.get("ProjectId")).isdigit():
            conditions.append("p.ProjectId = %s")
            params.append(int(filters["ProjectId"]))

        where_clause = " WHERE " + " AND ".join(conditions)

        count_sql = f"SELECT COUNT(*) FROM projects p {where_clause}"
        try:
            cnt_row = self._fetch_one(count_sql, tuple(params) if params else None)
            total_count = list(cnt_row.values())[0] if cnt_row else 0
        except Exception:
            total_count = 0

        sort_map = {
            "ProjectId": "p.ProjectId",
            "ProjectName": "p.ProjectName",
            "Status": "p.Status",
            "PaperCode": "pap.PaperCode",
            "template_name": "t.template_name"
        }
        order_col = sort_map.get(sort_field, "p.ProjectId")
        order_dir = "DESC" if str(sort_order).lower() == "desc" else "ASC"

        query_sql = f"""
        SELECT p.ProjectId, p.ProjectName,
               COALESCE(p.IsActive, p.Status, 1) AS IsActive,
               COALESCE(p.Status, p.IsActive, 1) AS Status,
               pc.ProjectConfigId, pc.input_folder, pc.output_folder,
               COALESCE(pap.PaperCode, '') AS PaperCode,
               COALESCE(pap.PaperName, '') AS PaperName,
               COALESCE(t.template_name, '') AS template_name,
               COALESCE(t.total_pages, 32) AS total_pages,
               COALESCE(bc.barcode_rule_name, '') AS BarcodeText
        FROM projects p
        LEFT JOIN (
            SELECT pc1.*
            FROM project_configuration pc1
            INNER JOIN (
                SELECT ProjectId, MAX(ProjectConfigId) as max_id
                FROM project_configuration
                GROUP BY ProjectId
            ) pc2 ON pc1.ProjectId = pc2.ProjectId AND pc1.ProjectConfigId = pc2.max_id
        ) pc ON p.ProjectId = pc.ProjectId
        LEFT JOIN projectpapers pp ON pc.ProjectPaperId = pp.Id
        LEFT JOIN papers pap ON pp.PaperId = pap.PaperId
        LEFT JOIN template_configuration t ON pc.TemplateId = t.template_id
        LEFT JOIN barcode_configurations bc ON pc.BarcodeId = bc.id
        {where_clause}
        ORDER BY {order_col} {order_dir}
        LIMIT %s OFFSET %s
        """
        items = self._fetch_all(query_sql, tuple(params + [page_size, offset]))
        return {"items": items, "total_count": total_count}

    def get_paginated_templates(
        self,
        page: int = 1,
        page_size: int = 10,
        search: str = "",
        sort_field: str = "",
        sort_order: str = "asc",
        filters: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Backend paginated query for template configuration registry."""
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 10), 200))
        offset = (page - 1) * page_size

        conditions = ["status = 1"]
        params: List[Any] = []

        if search:
            search_pat = f"%{search.strip()}%"
            conditions.append("(template_name LIKE %s OR page_range LIKE %s OR page_dimension LIKE %s)")
            params.extend([search_pat, search_pat, search_pat])

        # Backend Column Filters
        filters = filters or {}
        for f_key in ("template_name", "page_range", "dpi", "page_no_position", "blur_area"):
            f_val = filters.get(f_key)
            if f_val and str(f_val).strip() and str(f_val).lower() not in ("all", "none"):
                conditions.append(f"{f_key} LIKE %s")
                params.append(f"%{str(f_val).strip()}%")
        if filters.get("total_pages") and str(filters.get("total_pages")).isdigit():
            conditions.append("total_pages = %s")
            params.append(int(filters["total_pages"]))
        if filters.get("skip_pages") and str(filters.get("skip_pages")).isdigit():
            conditions.append("skip_pages = %s")
            params.append(int(filters["skip_pages"]))

        where_clause = " WHERE " + " AND ".join(conditions)

        count_sql = f"SELECT COUNT(*) FROM template_configuration {where_clause}"
        try:
            cnt_row = self._fetch_one(count_sql, tuple(params) if params else None)
            total_count = list(cnt_row.values())[0] if cnt_row else 0
        except Exception:
            total_count = 0

        sort_map = {
            "template_name": "template_name",
            "total_pages": "total_pages",
            "dpi": "dpi",
            "quality": "quality",
            "template_id": "template_id"
        }
        order_col = sort_map.get(sort_field, "template_id")
        order_dir = "DESC" if str(sort_order).lower() == "desc" else "ASC"

        query_sql = f"""
        SELECT * FROM template_configuration
        {where_clause}
        ORDER BY {order_col} {order_dir}
        LIMIT %s OFFSET %s
        """
        items = self._fetch_all(query_sql, tuple(params + [page_size, offset]))
        return {"items": items, "total_count": total_count}

    def get_paginated_pdf_records(
        self,
        project_id: Optional[int] = None,
        page: int = 1,
        page_size: int = 10,
        search: str = "",
        sort_field: str = "",
        sort_order: str = "asc",
        filters: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Backend paginated query for PDF audit records."""
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 10), 200))
        offset = (page - 1) * page_size

        conditions = ["1=1"]
        params: List[Any] = []

        if project_id and int(project_id) > 0:
            conditions.append("project_id = %s")
            params.append(int(project_id))

        if search:
            search_pat = f"%{search.strip()}%"
            conditions.append("(generated_barcode LIKE %s OR pdf_name LIKE %s OR inbuilt_barcode LIKE %s OR COALESCE(bundle_no, '') LIKE %s OR CAST(COALESCE(user_id, '') AS CHAR) LIKE %s)")
            params.extend([search_pat, search_pat, search_pat, search_pat, search_pat])

        # Backend Column Filters
        filters = filters or {}
        for f_key in ("pdf_name", "generated_barcode", "inbuilt_barcode", "bundle_no", "status"):
            f_val = filters.get(f_key)
            if f_val and str(f_val).strip() and str(f_val).lower() not in ("all", "none"):
                conditions.append(f"LOWER(COALESCE({f_key}, '')) LIKE %s")
                params.append(f"%{str(f_val).strip().lower()}%")
        if filters.get("user_id") is not None and str(filters.get("user_id")).strip().isdigit():
            conditions.append("user_id = %s")
            params.append(int(str(filters["user_id"]).strip()))
        sf = filters.get("sync_status")
        if sf is not None and str(sf).strip() and str(sf).lower() not in ("all", "none"):
            sf_low = str(sf).strip().lower()
            if sf_low in ("1", "synced"):
                conditions.append("sync_status = 1")
            elif sf_low in ("2", "failed"):
                conditions.append("sync_status = 2")
            elif sf_low in ("0", "pending"):
                conditions.append("(sync_status = 0 OR sync_status IS NULL)")
        if filters.get("total_pages") and str(filters.get("total_pages")).isdigit():
            conditions.append("total_pages = %s")
            params.append(int(filters["total_pages"]))

        where_clause = " WHERE " + " AND ".join(conditions)

        count_sql = f"SELECT COUNT(*) FROM pdf_records {where_clause}"
        try:
            cnt_row = self._fetch_one(count_sql, tuple(params) if params else None)
            total_count = list(cnt_row.values())[0] if cnt_row else 0
        except Exception:
            total_count = 0

        sort_map = {
            "id": "id",
            "pdf_name": "pdf_name",
            "generated_barcode": "generated_barcode",
            "inbuilt_barcode": "inbuilt_barcode",
            "bundle_no": "bundle_no",
            "user_id": "user_id",
            "total_pages": "total_pages",
            "status": "status",
            "sync_status": "sync_status"
        }
        order_col = sort_map.get(sort_field, "id")
        order_dir = "DESC" if str(sort_order).lower() == "desc" else "DESC"

        query_sql = f"""
        SELECT id, pdf_id, project_id, projectpaperid, pdf_name, pdf_location,
               generated_barcode, inbuilt_barcode, bundle_no, user_id, total_pages, status,
               sync_status, synced_at, sync_error
        FROM pdf_records
        {where_clause}
        ORDER BY {order_col} {order_dir}
        LIMIT %s OFFSET %s
        """
        items = self._fetch_all(query_sql, tuple(params + [page_size, offset]))
        return {"items": items, "total_count": total_count}

    def get_paginated_roles(
        self,
        page: int = 1,
        page_size: int = 10,
        search: str = "",
        sort_field: str = "",
        sort_order: str = "asc",
        filters: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Backend paginated query for roles table."""
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 10), 200))
        offset = (page - 1) * page_size

        conditions = ["1=1"]
        params: List[Any] = []

        if search:
            search_pat = f"%{search.strip()}%"
            conditions.append("(RoleName LIKE %s OR Description LIKE %s)")
            params.extend([search_pat, search_pat])

        # Backend Column Filters
        filters = filters or {}
        if filters.get("RoleName"):
            conditions.append("RoleName LIKE %s")
            params.append(f"%{str(filters['RoleName']).strip()}%")
        if filters.get("IsActive") is not None and str(filters.get("IsActive")).lower() not in ("all", "none", ""):
            st = 1 if str(filters.get("IsActive")).lower() in ("1", "true", "active", "enabled") else 0
            conditions.append("IsActive = %s")
            params.append(st)

        where_clause = " WHERE " + " AND ".join(conditions)

        count_sql = f"SELECT COUNT(*) FROM roles {where_clause}"
        try:
            cnt_row = self._fetch_one(count_sql, tuple(params) if params else None)
            total_count = list(cnt_row.values())[0] if cnt_row else 0
        except Exception:
            total_count = 0

        sort_map = {"RoleId": "RoleId", "RoleName": "RoleName", "IsActive": "IsActive"}
        order_col = sort_map.get(sort_field, "RoleId")
        order_dir = "DESC" if str(sort_order).lower() == "desc" else "ASC"

        query_sql = f"SELECT * FROM roles {where_clause} ORDER BY {order_col} {order_dir} LIMIT %s OFFSET %s"
        items = self._fetch_all(query_sql, tuple(params + [page_size, offset]))
        return {"items": items, "total_count": total_count}

    def get_paginated_users(
        self,
        page: int = 1,
        page_size: int = 10,
        search: str = "",
        sort_field: str = "",
        sort_order: str = "asc",
        filters: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Backend paginated query for users table."""
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 10), 200))
        offset = (page - 1) * page_size

        conditions = ["1=1"]
        params: List[Any] = []

        if search:
            search_pat = f"%{search.strip()}%"
            conditions.append("(Name LIKE %s OR Email LIKE %s OR UserType LIKE %s)")
            params.extend([search_pat, search_pat, search_pat])

        # Backend Column Filters
        filters = filters or {}
        if filters.get("Name"):
            conditions.append("Name LIKE %s")
            params.append(f"%{str(filters['Name']).strip()}%")
        if filters.get("Email"):
            conditions.append("Email LIKE %s")
            params.append(f"%{str(filters['Email']).strip()}%")
        if filters.get("UserType") or filters.get("RoleName"):
            ut = filters.get("UserType") or filters.get("RoleName")
            conditions.append("UserType LIKE %s")
            params.append(f"%{str(ut).strip()}%")
        if filters.get("IsActive") is not None and str(filters.get("IsActive")).lower() not in ("all", "none", ""):
            st = 1 if str(filters.get("IsActive")).lower() in ("1", "true", "active", "enabled") else 0
            conditions.append("IsActive = %s")
            params.append(st)

        where_clause = " WHERE " + " AND ".join(conditions)

        count_sql = f"SELECT COUNT(*) FROM users {where_clause}"
        try:
            cnt_row = self._fetch_one(count_sql, tuple(params) if params else None)
            total_count = list(cnt_row.values())[0] if cnt_row else 0
        except Exception:
            total_count = 0

        sort_map = {"Id": "Id", "Name": "Name", "Email": "Email", "UserType": "UserType"}
        order_col = sort_map.get(sort_field, "Id")
        order_dir = "DESC" if str(sort_order).lower() == "desc" else "ASC"

        query_sql = f"SELECT * FROM users {where_clause} ORDER BY {order_col} {order_dir} LIMIT %s OFFSET %s"
        items = self._fetch_all(query_sql, tuple(params + [page_size, offset]))
        return {"items": items, "total_count": total_count}

    def delete_master_question_paper(self, record_id: int) -> bool:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM master_question_papers WHERE id = %s", (int(record_id),))
            conn.commit()
            return cursor.rowcount > 0
        finally:
            cursor.close()
            conn.close()

    @staticmethod
    def calculate_bundle_split(total_copies: int, bundle_quantity: int) -> List[int]:
        """Splits total received copies into fixed-size bundles plus any remainder bundle."""
        total = int(total_copies)
        qty = int(bundle_quantity)
        if total <= 0:
            raise ValueError("Copies received must be greater than zero.")
        if qty <= 0:
            raise ValueError("Bundle quantity must be greater than zero.")
        full_count, remainder = divmod(total, qty)
        bundles = [qty] * full_count
        if remainder > 0:
            bundles.append(remainder)
        return bundles

    def _ensure_copy_intake_tables_with_cursor(self, cursor) -> None:
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS copy_receipts (
            id INT AUTO_INCREMENT PRIMARY KEY,
            project_id INT NOT NULL,
            projectpaperid INT DEFAULT NULL,
            paper_id INT DEFAULT NULL,
            paper_code VARCHAR(100) NOT NULL,
            paper_name VARCHAR(255) DEFAULT '',
            copies_received INT NOT NULL,
            create_bundles TINYINT(1) NOT NULL DEFAULT 1,
            bundle_quantity INT DEFAULT NULL,
            bundles_created INT NOT NULL DEFAULT 0,
            user_id INT DEFAULT NULL,
            remarks VARCHAR(255) DEFAULT '',
            received_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_cr_project (project_id),
            INDEX idx_cr_paper_code (paper_code),
            INDEX idx_cr_projectpaperid (projectpaperid)
        );
        """)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS copy_bundles (
            id INT AUTO_INCREMENT PRIMARY KEY,
            receipt_id INT NOT NULL,
            project_id INT NOT NULL,
            projectpaperid INT DEFAULT NULL,
            paper_code VARCHAR(100) NOT NULL,
            bundle_no VARCHAR(100) NOT NULL,
            bundle_sequence INT NOT NULL,
            copies_count INT NOT NULL,
            status VARCHAR(50) DEFAULT 'PENDING',
            user_id INT DEFAULT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_cb_receipt (receipt_id),
            INDEX idx_cb_project (project_id),
            INDEX idx_cb_paper_code (paper_code),
            INDEX idx_cb_bundle_no (bundle_no)
        );
        """)

    def validate_bundle_number_for_project_paper(
        self,
        bundle_no: Optional[str],
        project_id: Optional[Union[int, str]],
        projectpaperid: Optional[Union[int, str]] = None,
        cursor=None,
    ) -> Optional[str]:
        """
        Ensures a bundle_no used for one (project_id, projectpaperid) combination
        cannot be reused for a different projectpaperid within the same project_id.
        Returns a user-facing error message if a conflict exists, else None.
        """
        b_no = str(bundle_no or "").strip()
        if not b_no or project_id is None or str(project_id).strip() == "":
            return None
        try:
            p_id = int(project_id)
        except Exception:
            return None

        resolved_pp_id: Optional[int] = None
        if projectpaperid is not None and str(projectpaperid).strip() != "":
            try:
                resolved_pp_id = self._resolve_project_paper_id(projectpaperid, project_id=p_id)
                if resolved_pp_id is None:
                    resolved_pp_id = int(projectpaperid)
            except Exception:
                return None

        if resolved_pp_id is None:
            return None

        own_conn = None
        cur = cursor
        try:
            if cur is None:
                own_conn = self.get_raw_connection()
                cur = own_conn.cursor()

            def _extract_conflict(row_val) -> Tuple[Optional[int], str]:
                if isinstance(row_val, dict):
                    pp = row_val.get("projectpaperid")
                    pc = str(row_val.get("PaperCode") or row_val.get("paper_code") or "").strip()
                    return (int(pp) if pp is not None else None, pc)
                if isinstance(row_val, (tuple, list)) and len(row_val) >= 1 and isinstance(row_val[0], (int, float)):
                    pp = int(row_val[0])
                    pc = str(row_val[1] or "").strip() if len(row_val) >= 2 and row_val[1] is not None else ""
                    return (pp, pc)
                return (None, "")

            # 1. Check existing scanned PDFs in pdf_records
            try:
                cur.execute(
                    """
                    SELECT pr.projectpaperid, COALESCE(p.PaperCode, '') AS PaperCode
                    FROM pdf_records pr
                    LEFT JOIN projectpapers pp ON pr.projectpaperid = pp.Id
                    LEFT JOIN papers p ON pp.PaperId = p.PaperId
                    WHERE pr.project_id = %s
                      AND LOWER(TRIM(COALESCE(pr.bundle_no, ''))) = LOWER(%s)
                      AND pr.projectpaperid IS NOT NULL
                      AND pr.projectpaperid != %s
                    LIMIT 1
                    """,
                    (p_id, b_no, resolved_pp_id),
                )
                row_pdf = cur.fetchone()
                c_pp, c_pc = _extract_conflict(row_pdf)
                if c_pp is not None:
                    return "Bundle number already used"
            except Exception as e_pr:
                logger.debug(f"pdf_records bundle validation check note: {e_pr}")

            # 2. Check existing created bundles in copy_bundles
            try:
                cur.execute(
                    """
                    SELECT cb.projectpaperid, COALESCE(cb.paper_code, '') AS paper_code
                    FROM copy_bundles cb
                    WHERE cb.project_id = %s
                      AND LOWER(TRIM(COALESCE(cb.bundle_no, ''))) = LOWER(%s)
                      AND cb.projectpaperid IS NOT NULL
                      AND cb.projectpaperid != %s
                    LIMIT 1
                    """,
                    (p_id, b_no, resolved_pp_id),
                )
                row_cb = cur.fetchone()
                c_pp, c_pc = _extract_conflict(row_cb)
                if c_pp is not None:
                    return "Bundle number already used"
            except Exception as e_cb:
                logger.debug(f"copy_bundles bundle validation check note: {e_cb}")

            return None
        finally:
            if own_conn is not None:
                try:
                    cur.close()
                except Exception:
                    pass
                try:
                    own_conn.close()
                except Exception:
                    pass

    def _insert_bundles_for_receipt_cursor(
        self,
        cursor,
        receipt_id: int,
        project_id: int,
        projectpaperid: Optional[int],
        paper_code: str,
        copies_received: int,
        bundle_quantity: int,
        user_id: Optional[int] = None,
        bundle_prefix: str = "",
    ) -> List[Dict[str, Any]]:
        prefix_clean = (bundle_prefix or "").strip().upper()
        sizes = self.calculate_bundle_split(copies_received, bundle_quantity)

        # Project-wide bundle sequence so bundle numbers never collide across paper codes in the same project
        cursor.execute(
            "SELECT COALESCE(MAX(bundle_sequence), 0) FROM copy_bundles WHERE project_id = %s",
            (int(project_id),),
        )
        row_max = cursor.fetchone()
        next_seq = int(row_max[0] if isinstance(row_max, (tuple, list)) and row_max and row_max[0] is not None else 0)

        used_nos = set()
        try:
            cursor.execute(
                "SELECT bundle_no FROM copy_bundles WHERE project_id = %s AND bundle_no IS NOT NULL",
                (int(project_id),),
            )
            for row_u in (cursor.fetchall() or []):
                val = row_u[0] if isinstance(row_u, (tuple, list)) else (row_u.get("bundle_no") if isinstance(row_u, dict) else None)
                if val is not None and str(val).strip():
                    used_nos.add(str(val).strip().lower())
        except Exception:
            pass
        try:
            cursor.execute(
                "SELECT DISTINCT bundle_no FROM pdf_records WHERE project_id = %s AND bundle_no IS NOT NULL AND TRIM(bundle_no) != ''",
                (int(project_id),),
            )
            for row_u in (cursor.fetchall() or []):
                val = row_u[0] if isinstance(row_u, (tuple, list)) else (row_u.get("bundle_no") if isinstance(row_u, dict) else None)
                if val is not None and str(val).strip():
                    used_nos.add(str(val).strip().lower())
        except Exception:
            pass

        created_bundles: List[Dict[str, Any]] = []
        for size in sizes:
            while True:
                next_seq += 1
                bundle_no = f"{prefix_clean}{next_seq:03d}" if prefix_clean else str(next_seq)
                if bundle_no.lower() not in used_nos:
                    used_nos.add(bundle_no.lower())
                    break
            cursor.execute(
                """
                INSERT INTO copy_bundles (
                    receipt_id, project_id, projectpaperid, paper_code,
                    bundle_no, bundle_sequence, copies_count, status, user_id
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    int(receipt_id),
                    int(project_id),
                    int(projectpaperid) if projectpaperid else None,
                    str(paper_code).strip(),
                    bundle_no,
                    next_seq,
                    int(size),
                    "PENDING",
                    int(user_id) if user_id is not None else None,
                ),
            )
            created_bundles.append({
                "id": cursor.lastrowid,
                "receipt_id": int(receipt_id),
                "project_id": int(project_id),
                "projectpaperid": int(projectpaperid) if projectpaperid else None,
                "paper_code": str(paper_code).strip(),
                "bundle_no": bundle_no,
                "bundle_sequence": next_seq,
                "copies_count": int(size),
                "status": "PENDING",
            })
        return created_bundles

    def receive_copies_and_create_bundles(
        self,
        project_id: int,
        paper_code: str,
        copies_received: int,
        create_bundles: bool = True,
        bundle_quantity: Optional[int] = None,
        projectpaperid: Optional[int] = None,
        paper_id: Optional[int] = None,
        paper_name: str = "",
        user_id: Optional[int] = None,
        remarks: str = "",
        bundle_prefix: str = "",
    ) -> Dict[str, Any]:
        """Records received physical copies for a Project & Paper Code and optionally splits into bundles."""
        if not project_id:
            raise ValueError("Project is required.")
        clean_code = (paper_code or "").strip()
        if not clean_code:
            raise ValueError("Paper Code is required.")
        total_copies = int(copies_received)
        if total_copies <= 0:
            raise ValueError("Copies received must be greater than zero.")

        b_qty: Optional[int] = None
        if create_bundles:
            b_qty = int(bundle_quantity or 0)
            if b_qty <= 0:
                raise ValueError("Bundle quantity must be greater than zero when creating bundles.")

        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            self._ensure_copy_intake_tables_with_cursor(cursor)
            planned_bundles = self.calculate_bundle_split(total_copies, b_qty) if create_bundles and b_qty else []
            cursor.execute(
                """
                INSERT INTO copy_receipts (
                    project_id, projectpaperid, paper_id, paper_code, paper_name,
                    copies_received, create_bundles, bundle_quantity, bundles_created,
                    user_id, remarks
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    int(project_id),
                    int(projectpaperid) if projectpaperid else None,
                    int(paper_id) if paper_id else None,
                    clean_code,
                    (paper_name or "").strip(),
                    total_copies,
                    1 if create_bundles else 0,
                    b_qty,
                    len(planned_bundles),
                    int(user_id) if user_id is not None else None,
                    (remarks or "").strip(),
                ),
            )
            receipt_id = cursor.lastrowid
            created_bundles: List[Dict[str, Any]] = []
            if create_bundles and b_qty:
                created_bundles = self._insert_bundles_for_receipt_cursor(
                    cursor=cursor,
                    receipt_id=receipt_id,
                    project_id=int(project_id),
                    projectpaperid=projectpaperid,
                    paper_code=clean_code,
                    copies_received=total_copies,
                    bundle_quantity=b_qty,
                    user_id=user_id,
                    bundle_prefix=bundle_prefix,
                )
            conn.commit()
            return {
                "receipt_id": receipt_id,
                "copies_received": total_copies,
                "bundle_count": len(created_bundles),
                "bundles": created_bundles,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
            conn.close()

    def generate_bundles_for_receipt(
        self,
        receipt_id: int,
        bundle_quantity: int,
        user_id: Optional[int] = None,
        bundle_prefix: str = "",
    ) -> Dict[str, Any]:
        """Creates bundles for an existing copy receipt that does not yet have bundles."""
        b_qty = int(bundle_quantity)
        if b_qty <= 0:
            raise ValueError("Bundle quantity must be greater than zero.")

        conn = self.get_raw_connection()
        cursor = conn.cursor(dictionary=True)
        raw_cur = conn.cursor()
        try:
            self._ensure_copy_intake_tables_with_cursor(raw_cur)
            cursor.execute("SELECT * FROM copy_receipts WHERE id = %s", (int(receipt_id),))
            rec = cursor.fetchone()
            if not rec:
                raise ValueError(f"Copy receipt ID {receipt_id} not found.")
            cursor.execute("SELECT COUNT(*) AS cnt FROM copy_bundles WHERE receipt_id = %s", (int(receipt_id),))
            existing = cursor.fetchone()
            if existing and int(existing.get("cnt") or 0) > 0:
                raise ValueError("Bundles already exist for this receipt.")

            created_bundles = self._insert_bundles_for_receipt_cursor(
                cursor=raw_cur,
                receipt_id=int(receipt_id),
                project_id=int(rec["project_id"]),
                projectpaperid=rec.get("projectpaperid"),
                paper_code=rec["paper_code"],
                copies_received=int(rec["copies_received"]),
                bundle_quantity=b_qty,
                user_id=user_id,
                bundle_prefix=bundle_prefix,
            )
            raw_cur.execute(
                """
                UPDATE copy_receipts
                SET create_bundles = 1, bundle_quantity = %s, bundles_created = %s
                WHERE id = %s
                """,
                (b_qty, len(created_bundles), int(receipt_id)),
            )
            conn.commit()
            return {
                "receipt_id": int(receipt_id),
                "bundle_count": len(created_bundles),
                "bundles": created_bundles,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
            raw_cur.close()
            conn.close()

    def get_copy_receipts(self, project_id: Optional[int] = None, search: str = "") -> List[Dict[str, Any]]:
        """Returns physical copy receipts joined with ProjectName and receiver Name."""
        conditions = []
        params: List[Any] = []
        if project_id:
            conditions.append("cr.project_id = %s")
            params.append(int(project_id))
        if search and search.strip():
            pat = f"%{search.strip()}%"
            conditions.append("(cr.paper_code LIKE %s OR cr.paper_name LIKE %s OR p.ProjectName LIKE %s OR cr.remarks LIKE %s)")
            params.extend([pat, pat, pat, pat])

        where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        sql = f"""
            SELECT cr.*, p.ProjectName, u.Name AS ReceivedByName
            FROM copy_receipts cr
            LEFT JOIN projects p ON cr.project_id = p.ProjectId
            LEFT JOIN users u ON cr.user_id = u.Id
            {where_sql}
            ORDER BY cr.id DESC
        """
        try:
            return self._fetch_all(sql, tuple(params) if params else None)
        except Exception as e:
            logger.debug(f"get_copy_receipts note: {e}")
            return []

    def get_copy_bundles(
        self,
        receipt_id: Optional[int] = None,
        project_id: Optional[int] = None,
        paper_code: str = "",
    ) -> List[Dict[str, Any]]:
        """Returns auto-created copy bundles filtered by receipt, project, or paper code."""
        conditions = []
        params: List[Any] = []
        if receipt_id is not None:
            conditions.append("cb.receipt_id = %s")
            params.append(int(receipt_id))
        if project_id:
            conditions.append("cb.project_id = %s")
            params.append(int(project_id))
        if paper_code and paper_code.strip():
            conditions.append("cb.paper_code = %s")
            params.append(paper_code.strip())

        where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        sql = f"""
            SELECT cb.*, p.ProjectName
            FROM copy_bundles cb
            LEFT JOIN projects p ON cb.project_id = p.ProjectId
            {where_sql}
            ORDER BY cb.receipt_id DESC, cb.bundle_sequence ASC
        """
        try:
            return self._fetch_all(sql, tuple(params) if params else None)
        except Exception as e:
            logger.debug(f"get_copy_bundles note: {e}")
            return []

    def delete_copy_receipt(self, receipt_id: int) -> bool:
        """Deletes a copy receipt and any bundles generated from it."""
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM copy_bundles WHERE receipt_id = %s", (int(receipt_id),))
            cursor.execute("DELETE FROM copy_receipts WHERE id = %s", (int(receipt_id),))
            deleted = cursor.rowcount > 0
            conn.commit()
            return deleted
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
            conn.close()


def get_db_connection():
    """Returns DatabaseManager singleton instance."""
    return DatabaseManager.get_instance()
