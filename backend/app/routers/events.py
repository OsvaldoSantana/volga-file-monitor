"""Endpoints de consulta de eventos, estatísticas de fluxo e exportação CSV/Excel."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from openpyxl import Workbook

from app.schemas import FileEventOut

router = APIRouter(prefix="/api/events", tags=["events"])


def _build_filter_clause(
    folder_id: Optional[int],
    direction: Optional[str],
    search: Optional[str],
    extension: Optional[str],
    date_from: Optional[str],
    date_to: Optional[str],
) -> tuple[str, list]:
    clauses: list[str] = []
    params: list = []

    if folder_id is not None:
        clauses.append("e.folder_id = ?")
        params.append(folder_id)
    if direction:
        clauses.append("e.direction = ?")
        params.append(direction)
    if extension:
        ext = extension.lower() if extension.startswith(".") else f".{extension.lower()}"
        clauses.append("e.extension = ?")
        params.append(ext)
    if search:
        like = f"%{search}%"
        clauses.append("(e.filename LIKE ? OR e.path LIKE ? OR COALESCE(e.old_path, '') LIKE ?)")
        params.extend([like, like, like])
    if date_from:
        clauses.append("e.detected_at >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("e.detected_at <= ?")
        params.append(date_to)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where_sql, params


def _row_to_event(row) -> FileEventOut:
    return FileEventOut(
        id=int(row["id"]),
        folder_id=int(row["folder_id"]),
        folder_name=row["folder_name"],
        direction=row["direction"],
        raw_event=row["raw_event"],
        item_type=row["item_type"],
        path=row["path"],
        old_path=row["old_path"],
        filename=row["filename"],
        extension=row["extension"] or "",
        size_bytes=row["size_bytes"],
        ntfs_owner=row["ntfs_owner"],
        collector_mode=row["collector_mode"],
        detected_at=row["detected_at"],
    )


@router.get("")
def list_events(
    request: Request,
    folder_id: Optional[int] = None,
    direction: Optional[str] = None,
    search: Optional[str] = None,
    extension: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    db = request.app.state.db
    where_sql, params = _build_filter_clause(folder_id, direction, search, extension, date_from, date_to)

    with db.read() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM file_events e {where_sql}",
            params,
        ).fetchone()[0]

        rows = conn.execute(
            f"""
            SELECT e.*, f.name AS folder_name
            FROM file_events e
            LEFT JOIN watched_folders f ON f.id = e.folder_id
            {where_sql}
            ORDER BY e.detected_at DESC, e.id DESC
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset],
        ).fetchall()

    return {
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "items": [_row_to_event(r) for r in rows],
    }


@router.get("/stats")
def get_stats(request: Request, hours: int = Query(default=24, ge=1, le=720)):
    db = request.app.state.db
    disk_monitor = request.app.state.disk_monitor
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    with db.read() as conn:
        by_dir_rows = conn.execute(
            """
            SELECT direction, COUNT(*) AS total
            FROM file_events
            WHERE detected_at >= ?
            GROUP BY direction
            """,
            (since,),
        ).fetchall()
        counts = {r["direction"]: int(r["total"]) for r in by_dir_rows}

        timeline_rows = conn.execute(
            """
            SELECT substr(detected_at, 1, 13) || ':00' AS bucket,
                   direction,
                   COUNT(*) AS total
            FROM file_events
            WHERE detected_at >= ?
            GROUP BY bucket, direction
            ORDER BY bucket ASC
            """,
            (since,),
        ).fetchall()

        top_folders = conn.execute(
            """
            SELECT f.id, f.name, f.path, f.status, f.strategy,
                   SUM(CASE WHEN e.direction = 'entrada' THEN 1 ELSE 0 END) AS entradas,
                   SUM(CASE WHEN e.direction = 'saida' THEN 1 ELSE 0 END) AS saidas,
                   COUNT(e.id) AS total
            FROM watched_folders f
            LEFT JOIN file_events e ON e.folder_id = f.id AND e.detected_at >= ?
            GROUP BY f.id
            ORDER BY total DESC, f.id ASC
            """,
            (since,),
        ).fetchall()

        latest_disks = conn.execute(
            """
            SELECT d.*
            FROM disk_metrics d
            INNER JOIN (
                SELECT drive_path, MAX(id) AS max_id
                FROM disk_metrics
                GROUP BY drive_path
            ) latest ON latest.max_id = d.id
            ORDER BY d.drive_path ASC
            """
        ).fetchall()

        unack_alerts = conn.execute(
            "SELECT COUNT(*) FROM alerts_log WHERE acknowledged = 0"
        ).fetchone()[0]

    if not latest_disks:
        disks_out = disk_monitor.collect_now()
    else:
        disks_out = [
            {
                "drive_path": r["drive_path"],
                "total_bytes": int(r["total_bytes"]),
                "used_bytes": int(r["used_bytes"]),
                "free_bytes": int(r["free_bytes"]),
                "used_percent": float(r["used_percent"]),
                "free_gb": round(int(r["free_bytes"]) / (1024 ** 3), 2),
                "total_tb": round(int(r["total_bytes"]) / (1024 ** 4), 2),
                "used_tb": round(int(r["used_bytes"]) / (1024 ** 4), 2),
                "recorded_at": r["recorded_at"],
            }
            for r in latest_disks
        ]

    # Agrupa timeline por bucket
    buckets: dict[str, dict] = {}
    for row in timeline_rows:
        b = row["bucket"]
        if b not in buckets:
            buckets[b] = {"bucket": b, "entrada": 0, "saida": 0, "alteracao": 0, "renomeacao": 0}
        buckets[b][row["direction"]] = int(row["total"])

    return {
        "window_hours": hours,
        "summary": {
            "entrada": counts.get("entrada", 0),
            "saida": counts.get("saida", 0),
            "alteracao": counts.get("alteracao", 0),
            "renomeacao": counts.get("renomeacao", 0),
            "total": sum(counts.values()),
            "unacknowledged_alerts": int(unack_alerts),
        },
        "timeline": list(buckets.values()),
        "folders": [dict(r) for r in top_folders],
        "disks": disks_out,
    }


