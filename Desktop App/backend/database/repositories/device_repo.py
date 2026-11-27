"""Repository for tracking synchronized mobile devices and managing tombstone garbage collection."""

import time
from typing import Any, Dict, List, Optional

from backend.core.time_utils import get_current_epoch
from backend.database.connection import DatabaseConnection
from backend.database.repositories.base_repo import BaseRepository


class SyncedDeviceRepository(BaseRepository):
    """Data access object for the SyncedDevices table."""

    def __init__(self, db_conn: DatabaseConnection):
        super().__init__(db_conn)

    def upsert_device_sync(
        self,
        device_id: str,
        device_name: Optional[str] = None,
        last_sync_timestamp: Optional[int] = None,
        db_instance_id: Optional[str] = None,
    ) -> None:
        """
        Inserts a new synced device or updates its last_sync_timestamp, name, and db_instance_id.
        """
        now = get_current_epoch()
        sync_ts = last_sync_timestamp if last_sync_timestamp is not None else now
        dev_name = (device_name or device_id).strip()
        instance_id = db_instance_id if db_instance_id is not None else self.get_db_instance_id()

        query = """
        INSERT INTO SyncedDevices (device_id, device_name, last_sync_timestamp, created_at, db_instance_id)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(device_id) DO UPDATE SET
            device_name = excluded.device_name,
            last_sync_timestamp = excluded.last_sync_timestamp,
            db_instance_id = COALESCE(excluded.db_instance_id, SyncedDevices.db_instance_id);
        """
        self._execute(query, (device_id.strip(), dev_name, sync_ts, now, instance_id))

    def get_active_min_sync_timestamp(self, active_window_seconds: int = 30 * 86400) -> Optional[int]:
        """
        Returns the minimum last_sync_timestamp among devices active within active_window_seconds.
        Devices inactive for longer than active_window_seconds (default 30 days) are evicted from
        the minimum calculation to avoid blocking tombstone purging.
        Returns None if no devices are registered or active.
        """
        now = get_current_epoch()
        active_cutoff = now - active_window_seconds
        query = """
        SELECT MIN(last_sync_timestamp) AS min_sync
        FROM SyncedDevices
        WHERE last_sync_timestamp >= ?;
        """
        row = self._query_one(query, (active_cutoff,))
        if row and row["min_sync"] is not None:
            return int(row["min_sync"])
        return None

    def get_device(self, device_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves metadata for a specific synced device."""
        query = "SELECT device_id, device_name, last_sync_timestamp, created_at, db_instance_id FROM SyncedDevices WHERE device_id = ?;"
        row = self._query_one(query, (device_id.strip(),))
        return dict(row) if row else None

    def get_all_devices(self) -> List[Dict[str, Any]]:
        """Returns all tracked devices ordered by last sync time descending."""
        query = "SELECT device_id, device_name, last_sync_timestamp, created_at, db_instance_id FROM SyncedDevices ORDER BY last_sync_timestamp DESC;"
        rows = self._query_all(query)
        return [dict(r) for r in rows]

    def delete_device(self, device_id: str) -> bool:
        """Removes a device from sync tracking."""
        query = "DELETE FROM SyncedDevices WHERE device_id = ?;"
        cursor = self._execute(query, (device_id.strip(),))
        return cursor.rowcount > 0

    def prune_inactive_devices(self, inactive_window_seconds: int = 30 * 86400) -> int:
        """Purges devices that have not synced for longer than inactive_window_seconds."""
        now = get_current_epoch()
        cutoff = now - inactive_window_seconds
        query = "DELETE FROM SyncedDevices WHERE last_sync_timestamp < ?;"
        cursor = self._execute(query, (cutoff,))
        return cursor.rowcount

    def get_db_instance_id(self) -> Optional[str]:
        """Returns the current database instance UUID from DatabaseMetadata."""
        try:
            row = self._query_one("SELECT value FROM DatabaseMetadata WHERE key = 'db_instance_id';")
            return str(row["value"]) if row else None
        except Exception:
            return None

    def get_db_reset_at(self) -> int:
        """Returns the epoch timestamp of the most recent database import or hard reset (0 if none)."""
        try:
            row = self._query_one("SELECT value FROM DatabaseMetadata WHERE key = 'db_reset_at';")
            if row and row["value"] is not None:
                return int(row["value"])
        except Exception:
            pass
        return 0

    def mark_database_reset(self, reset_at: Optional[int] = None) -> str:
        """Rotates db_instance_id, sets db_reset_at, and clears SyncedDevices."""
        from backend.database.schema import mark_database_reset
        conn = self.db_conn.get_connection()
        try:
            return mark_database_reset(conn, reset_at=reset_at)
        finally:
            conn.close()
