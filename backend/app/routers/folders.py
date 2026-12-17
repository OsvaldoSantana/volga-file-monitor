"""Endpoints para gerenciar pastas monitoradas e navegar diretórios locais/SMB."""

from __future__ import annotations

import os
import string
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool

from app.collectors.polling_collector import reconcile_folder_snapshot
from app.database import deserialize_patterns, serialize_patterns
from app.schemas import FolderCreate, FolderOut, FolderUpdate

router = APIRouter(prefix="/api/folders", tags=["folders"])


def _row_to_folder(row) -> FolderOut:
    return FolderOut(
        id=int(row["id"]),
        name=str(row["name"]),
        path=str(row["path"]),
        strategy=row["strategy"],
        poll_interval_seconds=int(row["poll_interval_seconds"]),
        reconcile_interval_seconds=int(row["reconcile_interval_seconds"]),
        max_depth=int(row["max_depth"]),
        ignore_patterns=deserialize_patterns(row["ignore_patterns"]),
        enabled=bool(row["enabled"]),
        status=str(row["status"]),
        last_error=row["last_error"],
        last_sync_at=row["last_sync_at"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _is_drive_root(path: str) -> bool:
    abs_p = os.path.abspath(path)
    drive, tail = os.path.splitdrive(abs_p)
    return bool(drive) and tail in ("\\", "/", "")


@router.get("", response_model=list[FolderOut])
def list_folders(request: Request):
    db = request.app.state.db
    with db.read() as conn:
        rows = conn.execute("SELECT * FROM watched_folders ORDER BY id ASC").fetchall()
    return [_row_to_folder(r) for r in rows]


@router.get("/browse")
def browse_directories(path: Optional[str] = Query(default=None)):
    """Lista unidades disponíveis no Windows ou subpastas imediatas de um diretório."""
    if not path:
        drives: list[dict] = []
        for letter in string.ascii_uppercase:
            candidate = f"{letter}:\\"
            if os.path.exists(candidate):
                drives.append({"name": candidate, "path": candidate, "is_drive": True})
        return {"current_path": None, "parent_path": None, "entries": drives}

    target = os.path.abspath(path)
    if not os.path.isdir(target):
        raise HTTPException(status_code=404, detail=f"Diretório não encontrado: {target}")

    entries: list[dict] = []
    try:
        with os.scandir(target) as it:
            for entry in it:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        entries.append(
                            {
                                "name": entry.name,
                                "path": entry.path,
                                "is_drive": False,
                            }
                        )
                except OSError:
                    continue
    except OSError as exc:
        raise HTTPException(status_code=403, detail=f"Sem permissão para listar {target}: {exc}") from exc

    entries.sort(key=lambda e: e["name"].lower())
    parent = os.path.dirname(target.rstrip("\\/"))
    if parent == target or _is_drive_root(target):
        parent_out = None if _is_drive_root(target) else parent
    else:
        parent_out = parent
    return {"current_path": target, "parent_path": parent_out, "entries": entries[:250]}


@router.post("", response_model=FolderOut, status_code=201)
def create_folder(payload: FolderCreate, request: Request):
    db = request.app.state.db
    manager = request.app.state.collector_manager
    norm_path = os.path.abspath(payload.path)

    if _is_drive_root(norm_path) and not payload.confirm_drive_root:
        raise HTTPException(
            status_code=400,
            detail=(
                "Monitorar a raiz inteira de uma unidade (ex.: Y:\\) pode gerar alto tráfego de rede. "
                "Escolha subpastas específicas ou marque confirm_drive_root=true com max_depth baixo."
            ),
        )

    if not os.path.isdir(norm_path):
        raise HTTPException(status_code=400, detail=f"Caminho inacessível ou inexistente: {norm_path}")

    now = datetime.now(timezone.utc).isoformat()
    with db.write() as conn:
        exists = conn.execute("SELECT id FROM watched_folders WHERE path = ?", (norm_path,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="Esta pasta já está cadastrada no monitoramento.")
        cur = conn.execute(
            """
            INSERT INTO watched_folders (
                name, path, strategy, poll_interval_seconds, reconcile_interval_seconds,
                max_depth, ignore_patterns, enabled, status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'idle', ?, ?)
            """,
            (
                payload.name.strip(),
                norm_path,
                payload.strategy,
                payload.poll_interval_seconds,
                payload.reconcile_interval_seconds,
                payload.max_depth,
                serialize_patterns(payload.ignore_patterns),
                1 if payload.enabled else 0,
                now,
                now,
            ),
        )
        folder_id = int(cur.lastrowid)

    manager.sync_folder(folder_id)
    with db.read() as conn:
        row = conn.execute("SELECT * FROM watched_folders WHERE id = ?", (folder_id,)).fetchone()
    return _row_to_folder(row)


@router.patch("/{folder_id}", response_model=FolderOut)
def update_folder(folder_id: int, payload: FolderUpdate, request: Request):
    db = request.app.state.db
    manager = request.app.state.collector_manager

    with db.read() as conn:
        existing = conn.execute("SELECT * FROM watched_folders WHERE id = ?", (folder_id,)).fetchone()
    if existing is None:
        raise HTTPException(status_code=404, detail="Pasta não encontrada.")

    updates: dict[str, object] = {"updated_at": datetime.now(timezone.utc).isoformat()}
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.strategy is not None:
        updates["strategy"] = payload.strategy
    if payload.poll_interval_seconds is not None:
        updates["poll_interval_seconds"] = payload.poll_interval_seconds
    if payload.reconcile_interval_seconds is not None:
        updates["reconcile_interval_seconds"] = payload.reconcile_interval_seconds
    if payload.max_depth is not None:
        updates["max_depth"] = payload.max_depth
    if payload.ignore_patterns is not None:
        updates["ignore_patterns"] = serialize_patterns(payload.ignore_patterns)
    if payload.enabled is not None:
        updates["enabled"] = 1 if payload.enabled else 0

    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [folder_id]

    with db.write() as conn:
        conn.execute(f"UPDATE watched_folders SET {set_clause} WHERE id = ?", values)

    manager.sync_folder(folder_id)
    with db.read() as conn:
        row = conn.execute("SELECT * FROM watched_folders WHERE id = ?", (folder_id,)).fetchone()
    return _row_to_folder(row)


@router.delete("/{folder_id}")
def delete_folder(folder_id: int, request: Request):
    db = request.app.state.db
    manager = request.app.state.collector_manager
    manager.stop_folder(folder_id)

    with db.write() as conn:
        cur = conn.execute("DELETE FROM watched_folders WHERE id = ?", (folder_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pasta não encontrada.")
    return {"deleted": True, "id": folder_id}


@router.post("/{folder_id}/sync")
async def sync_folder_now(folder_id: int, request: Request):
    """Executa uma reconciliação sob demanda comparando estado atual com o último snapshot."""
    db = request.app.state.db
    recorder = request.app.state.recorder
    with db.read() as conn:
        row = conn.execute("SELECT * FROM watched_folders WHERE id = ?", (folder_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Pasta não encontrada.")
    if not os.path.isdir(row["path"]):
        raise HTTPException(status_code=400, detail=f"Caminho inacessível: {row['path']}")

    baseline_done = bool(row["baseline_done"])

    items_count, events_count = await run_in_threadpool(
        reconcile_folder_snapshot,
        db,
        folder_id,
        row["path"],
        int(row["max_depth"]),
        deserialize_patterns(row["ignore_patterns"]),
        recorder.record,
        "manual_sync",
        baseline_done,
    )
    return {
        "folder_id": folder_id,
        "items_scanned": items_count,
        "events_detected": events_count,
        "baseline_initialized": not baseline_done,
    }
