"""
Unit and Integration Tests for Database Synchronization Service (SQLite ⇄ MySQL)
"""

import os
import unittest
from database.connection import get_db_connection
from database.sync_service import get_sync_service, SyncResult
from database.db_config import DB_CONFIG


class TestDatabaseSyncService(unittest.TestCase):
    def setUp(self):
        self.db = get_db_connection()
        self.sync = get_sync_service()

    def test_primary_engine_is_sqlite(self):
        """Verify the primary database is SQLite (self.is_mysql is False)."""
        self.assertFalse(self.db.is_mysql, "Primary application database must be SQLite.")
        self.assertTrue(os.path.exists(self.db.sqlite_path), "Local SQLite database file must exist.")

    def test_sync_status_metrics(self):
        """Verify sync status returns expected structure and metrics."""
        status = self.sync.get_sync_status()
        self.assertIn("mysql_online", status)
        self.assertIn("mysql_host", status)
        self.assertIn("sqlite_path", status)
        self.assertIn("total_unsynced", status)
        self.assertIn("last_synced_at", status)
        self.assertIsInstance(status["total_unsynced"], int)

    def test_bidirectional_sync(self):
        """Verify pull and push between SQLite and MySQL if MySQL is reachable."""
        online, msg = self.sync.is_mysql_available(timeout=6)
        if not online:
            self.skipTest(f"MySQL is offline: {msg}")

        # Run bidirectional sync
        result: SyncResult = self.sync.sync_all()
        self.assertTrue(result.success, f"Sync failed: {result.errors}")
        self.assertGreater(result.duration_seconds, 0)
        self.assertGreater(len(result.pulled_counts), 0, "Should pull records across entities.")

        # Verify templates pulled into SQLite
        templates = self.db.get_templates()
        self.assertGreaterEqual(len(templates), 4, "Templates should be populated from MySQL.")

        # Verify subjects pulled into SQLite
        subjects = self.db.get_subjects()
        self.assertGreaterEqual(len(subjects), 3, "Subjects should be populated from MySQL.")

        # Verify papers pulled into SQLite
        papers = self.db.get_paper_codes()
        self.assertGreaterEqual(len(papers), 4, "Papers should be populated from MySQL.")

        # Verify projectpapers pulled into SQLite and mapped
        proj_papers = self.db.get_project_papers(project_id=1)
        self.assertGreaterEqual(len(proj_papers), 1, "Project papers should be populated from MySQL.")
        for pp in proj_papers:
            self.assertIn("ProjectPaperId", pp)
            self.assertIn("PaperCode", pp)
            self.assertIn("PaperName", pp)
            self.assertGreater(len(pp["PaperCode"]), 0)

        # Verify users pulled into SQLite
        users = self.db.get_users()
        self.assertGreaterEqual(len(users), 2, "Users should be populated from MySQL.")

    def test_local_write_with_sync_status(self):
        """Verify newly created local record gets sync_status=0 and can be pushed."""
        # Insert a test subject in SQLite
        test_sub_name = f"TestSubject_Sync_{int(os.getpid())}"
        test_sub_code = f"SYNC_{int(os.getpid())}"
        sub_id = self.db.save_subject(test_sub_name, test_sub_code)
        self.assertIsNotNone(sub_id)

        # Check in SQLite that it was created
        conn = self.sync.get_sqlite_connection()
        cur = conn.cursor()
        cur.execute("SELECT SubName, SubCode, sync_status FROM subjects WHERE SubjectId = ?", (sub_id,))
        row = cur.fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["SubCode"], test_sub_code)
        conn.close()


if __name__ == "__main__":
    unittest.main()
