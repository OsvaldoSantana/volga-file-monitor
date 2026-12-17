"""Motor de benchmark para comparar eficiência entre estratégias em pastas locais e na rede Y:\\."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import psutil

from app.collectors.hybrid_collector import HybridCollector
from app.collectors.polling_collector import PollingCollector, scan_directory_tree
from app.collectors.realtime_collector import RealtimeCollector
from app.database import Database
from app.schemas import BenchmarkRequest
from app.services.event_classifier import ClassifiedEvent


def _is_network_path(path: str) -> bool:
    if path.startswith("\\\\"):
        return True
    drive, _ = os.path.splitdrive(os.path.abspath(path))
    return drive.upper() == "Y:"


def _percentile(values: list[float], pct: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


class BenchmarkService:
    """Executa testes controlados (sintéticos) ou passivos (read-only) e persiste os resultados."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def run(self, req: BenchmarkRequest) -> list[dict]:
        target = os.path.abspath(req.target_path)
        if not os.path.isdir(target):
            raise FileNotFoundError(f"Diretório não encontrado ou inacessível: {target}")

        if req.mode == "readonly":
            return [self._run_readonly(target, req)]
        return [self._run_synthetic_strategy(target, strategy, req.file_count) for strategy in req.strategies]

    def _run_readonly(self, target: str, req: BenchmarkRequest) -> dict:
        proc = psutil.Process(os.getpid())
        proc.cpu_percent(interval=None)
        t0 = time.perf_counter()
        entries = scan_directory_tree(
            root_path=target,
            max_depth=req.max_depth,
            ignore_patterns=[],
            max_entries=req.max_files_readonly,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        cpu_pct = proc.cpu_percent(interval=None)
        mem_mb = proc.memory_info().rss / (1024 * 1024)

        count = len(entries)
        fps = round(count / (elapsed_ms / 1000.0), 2) if elapsed_ms > 0 else 0.0
        truncated = count >= req.max_files_readonly

        if count > 3000 or elapsed_ms > 2500:
            rec = (
                f"Alta contagem ({count} itens em {elapsed_ms:.0f} ms, {fps:.0f} itens/s). "
                "Recomendado modo 'realtime' ou 'hybrid' com reconciliação >= 600s e max_depth <= 4."
            )
        elif _is_network_path(target):
            rec = (
                f"Leitura SMB saudável ({count} itens em {elapsed_ms:.0f} ms, {fps:.0f} itens/s). "
                "Recomendado modo 'hybrid' (eventos em tempo real + reconciliação a cada 300s)."
            )
        else:
            rec = (
                f"Leitura local muito rápida ({count} itens em {elapsed_ms:.0f} ms, {fps:.0f} itens/s). "
                "Qualquer modo é eficiente; 'hybrid' oferece máxima garantia."
            )

        record = {
            "target_path": target,
            "mode": "readonly",
            "strategy": "scandir",
            "files_tested": count,
            "events_expected": 0,
            "events_captured": count,
            "capture_rate": 100.0,
            "avg_latency_ms": None,
            "p95_latency_ms": None,
            "duration_ms": round(elapsed_ms, 2),
            "files_per_second": fps,
            "cpu_percent": round(cpu_pct, 2),
            "memory_mb": round(mem_mb, 2),
            "recommendation": rec,
            "details": {
                "truncated_at_limit": truncated,
                "max_depth": req.max_depth,
                "network_path": _is_network_path(target),
            },
        }
        return self._save_run(record)

    def _run_synthetic_strategy(self, target: str, strategy: str, file_count: int) -> dict:
        bench_dir = os.path.join(target, f"_vfm_benchmark_tmp_{uuid.uuid4().hex[:8]}")
        os.makedirs(bench_dir, exist_ok=True)
        temp_db_dir = tempfile.mkdtemp(prefix="vfm_bench_db_")

        try:
            bench_db = Database(Path(temp_db_dir) / "bench.db")
            now_iso = datetime.now(timezone.utc).isoformat()
            with bench_db.write() as conn:
                conn.execute(
                    """
                    INSERT INTO watched_folders
                    (id, name, path, strategy, poll_interval_seconds, reconcile_interval_seconds, max_depth, ignore_patterns, enabled, status, created_at, updated_at)
                    VALUES (1, 'Benchmark', ?, ?, 1, 2, 3, '[]', 1, 'watching', ?, ?)
                    """,
                    (bench_dir, strategy, now_iso, now_iso),
                )

            lock = threading.Lock()
            action_times: dict[tuple[str, str], float] = {}
            captured_keys: set[tuple[str, str]] = set()
            latencies_ms: list[float] = []
            ready_event = threading.Event()

            def on_status(_fid: int, status: str, _err: Optional[str]) -> None:
                if status == "watching":
                    ready_event.set()

            def on_event(
                _fid: int,
                ev: ClassifiedEvent,
                _size: Optional[int],
                _owner: Optional[str],
                _mode: str,
            ) -> None:
                recv_t = time.perf_counter()
                norm_p = os.path.normcase(os.path.abspath(ev.path))
                key = (ev.direction, norm_p)
                with lock:
                    if key in action_times and key not in captured_keys:
                        captured_keys.add(key)
                        latencies_ms.append((recv_t - action_times[key]) * 1000.0)

            if strategy == "realtime":
                collector = RealtimeCollector(
                    folder_id=1,
                    name="Benchmark",
                    path=bench_dir,
                    max_depth=3,
                    ignore_patterns=[],
                    on_event=on_event,
                    on_status=on_status,
                    debounce_seconds=0.1,
                )
            elif strategy == "polling":
                collector = PollingCollector(
                    db=bench_db,
                    folder_id=1,
                    name="Benchmark",
                    path=bench_dir,
                    max_depth=3,
                    ignore_patterns=[],
                    poll_interval_seconds=1,
                    on_event=on_event,
                    on_status=on_status,
                )
            else:
                collector = HybridCollector(
                    db=bench_db,
                    folder_id=1,
                    name="Benchmark",
                    path=bench_dir,
                    max_depth=3,
                    ignore_patterns=[],
                    reconcile_interval_seconds=2,
                    on_event=on_event,
                    on_status=on_status,
                )

            proc = psutil.Process(os.getpid())
            proc.cpu_percent(interval=None)
            t_start = time.perf_counter()
            collector.start()
            ready_event.wait(timeout=3.0)
            time.sleep(0.3)

            try:
                created_paths: list[str] = []
                # 1. Criação (entrada)
                for i in range(file_count):
                    p = os.path.join(bench_dir, f"bench_{i:03d}.txt")
                    norm_p = os.path.normcase(os.path.abspath(p))
                    with lock:
                        action_times[("entrada", norm_p)] = time.perf_counter()
                    with open(p, "wb") as f:
                        f.write(b"VOLGA_BENCHMARK_SAMPLE\n" * 16)
                    created_paths.append(p)

                time.sleep(0.4 if strategy != "polling" else 1.4)

                # 2. Exclusão (saída)
                for p in created_paths:
                    norm_p = os.path.normcase(os.path.abspath(p))
                    with lock:
                        action_times[("saida", norm_p)] = time.perf_counter()
                    os.remove(p)

                expected = len(action_times)
                wait_budget = max(5.0, file_count * 0.05)
                deadline = time.perf_counter() + wait_budget
                while time.perf_counter() < deadline:
                    with lock:
                        if len(captured_keys) >= expected:
                            break
                    time.sleep(0.1)
            finally:
                collector.stop()

            duration_ms = (time.perf_counter() - t_start) * 1000.0
            cpu_pct = proc.cpu_percent(interval=None)
            mem_mb = proc.memory_info().rss / (1024 * 1024)

            with lock:
                captured = len(captured_keys)
                expected = len(action_times)
                lats = list(latencies_ms)

            capture_rate = round((captured / expected) * 100.0, 2) if expected > 0 else 0.0
            avg_lat = round(sum(lats) / len(lats), 2) if lats else None
            p95_lat = _percentile(lats, 95.0)
            fps = round((file_count * 2) / (duration_ms / 1000.0), 2) if duration_ms > 0 else 0.0

            if capture_rate >= 98.0 and (avg_lat or 9999) < 300:
                rec = f"Modo '{strategy}' capturou {capture_rate:.1f}% dos eventos com baixa latência ({avg_lat} ms)."
            elif capture_rate >= 95.0:
                rec = f"Modo '{strategy}' confiável ({capture_rate:.1f}%), latência média de {avg_lat} ms."
            else:
                rec = (
                    f"Modo '{strategy}' capturou {capture_rate:.1f}% em rajada; "
                    "considere 'hybrid' para reconciliar perdas de buffer SMB."
                )

            record = {
                "target_path": target,
                "mode": "synthetic",
                "strategy": strategy,
                "files_tested": file_count,
                "events_expected": expected,
                "events_captured": captured,
                "capture_rate": capture_rate,
                "avg_latency_ms": avg_lat,
                "p95_latency_ms": p95_lat,
                "duration_ms": round(duration_ms, 2),
                "files_per_second": fps,
                "cpu_percent": round(cpu_pct, 2),
                "memory_mb": round(mem_mb, 2),
                "recommendation": rec,
                "details": {
                    "network_path": _is_network_path(target),
                    "operations": ["create", "delete"],
                },
            }
            return self._save_run(record)
        finally:
            shutil.rmtree(bench_dir, ignore_errors=True)
            shutil.rmtree(temp_db_dir, ignore_errors=True)

    def _save_run(self, rec: dict) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        with self.db.write() as conn:
            cur = conn.execute(
                """
                INSERT INTO benchmark_runs (
                    target_path, mode, strategy, files_tested, events_expected, events_captured,
                    capture_rate, avg_latency_ms, p95_latency_ms, duration_ms, files_per_second,
                    cpu_percent, memory_mb, recommendation, details_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec["target_path"],
                    rec["mode"],
                    rec["strategy"],
                    rec["files_tested"],
                    rec["events_expected"],
                    rec["events_captured"],
                    rec["capture_rate"],
                    rec["avg_latency_ms"],
                    rec["p95_latency_ms"],
                    rec["duration_ms"],
                    rec["files_per_second"],
                    rec["cpu_percent"],
                    rec["memory_mb"],
                    rec["recommendation"],
                    json.dumps(rec["details"], ensure_ascii=False),
                    now,
                ),
            )
            run_id = int(cur.lastrowid)
        return {**rec, "id": run_id, "created_at": now}
