"""Base repository providing database connection handling and common utilities."""

import sqlite3
from typing import Any, List, Optional
from backend.database.connection import DatabaseConnection


class BaseRepository:
    """Base class for all repository DAOs."""

    def __init__(self, db_conn: DatabaseConnection):
        self.db_conn = db_conn

    def _execute(self, query: str, params: tuple = ()) -> sqlite3.Cursor:
        """Executes a single write/update query inside a transaction."""
        conn = self.db_conn.get_connection()
        try:
            with conn:
                cursor = conn.execute(query, params)
                return cursor
        finally:
            conn.close()

    def _execute_without_fk(self, query: str, params: tuple = ()) -> sqlite3.Cursor:
        """Executes a write/update query with foreign keys disabled to prevent cascading."""
        conn = self.db_conn.get_connection()
        try:
            conn.execute("PRAGMA foreign_keys = OFF;")
            with conn:
                cursor = conn.execute(query, params)
                return cursor
        finally:
            conn.close()

    def _query_one(self, query: str, params: tuple = ()) -> Optional[sqlite3.Row]:
        """Executes a read query returning a single row, or None."""
        conn = self.db_conn.get_connection()
        try:
            cursor = conn.execute(query, params)
            return cursor.fetchone()
        finally:
            conn.close()

    def _query_all(self, query: str, params: tuple = ()) -> List[sqlite3.Row]:
        """Executes a read query returning all matching rows."""
        conn = self.db_conn.get_connection()
        try:
            cursor = conn.execute(query, params)
            return cursor.fetchall()
        finally:
            conn.close()

    def mark_database_reset(self, reset_at: Optional[int] = None) -> str:
        """Rotates DB instance ID, records reset timestamp, and clears SyncedDevices."""
        from backend.database.schema import mark_database_reset
        conn = self.db_conn.get_connection()
        try:
            return mark_database_reset(conn, reset_at=reset_at)
        finally:
            conn.close()