@router.get("/export")
def export_events(
    request: Request,
    fmt: str = Query(default="csv", pattern="^(csv|xlsx)$"),
    folder_id: Optional[int] = None,
    direction: Optional[str] = None,
    search: Optional[str] = None,
    extension: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
):
    db = request.app.state.db
    where_sql, params = _build_filter_clause(folder_id, direction, search, extension, date_from, date_to)

    with db.read() as conn:
        rows = conn.execute(
            f"""
            SELECT e.id, f.name AS folder_name, e.direction, e.raw_event, e.item_type,
                   e.filename, e.extension, e.size_bytes, e.ntfs_owner, e.collector_mode,
                   e.path, e.old_path, e.detected_at
            FROM file_events e
            LEFT JOIN watched_folders f ON f.id = e.folder_id
            {where_sql}
            ORDER BY e.detected_at DESC, e.id DESC
            LIMIT 10000
            """,
            params,
        ).fetchall()

    headers = [
        "ID",
        "Pasta Monitorada",
        "Direcao",
        "Evento Bruto",
        "Tipo",
        "Arquivo/Pasta",
        "Extensao",
        "Tamanho (Bytes)",
        "Proprietario NTFS",
        "Coletor",
        "Caminho",
        "Caminho Anterior",
        "Data/Hora (UTC)",
    ]

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if fmt == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = "Auditoria Volga"
        ws.append(headers)
        for r in rows:
            ws.append(
                [
                    r["id"],
                    r["folder_name"] or "",
                    r["direction"],
                    r["raw_event"],
                    r["item_type"],
                    r["filename"],
                    r["extension"] or "",
                    r["size_bytes"] if r["size_bytes"] is not None else "",
                    r["ntfs_owner"] or "N/A (sem auditoria no servidor)",
                    r["collector_mode"],
                    r["path"],
                    r["old_path"] or "",
                    r["detected_at"],
                ]
            )
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="volga_eventos_{stamp}.xlsx"'},
        )

    sbuf = io.StringIO()
    writer = csv.writer(sbuf, delimiter=";")
    writer.writerow(headers)
    for r in rows:
        writer.writerow(
            [
                r["id"],
                r["folder_name"] or "",
                r["direction"],
                r["raw_event"],
                r["item_type"],
                r["filename"],
                r["extension"] or "",
                r["size_bytes"] if r["size_bytes"] is not None else "",
                r["ntfs_owner"] or "N/A (sem auditoria no servidor)",
                r["collector_mode"],
                r["path"],
                r["old_path"] or "",
                r["detected_at"],
            ]
        )

    csv_bytes = sbuf.getvalue().encode("utf-8-sig")
    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="volga_eventos_{stamp}.csv"'},
    )
