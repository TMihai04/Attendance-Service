"""Database DDL schemas and initialization utilities."""

import sqlite3
import time
import uuid
from typing import Optional

DDL_ROOMS = """
CREATE TABLE IF NOT EXISTS Rooms (
    room_name TEXT PRIMARY KEY COLLATE NOCASE,
    created_at INTEGER NOT NULL
);
"""

DDL_SUBJECTS = """
CREATE TABLE IF NOT EXISTS Subjects (
    subject_name TEXT PRIMARY KEY COLLATE NOCASE,
    color TEXT DEFAULT '#2563eb',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    pending_delete BOOLEAN DEFAULT 0
);
"""

DDL_CLASSES = """
CREATE TABLE IF NOT EXISTS Classes (
    class_id TEXT PRIMARY KEY,
    subject_name TEXT NOT NULL COLLATE NOCASE,
    class_type TEXT NOT NULL CHECK(class_type IN ('course', 'lab', 'seminar')),
    class_room TEXT NOT NULL,
    scheduled_start_hours REAL NOT NULL,
    standard_duration_hours REAL NOT NULL,
    week_parity TEXT DEFAULT 'all' CHECK(week_parity IN ('all', 'odd', 'even')),
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    pending_delete BOOLEAN DEFAULT 0,
    FOREIGN KEY (subject_name) REFERENCES Subjects(subject_name) ON UPDATE CASCADE ON DELETE CASCADE
);
"""

DDL_STUDENTS = """
CREATE TABLE IF NOT EXISTS Students (
    student_serial_number TEXT PRIMARY KEY,
    student_name TEXT NOT NULL,
    faculty TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    pending_delete BOOLEAN DEFAULT 0
);
"""

DDL_RFIDS = """
CREATE TABLE IF NOT EXISTS RFIDs (
    RFID TEXT PRIMARY KEY,
    student_serial_number TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    pending_delete BOOLEAN DEFAULT 0,
    FOREIGN KEY (student_serial_number) REFERENCES Students(student_serial_number) ON DELETE CASCADE
);
"""

DDL_CLASS_SESSIONS = """
CREATE TABLE IF NOT EXISTS ClassSessions (
    session_id TEXT PRIMARY KEY,
    class_id TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    started_at INTEGER NOT NULL,
    scheduled_end INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    pending_delete BOOLEAN DEFAULT 0,
    FOREIGN KEY (class_id) REFERENCES Classes(class_id) ON DELETE CASCADE
);
"""

DDL_ATTENDANCES = """
CREATE TABLE IF NOT EXISTS Attendances (
    attendance_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    student_serial_number TEXT NOT NULL,
    scan_time INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    pending_delete BOOLEAN DEFAULT 0,
    UNIQUE(session_id, student_serial_number),
    FOREIGN KEY (session_id) REFERENCES ClassSessions(session_id) ON DELETE CASCADE,
    FOREIGN KEY (student_serial_number) REFERENCES Students(student_serial_number) ON DELETE CASCADE
);
"""

DDL_SYNCED_DEVICES = """
CREATE TABLE IF NOT EXISTS SyncedDevices (
    device_id TEXT PRIMARY KEY,
    device_name TEXT,
    last_sync_timestamp INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    db_instance_id TEXT
);
"""

DDL_DB_METADATA = """
CREATE TABLE IF NOT EXISTS DatabaseMetadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
"""

DDL_INDEXES = """
-- Rooms Indexes (Case-insensitive)
CREATE INDEX IF NOT EXISTS idx_rooms_name ON Rooms(room_name COLLATE NOCASE);

-- Subjects Indexes (Case-insensitive)
CREATE INDEX IF NOT EXISTS idx_subjects_name ON Subjects(subject_name COLLATE NOCASE);

-- Students Indexes (Case-insensitive)
CREATE INDEX IF NOT EXISTS idx_student_name ON Students(student_name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_student_faculty ON Students(faculty COLLATE NOCASE);

-- RFIDs Indexes
CREATE INDEX IF NOT EXISTS idx_rfids_serial ON RFIDs(student_serial_number);

-- Classes Indexes (Case-insensitive)
CREATE INDEX IF NOT EXISTS idx_classes_subject ON Classes(subject_name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_classes_room ON Classes(class_room COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_classes_type ON Classes(class_type);
CREATE INDEX IF NOT EXISTS idx_classes_schedule ON Classes(scheduled_start_hours);

-- Sessions Indexes
CREATE INDEX IF NOT EXISTS idx_sessions_class ON ClassSessions(class_id);
CREATE INDEX IF NOT EXISTS idx_sessions_end ON ClassSessions(scheduled_end);

-- Attendances Indexes
CREATE INDEX IF NOT EXISTS idx_attendance_session ON Attendances(session_id);
CREATE INDEX IF NOT EXISTS idx_attendance_student ON Attendances(student_serial_number);
CREATE INDEX IF NOT EXISTS idx_attendance_scan_time ON Attendances(scan_time);
"""


