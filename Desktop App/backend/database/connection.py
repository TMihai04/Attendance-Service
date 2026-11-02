"""Thread-safe SQLite connection factory with WAL mode and PRAGMA settings."""

import os
import sqlite3
import threading
from contextlib import contextmanager
from typing import Generator
from backend.core.config import DEFAULT_DB_PATH


class DatabaseConnection:
    """
    Manages SQLite connections with thread safety, connection timeouts,
    Write-Ahead Logging (WAL), and foreign key enforcement.
    Supports read-only mode for visualization of archive databases.
    """

    def __init__(self, db_path: str = DEFAULT_DB_PATH, read_only: bool = False):
        self.db_path = db_path
        self.read_only = read_only
        self._local = threading.local()

    def get_connection(self) -> sqlite3.Connection:
        """
        Creates and configures a new SQLite connection.
        Enforces foreign keys, busy timeout, and WAL mode (if writable).
        """
        if self.read_only:
            abs_p = os.path.abspath(self.db_path).replace("\\", "/")
            uri = f"file:///{abs_p}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA busy_timeout = 5000;")
            return conn

        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row

        # Foreign keys must be explicitly enabled per connection in SQLite
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")

        # Enable WAL mode for disk databases (in-memory ignores WAL)
        if self.db_path != ":memory:":
            try:
                conn.execute("PRAGMA journal_mode = WAL;")
            except sqlite3.OperationalError:
                pass

        return conn

    @contextmanager
    def get_cursor(self) -> Generator[sqlite3.Cursor, None, None]:
        """
        Context manager providing an active cursor inside a transaction.
        Automatically commits on success or rolls back on error.
        """
        conn = self.get_connection()
        cursor = conn.cursor()
        try:
            yield cursor
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
            conn.close()
