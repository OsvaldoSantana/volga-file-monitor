"""Coletor híbrido: eventos em tempo real + reconciliação periódica por snapshot."""

from __future__ import annotations

import os
import threading
from typing import Optional

from app.collectors.base import BaseCollector, EventCallback, StatusCallback
from app.collectors.polling_collector import reconcile_folder_snapshot
from app.collectors.realtime_collector import RealtimeCollector
from app.database import Database


class HybridCollector(BaseCollector):
    """Combina ReadDirectoryChangesW (instantâneo) com varredura de reconciliação (consistência SMB)."""

    def __init__(
        self,
        db: Database,
        folder_id: int,
        name: str,
        path: str,
        max_depth: int,
        ignore_patterns: list[str],
        reconcile_interval_seconds: int,
        on_event: EventCallback,
        on_status: StatusCallback,
    ) -> None:
        super().__init__(folder_id, name, path, max_depth, ignore_patterns, on_event, on_status)
        self.db = db
        self.reconcile_interval_seconds = reconcile_interval_seconds
        self._realtime = RealtimeCollector(
            folder_id=folder_id,
            name=name,
            path=path,
            max_depth=max_depth,
            ignore_patterns=ignore_patterns,
            on_event=on_event,
            on_status=on_status,
            collector_mode="hybrid_realtime",
        )
        self._stop_event = threading.Event()
        self._reconcile_thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._stop_event.clear()
        self._realtime.start()
        self._reconcile_thread = threading.Thread(
            target=self._reconcile_loop,
            name=f"HybridReconcile-{self.folder_id}",
            daemon=True,
        )
        self._reconcile_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._realtime.stop()
        if self._reconcile_thread and self._reconcile_thread.is_alive():
            self._reconcile_thread.join(timeout=5.0)

    def _reconcile_loop(self) -> None:
        # Baseline inicial silencioso se ainda não foi concluído
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT baseline_done FROM watched_folders WHERE id = ?",
                (self.folder_id,),
            ).fetchone()
        baseline_done = bool(row and row["baseline_done"])

        if not baseline_done and os.path.isdir(self.path):
            try:
                reconcile_folder_snapshot(
                    db=self.db,
                    folder_id=self.folder_id,
                    root_path=self.path,
                    max_depth=self.max_depth,
                    ignore_patterns=self.ignore_patterns,
                    on_event=self.on_event,
                    collector_mode="hybrid_reconcile",
                    emit_events=False,
                )
            except Exception:
                pass

        while not self._stop_event.wait(self.reconcile_interval_seconds):
            if not os.path.isdir(self.path):
                continue
            try:
                reconcile_folder_snapshot(
                    db=self.db,
                    folder_id=self.folder_id,
                    root_path=self.path,
                    max_depth=self.max_depth,
                    ignore_patterns=self.ignore_patterns,
                    on_event=self.on_event,
                    collector_mode="hybrid_reconcile",
                    emit_events=True,
                    recently_seen_guard=lambda p: self._realtime.was_recently_handled(p, window_seconds=5.0),
                )
            except Exception:
                pass
