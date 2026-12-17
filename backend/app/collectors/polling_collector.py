"""Coletor por varredura incremental usando os.scandir e snapshots SQLite."""

from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from typing import Callable, Optional

from app.collectors.base import BaseCollector, EventCallback, StatusCallback, resolve_ntfs_owner
from app.database import Database
from app.services.event_classifier import ClassifiedEvent, extract_filename_and_ext, should_ignore


def scan_directory_tree(
    root_path: str,
    max_depth: int,
    ignore_patterns: list[str],
    max_entries: Optional[int] = None,
) -> dict[str, tuple[str, int, int]]:
    """Varre a árvore com os.scandir retornando rel_path -> (item_type, size_bytes, mtime_ns)."""
    results: dict[str, tuple[str, int, int]] = {}
    root_abs = os.path.abspath(root_path)
    stack: list[tuple[str, int]] = [(root_abs, 0)]

    while stack:
        current_dir, depth = stack.pop()
        try:
            with os.scandir(current_dir) as it:
                for entry in it:
                    full_path = entry.path
                    if should_ignore(full_path, ignore_patterns, root_path=root_abs):
                        continue
                    rel_path = os.path.relpath(full_path, root_abs)
                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                        stat_res = entry.stat(follow_symlinks=False)
                        size_bytes = 0 if is_dir else int(stat_res.st_size)
                        mtime_ns = int(getattr(stat_res, "st_mtime_ns", int(stat_res.st_mtime * 1e9)))
                    except OSError:
                        continue

                    results[rel_path] = ("dir" if is_dir else "file", size_bytes, mtime_ns)
                    if max_entries is not None and len(results) >= max_entries:
                        return results

                    if is_dir and (depth + 1) < max_depth:
                        stack.append((full_path, depth + 1))
        except OSError:
            if current_dir == root_abs:
                raise
            continue

    return results


def reconcile_folder_snapshot(
    db: Database,
    folder_id: int,
    root_path: str,
    max_depth: int,
    ignore_patterns: list[str],
    on_event: EventCallback,
    collector_mode: str = "polling",
    emit_events: bool = True,
    recently_seen_guard: Optional[Callable[[str], bool]] = None,
) -> tuple[int, int]:
    """Compara o estado atual da pasta com o snapshot salvo no SQLite."""
    current = scan_directory_tree(root_path, max_depth=max_depth, ignore_patterns=ignore_patterns)
    now = datetime.now(timezone.utc).isoformat()

    with db.read() as conn:
        rows = conn.execute(
            "SELECT rel_path, item_type, size_bytes, mtime_ns FROM folder_snapshots WHERE folder_id = ?",
            (folder_id,),
        ).fetchall()

    previous: dict[str, tuple[str, int, int]] = {
        r["rel_path"]: (r["item_type"], int(r["size_bytes"]), int(r["mtime_ns"])) for r in rows
    }

    events_emitted = 0
    if emit_events:
        # Entradas e modificações
        for rel_path, (item_type, size_bytes, mtime_ns) in current.items():
            full_path = os.path.join(root_path, rel_path)
            if recently_seen_guard and recently_seen_guard(full_path):
                continue
            prev = previous.get(rel_path)
            if prev is None:
                name, ext = extract_filename_and_ext(full_path, item_type)
                ev = ClassifiedEvent(
                    direction="entrada",
                    raw_event="created",
                    item_type=item_type,
                    path=full_path,
                    old_path=None,
                    filename=name,
                    extension=ext,
                )
                owner = resolve_ntfs_owner(full_path)
                on_event(folder_id, ev, None if item_type == "dir" else size_bytes, owner, collector_mode)
                events_emitted += 1
            elif item_type == "file" and (prev[1] != size_bytes or prev[2] != mtime_ns):
                name, ext = extract_filename_and_ext(full_path, item_type)
                ev = ClassifiedEvent(
                    direction="alteracao",
                    raw_event="modified",
                    item_type="file",
                    path=full_path,
                    old_path=None,
                    filename=name,
                    extension=ext,
                )
                owner = resolve_ntfs_owner(full_path)
                on_event(folder_id, ev, size_bytes, owner, collector_mode)
                events_emitted += 1

        # Saídas (exclusões ou movimentações para fora)
        for rel_path, (item_type, prev_size, _prev_mtime) in previous.items():
            if rel_path in current:
                continue
            full_path = os.path.join(root_path, rel_path)
            if recently_seen_guard and recently_seen_guard(full_path):
                continue
            name, ext = extract_filename_and_ext(full_path, item_type)
            ev = ClassifiedEvent(
                direction="saida",
                raw_event="deleted",
                item_type=item_type,
                path=full_path,
                old_path=None,
                filename=name,
                extension=ext,
            )
            on_event(folder_id, ev, None if item_type == "dir" else prev_size, None, collector_mode)
            events_emitted += 1

    # Atualiza snapshot completo no SQLite e marca baseline como concluído
    with db.write() as conn:
        conn.execute("DELETE FROM folder_snapshots WHERE folder_id = ?", (folder_id,))
        conn.executemany(
            """
            INSERT INTO folder_snapshots (folder_id, rel_path, item_type, size_bytes, mtime_ns, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (folder_id, rel_path, item_type, size_bytes, mtime_ns, now)
                for rel_path, (item_type, size_bytes, mtime_ns) in current.items()
            ],
        )
        conn.execute(
            "UPDATE watched_folders SET baseline_done = 1, last_sync_at = ? WHERE id = ?",
            (now, folder_id),
        )

    return len(current), events_emitted


class PollingCollector(BaseCollector):
    """Coletor periódico baseado em os.scandir + comparação com snapshot SQLite."""

    def __init__(
        self,
        db: Database,
        folder_id: int,
        name: str,
        path: str,
        max_depth: int,
        ignore_patterns: list[str],
        poll_interval_seconds: int,
        on_event: EventCallback,
        on_status: StatusCallback,
    ) -> None:
        super().__init__(folder_id, name, path, max_depth, ignore_patterns, on_event, on_status)
        self.db = db
        self.poll_interval_seconds = poll_interval_seconds
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"PollingCollector-{self.folder_id}",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5.0)

    def _run_loop(self) -> None:
        # Primeiro ciclo cria/atualiza baseline silenciosamente se ainda não foi feito
        while not self._stop_event.is_set():
            try:
                if not os.path.isdir(self.path):
                    self.on_status(self.folder_id, "offline", f"Caminho inacessível: {self.path}")
                else:
                    with self.db.read() as conn:
                        row = conn.execute(
                            "SELECT baseline_done FROM watched_folders WHERE id = ?",
                            (self.folder_id,),
                        ).fetchone()
                    baseline_done = bool(row and row["baseline_done"])
                    reconcile_folder_snapshot(
                        db=self.db,
                        folder_id=self.folder_id,
                        root_path=self.path,
                        max_depth=self.max_depth,
                        ignore_patterns=self.ignore_patterns,
                        on_event=self.on_event,
                        collector_mode="polling",
                        emit_events=baseline_done,
                    )
                    self.on_status(self.folder_id, "watching", None)
            except Exception as exc:
                self.on_status(self.folder_id, "error", str(exc))

            self._stop_event.wait(self.poll_interval_seconds)
