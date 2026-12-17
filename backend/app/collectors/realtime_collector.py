"""Coletor em tempo real via ReadDirectoryChangesW (watchdog) com resiliência SMB."""

from __future__ import annotations

import os
import threading
import time
from typing import Optional

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from app.collectors.base import (
    BaseCollector,
    EventCallback,
    StatusCallback,
    relative_depth,
    resolve_ntfs_owner,
    safe_file_size,
)
from app.config import DEFAULT_MODIFIED_DEBOUNCE_SECONDS
from app.services.event_classifier import classify_event, should_ignore


class _WatchdogHandler(FileSystemEventHandler):
    def __init__(self, owner: "RealtimeCollector") -> None:
        super().__init__()
        self.owner = owner

    def on_created(self, event: FileSystemEvent) -> None:
        self.owner._handle_raw_event("created", event.src_path, event.is_directory)

    def on_deleted(self, event: FileSystemEvent) -> None:
        self.owner._handle_raw_event("deleted", event.src_path, event.is_directory)

    def on_modified(self, event: FileSystemEvent) -> None:
        # Windows/SMB dispara modified no diretório pai a cada criação/exclusão filha
        if event.is_directory:
            return
        self.owner._handle_raw_event("modified", event.src_path, False)

    def on_moved(self, event: FileSystemEvent) -> None:
        dest_path = getattr(event, "dest_path", None)
        self.owner._handle_raw_event("moved", event.src_path, event.is_directory, dest_path=dest_path)


class RealtimeCollector(BaseCollector):
    """Observa eventos Win32 em tempo real com debounce e reconexão SMB."""

    def __init__(
        self,
        folder_id: int,
        name: str,
        path: str,
        max_depth: int,
        ignore_patterns: list[str],
        on_event: EventCallback,
        on_status: StatusCallback,
        collector_mode: str = "realtime",
        debounce_seconds: float = DEFAULT_MODIFIED_DEBOUNCE_SECONDS,
        health_check_seconds: float = 10.0,
    ) -> None:
        super().__init__(folder_id, name, path, max_depth, ignore_patterns, on_event, on_status)
        self.collector_mode = collector_mode
        self.debounce_seconds = debounce_seconds
        self.health_check_seconds = health_check_seconds
        self._observer: Optional[Observer] = None
        self._stop_event = threading.Event()
        self._health_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._last_modified_at: dict[str, float] = {}
        self._recent_paths: dict[str, float] = {}

    def was_recently_handled(self, path: str, window_seconds: float = 5.0) -> bool:
        norm = os.path.normcase(os.path.abspath(path))
        with self._lock:
            ts = self._recent_paths.get(norm)
            if ts is None:
                return False
            return (time.monotonic() - ts) <= window_seconds

    def start(self) -> None:
        self._stop_event.clear()
        self._start_observer()
        self._health_thread = threading.Thread(
            target=self._health_loop,
            name=f"RealtimeHealth-{self.folder_id}",
            daemon=True,
        )
        self._health_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._stop_observer()
        if self._health_thread and self._health_thread.is_alive():
            self._health_thread.join(timeout=5.0)

    def _start_observer(self) -> bool:
        self._stop_observer()
        if not os.path.isdir(self.path):
            self.on_status(self.folder_id, "offline", f"Caminho inacessível: {self.path}")
            return False

        try:
            observer = Observer()
            handler = _WatchdogHandler(self)
            observer.schedule(handler, self.path, recursive=(self.max_depth > 1))
            observer.start()
            self._observer = observer
            self.on_status(self.folder_id, "watching", None)
            return True
        except Exception as exc:
            self._observer = None
            self.on_status(self.folder_id, "error", str(exc))
            return False

    def _stop_observer(self) -> None:
        obs = self._observer
        self._observer = None
        if obs is not None:
            try:
                obs.stop()
                obs.join(timeout=4.0)
            except Exception:
                pass

    def _health_loop(self) -> None:
        backoff = self.health_check_seconds
        while not self._stop_event.wait(backoff):
            dir_ok = os.path.isdir(self.path)
            obs_alive = self._observer is not None and self._observer.is_alive()
            if dir_ok and obs_alive:
                backoff = self.health_check_seconds
                continue
            if not dir_ok:
                self._stop_observer()
                self.on_status(self.folder_id, "reconnecting", f"Aguardando reconexão com {self.path}")
                backoff = min(backoff * 1.5, 60.0)
                continue
            # Diretório voltou ou observer morreu: reinicia
            if self._start_observer():
                backoff = self.health_check_seconds
            else:
                backoff = min(backoff * 1.5, 60.0)

    def _handle_raw_event(
        self,
        event_type: str,
        src_path: str,
        is_directory: bool,
        dest_path: Optional[str] = None,
    ) -> None:
        target_for_filter = dest_path or src_path
        if should_ignore(src_path, self.ignore_patterns, root_path=self.path) and (
            not dest_path or should_ignore(dest_path, self.ignore_patterns, root_path=self.path)
        ):
            return

        if relative_depth(target_for_filter, self.path) > self.max_depth:
            return

        now = time.monotonic()
        norm_src = os.path.normcase(os.path.abspath(src_path))
        norm_target = os.path.normcase(os.path.abspath(target_for_filter))

        with self._lock:
            # Limpa entradas antigas periodicamente
            if len(self._recent_paths) > 4000:
                cutoff = now - 60.0
                self._recent_paths = {k: v for k, v in self._recent_paths.items() if v >= cutoff}
                self._last_modified_at = {k: v for k, v in self._last_modified_at.items() if v >= cutoff}

            if event_type == "modified":
                last_mod = self._last_modified_at.get(norm_src)
                if last_mod is not None and (now - last_mod) < self.debounce_seconds:
                    return
                self._last_modified_at[norm_src] = now
            elif event_type == "created":
                # Evita modified imediato logo após created durante cópia rápida
                self._last_modified_at[norm_src] = now

            self._recent_paths[norm_src] = now
            self._recent_paths[norm_target] = now

        classified = classify_event(
            event_type=event_type,
            src_path=src_path,
            root_path=self.path,
            is_directory=is_directory,
            dest_path=dest_path,
        )

        size_bytes: Optional[int] = None
        ntfs_owner: Optional[str] = None
        if classified.raw_event != "deleted" and classified.raw_event != "moved_out":
            size_bytes = safe_file_size(classified.path, is_dir=is_directory)
            ntfs_owner = resolve_ntfs_owner(classified.path)

        self.on_event(self.folder_id, classified, size_bytes, ntfs_owner, self.collector_mode)
