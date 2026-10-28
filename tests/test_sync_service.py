"""
Integration Tests for Direct MySQL Database Connection
"""

import unittest
from database.connection import get_db_connection
from database.db_config import DB_CONFIG


class TestDatabaseConnection(unittest.TestCase):
    def setUp(self):
        self.db = get_db_connection()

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


if __name__ == "__main__":
    unittest.main()
