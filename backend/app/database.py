"""Camada de persistência SQLite em modo WAL."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import DB_PATH

_WRITE_LOCK = threading.RLock()


class Database:
    """Gerencia conexões e migrações SQLite thread-safe."""

    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        with _WRITE_LOCK:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self.write() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS watched_folders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    path TEXT NOT NULL UNIQUE,
                    strategy TEXT NOT NULL DEFAULT 'hybrid',
                    poll_interval_seconds INTEGER NOT NULL DEFAULT 30,
                    reconcile_interval_seconds INTEGER NOT NULL DEFAULT 300,
                    max_depth INTEGER NOT NULL DEFAULT 5,
                    ignore_patterns TEXT NOT NULL DEFAULT '[]',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    baseline_done INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'idle',
                    last_error TEXT,
                    last_sync_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS file_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    folder_id INTEGER NOT NULL,
                    direction TEXT NOT NULL,
                    raw_event TEXT NOT NULL,
                    item_type TEXT NOT NULL,
                    path TEXT NOT NULL,
                    old_path TEXT,
                    filename TEXT NOT NULL,
                    extension TEXT NOT NULL DEFAULT '',
                    size_bytes INTEGER,
                    ntfs_owner TEXT,
                    collector_mode TEXT NOT NULL,
                    detected_at TEXT NOT NULL,
                    FOREIGN KEY (folder_id) REFERENCES watched_folders(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_file_events_detected_at
                    ON file_events (detected_at DESC);
                CREATE INDEX IF NOT EXISTS idx_file_events_folder_dir
                    ON file_events (folder_id, direction, detected_at DESC);
                CREATE INDEX IF NOT EXISTS idx_file_events_filename
                    ON file_events (filename);

                CREATE TABLE IF NOT EXISTS folder_snapshots (
                    folder_id INTEGER NOT NULL,
                    rel_path TEXT NOT NULL,
                    item_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    mtime_ns INTEGER NOT NULL DEFAULT 0,
                    last_seen_at TEXT NOT NULL,
                    PRIMARY KEY (folder_id, rel_path),
                    FOREIGN KEY (folder_id) REFERENCES watched_folders(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS disk_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    drive_path TEXT NOT NULL,
                    total_bytes INTEGER NOT NULL,
                    used_bytes INTEGER NOT NULL,
                    free_bytes INTEGER NOT NULL,
                    used_percent REAL NOT NULL,
                    recorded_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_disk_metrics_drive_time
                    ON disk_metrics (drive_path, recorded_at DESC);

                CREATE TABLE IF NOT EXISTS alert_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    rule_type TEXT NOT NULL,
                    threshold_value REAL NOT NULL,
                    window_seconds INTEGER NOT NULL DEFAULT 60,
                    folder_id INTEGER,
                    webhook_url TEXT,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (folder_id) REFERENCES watched_folders(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS alerts_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rule_id INTEGER,
                    severity TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    webhook_status TEXT,
                    acknowledged INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (rule_id) REFERENCES alert_rules(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS benchmark_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target_path TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    strategy TEXT NOT NULL,
                    files_tested INTEGER NOT NULL,
                    events_expected INTEGER NOT NULL,
                    events_captured INTEGER NOT NULL,
                    capture_rate REAL NOT NULL,
                    avg_latency_ms REAL,
                    p95_latency_ms REAL,
                    duration_ms REAL NOT NULL,
                    files_per_second REAL,
                    cpu_percent REAL,
                    memory_mb REAL,
                    recommendation TEXT,
                    details_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                """
            )
            self._seed_default_alert_rules(conn)

    def _seed_default_alert_rules(self, conn: sqlite3.Connection) -> None:
        existing = conn.execute("SELECT COUNT(*) FROM alert_rules").fetchone()[0]
        if existing > 0:
            return
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        defaults = [
            ("Exclusão em massa", "mass_delete", 15.0, 60, None, None, 1, now),
            ("Espaço livre crítico em Y:", "disk_free_gb_below", 500.0, 300, None, None, 1, now),
            ("Pasta de rede inacessível", "folder_offline", 1.0, 60, None, None, 1, now),
        ]
        conn.executemany(
            """
            INSERT INTO alert_rules
            (name, rule_type, threshold_value, window_seconds, folder_id, webhook_url, enabled, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            defaults,
        )


def serialize_patterns(patterns: list[str]) -> str:
    return json.dumps(patterns, ensure_ascii=False)


def deserialize_patterns(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []
