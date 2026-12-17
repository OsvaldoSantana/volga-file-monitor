"""Testes de integração dos coletores realtime, polling e hybrid em pastas locais."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from app.collectors.hybrid_collector import HybridCollector
from app.collectors.polling_collector import PollingCollector, reconcile_folder_snapshot
from app.collectors.realtime_collector import RealtimeCollector
from app.database import Database


def _create_folder_row(db: Database, path: str, strategy: str) -> int:
    now = datetime.now(timezone.utc).isoformat()
    with db.write() as conn:
        cur = conn.execute(
            """
            INSERT INTO watched_folders
            (name, path, strategy, poll_interval_seconds, reconcile_interval_seconds, max_depth, ignore_patterns, enabled, status, created_at, updated_at)
            VALUES (?, ?, ?, 1, 2, 4, '[]', 1, 'idle', ?, ?)
            """,
            ("Teste", path, strategy, now, now),
        )
        return int(cur.lastrowid)


def test_realtime_collector_captures_create_rename_delete(tmp_path: Path):
    watch_dir = tmp_path / "rt"
    watch_dir.mkdir()
    captured: list[tuple[str, str, str]] = []
    lock = threading.Lock()
    ready = threading.Event()

    def on_status(_fid: int, status: str, _err):
        if status == "watching":
            ready.set()

    def on_event(_fid: int, ev, _size, _owner, mode: str):
        with lock:
            captured.append((ev.direction, ev.filename, mode))

    collector = RealtimeCollector(
        folder_id=1,
        name="RT",
        path=str(watch_dir),
        max_depth=3,
        ignore_patterns=[],
        on_event=on_event,
        on_status=on_status,
        debounce_seconds=0.1,
    )
    collector.start()
    try:
        assert ready.wait(timeout=3.0)
        time.sleep(0.15)

        f1 = watch_dir / "entrada.txt"
        f1.write_text("conteudo", encoding="utf-8")
        time.sleep(0.25)

        f2 = watch_dir / "renomeado.txt"
        f1.rename(f2)
        time.sleep(0.25)

        f2.unlink()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            with lock:
                dirs = {d for d, _, _ in captured}
                if {"entrada", "renomeacao", "saida"}.issubset(dirs):
                    break
            time.sleep(0.05)

        with lock:
            directions = {d for d, _, _ in captured}
        assert "entrada" in directions
        assert "saida" in directions
        assert "renomeacao" in directions
    finally:
        collector.stop()


def test_polling_reconciliation_detects_entry_modification_and_exit(tmp_path: Path):
    db = Database(tmp_path / "poll.db")
    watch_dir = tmp_path / "poll"
    watch_dir.mkdir()
    fid = _create_folder_row(db, str(watch_dir), "polling")

    events: list[tuple[str, str, int | None]] = []

    def on_event(_fid: int, ev, size, _owner, _mode: str):
        events.append((ev.direction, ev.filename, size))

    # Baseline inicial silencioso
    reconcile_folder_snapshot(db, fid, str(watch_dir), 3, [], on_event, emit_events=False)
    assert events == []

    # Entrada
    sample = watch_dir / "relatorio.csv"
    sample.write_bytes(b"a,b,c\n1,2,3\n")
    reconcile_folder_snapshot(db, fid, str(watch_dir), 3, [], on_event, emit_events=True)
    assert ("entrada", "relatorio.csv", 12) in events

    # Modificação
    events.clear()
    sample.write_bytes(b"a,b,c\n1,2,3\n4,5,6\n")
    reconcile_folder_snapshot(db, fid, str(watch_dir), 3, [], on_event, emit_events=True)
    assert ("alteracao", "relatorio.csv", 18) in events

    # Saída
    events.clear()
    sample.unlink()
    reconcile_folder_snapshot(db, fid, str(watch_dir), 3, [], on_event, emit_events=True)
    assert ("saida", "relatorio.csv", 18) in events


def test_hybrid_and_polling_collectors_start_and_stop(tmp_path: Path):
    db = Database(tmp_path / "hyb.db")
    watch_dir = tmp_path / "hyb"
    watch_dir.mkdir()
    fid = _create_folder_row(db, str(watch_dir), "hybrid")

    captured = []
    p_col = PollingCollector(
        db=db,
        folder_id=fid,
        name="P",
        path=str(watch_dir),
        max_depth=2,
        ignore_patterns=[],
        poll_interval_seconds=1,
        on_event=lambda *_args: None,
        on_status=lambda *_args: None,
    )
    p_col.start()
    time.sleep(0.2)
    p_col.stop()

    h_col = HybridCollector(
        db=db,
        folder_id=fid,
        name="H",
        path=str(watch_dir),
        max_depth=2,
        ignore_patterns=[],
        reconcile_interval_seconds=2,
        on_event=lambda _fid, ev, *_rest: captured.append(ev.direction),
        on_status=lambda *_args: None,
    )
    h_col.start()
    time.sleep(0.2)
    (watch_dir / "novo.txt").write_text("ok", encoding="utf-8")
    time.sleep(0.4)
    h_col.stop()
    assert "entrada" in captured
