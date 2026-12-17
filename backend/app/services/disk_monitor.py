"""Monitoramento periódico de ocupação de disco (ex.: unidade Y:\\ do Volga Fileserver)."""

from __future__ import annotations

import os
import shutil
import threading
from datetime import datetime, timezone
from typing import Optional

from app.config import DEFAULT_DISK_CHECK_SECONDS, DEFAULT_MONITORED_DRIVE
from app.database import Database
from app.services.alert_service import AlertService


def read_drive_usage(drive_path: str) -> Optional[dict]:
    """Lê capacidade total, usada e livre de uma unidade ou pasta acessível."""
    try:
        if not os.path.exists(drive_path):
            return None
        usage = shutil.disk_usage(drive_path)
        used_percent = (usage.used / usage.total * 100.0) if usage.total > 0 else 0.0
        return {
            "drive_path": drive_path,
            "total_bytes": int(usage.total),
            "used_bytes": int(usage.used),
            "free_bytes": int(usage.free),
            "used_percent": round(used_percent, 2),
            "free_gb": round(usage.free / (1024 ** 3), 2),
            "total_tb": round(usage.total / (1024 ** 4), 2),
            "used_tb": round(usage.used / (1024 ** 4), 2),
        }
    except OSError:
        return None


class DiskMonitorService:
    """Registra periodicamente a ocupação de Y:\\ e das raízes monitoradas."""

    def __init__(
        self,
        db: Database,
        alert_service: AlertService,
        interval_seconds: int = DEFAULT_DISK_CHECK_SECONDS,
    ) -> None:
        self.db = db
        self.alert_service = alert_service
        self.interval_seconds = interval_seconds
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="DiskMonitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=4.0)

    def collect_now(self) -> list[dict]:
        """Coleta leitura imediata das unidades relevantes (Y:\\ e raízes das pastas ativas)."""
        targets: list[str] = []
        if os.path.exists(DEFAULT_MONITORED_DRIVE):
            targets.append(DEFAULT_MONITORED_DRIVE)

        with self.db.read() as conn:
            rows = conn.execute("SELECT path FROM watched_folders WHERE enabled = 1").fetchall()
        for row in rows:
            drive, _ = os.path.splitdrive(row["path"])
            root = f"{drive}\\" if drive else os.path.abspath(row["path"])
            if root and root not in targets and os.path.exists(root):
                targets.append(root)

        if not targets:
            # Fallback para unidade local do workspace caso Y:\ não esteja montada no momento
            drive, _ = os.path.splitdrive(os.getcwd())
            if drive:
                targets.append(f"{drive}\\")

        recorded: list[dict] = []
        now = datetime.now(timezone.utc).isoformat()
        for target in targets:
            info = read_drive_usage(target)
            if not info:
                continue
            with self.db.write() as conn:
                conn.execute(
                    """
                    INSERT INTO disk_metrics (drive_path, total_bytes, used_bytes, free_bytes, used_percent, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        info["drive_path"],
                        info["total_bytes"],
                        info["used_bytes"],
                        info["free_bytes"],
                        info["used_percent"],
                        now,
                    ),
                )
            info["recorded_at"] = now
            recorded.append(info)
            self.alert_service.evaluate_disk_free(
                drive_path=info["drive_path"],
                free_gb=info["free_gb"],
                used_percent=info["used_percent"],
            )
        return recorded

    def _loop(self) -> None:
        self.collect_now()
        while not self._stop_event.wait(self.interval_seconds):
            try:
                self.collect_now()
            except Exception:
                pass