def init_database(conn: sqlite3.Connection) -> None:
    """
    Executes table creation DDL and indexes within a single transaction.
    Safe to call repeatedly (uses IF NOT EXISTS).
    """
    with conn:
        conn.execute(DDL_ROOMS)
        conn.execute(DDL_SUBJECTS)
        conn.execute(DDL_CLASSES)
        conn.execute(DDL_STUDENTS)
        conn.execute(DDL_RFIDS)
        conn.execute(DDL_CLASS_SESSIONS)
        conn.execute(DDL_ATTENDANCES)
        conn.execute(DDL_SYNCED_DEVICES)
        conn.execute(DDL_DB_METADATA)
        conn.executescript(DDL_INDEXES)

        # Backfill Rooms table from any existing classes
        conn.execute("""
            INSERT OR IGNORE INTO Rooms (room_name, created_at)
            SELECT DISTINCT trim(class_room), strftime('%s', 'now')
            FROM Classes
            WHERE pending_delete = 0 AND trim(class_room) != '';
        """)

        # Migration: Ensure legacy 'color' column is dropped from Classes table if present
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(Classes);")
        class_cols = [row[1] for row in cursor.fetchall()]
        if "color" in class_cols:
            cursor.execute("ALTER TABLE Classes DROP COLUMN color;")

        # Migration: Ensure SyncedDevices has db_instance_id column
        cursor.execute("PRAGMA table_info(SyncedDevices);")
        sd_cols = [row[1] for row in cursor.fetchall()]
        if "db_instance_id" not in sd_cols:
            cursor.execute("ALTER TABLE SyncedDevices ADD COLUMN db_instance_id TEXT;")

        # Ensure db_instance_id exists in DatabaseMetadata
        now = int(time.time())
        conn.execute(
            """
            INSERT OR IGNORE INTO DatabaseMetadata (key, value, updated_at)
            VALUES ('db_instance_id', ?, ?);
            """,
            (str(uuid.uuid4()), now),
        )


def mark_database_reset(conn: sqlite3.Connection, reset_at: Optional[int] = None) -> str:
    """
    Rotates db_instance_id, sets db_reset_at timestamp, and clears SyncedDevices
    so any previously synchronized mobile device will be forced to perform full_resync_required=True.
    """
    now = reset_at if reset_at is not None else int(time.time())
    new_id = str(uuid.uuid4())
    with conn:
        conn.execute(DDL_DB_METADATA)
        try:
            conn.execute("DELETE FROM SyncedDevices;")
        except sqlite3.OperationalError:
            pass
        conn.execute(
            """
            INSERT INTO DatabaseMetadata (key, value, updated_at)
            VALUES ('db_instance_id', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at;
            """,
            (new_id, now),
        )
        conn.execute(
            """
            INSERT INTO DatabaseMetadata (key, value, updated_at)
            VALUES ('db_reset_at', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at;
            """,
            (str(now), now),
        )
    return new_id


def reset_database(conn: sqlite3.Connection) -> None:
    """
    Drops all application tables and completely rewrites the schema fresh.
    """
    conn.execute("PRAGMA foreign_keys = OFF;")
    with conn:
        conn.execute("DROP TABLE IF EXISTS DatabaseMetadata;")
        conn.execute("DROP TABLE IF EXISTS SyncedDevices;")
        conn.execute("DROP TABLE IF EXISTS Attendances;")
        conn.execute("DROP TABLE IF EXISTS ClassSessions;")
        conn.execute("DROP TABLE IF EXISTS RFIDs;")
        conn.execute("DROP TABLE IF EXISTS Students;")
        conn.execute("DROP TABLE IF EXISTS Classes;")
        conn.execute("DROP TABLE IF EXISTS Subjects;")
        conn.execute("DROP TABLE IF EXISTS Rooms;")
    conn.execute("PRAGMA foreign_keys = ON;")
    init_database(conn)
    mark_database_reset(conn)


