import { useEffect, useState } from "react";
import { Activity, Bell, FolderKanban, Gauge, ListFilter } from "lucide-react";
import { api } from "./api";
import { AlertsPage } from "./pages/AlertsPage";
import { AuditLog } from "./pages/AuditLog";
import { BenchmarkLab } from "./pages/BenchmarkLab";
import { Dashboard } from "./pages/Dashboard";
import { FoldersConfig } from "./pages/FoldersConfig";
import type { FileEventItem, StatsResponse, WatchedFolder } from "./types";

type Tab = "dashboard" | "audit" | "folders" | "benchmark" | "alerts";

export function App() {
  const [tab, setTab] = useState<Tab>("dashboard");
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [folders, setFolders] = useState<WatchedFolder[]>([]);
  const [liveEvents, setLiveEvents] = useState<FileEventItem[]>([]);
  const [wsConnected, setWsConnected] = useState(false);

  const loadAll = async () => {
    try {
      const [s, f, ev] = await Promise.all([
        api.getStats(24),
        api.getFolders(),
        api.getEvents({ limit: 20, offset: 0 }),
      ]);
      setStats(s);
      setFolders(f);
      setLiveEvents(ev.items);
    } catch {
      // ignora erro transitório durante inicialização
    }
  };

  useEffect(() => {
    void loadAll();
    const timer = window.setInterval(() => {
      void loadAll();
    }, 15000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const wsUrl = `${proto}://${window.location.host}/ws/events`;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let unmounted = false;

    const connect = () => {
      socket = new WebSocket(wsUrl);
      socket.onopen = () => setWsConnected(true);
      socket.onclose = () => {
        setWsConnected(false);
        if (!unmounted) {
          reconnectTimer = window.setTimeout(connect, 3000);
        }
      };
      socket.onmessage = (msg) => {
        try {
          const parsed = JSON.parse(msg.data) as { type: string; data: unknown };
          if (parsed.type === "file_event") {
            const ev = parsed.data as FileEventItem;
            setLiveEvents((prev) => [ev, ...prev].slice(0, 50));
            void api.getStats(24).then(setStats).catch(() => undefined);
          } else if (parsed.type === "folder_status" || parsed.type === "alert") {
            void loadAll();
          }
        } catch {
          // ignora payload inválido
        }
      };
    };

    connect();
    return () => {
      unmounted = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, []);

  const unackCount = stats?.summary.unacknowledged_alerts ?? 0;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">VF</div>
          <div>
            <div className="brand-title">Volga File Monitor</div>
            <div className="brand-sub">Auditoria Y:\ &amp; Pastas</div>
          </div>
        </div>

        <nav className="nav-list">
          <button className={`nav-btn ${tab === "dashboard" ? "active" : ""}`} onClick={() => setTab("dashboard")}>
            <span className="nav-btn-left">
              <Activity size={16} /> Visão Geral
            </span>
          </button>
          <button className={`nav-btn ${tab === "audit" ? "active" : ""}`} onClick={() => setTab("audit")}>
            <span className="nav-btn-left">
              <ListFilter size={16} /> Auditoria &amp; Logs
            </span>
          </button>
          <button className={`nav-btn ${tab === "folders" ? "active" : ""}`} onClick={() => setTab("folders")}>
            <span className="nav-btn-left">
              <FolderKanban size={16} /> Pastas ({folders.length})
            </span>
          </button>
          <button className={`nav-btn ${tab === "benchmark" ? "active" : ""}`} onClick={() => setTab("benchmark")}>
            <span className="nav-btn-left">
              <Gauge size={16} /> Benchmark
            </span>
          </button>
          <button className={`nav-btn ${tab === "alerts" ? "active" : ""}`} onClick={() => setTab("alerts")}>
            <span className="nav-btn-left">
              <Bell size={16} /> Alertas
            </span>
            {unackCount > 0 && <span className="badge badge-saida">{unackCount}</span>}
          </button>
        </nav>

        <div className="sidebar-footer">
          <div>
            <span className={`ws-dot ${wsConnected ? "online" : "offline"}`} />
            {wsConnected ? "Tempo real conectado" : "Reconectando WS..."}
          </div>
          <div style={{ marginTop: 6, color: "var(--text-muted)", fontSize: 11.5 }}>
            Modo cliente local · sem agente no servidor
          </div>
        </div>
      </aside>

      <main className="main-area">
        {tab === "dashboard" && (
          <Dashboard
            stats={stats}
            liveEvents={liveEvents}
            onRefresh={() => void loadAll()}
            onNavigate={(next) => setTab(next)}
          />
        )}
        {tab === "audit" && <AuditLog folders={folders} />}
        {tab === "folders" && <FoldersConfig folders={folders} onChanged={() => void loadAll()} />}
        {tab === "benchmark" && <BenchmarkLab />}
        {tab === "alerts" && <AlertsPage onChanged={() => void loadAll()} />}
      </main>
    </div>
  );
}
export default App;
