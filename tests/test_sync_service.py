"""
Integration Tests for Direct MySQL Database Connection
"""

import unittest
from database.connection import get_db_connection
from database.db_config import DB_CONFIG


class TestDatabaseConnection(unittest.TestCase):
    def setUp(self):
        self.db = get_db_connection()

    def tearDown(self):
        try:
            from database.sync_service import get_sync_service
            svc = get_sync_service()
            if svc.is_auto_sync_active:
                svc.stop_auto_sync()
        except Exception:
            pass

    def test_primary_engine_is_mysql(self):
        """Verify the primary database is MySQL directly."""
        self.assertTrue(self.db.is_mysql, "Primary application database must be MySQL.")

    def test_mysql_raw_connection(self):
        """Verify direct MySQL raw connection executes queries."""
        conn = self.db.get_raw_connection()
        self.assertIsNotNone(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        row = cursor.fetchone()
        self.assertEqual(row[0], 1)
        cursor.close()
        conn.close()

    def test_fetch_templates(self):
        """Verify templates can be retrieved directly from MySQL."""
        templates = self.db.get_templates()
        self.assertIsInstance(templates, list)
        self.assertGreaterEqual(len(templates), 1)

    def test_fetch_users(self):
        """Verify user accounts can be fetched directly from MySQL."""
        users = self.db.get_users()
        self.assertIsInstance(users, list)
        self.assertGreaterEqual(len(users), 1)

    def test_database_sync(self):
        """Verify database synchronization returns success and status counts."""
        res = self.db.sync_database()
        self.assertTrue(res["success"])
        self.assertIn("table_counts", res)
        self.assertGreater(len(res["table_counts"]), 0)
        self.assertIn("template_configuration", res["table_counts"])

    def test_get_table_counts(self):
        """Verify table counts returns dictionary with expected keys."""
        counts = self.db.get_table_counts()
        self.assertIsInstance(counts, dict)
        self.assertIn("subjects", counts)
        self.assertIn("roles", counts)
        self.assertIn("users", counts)

    def test_test_connection_params(self):
        """Verify test_connection_params connects and lists server databases."""
        from database.db_config import DB_CONFIG
        ok, msg, dbs = self.db.test_connection_params(
            DB_CONFIG["host"], DB_CONFIG["port"], DB_CONFIG["user"], DB_CONFIG["password"]
        )
        self.assertTrue(ok)
        self.assertIsInstance(dbs, list)
        self.assertGreater(len(dbs), 0)

    def test_sync_service_sync_all(self):
        """Verify DatabaseSyncService sync_all returns SyncResult."""
        from database.sync_service import get_sync_service
        svc = get_sync_service()
        result = svc.sync_all()
        self.assertTrue(result.success)
        self.assertGreater(len(result.table_counts), 0)

    def test_duplex_sync_with_peer(self):
        """Verify duplex synchronization between active DB and peer DB."""
        from database.sync_service import get_sync_service
        svc = get_sync_service()
        result = svc.sync_all(peer_database="osm")
        self.assertTrue(result.success, f"Duplex sync failed: {result.message} - {result.errors}")
        self.assertEqual(result.peer_database, "osm")
        self.assertIn("projects", result.table_counts)
        self.assertIn("papers", result.table_counts)
        print(f"  [OK] Duplex sync: pulled={result.total_pulled}, pushed={result.total_pushed}")

    def test_auto_sync_daemon(self):
        """Verify auto-sync daemon starts, runs, and stops cleanly."""
        from database.sync_service import get_sync_service
        svc = get_sync_service()
        svc.start_auto_sync()
        self.assertTrue(svc.is_auto_sync_active)
        svc.stop_auto_sync()
        self.assertFalse(svc.is_auto_sync_active)
        print("  [OK] Auto-sync daemon start and stop verified")

    def test_projects_include_synced_records(self):
        """Verify projects table in active database includes synced Project 5."""
        projects = self.db.get_projects()
        proj_ids = [p["ProjectId"] for p in projects]
        self.assertIn(5, proj_ids)
        print(f"  [OK] Active database contains synced Project 5: {projects}")


if __name__ == "__main__":
    unittest.main()

