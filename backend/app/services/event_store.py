"""Persistência de eventos, atualização incremental de snapshots e broadcast."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Callable, Optional

from app.database import Database
from app.services.alert_service import AlertService
from app.services.event_classifier import ClassifiedEvent


class EventRecorder:
    """Centraliza gravação de eventos, cache de tamanho para exclusões futuras e alertas."""

    def __init__(
        self,
        db: Database,
        alert_service: AlertService,
        on_broadcast: Optional[Callable[[str, dict], None]] = None,
    ) -> None:
        self.db = db
        self.alert_service = alert_service
        self.on_broadcast = on_broadcast

    def record(
        self,
        folder_id: int,
        event: ClassifiedEvent,
        size_bytes: Optional[int],
        ntfs_owner: Optional[str],
        collector_mode: str,
    ) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        resolved_size = size_bytes

        with self.db.write() as conn:
            folder_row = conn.execute(
                "SELECT id, name, path FROM watched_folders WHERE id = ?",
                (folder_id,),
            ).fetchone()
            if folder_row is None:
                return {}

            folder_root = folder_row["path"]
            folder_name = folder_row["name"]

            # Se foi uma saída e não sabemos o tamanho, busca no último snapshot conhecido
            rel_path = self._safe_rel_path(event.path, folder_root)
            if resolved_size is None and event.direction == "saida" and rel_path is not None:
                snap = conn.execute(
                    "SELECT size_bytes FROM folder_snapshots WHERE folder_id = ? AND rel_path = ?",
                    (folder_id, rel_path),
                ).fetchone()
                if snap is not None and event.item_type == "file":
                    resolved_size = int(snap["size_bytes"])

            cur = conn.execute(
                """
                INSERT INTO file_events (
                    folder_id, direction, raw_event, item_type, path, old_path,
                    filename, extension, size_bytes, ntfs_owner, collector_mode, detected_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    folder_id,
                    event.direction,
                    event.raw_event,
                    event.item_type,
                    event.path,
                    event.old_path,
                    event.filename,
                    event.extension,
                    resolved_size,
                    ntfs_owner,
                    collector_mode,
                    now,
                ),
            )
            event_id = int(cur.lastrowid)

            # Mantém folder_snapshots atualizado incrementalmente quando vier de realtime
            if collector_mode in ("realtime", "hybrid_realtime") and rel_path is not None:
                self._update_snapshot_incremental(
                    conn=conn,
                    folder_id=folder_id,
                    folder_root=folder_root,
                    event=event,
                    rel_path=rel_path,
                    size_bytes=resolved_size or 0,
                    now=now,
                )

            conn.execute(
                "UPDATE watched_folders SET last_sync_at = ? WHERE id = ?",
                (now, folder_id),
            )

        payload = {
            "id": event_id,
            "folder_id": folder_id,
            "folder_name": folder_name,
            "direction": event.direction,
            "raw_event": event.raw_event,
            "item_type": event.item_type,
            "path": event.path,
            "old_path": event.old_path,
            "filename": event.filename,
            "extension": event.extension,
            "size_bytes": resolved_size,
            "ntfs_owner": ntfs_owner,
            "collector_mode": collector_mode,
            "detected_at": now,
        }

        self.alert_service.evaluate_event(
            folder_id=folder_id,
            direction=event.direction,
            extension=event.extension,
        )
        if self.on_broadcast:
            self.on_broadcast("file_event", payload)

        return payload

    def _safe_rel_path(self, target_path: str, root_path: str) -> Optional[str]:
        try:
            rel = os.path.relpath(os.path.abspath(target_path), os.path.abspath(root_path))
            return None if rel.startswith("..") else rel
        except ValueError:
            return None

    def _update_snapshot_incremental(
        self,
        conn,
        folder_id: int,
        folder_root: str,
        event: ClassifiedEvent,
        rel_path: str,
        size_bytes: int,
        now: str,
    ) -> None:
        if event.direction == "saida":
            conn.execute(
                "DELETE FROM folder_snapshots WHERE folder_id = ? AND rel_path = ?",
                (folder_id, rel_path),
            )
            return

        if event.old_path:
            old_rel = self._safe_rel_path(event.old_path, folder_root)
            if old_rel is not None:
                conn.execute(
                    "DELETE FROM folder_snapshots WHERE folder_id = ? AND rel_path = ?",
                    (folder_id, old_rel),
                )

        mtime_ns = 0
        try:
            if os.path.exists(event.path):
                st = os.stat(event.path)
                mtime_ns = int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)))
        except OSError:
            pass

        conn.execute(
            """
            INSERT INTO folder_snapshots (folder_id, rel_path, item_type, size_bytes, mtime_ns, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(folder_id, rel_path) DO UPDATE SET
                item_type = excluded.item_type,
                size_bytes = excluded.size_bytes,
                mtime_ns = excluded.mtime_ns,
                last_seen_at = excluded.last_seen_at
            """,
            (folder_id, rel_path, event.item_type, size_bytes, mtime_ns, now),
        )
