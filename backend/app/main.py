"""Ponto de entrada FastAPI, WebSocket em tempo real e ciclo de vida dos serviços."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import DB_PATH, FRONTEND_DIST_DIR
from app.database import Database
from app.routers import alerts, benchmark, events, folders
from app.services.alert_service import AlertService
from app.services.benchmark import BenchmarkService
from app.services.collector_manager import CollectorManager
from app.services.disk_monitor import DiskMonitorService
from app.services.event_store import EventRecorder


class WebSocketHub:
    """Gerencia clientes WebSocket e permite broadcast seguro a partir de threads de coletores."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    def broadcast_threadsafe(self, event_type: str, data: dict) -> None:
        if not self._loop or self._loop.is_closed() or not self._clients:
            return
        asyncio.run_coroutine_threadsafe(
            self._send_all({"type": event_type, "data": data}),
            self._loop,
        )

    async def _send_all(self, message: dict) -> None:
        dead: list[WebSocket] = []
        for client in list(self._clients):
            try:
                await client.send_json(message)
            except Exception:
                dead.append(client)
        for d in dead:
            self._clients.discard(d)


def create_app(db_path: Path | str = DB_PATH, start_background: bool = True) -> FastAPI:
    ws_hub = WebSocketHub()
    db = Database(db_path=db_path)

    alert_service = AlertService(
        db=db,
        on_alert=lambda alert: ws_hub.broadcast_threadsafe("alert", alert),
    )
    recorder = EventRecorder(
        db=db,
        alert_service=alert_service,
        on_broadcast=ws_hub.broadcast_threadsafe,
    )
    collector_manager = CollectorManager(
        db=db,
        recorder=recorder,
        alert_service=alert_service,
        on_broadcast=ws_hub.broadcast_threadsafe,
    )
    disk_monitor = DiskMonitorService(db=db, alert_service=alert_service)
    benchmark_service = BenchmarkService(db=db)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ws_hub.bind_loop(asyncio.get_running_loop())
        if start_background:
            collector_manager.start_all()
            disk_monitor.start()
        try:
            yield
        finally:
            if start_background:
                collector_manager.stop_all()
                disk_monitor.stop()

    app = FastAPI(
        title="Volga File Monitor API",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.db = db
    app.state.ws_hub = ws_hub
    app.state.alert_service = alert_service
    app.state.recorder = recorder
    app.state.collector_manager = collector_manager
    app.state.disk_monitor = disk_monitor
    app.state.benchmark_service = benchmark_service

    app.include_router(folders.router)
    app.include_router(events.router)
    app.include_router(benchmark.router)
    app.include_router(alerts.router)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "service": "volga-file-monitor"}

    @app.post("/api/disk/refresh")
    def refresh_disk():
        return {"disks": disk_monitor.collect_now()}

    @app.websocket("/ws/events")
    async def websocket_events(ws: WebSocket):
        await ws_hub.connect(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            ws_hub.disconnect(ws)

    # Serve build de produção do frontend se existir
    if FRONTEND_DIST_DIR.is_dir():
        assets_dir = FRONTEND_DIST_DIR / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Endpoint não encontrado.")
            candidate = FRONTEND_DIST_DIR / full_path
            if full_path and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(FRONTEND_DIST_DIR / "index.html"))

    return app


app = create_app()
