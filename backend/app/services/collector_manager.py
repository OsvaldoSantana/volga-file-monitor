"""Orquestrador de coletores ativos para as pastas monitoradas."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Callable, Optional

from app.collectors.base import BaseCollector
from app.collectors.hybrid_collector import HybridCollector
from app.collectors.polling_collector import PollingCollector
from app.collectors.realtime_collector import RealtimeCollector
from app.database import Database, deserialize_patterns
from app.services.alert_service import AlertService
from app.services.event_store import EventRecorder


class CollectorManager:
    """Gerencia o ciclo de vida dos coletores por pasta monitorada."""

    def __init__(
        self,
        db: Database,
        recorder: EventRecorder,
        alert_service: AlertService,
        on_broadcast: Optional[Callable[[str, dict], None]] = None,
    ) -> None:
        self.db = db
        self.recorder = recorder
        self.alert_service = alert_service
        self.on_broadcast = on_broadcast
        self._collectors: dict[int, BaseCollector] = {}
        self._lock = threading.Lock()

    def start_all(self) -> None:
        with self.db.read() as conn:
            rows = conn.execute("SELECT id FROM watched_folders WHERE enabled = 1").fetchall()
        for row in rows:
            self.sync_folder(int(row["id"]))

    def stop_all(self) -> None:
        with self._lock:
            collectors = list(self._collectors.values())
            self._collectors.clear()
        for col in collectors:
            try:
                col.stop()
            except Exception:
                pass

    def sync_folder(self, folder_id: int) -> None:
        self.stop_folder(folder_id)

        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM watched_folders WHERE id = ?", (folder_id,)).fetchone()

        if row is None or not bool(row["enabled"]):
            if row is not None:
                self._update_status(folder_id, "paused", None)
            return

        patterns = deserialize_patterns(row["ignore_patterns"])
        strategy = row["strategy"]
        name = row["name"]
        path = row["path"]
        max_depth = int(row["max_depth"])
        poll_interval = int(row["poll_interval_seconds"])
        reconcile_interval = int(row["reconcile_interval_seconds"])

        if strategy == "realtime":
            collector: BaseCollector = RealtimeCollector(
                folder_id=folder_id,
                name=name,
                path=path,
                max_depth=max_depth,
                ignore_patterns=patterns,
                on_event=self.recorder.record,
                on_status=self._handle_status,
            )
        elif strategy == "polling":
            collector = PollingCollector(
                db=self.db,
                folder_id=folder_id,
                name=name,
                path=path,
                max_depth=max_depth,
                ignore_patterns=patterns,
                poll_interval_seconds=poll_interval,
                on_event=self.recorder.record,
                on_status=self._handle_status,
            )
        else:
            collector = HybridCollector(
                db=self.db,
                folder_id=folder_id,
                name=name,
                path=path,
                max_depth=max_depth,
                ignore_patterns=patterns,
                reconcile_interval_seconds=reconcile_interval,
                on_event=self.recorder.record,
                on_status=self._handle_status,
            )

        with self._lock:
            self._collectors[folder_id] = collector
        collector.start()

    def stop_folder(self, folder_id: int) -> None:
        with self._lock:
            existing = self._collectors.pop(folder_id, None)
        if existing is not None:
            try:
                existing.stop()
            except Exception:
                pass

    def _handle_status(self, folder_id: int, status: str, last_error: Optional[str]) -> None:
        folder_name, folder_path = self._update_status(folder_id, status, last_error)
        if folder_name:
            self.alert_service.evaluate_folder_offline(
                folder_id=folder_id,
                folder_name=folder_name,
                folder_path=folder_path,
                status=status,
            )

    def _update_status(
        self, folder_id: int, status: str, last_error: Optional[str]
    ) -> tuple[str, str]:
        now = datetime.now(timezone.utc).isoformat()
        with self.db.write() as conn:
            conn.execute(
                """
                UPDATE watched_folders
                SET status = ?, last_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, last_error, now, folder_id),
            )
            row = conn.execute(
                "SELECT name, path FROM watched_folders WHERE id = ?",
                (folder_id,),
            ).fetchone()
        if self.on_broadcast:
            self.on_broadcast(
                "folder_status",
                {
                    "folder_id": folder_id,
                    "status": status,
                    "last_error": last_error,
                    "updated_at": now,
                },
            )
        if row:
            return str(row["name"]), str(row["path"])
        return "", ""
