"""Serviço de avaliação e disparo de alertas (exclusão em massa, disco crítico, pasta offline)."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

import httpx

from app.database import Database


class AlertService:
    """Avalia regras de alerta em tempo real e registra/envia notificações."""

    def __init__(
        self,
        db: Database,
        on_alert: Optional[Callable[[dict], None]] = None,
    ) -> None:
        self.db = db
        self.on_alert = on_alert
        self._cooldowns: dict[int, float] = {}
        self._lock = threading.Lock()

    def _in_cooldown(self, rule_id: int, cooldown_seconds: float) -> bool:
        now = time.monotonic()
        with self._lock:
            last = self._cooldowns.get(rule_id)
            if last is not None and (now - last) < cooldown_seconds:
                return True
            self._cooldowns[rule_id] = now
            return False

    def _create_alert(
        self,
        rule_id: Optional[int],
        severity: str,
        title: str,
        message: str,
        webhook_url: Optional[str],
    ) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        webhook_status = "not_configured"
        if webhook_url:
            webhook_status = self._dispatch_webhook(webhook_url, severity, title, message, now)

        with self.db.write() as conn:
            cur = conn.execute(
                """
                INSERT INTO alerts_log (rule_id, severity, title, message, webhook_status, acknowledged, created_at)
                VALUES (?, ?, ?, ?, ?, 0, ?)
                """,
                (rule_id, severity, title, message, webhook_status, now),
            )
            alert_id = int(cur.lastrowid)

        payload = {
            "id": alert_id,
            "rule_id": rule_id,
            "severity": severity,
            "title": title,
            "message": message,
            "webhook_status": webhook_status,
            "acknowledged": False,
            "created_at": now,
        }
        if self.on_alert:
            self.on_alert(payload)
        return payload

    def _dispatch_webhook(
        self, webhook_url: str, severity: str, title: str, message: str, timestamp: str
    ) -> str:
        body = {
            "text": f"[{severity.upper()}] {title}: {message}",
            "title": title,
            "severity": severity,
            "message": message,
            "timestamp": timestamp,
        }
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(webhook_url, json=body)
                return f"http_{resp.status_code}"
        except Exception as exc:
            return f"error:{type(exc).__name__}"

    def evaluate_event(self, folder_id: int, direction: str, extension: str) -> None:
        with self.db.read() as conn:
            rules = conn.execute(
                """
                SELECT * FROM alert_rules
                WHERE enabled = 1 AND (folder_id IS NULL OR folder_id = ?)
                """,
                (folder_id,),
            ).fetchall()

        for rule in rules:
            rule_id = int(rule["id"])
            rtype = rule["rule_type"]

            if rtype == "mass_delete" and direction == "saida":
                window_sec = int(rule["window_seconds"])
                threshold = int(rule["threshold_value"])
                since = (datetime.now(timezone.utc) - timedelta(seconds=window_sec)).isoformat()
                with self.db.read() as conn:
                    count = conn.execute(
                        """
                        SELECT COUNT(*) FROM file_events
                        WHERE folder_id = ? AND direction = 'saida' AND detected_at >= ?
                        """,
                        (folder_id, since),
                    ).fetchone()[0]
                if count >= threshold and not self._in_cooldown(rule_id, max(window_sec, 30)):
                    self._create_alert(
                        rule_id=rule_id,
                        severity="critical",
                        title=rule["name"],
                        message=f"Detectadas {count} saídas/exclusões em {window_sec}s na pasta ID {folder_id}.",
                        webhook_url=rule["webhook_url"],
                    )

            elif rtype == "extension_watch" and direction == "entrada" and extension:
                # threshold_value > 0 dispara quando entra arquivo executável/comprimido ou suspeito
                if extension in {".exe", ".bat", ".ps1", ".cmd", ".msi", ".vbs"}:
                    if not self._in_cooldown(rule_id, 15):
                        self._create_alert(
                            rule_id=rule_id,
                            severity="warning",
                            title=rule["name"],
                            message=f"Entrada de arquivo executável/script ({extension}) na pasta ID {folder_id}.",
                            webhook_url=rule["webhook_url"],
                        )

    def evaluate_disk_free(self, drive_path: str, free_gb: float, used_percent: float) -> None:
        with self.db.read() as conn:
            rules = conn.execute(
                "SELECT * FROM alert_rules WHERE enabled = 1 AND rule_type = 'disk_free_gb_below'"
            ).fetchall()

        for rule in rules:
            rule_id = int(rule["id"])
            threshold_gb = float(rule["threshold_value"])
            if free_gb <= threshold_gb and not self._in_cooldown(rule_id, max(int(rule["window_seconds"]), 300)):
                self._create_alert(
                    rule_id=rule_id,
                    severity="warning" if free_gb > threshold_gb * 0.5 else "critical",
                    title=rule["name"],
                    message=(
                        f"Unidade {drive_path} com apenas {free_gb:.1f} GB livres "
                        f"({used_percent:.1f}% em uso; limite configurado: {threshold_gb:.0f} GB)."
                    ),
                    webhook_url=rule["webhook_url"],
                )

    def evaluate_folder_offline(self, folder_id: int, folder_name: str, folder_path: str, status: str) -> None:
        if status not in ("offline", "reconnecting", "error"):
            return
        with self.db.read() as conn:
            rules = conn.execute(
                """
                SELECT * FROM alert_rules
                WHERE enabled = 1 AND rule_type = 'folder_offline' AND (folder_id IS NULL OR folder_id = ?)
                """,
                (folder_id,),
            ).fetchall()

        for rule in rules:
            rule_id = int(rule["id"])
            if not self._in_cooldown(rule_id, max(int(rule["window_seconds"]), 120)):
                self._create_alert(
                    rule_id=rule_id,
                    severity="warning",
                    title=rule["name"],
                    message=f"Pasta '{folder_name}' ({folder_path}) mudou para estado '{status}'.",
                    webhook_url=rule["webhook_url"],
                )
