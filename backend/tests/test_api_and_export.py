"""Testes da API REST, exportação CSV/XLSX, alertas e módulo de benchmark."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


def test_folders_events_export_alerts_and_benchmark(tmp_path: Path):
    app = create_app(db_path=tmp_path / "api_test.db", start_background=False)
    watch_dir = tmp_path / "monitorada"
    watch_dir.mkdir()

    with TestClient(app) as client:
        # Health
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        # Browse root drives
        r = client.get("/api/folders/browse")
        assert r.status_code == 200
        assert len(r.json()["entries"]) >= 1

        # Proteção contra raiz de unidade sem confirmação
        r_root = client.post(
            "/api/folders",
            json={"name": "Raiz", "path": "C:\\", "strategy": "hybrid"},
        )
        assert r_root.status_code == 400

        # Cadastro válido de pasta local
        r_create = client.post(
            "/api/folders",
            json={"name": "Local Teste", "path": str(watch_dir), "strategy": "polling"},
        )
        assert r_create.status_code == 201
        folder_id = r_create.json()["id"]

        # Inicializa baseline e depois cria + sincroniza evento
        r_sync1 = client.post(f"/api/folders/{folder_id}/sync")
        assert r_sync1.status_code == 200
        assert r_sync1.json()["baseline_initialized"] is True

        (watch_dir / "documento.pdf").write_bytes(b"%PDF-1.4\nhello")
        r_sync2 = client.post(f"/api/folders/{folder_id}/sync")
        assert r_sync2.status_code == 200
        assert r_sync2.json()["events_detected"] == 1

        # Consulta eventos
        r_events = client.get("/api/events", params={"folder_id": folder_id, "direction": "entrada"})
        assert r_events.status_code == 200
        body = r_events.json()
        assert body["total"] == 1
        assert body["items"][0]["filename"] == "documento.pdf"

        # Stats
        r_stats = client.get("/api/events/stats")
        assert r_stats.status_code == 200
        assert r_stats.json()["summary"]["entrada"] == 1

        # Export CSV e XLSX
        r_csv = client.get("/api/events/export", params={"fmt": "csv"})
        assert r_csv.status_code == 200
        assert "documento.pdf" in r_csv.text

        r_xlsx = client.get("/api/events/export", params={"fmt": "xlsx"})
        assert r_xlsx.status_code == 200
        assert r_xlsx.content[:2] == b"PK"

        # Benchmark read-only e sintético
        r_bench_ro = client.post(
            "/api/benchmark/run",
            json={"target_path": str(watch_dir), "mode": "readonly", "max_depth": 2},
        )
        assert r_bench_ro.status_code == 200
        assert r_bench_ro.json()["runs"][0]["strategy"] == "scandir"

        r_bench_syn = client.post(
            "/api/benchmark/run",
            json={
                "target_path": str(watch_dir),
                "mode": "synthetic",
                "strategies": ["realtime", "hybrid"],
                "file_count": 5,
            },
        )
        assert r_bench_syn.status_code == 200
        syn_runs = r_bench_syn.json()["runs"]
        assert len(syn_runs) == 2
        assert all(run["capture_rate"] >= 80.0 for run in syn_runs)

        r_hist = client.get("/api/benchmark/history")
        assert r_hist.status_code == 200
        assert len(r_hist.json()["items"]) == 3

        # Regras de alerta
        r_alerts = client.get("/api/alerts")
        assert r_alerts.status_code == 200
        assert len(r_alerts.json()["rules"]) >= 3
