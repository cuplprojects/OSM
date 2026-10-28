"""
OSM Desktop Database Migration: AddExamBatchTracking
Version: 005
Created: 2026-10-26 13:02:23
"""

def up(cursor, conn):
    """
    Executes changes to advance schema forward.
    Example:
        cursor.execute("ALTER TABLE subjects ADD COLUMN description TEXT DEFAULT NULL;")
    """
    # Write your DDL / schema modification statements here
    pass

def down(cursor, conn):
    """
    Optional: Reverts changes made by up().
    Example:
        cursor.execute("ALTER TABLE subjects DROP COLUMN description;")
    """
    pass
