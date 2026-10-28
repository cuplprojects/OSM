"""
Database Connection & Entity Manager for OSM Scanner
Connects directly to MySQL 8.0+ database.
Includes full schema for Subjects, Templates, Barcodes, Paper Codes, Projects, Configurations, and PDF Records.
"""

import datetime
import logging
import os
from typing import Any, Dict, List, Optional, Tuple, Union

from .db_config import DB_CONFIG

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
        """No-op: Direct MySQL mode active."""
        pass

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
        """No-op: Direct MySQL mode active."""
        return {"status": "success", "message": "Direct MySQL mode - no synchronization needed"}

    def get_sync_status(self) -> Dict[str, Any]:
        """Returns direct MySQL connection status."""
        return {
            "mysql_online": True,
            "mysql_host": self.mysql_config["host"],
            "total_unsynced": 0,
            "pending_push": 0,
            "pending_pull": 0,
            "last_sync": "Direct MySQL Connection Active"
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
            CREATE TABLE IF NOT EXISTS paper_codes (
                PaperId INT PRIMARY KEY AUTO_INCREMENT,
                PaperCode VARCHAR(100) NOT NULL UNIQUE,
                PaperName VARCHAR(255) NOT NULL,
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
            CREATE TABLE IF NOT EXISTS barcode_configurations (
                BarcodeId INT PRIMARY KEY AUTO_INCREMENT,
                BarcodeText VARCHAR(100) NOT NULL,
                BarcodeType VARCHAR(100) NOT NULL,
                Prefix VARCHAR(50) DEFAULT 'EXAM',
                Position VARCHAR(50) DEFAULT 'TOP_RIGHT',
                CustomFormat VARCHAR(255) DEFAULT '{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}',
                Status BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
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
            CREATE TABLE IF NOT EXISTS template_configuration (
                template_id INT PRIMARY KEY AUTO_INCREMENT,
                template_name VARCHAR(255) NOT NULL,
                barcode_dimensions VARCHAR(100),
                page_dimension VARCHAR(100) DEFAULT 'A4',
                page_no_position VARCHAR(100),
                barcode_availability VARCHAR(100) DEFAULT 'Top-Right',
                total_pages INT NOT NULL DEFAULT 32,
                page_range VARCHAR(100) DEFAULT '1-32',
                has_barcode BOOLEAN DEFAULT TRUE,
                has_page_number BOOLEAN DEFAULT TRUE,
                skip_pages INT DEFAULT 0,
                blur_area VARCHAR(100) DEFAULT NULL,
                blur_pages_count INT DEFAULT 1,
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
                SubjectId INT,
                TemplateId INT,
                BarcodeId INT,
                PaperId INT,
                PaperCode VARCHAR(255) DEFAULT NULL,
                input_folder VARCHAR(500),
                output_folder VARCHAR(500),
                enable_ocr_validation BOOLEAN DEFAULT TRUE,
                enable_manual_correction BOOLEAN DEFAULT TRUE,
                status BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                FOREIGN KEY (ProjectId) REFERENCES projects(ProjectId) ON DELETE CASCADE,
                FOREIGN KEY (SubjectId) REFERENCES subjects(SubjectId) ON DELETE SET NULL,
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

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS booklet_configs (
                id CHAR(36) PRIMARY KEY,
                config_name VARCHAR(255) NOT NULL,
                total_pages INT NOT NULL DEFAULT 32,
                roi_x_start FLOAT DEFAULT 0.0,
                roi_x_end FLOAT DEFAULT 1.0,
                roi_y_start FLOAT DEFAULT 0.0,
                roi_y_end FLOAT DEFAULT 1.0,
                integration_path VARCHAR(500) DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS scan_sessions (
                id CHAR(36) PRIMARY KEY,
                machine_id CHAR(36) NOT NULL,
                operator_id CHAR(36) NULL,
                booklet_config_id CHAR(36) NULL,
                project_id INT NULL,
                paper_id INT NULL,
                exam_batch_id VARCHAR(36) DEFAULT NULL,
                integration_path VARCHAR(50) DEFAULT '',
                candidate_ref VARCHAR(255) DEFAULT NULL,
                status VARCHAR(50) DEFAULT 'COMPLETED',
                started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at DATETIME DEFAULT NULL,
                INDEX idx_ss_machine_id (machine_id),
                INDEX idx_ss_project_id (project_id),
                INDEX idx_ss_paper_id (paper_id)
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS booklets (
                id CHAR(36) PRIMARY KEY,
                session_id CHAR(36),
                total_pages_expected INT DEFAULT 32,
                candidate_ref VARCHAR(255),
                total_pages_received INT,
                status VARCHAR(50) DEFAULT 'COMPLETED',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_booklets_session (session_id),
                INDEX idx_booklets_cand_ref (candidate_ref)
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS generated_pdfs (
                id CHAR(36) PRIMARY KEY,
                booklet_id CHAR(36),
                project_id INT NULL,
                paper_id INT NULL,
                pdf_path TEXT NOT NULL,
                page_count INT NOT NULL,
                sha256_checksum CHAR(64) NOT NULL,
                file_size_bytes BIGINT NOT NULL,
                xmp_metadata TEXT,
                generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_gen_pdf_booklet (booklet_id),
                INDEX idx_gen_pdf_proj (project_id),
                INDEX idx_gen_pdf_paper (paper_id)
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS pdf_records (
                id INT AUTO_INCREMENT PRIMARY KEY,
                pdf_id VARCHAR(36) DEFAULT NULL,
                project_id INT DEFAULT NULL,
                paper_id INT DEFAULT NULL,
                pdf_name VARCHAR(255) NOT NULL,
                pdf_location TEXT NOT NULL,
                generated_barcode VARCHAR(255) NOT NULL,
                inbuilt_barcode VARCHAR(255) DEFAULT NULL,
                total_pages INT DEFAULT 0,
                status VARCHAR(50) DEFAULT 'VALID',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_pdf_generated_barcode (generated_barcode),
                INDEX idx_pdf_inbuilt_barcode (inbuilt_barcode),
                INDEX idx_pdf_project_id (project_id),
                INDEX idx_pdf_paper_id (paper_id)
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
            CREATE TABLE IF NOT EXISTS Scripts (
                Id INT AUTO_INCREMENT PRIMARY KEY,
                InBuiltBarcode VARCHAR(255) DEFAULT NULL,
                GeneratedBarcode VARCHAR(255) NOT NULL,
                ProjectPaperId INT NOT NULL DEFAULT 1,
                CleanPdfUrl TEXT NOT NULL,
                Status VARCHAR(50) DEFAULT 'pending',
                IsReEvaluationRequested BOOLEAN DEFAULT FALSE,
                RollNumber VARCHAR(100) DEFAULT NULL,
                TotalMarks DECIMAL(10, 2) DEFAULT 0.00,
                Percentage DECIMAL(10, 2) DEFAULT 0.00,
                Remarks TEXT DEFAULT NULL,
                SubmittedAt DATETIME DEFAULT NULL,
                CreatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                UpdatedAt DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_scripts_gen_bc (GeneratedBarcode),
                INDEX idx_scripts_inbuilt_bc (InBuiltBarcode),
                INDEX idx_scripts_paper_id (ProjectPaperId)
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
                AutoGeneratedPassword TEXT,
                CreatedAt DATETIME DEFAULT CURRENT_TIMESTAMP,
                UpdatedAt DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            );
            """)

            # Ensure new columns exist on existing tables (Migration check)
            try:
                # Check columns of project_configuration
                cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'PaperId'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE project_configuration ADD COLUMN PaperId INT AFTER BarcodeId")
                cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'PaperCode'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE project_configuration ADD COLUMN PaperCode VARCHAR(255) DEFAULT NULL")
                cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'enable_ocr_validation'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE project_configuration ADD COLUMN enable_ocr_validation BOOLEAN DEFAULT TRUE")
                cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'enable_manual_correction'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE project_configuration ADD COLUMN enable_manual_correction BOOLEAN DEFAULT TRUE")
                cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'status'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE project_configuration ADD COLUMN status BOOLEAN DEFAULT TRUE")
                cursor.execute("SHOW COLUMNS FROM project_configuration LIKE 'updated_at'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE project_configuration ADD COLUMN updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP")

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

                # Check subjects and paper_codes for updated_at and UniversityId
                cursor.execute("SHOW COLUMNS FROM subjects LIKE 'updated_at'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE subjects ADD COLUMN updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP")
                cursor.execute("SHOW COLUMNS FROM subjects LIKE 'UniversityId'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE subjects ADD COLUMN UniversityId INT DEFAULT 1")
                cursor.execute("SHOW COLUMNS FROM paper_codes LIKE 'updated_at'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE paper_codes ADD COLUMN updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP")

                # Check barcode_configurations
                cursor.execute("SHOW COLUMNS FROM barcode_configurations LIKE 'Position'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE barcode_configurations ADD COLUMN Position VARCHAR(50) DEFAULT 'TOP_RIGHT'")
                cursor.execute("SHOW COLUMNS FROM barcode_configurations LIKE 'CustomFormat'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE barcode_configurations ADD COLUMN CustomFormat VARCHAR(255) DEFAULT '{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}'")

                # Check booklet_configs
                cursor.execute("SHOW COLUMNS FROM booklet_configs LIKE 'integration_path'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE booklet_configs ADD COLUMN integration_path VARCHAR(500) DEFAULT ''")

                # Check operators
                cursor.execute("SHOW COLUMNS FROM operators LIKE 'workstation_id'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE operators ADD COLUMN workstation_id VARCHAR(100) DEFAULT 'OPERATOR'")

                # Check pdf_records for project_id, paper_id, total_pages, status, pdf_id
                cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'project_id'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE pdf_records ADD COLUMN project_id INT DEFAULT NULL")
                cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'paper_id'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE pdf_records ADD COLUMN paper_id INT DEFAULT NULL")
                cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'total_pages'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE pdf_records ADD COLUMN total_pages INT DEFAULT 0")
                cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'status'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE pdf_records ADD COLUMN status VARCHAR(50) DEFAULT 'VALID'")
                cursor.execute("SHOW COLUMNS FROM pdf_records LIKE 'pdf_id'")
                if not cursor.fetchone():
                    cursor.execute("ALTER TABLE pdf_records ADD COLUMN pdf_id VARCHAR(36) DEFAULT NULL")

                # Check scan_sessions for machine_id, project_id, paper_id, candidate_ref, completed_at and loosen exam_batch_id
                try:
                    cursor.execute("SHOW COLUMNS FROM scan_sessions LIKE 'machine_id'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE scan_sessions ADD COLUMN machine_id VARCHAR(36) DEFAULT NULL")
                    cursor.execute("SHOW COLUMNS FROM scan_sessions LIKE 'project_id'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE scan_sessions ADD COLUMN project_id INT DEFAULT NULL")
                    cursor.execute("SHOW COLUMNS FROM scan_sessions LIKE 'paper_id'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE scan_sessions ADD COLUMN paper_id INT DEFAULT NULL")
                    cursor.execute("SHOW COLUMNS FROM scan_sessions LIKE 'candidate_ref'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE scan_sessions ADD COLUMN candidate_ref VARCHAR(255) DEFAULT NULL")
                    cursor.execute("SHOW COLUMNS FROM scan_sessions LIKE 'completed_at'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE scan_sessions ADD COLUMN completed_at DATETIME DEFAULT NULL")
                    try:
                        cursor.execute("ALTER TABLE scan_sessions MODIFY COLUMN exam_batch_id VARCHAR(36) NULL DEFAULT NULL")
                    except Exception:
                        pass
                    try:
                        cursor.execute("ALTER TABLE scan_sessions MODIFY COLUMN integration_path VARCHAR(50) NULL DEFAULT ''")
                    except Exception:
                        pass
                except Exception as e_ss:
                    logger.debug(f"scan_sessions migration adjust: {e_ss}")

                # Check generated_pdfs for project_id and paper_id
                try:
                    cursor.execute("SHOW COLUMNS FROM generated_pdfs LIKE 'project_id'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE generated_pdfs ADD COLUMN project_id INT DEFAULT NULL")
                    cursor.execute("SHOW COLUMNS FROM generated_pdfs LIKE 'paper_id'")
                    if not cursor.fetchone():
                        cursor.execute("ALTER TABLE generated_pdfs ADD COLUMN paper_id INT DEFAULT NULL")
                except Exception as e_gp:
                    logger.debug(f"generated_pdfs migration adjust: {e_gp}")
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
                (template_name, barcode_dimensions, page_dimension, page_no_position, barcode_availability, total_pages, page_range, has_barcode, has_page_number, skip_pages, blur_area, blur_pages_count)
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

            # 3. Paper Codes
            cursor.execute("SELECT COUNT(*) FROM paper_codes")
            row = cursor.fetchone()
            if (row[0] if row else 0) == 0:
                paper_sql = "INSERT INTO paper_codes (PaperCode, PaperName, Status) VALUES (%s, %s, %s)"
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
            cursor.execute("SELECT COUNT(*) FROM barcode_configurations")
            row = cursor.fetchone()
            if (row[0] if row else 0) == 0:
                bc_sql = "INSERT INTO barcode_configurations (BarcodeText, BarcodeType, Prefix, Status) VALUES (%s, %s, %s, %s)"
                defaults_bc = [
                    ("123", "CS-201", "EXAM", 1),
                    ("456", "MATH-401", "MATH", 1),
                    ("789", "PHY-102", "PHY", 1),
                    ("101", "EE-302", "ENG", 1),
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

                cursor.execute("SELECT SubjectId FROM subjects ORDER BY SubjectId ASC LIMIT 1")
                s_row = cursor.fetchone()
                s_id = s_row[0] if s_row else 1

                cursor.execute("SELECT template_id FROM template_configuration ORDER BY template_id ASC LIMIT 1")
                t_row = cursor.fetchone()
                t_id = t_row[0] if t_row else 1

                cursor.execute("SELECT BarcodeId FROM barcode_configurations ORDER BY BarcodeId ASC LIMIT 1")
                b_row = cursor.fetchone()
                b_id = b_row[0] if b_row else 1

                cursor.execute("SELECT PaperId FROM paper_codes ORDER BY PaperId ASC LIMIT 1")
                pap_row = cursor.fetchone()
                pap_id = pap_row[0] if pap_row else 1

                default_in = os.path.join(os.path.expanduser("~"), "Documents", "CzurDoc", "sources").replace("\\", "/")
                default_out = "//192.168.1.16/dev/OSM"
                cfg_sql = """
                INSERT INTO project_configuration 
                (ProjectId, SubjectId, TemplateId, BarcodeId, PaperId, input_folder, output_folder, enable_ocr_validation, enable_manual_correction, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
                cursor.execute(cfg_sql, (p_id, s_id, t_id, b_id, pap_id, default_in, default_out, 1, 1, 1))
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
                admin_pw = self.hash_password("Admin@123")
                op_pw = self.hash_password("Operator@123")
                users_to_seed = [
                    (1, "System Administrator", "admin@osm.com", admin_pw, "admin", 1, 1, "9876543210"),
                    (2, "Scanner Operator", "operator@osm.com", op_pw, "Operator", 1, 1, "9876543211")
                ]
                u_sql = "INSERT INTO users (Id, Name, Email, PasswordHash, UserType, IsActive, IsApproved, Phone) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
                cursor.executemany(u_sql, users_to_seed)
                conn.commit()

            conn.commit()
            logger.info("Database initialized & seeded with standard OSM Masters, Roles, and Users.")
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
        return self._fetch_all("SELECT * FROM template_configuration WHERE status = 1 ORDER BY template_id DESC")

    def get_template_by_id(self, template_id: int) -> Optional[Dict[str, Any]]:
        return self._fetch_one("SELECT * FROM template_configuration WHERE template_id = %s", (template_id,))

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
            (template_name, barcode_dimensions, page_dimension, page_no_position, barcode_availability, total_pages, page_range, has_barcode, has_page_number, skip_pages, blur_area, blur_pages_count, status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            """
            values = (
                data.get("template_name", "Untitled Template"),
                data.get("barcode_dimensions", "1200,100,600,200"),
                data.get("page_dimension", "A4"),
                data.get("page_no_position", "1850,150,300,150"),
                data.get("barcode_availability", "Top-Right"),
                int(data.get("total_pages", 32)),
                data.get("page_range", "1-32"),
                1 if data.get("has_barcode", True) else 0,
                1 if data.get("has_page_number", True) else 0,
                int(data.get("skip_pages", 0)),
                data.get("blur_area"),
                int(data.get("blur_pages_count", 1)),
                1
            )
            cursor.execute(sql, values)
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()

    def update_template(self, template_id: int, data: Dict[str, Any]) -> bool:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            sql = """
            UPDATE template_configuration SET
                template_name = %s,
                barcode_dimensions = %s,
                page_dimension = %s,
                page_no_position = %s,
                barcode_availability = %s,
                total_pages = %s,
                page_range = %s,
                has_barcode = %s,
                has_page_number = %s,
                skip_pages = %s,
                blur_area = %s,
                blur_pages_count = %s,
                updated_at = NOW()
            WHERE template_id = %s
            """
            values = (
                data.get("template_name", "Untitled Template"),
                data.get("barcode_dimensions", "1200,100,600,200"),
                data.get("page_dimension", "A4"),
                data.get("page_no_position", "1850,150,300,150"),
                data.get("barcode_availability", "Top-Right"),
                int(data.get("total_pages", 32)),
                data.get("page_range", "1-32"),
                1 if data.get("has_barcode", True) else 0,
                1 if data.get("has_page_number", True) else 0,
                int(data.get("skip_pages", 0)),
                data.get("blur_area"),
                int(data.get("blur_pages_count", 1)),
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
        try:
            papers = self._fetch_all("SELECT PaperId, PaperCode, PaperName, IsActive as Status FROM papers WHERE IsActive = 1 ORDER BY PaperId ASC")
            if papers:
                return papers
        except Exception:
            pass
        return self._fetch_all("SELECT * FROM paper_codes WHERE Status = 1 ORDER BY PaperId ASC")

    def get_project_papers(self, project_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Retrieves project papers joined with papers to map PaperId to PaperCode and PaperName.
        The dropdown binds ProjectPaperId (Id from projectpapers).
        If project_id is provided, filters for that specific project.
        """
        # 1. Primary query: projectpapers JOIN papers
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
                LEFT JOIN papers p ON pp.PaperId = p.PaperId
                WHERE pp.IsActive = 1 AND pp.ProjectId = %s
                ORDER BY pp.Id ASC
                """
                res = self._fetch_all(q, (int(project_id),))
                if res:
                    return res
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
                LEFT JOIN papers p ON pp.PaperId = p.PaperId
                WHERE pp.IsActive = 1
                ORDER BY pp.Id ASC
                """
                res = self._fetch_all(q)
                if res:
                    return res
        except Exception as ex:
            logger.debug(f"get_project_papers primary query note: {ex}")

        # 2. Secondary fallback: projectpapers JOIN paper_codes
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
                LEFT JOIN paper_codes p ON pp.PaperId = p.PaperId
                WHERE pp.IsActive = 1 AND pp.ProjectId = %s
                ORDER BY pp.Id ASC
                """
                res = self._fetch_all(q, (int(project_id),))
                if res:
                    return res
        except Exception as ex:
            logger.debug(f"get_project_papers secondary join note: {ex}")

        # 3. Third fallback: All projectpapers
        try:
            all_pp = self._fetch_all("""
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
            LEFT JOIN papers p ON pp.PaperId = p.PaperId
            WHERE pp.IsActive = 1
            ORDER BY pp.Id ASC
            """)
            if all_pp:
                return all_pp
        except Exception:
            pass

        # 4. Final fallback: Map paper_codes / papers directly so dropdown is never empty
        papers = self.get_paper_codes()
        res = []
        for p in papers:
            p_dict = dict(p)
            p_dict["ProjectPaperId"] = p.get("PaperId", 1)
            p_dict["Id"] = p.get("PaperId", 1)
            p_dict["ProjectId"] = project_id or 1
            res.append(p_dict)
        return res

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
            try:
                cursor.execute(
                    "INSERT INTO papers (PaperCode, PaperName, IsActive, CreatedAt, UpdatedAt) VALUES (%s, %s, 1, NOW(), NOW())",
                    (paper_code, paper_name)
                )
            except Exception:
                cursor.execute(
                    "INSERT INTO paper_codes (PaperCode, PaperName, Status) VALUES (%s, %s, 1)",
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
            bcs_raw = self._fetch_all("SELECT BarcodeId, Barcode as BarcodeText, COALESCE(subject_code, 'CODE128') as BarcodeType, COALESCE(prefix, 'EXAM') as Prefix, 'TOP_RIGHT' as Position, CONCAT(COALESCE(prefix, 'EXAM'), '-{BOOKLET_ID}-P{PAGE:02d}') as CustomFormat, Status FROM barcode_configuration WHERE Status = 1 ORDER BY BarcodeId ASC")
            if bcs_raw:
                return bcs_raw
        except Exception:
            pass
        try:
            bcs = self._fetch_all("SELECT * FROM barcode_configurations WHERE Status = 1 ORDER BY BarcodeId ASC")
            if bcs:
                return bcs
        except Exception:
            pass
        return []

    def save_barcode(self, barcode_text: str, barcode_type: str, prefix: str = "EXAM", position: str = "TOP_RIGHT", custom_format: str = "{PREFIX}-{BOOKLET_ID}-P{PAGE:02d}") -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            try:
                cursor.execute(
                    "INSERT INTO barcode_configuration (Barcode, prefix, suffix, subject_code, Status, created_at, updated_at) VALUES (%s, %s, %s, %s, 1, NOW(), NOW())",
                    (barcode_text, prefix, "001", barcode_type)
                )
                conn.commit()
                return cursor.lastrowid
            except Exception:
                cursor.execute(
                    "INSERT INTO barcode_configurations (BarcodeText, BarcodeType, Prefix, Position, CustomFormat, Status, created_at) VALUES (%s, %s, %s, %s, %s, 1, NOW())",
                    (barcode_text, barcode_type, prefix, position, custom_format)
                )
                conn.commit()
                return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # Projects CRUD
    # -------------------------------------------------------------
    def get_projects(self) -> List[Dict[str, Any]]:
        try:
            return self._fetch_all("SELECT ProjectId, ProjectName, COALESCE(IsActive, 1) as IsActive FROM projects WHERE IsActive = 1 ORDER BY ProjectId ASC")
        except Exception:
            return self._fetch_all("SELECT * FROM projects WHERE Status = 1 ORDER BY ProjectId ASC")

    def get_all_projects_with_details(self) -> List[Dict[str, Any]]:
        query = """
        SELECT p.ProjectId, p.ProjectName,
               pc.ProjectConfigId, pc.input_folder, pc.output_folder,
               s.SubName, s.SubCode,
               COALESCE(pap.PaperCode, '') AS PaperCode,
               t.template_name, t.total_pages,
               COALESCE(b.BarcodeText, bc.Barcode, '') AS BarcodeText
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
        LEFT JOIN subjects s ON pc.SubjectId = s.SubjectId
        LEFT JOIN papers pap ON pc.PaperId = pap.PaperId
        LEFT JOIN template_configuration t ON pc.TemplateId = t.template_id
        LEFT JOIN barcode_configurations b ON pc.BarcodeId = b.BarcodeId
        LEFT JOIN barcode_configuration bc ON pc.BarcodeId = bc.BarcodeId
        ORDER BY p.ProjectId ASC
        """
        try:
            return self._fetch_all(query)
        except Exception as e:
            logger.warning(f"get_all_projects_with_details fallback: {e}")
            try:
                simple_q = """
                SELECT p.ProjectId, p.ProjectName,
                       pc.ProjectConfigId, pc.input_folder, pc.output_folder,
                       s.SubName, s.SubCode,
                       t.template_name, t.total_pages
                FROM projects p
                LEFT JOIN project_configuration pc ON p.ProjectId = pc.ProjectId
                LEFT JOIN subjects s ON pc.SubjectId = s.SubjectId
                LEFT JOIN template_configuration t ON pc.TemplateId = t.template_id
                ORDER BY p.ProjectId ASC
                """
                return self._fetch_all(simple_q)
            except Exception as e2:
                logger.warning(f"get_all_projects_with_details simple fallback: {e2}")
                return self.get_projects()

    def get_project_by_id(self, project_id: int) -> Optional[Dict[str, Any]]:
        return self._fetch_one("SELECT * FROM projects WHERE ProjectId = %s", (project_id,))

    def save_project(self, project_name: str, description: str = "") -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            try:
                cursor.execute(
                    "INSERT INTO projects (ProjectName, Description, SessionId, UniversityId, IsActive, CreatedAt) VALUES (%s, %s, 1, 1, 1, NOW())",
                    (project_name, description)
                )
            except Exception:
                try:
                    cursor.execute(
                        "INSERT INTO projects (ProjectName, SessionId, UniversityId, IsActive, CreatedAt) VALUES (%s, 1, 1, 1, NOW())",
                        (project_name,)
                    )
                except Exception:
                    cursor.execute(
                        "INSERT INTO projects (ProjectName, Description, Status) VALUES (%s, %s, 1)",
                        (project_name, description)
                    )
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # Project Configuration CRUD
    # -------------------------------------------------------------
    def get_project_configuration(self, project_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        base_q = """
        SELECT pc.ProjectConfigId, pc.ProjectId, pc.SubjectId, pc.TemplateId, pc.BarcodeId, pc.PaperId,
               pc.input_folder, pc.output_folder, pc.enable_ocr_validation, pc.enable_manual_correction,
               pc.status, pc.created_at, pc.updated_at,
               p.ProjectName,
               s.SubName, s.SubCode,
               t.template_name, t.total_pages, t.page_range,
               COALESCE(b.BarcodeText, 'EXAM_STD') AS BarcodeText,
               COALESCE(b.BarcodeType, 'CODE128') AS BarcodeType,
               COALESCE(b.Prefix, 'EXAM') AS BarcodePrefix,
               COALESCE(pap.PaperCode, pap_direct.PaperCode, pc.PaperCode, '') AS PaperCode,
               COALESCE(pap.PaperName, pap_direct.PaperName, '') AS PaperName
        FROM project_configuration pc
        LEFT JOIN projects p ON pc.ProjectId = p.ProjectId
        LEFT JOIN subjects s ON pc.SubjectId = s.SubjectId
        LEFT JOIN template_configuration t ON pc.TemplateId = t.template_id
        LEFT JOIN barcode_configurations b ON pc.BarcodeId = b.BarcodeId
        LEFT JOIN projectpapers pp ON pc.PaperId = pp.Id
        LEFT JOIN papers pap ON pp.PaperId = pap.PaperId
        LEFT JOIN papers pap_direct ON pc.PaperId = pap_direct.PaperId
        """
        if project_id is not None:
            where_clause = "WHERE pc.ProjectId = %s OR pc.ProjectConfigId = %s"
            q = f"{base_q} {where_clause} ORDER BY pc.ProjectConfigId DESC LIMIT 1"
            res = self._fetch_one(q, (project_id, project_id))
            if res:
                return res
        
        # Fallback to latest configuration
        q = f"{base_q} ORDER BY pc.ProjectConfigId DESC LIMIT 1"
        res = self._fetch_one(q)
        if res:
            return res

        return self._fetch_one("SELECT * FROM project_configuration ORDER BY ProjectConfigId DESC LIMIT 1")

    def save_project_configuration(self, data: Dict[str, Any]) -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            project_id = int(data.get("project_id", 1))
            cursor.execute("SELECT ProjectConfigId FROM project_configuration WHERE ProjectId = %s", (project_id,))
            row = cursor.fetchone()

            if row:
                config_id = row[0]
                upd_q = """
                UPDATE project_configuration
                SET SubjectId = %s, TemplateId = %s, BarcodeId = %s, PaperId = %s,
                    input_folder = %s, output_folder = %s, enable_ocr_validation = %s,
                    enable_manual_correction = %s, updated_at = NOW()
                WHERE ProjectConfigId = %s
                """
                cursor.execute(upd_q, (
                    data.get("subject_id"),
                    data.get("template_id"),
                    data.get("barcode_id"),
                    data.get("paper_id"),
                    data.get("input_folder"),
                    data.get("output_folder"),
                    1 if data.get("enable_ocr_validation", True) else 0,
                    1 if data.get("enable_manual_correction", True) else 0,
                    config_id
                ))
                conn.commit()
                return config_id
            else:
                ins_q = """
                INSERT INTO project_configuration
                (ProjectId, SubjectId, TemplateId, BarcodeId, PaperId, input_folder, output_folder, enable_ocr_validation, enable_manual_correction, status, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1, NOW(), NOW())
                """
                cursor.execute(ins_q, (
                    project_id,
                    data.get("subject_id"),
                    data.get("template_id"),
                    data.get("barcode_id"),
                    data.get("paper_id"),
                    data.get("input_folder"),
                    data.get("output_folder"),
                    1 if data.get("enable_ocr_validation", True) else 0,
                    1 if data.get("enable_manual_correction", True) else 0
                ))
                conn.commit()
                return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # PDF Records & Audit Trail
    # -------------------------------------------------------------
    def _ensure_session_and_booklet(
        self,
        cursor,
        candidate_ref: str,
        total_pages: int = 32,
        project_id: Optional[Union[str, int]] = None,
        paper_id: Optional[Union[str, int]] = None
    ) -> str:
        """Ensures active operator, booklet_config, scan_session (with machine_id, project_id, paper_id), and creates a booklet entry."""
        import uuid

        # 1. Operator
        cursor.execute("SELECT id FROM operators LIMIT 1")
        op_row = cursor.fetchone()
        if not op_row:
            op_id = str(uuid.uuid4())
            try:
                cursor.execute(
                    "INSERT INTO operators (id, name, email, created_at) VALUES (%s, %s, %s, NOW())",
                    (op_id, "Scanner Operator", "scanner@osm.local")
                )
            except Exception:
                cursor.execute(
                    "INSERT INTO operators (id, name, email, workstation_id, created_at) VALUES (%s, %s, %s, %s, NOW())",
                    (op_id, "Scanner Operator", "scanner@osm.local", "OPERATOR")
                )
        else:
            op_id = op_row[0] if isinstance(op_row, (tuple, list)) else op_row['id']

        # 2. Booklet Config
        cursor.execute("SELECT id FROM booklet_configs LIMIT 1")
        bc_row = cursor.fetchone()
        if not bc_row:
            bc_id = str(uuid.uuid4())
            try:
                cursor.execute(
                    "INSERT INTO booklet_configs (id, config_name, total_pages, roi_x_start, roi_x_end, roi_y_start, roi_y_end, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())",
                    (bc_id, "Standard Booklet", total_pages, 0.0, 1.0, 0.0, 1.0)
                )
            except Exception:
                cursor.execute(
                    "INSERT INTO booklet_configs (id, config_name, total_pages, roi_x_start, roi_x_end, roi_y_start, roi_y_end, integration_path, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())",
                    (bc_id, "Standard Booklet", total_pages, 0.0, 1.0, 0.0, 1.0, "")
                )
        else:
            bc_id = bc_row[0] if isinstance(bc_row, (tuple, list)) else bc_row['id']

        # 3. Machine ID from persistent machine identity service
        machine_id = "UNKNOWN-MACHINE"
        try:
            from services.machine_service import machine_service
            machine_id = machine_service.machine_id or "UNKNOWN-MACHINE"
        except Exception:
            pass

        # 4. Scan Session
        cursor.execute("SELECT id FROM scan_sessions WHERE machine_id = %s LIMIT 1", (machine_id,))
        ss_row = cursor.fetchone()
        if not ss_row:
            cursor.execute("SELECT id FROM scan_sessions LIMIT 1")
            ss_row = cursor.fetchone()

        if not ss_row:
            ss_id = str(uuid.uuid4())
            try:
                cursor.execute(
                    "INSERT INTO scan_sessions (id, machine_id, operator_id, booklet_config_id, project_id, paper_id, status, started_at) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())",
                    (ss_id, machine_id, op_id, bc_id, project_id, paper_id, "COMPLETED")
                )
            except Exception:
                try:
                    cursor.execute(
                        "INSERT INTO scan_sessions (id, machine_id, operator_id, booklet_config_id, status, started_at) VALUES (%s, %s, %s, %s, %s, NOW())",
                        (ss_id, machine_id, op_id, bc_id, "COMPLETED")
                    )
                except Exception:
                    cursor.execute(
                        "INSERT INTO scan_sessions (id, exam_batch_id, operator_id, booklet_config_id, integration_path, status, started_at) VALUES (%s, %s, %s, %s, %s, %s, NOW())",
                        (ss_id, machine_id, op_id, bc_id, "", "COMPLETED")
                    )
        else:
            ss_id = ss_row[0] if isinstance(ss_row, (tuple, list)) else ss_row['id']
            try:
                cursor.execute(
                    "UPDATE scan_sessions SET machine_id = %s, project_id = COALESCE(project_id, %s), paper_id = COALESCE(paper_id, %s) WHERE id = %s",
                    (machine_id, project_id, paper_id, ss_id)
                )
            except Exception:
                pass

        # 5. Booklet
        booklet_id = str(uuid.uuid4())
        cursor.execute(
            "INSERT INTO booklets (id, session_id, total_pages_expected, candidate_ref, total_pages_received, status, created_at, completed_at) VALUES (%s, %s, %s, %s, %s, %s, NOW(), NOW())",
            (booklet_id, ss_id, total_pages, candidate_ref, total_pages, "COMPLETED")
        )
        return booklet_id

    @staticmethod
    def format_relative_db_path(path_str: str) -> str:
        """
        Normalizes a full output path to a database relative path starting from 'OSM/'.
        """
        if not path_str:
            return ""
        norm = str(path_str).replace("\\", "/")
        lower_norm = norm.lower()
        idx = lower_norm.find("osm/")
        if idx >= 0:
            return "OSM/" + norm[idx + 4:]
        if lower_norm.startswith("osm/"):
            return "OSM/" + norm[4:]
        return norm.lstrip("/")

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
            if cfg and cfg.get("PaperId"):
                cfg_p_id = int(cfg["PaperId"])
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

    def insert_pdf_record(
        self,
        pdf_name: str,
        pdf_location: str,
        generated_barcode: str,
        inbuilt_barcode: Optional[str] = None,
        total_pages: int = 0,
        status: str = "VALID",
        project_id: Optional[Union[int, str]] = None,
        paper_id: Optional[Union[int, str]] = None,
        project_paper_id: Optional[int] = None,
        roll_number: Optional[str] = None,
        remarks: Optional[str] = None
    ) -> int:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        rec_id = 0
        db_pdf_location = self.format_relative_db_path(pdf_location)
        try:
            # Resolve ProjectId and PaperId
            p_id = None
            if project_id is not None and str(project_id).strip():
                try:
                    p_id = int(project_id)
                except Exception:
                    p_id = None

            pap_id = None
            if paper_id is not None and str(paper_id).strip():
                try:
                    pap_id = int(paper_id)
                except Exception:
                    pap_id = None
            elif project_paper_id is not None:
                pap_id = int(project_paper_id)

            if p_id is None or pap_id is None:
                try:
                    active_cfg = self.get_project_configuration()
                    if active_cfg:
                        if p_id is None and active_cfg.get("ProjectId"):
                            p_id = int(active_cfg.get("ProjectId"))
                        if pap_id is None and active_cfg.get("PaperId"):
                            pap_id = int(active_cfg.get("PaperId"))
                except Exception:
                    pass

            # 1. Populate generated_pdfs table
            try:
                import uuid, hashlib, json
                norm_path = db_pdf_location
                file_size = os.path.getsize(pdf_location) if os.path.exists(pdf_location) else 0
                sha256 = "0" * 64
                if os.path.exists(pdf_location):
                    with open(pdf_location, "rb") as f:
                        sha256 = hashlib.sha256(f.read()).hexdigest()

                booklet_id = self._ensure_session_and_booklet(
                    cursor, candidate_ref=generated_barcode, total_pages=total_pages or 32,
                    project_id=p_id, paper_id=pap_id
                )
                meta = json.dumps({
                    "generated_barcode": generated_barcode,
                    "inbuilt_barcode": inbuilt_barcode,
                    "filename": pdf_name,
                    "status": status,
                    "project_id": p_id,
                    "paper_id": pap_id
                })
                gen_pdf_id = str(uuid.uuid4())
                try:
                    cursor.execute(
                        "INSERT INTO generated_pdfs (id, booklet_id, project_id, paper_id, pdf_path, page_count, sha256_checksum, file_size_bytes, xmp_metadata, generated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())",
                        (gen_pdf_id, booklet_id, p_id, pap_id, norm_path, total_pages, sha256, file_size, meta)
                    )
                except Exception:
                    cursor.execute(
                        "INSERT INTO generated_pdfs (id, booklet_id, pdf_path, page_count, sha256_checksum, file_size_bytes, xmp_metadata, generated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())",
                        (gen_pdf_id, booklet_id, norm_path, total_pages, sha256, file_size, meta)
                    )
            except Exception as ex:
                logger.warning(f"Could not insert into generated_pdfs: {ex}")

            # 2. Insert into Scripts table (C# EF Core API.Models.Script mapping)
            p_paper_id = self._resolve_project_paper_id(project_paper_id, project_id=project_id)
            try:
                clean_url = db_pdf_location
                script_status = "pending" if status.upper() in ["VALID", "SUCCESS", "PENDING"] else status.lower()
                r_num = roll_number if roll_number else (inbuilt_barcode if inbuilt_barcode else None)

                script_sql = """
                INSERT INTO Scripts 
                (InBuiltBarcode, GeneratedBarcode, ProjectPaperId, CleanPdfUrl, Status, IsReEvaluationRequested, RollNumber, TotalMarks, Percentage, Remarks, CreatedAt, UpdatedAt)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
                ON DUPLICATE KEY UPDATE
                CleanPdfUrl = VALUES(CleanPdfUrl),
                InBuiltBarcode = COALESCE(VALUES(InBuiltBarcode), InBuiltBarcode),
                RollNumber = COALESCE(VALUES(RollNumber), RollNumber),
                ProjectPaperId = VALUES(ProjectPaperId),
                Status = VALUES(Status),
                UpdatedAt = NOW()
                """
                cursor.execute(script_sql, (
                    inbuilt_barcode,
                    generated_barcode,
                    p_paper_id,
                    clean_url,
                    script_status,
                    0,
                    r_num,
                    0.0,
                    0.0,
                    remarks
                ))
            except Exception as ex_script:
                logger.warning(f"Could not insert into Scripts table: {ex_script}")
                try:
                    script_sql_lower = """
                    INSERT INTO scripts 
                    (InBuiltBarcode, GeneratedBarcode, ProjectPaperId, CleanPdfUrl, Status, IsReEvaluationRequested, RollNumber, TotalMarks, Percentage, Remarks, CreatedAt, UpdatedAt)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
                    ON DUPLICATE KEY UPDATE
                    CleanPdfUrl = VALUES(CleanPdfUrl),
                    InBuiltBarcode = COALESCE(VALUES(InBuiltBarcode), InBuiltBarcode),
                    RollNumber = COALESCE(VALUES(RollNumber), RollNumber),
                    ProjectPaperId = VALUES(ProjectPaperId),
                    Status = VALUES(Status),
                    UpdatedAt = NOW()
                    """
                    cursor.execute(script_sql_lower, (
                        inbuilt_barcode,
                        generated_barcode,
                        p_paper_id,
                        clean_url,
                        script_status,
                        0,
                        r_num,
                        0.0,
                        0.0,
                        remarks
                    ))
                except Exception as ex2:
                    logger.debug(f"Fallback insert into scripts failed: {ex2}")

            # 3. Insert into pdf_records with project_id and paper_id
            try:
                sql = """
                INSERT INTO pdf_records 
                (project_id, paper_id, pdf_name, pdf_location, generated_barcode, inbuilt_barcode, total_pages, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
                """
                cursor.execute(sql, (p_id, pap_id, pdf_name, db_pdf_location, generated_barcode, inbuilt_barcode, total_pages, status))
            except Exception:
                sql = """
                INSERT INTO pdf_records 
                (pdf_name, pdf_location, generated_barcode, inbuilt_barcode, total_pages, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, NOW())
                """
                cursor.execute(sql, (pdf_name, db_pdf_location, generated_barcode, inbuilt_barcode, total_pages, status))

            conn.commit()
            rec_id = cursor.lastrowid
            return rec_id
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

    def get_pdf_records(self, limit: int = 100, search_query: Optional[str] = None) -> List[Dict[str, Any]]:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        records = []
        try:
            if search_query:
                param = (f"%{search_query}%", f"%{search_query}%", limit)
                q = """
                SELECT * FROM pdf_records 
                WHERE generated_barcode LIKE %s OR pdf_name LIKE %s 
                ORDER BY 1 DESC LIMIT %s
                """
                cursor.execute(q, param)
            else:
                param = (limit,)
                q = "SELECT * FROM pdf_records ORDER BY 1 DESC LIMIT %s"
                cursor.execute(q, param)

            rows = cursor.fetchall()
            cols = [desc[0] for desc in cursor.description]
            for r in rows:
                records.append(dict(zip(cols, r)))
        finally:
            cursor.close()
            conn.close()
        return records

    # -------------------------------------------------------------
    # Scripts Table CRUD (API.Models.Script)
    # -------------------------------------------------------------
    def get_scripts(self, limit: int = 100, search_query: Optional[str] = None) -> List[Dict[str, Any]]:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        scripts = []
        try:
            tbl = "Scripts"
            if search_query:
                param = (f"%{search_query}%", f"%{search_query}%", f"%{search_query}%", limit)
                q = f"""
                SELECT * FROM {tbl} 
                WHERE GeneratedBarcode LIKE %s OR InBuiltBarcode LIKE %s OR RollNumber LIKE %s
                ORDER BY Id DESC LIMIT %s
                """
                try:
                    cursor.execute(q, param)
                except Exception:
                    tbl = "scripts"
                    q = f"""
                    SELECT * FROM {tbl} 
                    WHERE GeneratedBarcode LIKE %s OR InBuiltBarcode LIKE %s OR RollNumber LIKE %s
                    ORDER BY Id DESC LIMIT %s
                    """
                    cursor.execute(q, param)
            else:
                param = (limit,)
                q = f"SELECT * FROM {tbl} ORDER BY Id DESC LIMIT %s"
                try:
                    cursor.execute(q, param)
                except Exception:
                    tbl = "scripts"
                    q = f"SELECT * FROM {tbl} ORDER BY Id DESC LIMIT %s"
                    cursor.execute(q, param)

            rows = cursor.fetchall()
            cols = [desc[0] for desc in cursor.description]
            for r in rows:
                scripts.append(dict(zip(cols, r)))
        finally:
            cursor.close()
            conn.close()
        return scripts

    def get_script_by_barcode(self, barcode: str) -> Optional[Dict[str, Any]]:
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            q = "SELECT * FROM Scripts WHERE GeneratedBarcode = %s OR InBuiltBarcode = %s LIMIT 1"
            try:
                cursor.execute(q, (barcode, barcode))
            except Exception:
                q = "SELECT * FROM scripts WHERE GeneratedBarcode = %s OR InBuiltBarcode = %s LIMIT 1"
                cursor.execute(q, (barcode, barcode))
            row = cursor.fetchone()
            if not row:
                return None
            cols = [desc[0] for desc in cursor.description]
            return dict(zip(cols, row))
        finally:
            cursor.close()
            conn.close()

    # -------------------------------------------------------------
    # User Authentication & Role Permissions
    # -------------------------------------------------------------
    @staticmethod
    def hash_password(password: str) -> str:
        """Computes Base64-encoded SHA-256 hash matching backend conventions."""
        import hashlib, base64
        return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest()).decode("utf-8")

    def authenticate_user(self, email_or_username: str, password: str) -> Optional[Dict[str, Any]]:
        """
        Authenticates a user against the database and returns user profile with roles & permissions.
        """
        import json
        clean_input = email_or_username.strip()
        users = self._fetch_all(
            "SELECT * FROM users WHERE (LOWER(Email) = LOWER(%s) OR LOWER(Name) = LOWER(%s)) AND IsActive = 1 LIMIT 1",
            (clean_input, clean_input)
        )
        if not users:
            return None

        user = users[0]
        stored_hash = user.get("PasswordHash") or ""
        input_hash = self.hash_password(password)

        if stored_hash != input_hash and stored_hash != password:
            return None

        user_type = str(user.get("UserType", "operator")).strip()
        role = self.get_role_by_name(user_type)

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
        """Registers a new user in the system."""
        pw_hash = self.hash_password(password)
        conn = self.get_raw_connection()
        cursor = conn.cursor()
        try:
            sql = """
            INSERT INTO users (Name, Email, PasswordHash, UserType, Phone, Address, IsActive, IsApproved, AutoGeneratedPassword, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            """
            cursor.execute(sql, (name, email, pw_hash, user_type, phone, address, is_active, 1, password))
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()
            conn.close()

    def update_user(self, user_id: int, data: Dict[str, Any]) -> bool:
        """Updates user profile information and credentials."""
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

            sql = f"UPDATE users SET {', '.join(fields)} WHERE Id = %s"
            params.append(user_id)
            cursor.execute(sql, tuple(params))
            conn.commit()
            return True
        finally:
            cursor.close()
            conn.close()

    def delete_user(self, user_id: int) -> bool:
        """Deactivates / deletes a user by ID."""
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
        """Updates permissions JSON for a given role."""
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
        """Updates role name, active status, description, and permissions."""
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
        """Deletes a role by ID (protected for core Admin role)."""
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
        """Creates a new user role with specific permissions."""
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
            # 4. OCR & Text Extraction
            "OCR_INSPECTION", "MANAGE_SECTIONS",
            # 5. Project & Examination Masters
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
            "OCR Text Extractor": [
                ("OCR_INSPECTION", "Run OCR Extraction & Confidence Inspection"),
                ("MANAGE_SECTIONS", "Validate Sequence & Edit OCR Text"),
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


def get_db_connection():
    """Returns DatabaseManager singleton instance."""
    return DatabaseManager.get_instance()
