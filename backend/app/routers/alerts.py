"""Endpoints para gerenciamento de regras e histórico de alertas."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request

from app.schemas import AlertRuleCreate, AlertRuleUpdate

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("")
def list_alerts(request: Request, limit: int = 100):
    db = request.app.state.db
    with db.read() as conn:
        alerts = conn.execute(
            "SELECT * FROM alerts_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        rules = conn.execute("SELECT * FROM alert_rules ORDER BY id ASC").fetchall()
    return {
        "alerts": [
            {**dict(a), "acknowledged": bool(a["acknowledged"])}
            for a in alerts
        ],
        "rules": [
            {**dict(r), "enabled": bool(r["enabled"])}
            for r in rules
        ],
    }


@router.post("/{alert_id}/ack")
def acknowledge_alert(alert_id: int, request: Request):
    db = request.app.state.db
    with db.write() as conn:
        cur = conn.execute("UPDATE alerts_log SET acknowledged = 1 WHERE id = ?", (alert_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Alerta não encontrado.")
    return {"acknowledged": True, "id": alert_id}


@router.post("/rules", status_code=201)
def create_rule(payload: AlertRuleCreate, request: Request):
    db = request.app.state.db
    now = datetime.now(timezone.utc).isoformat()
    with db.write() as conn:
        cur = conn.execute(
            """
            INSERT INTO alert_rules
            (name, rule_type, threshold_value, window_seconds, folder_id, webhook_url, enabled, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name.strip(),
                payload.rule_type,
                payload.threshold_value,
                payload.window_seconds,
                payload.folder_id,
                payload.webhook_url,
                1 if payload.enabled else 0,
                now,
            ),
        )
        rule_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM alert_rules WHERE id = ?", (rule_id,)).fetchone()
    return {**dict(row), "enabled": bool(row["enabled"])}


@router.patch("/rules/{rule_id}")
def update_rule(rule_id: int, payload: AlertRuleUpdate, request: Request):
    db = request.app.state.db
    updates: dict[str, object] = {}
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.threshold_value is not None:
        updates["threshold_value"] = payload.threshold_value
    if payload.window_seconds is not None:
        updates["window_seconds"] = payload.window_seconds
    if payload.webhook_url is not None:
        updates["webhook_url"] = payload.webhook_url or None
    if payload.enabled is not None:
        updates["enabled"] = 1 if payload.enabled else 0

    if not updates:
        raise HTTPException(status_code=400, detail="Nenhum campo para atualizar.")

    set_clause = ", ".join(f"{k} = ?" for k in updates)
    with db.write() as conn:
        cur = conn.execute(f"UPDATE alert_rules SET {set_clause} WHERE id = ?", list(updates.values()) + [rule_id])
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Regra não encontrada.")
        row = conn.execute("SELECT * FROM alert_rules WHERE id = ?", (rule_id,)).fetchone()
    return {**dict(row), "enabled": bool(row["enabled"])}


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: int, request: Request):
    db = request.app.state.db
    with db.write() as conn:
        cur = conn.execute("DELETE FROM alert_rules WHERE id = ?", (rule_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Regra não encontrada.")
    return {"deleted": True, "id": rule_id}
