"""Endpoints para o laboratório de benchmark de eficiência."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from app.schemas import BenchmarkRequest

router = APIRouter(prefix="/api/benchmark", tags=["benchmark"])


@router.post("/run")
async def run_benchmark(payload: BenchmarkRequest, request: Request):
    service = request.app.state.benchmark_service
    try:
        results = await run_in_threadpool(service.run, payload)
        return {"runs": results}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=f"Sem permissão no caminho informado: {exc}") from exc


@router.get("/history")
def get_benchmark_history(request: Request, limit: int = 30):
    db = request.app.state.db
    with db.read() as conn:
        rows = conn.execute(
            "SELECT * FROM benchmark_runs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()

    items = []
    for r in rows:
        item = dict(r)
        try:
            item["details"] = json.loads(item.pop("details_json", "{}") or "{}")
        except json.JSONDecodeError:
            item["details"] = {}
        items.append(item)
    return {"items": items}
