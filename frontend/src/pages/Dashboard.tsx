import { ArrowDownLeft, ArrowUpRight, HardDrive, RefreshCw, ShieldAlert } from "lucide-react";
import { api, formatBytes, formatDateTime } from "../api";
import { DirectionBadge, ItemTypeIcon } from "../components/DirectionBadge";
import type { FileEventItem, StatsResponse } from "../types";

interface Props {
  stats: StatsResponse | null;
  liveEvents: FileEventItem[];
  onRefresh: () => void;
  onNavigate: (tab: "audit" | "folders" | "benchmark" | "alerts") => void;
}

export function Dashboard({ stats, liveEvents, onRefresh, onNavigate }: Props) {
  const summary = stats?.summary ?? {
    entrada: 0,
    saida: 0,
    alteracao: 0,
    renomeacao: 0,
    total: 0,
    unacknowledged_alerts: 0,
  };

  const timeline = stats?.timeline ?? [];
  const maxBar = Math.max(1, ...timeline.map((t) => t.entrada + t.saida));

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">Visão Geral em Tempo Real</h1>
          <p className="page-subtitle">
            Fluxo de entradas, saídas e saúde das pastas monitoradas nas últimas 24 horas.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button
            className="btn"
            onClick={() => {
              void api.refreshDisk().then(onRefresh);
            }}
          >
            <RefreshCw size={14} /> Atualizar Disco
          </button>
          <button className="btn btn-primary" onClick={() => onNavigate("benchmark")}>
            Testar Eficiência (Benchmark)
          </button>
        </div>
      </div>

      {/* KPIs */}
      <div className="grid-4">
        <div className="card">
          <div className="kpi-label">
            <span>Entradas (24h)</span>
            <ArrowDownLeft size={16} color="var(--entrada)" />
          </div>
          <div className="kpi-value tabular" style={{ color: "var(--entrada)" }}>
            {summary.entrada}
          </div>
          <div className="kpi-hint">Novos arquivos, pastas ou movidos para dentro</div>
        </div>

        <div className="card">
          <div className="kpi-label">
            <span>Saídas (24h)</span>
            <ArrowUpRight size={16} color="var(--saida)" />
          </div>
          <div className="kpi-value tabular" style={{ color: "var(--saida)" }}>
            {summary.saida}
          </div>
          <div className="kpi-hint">Exclusões ou movidos para fora da pasta</div>
        </div>

        <div className="card">
          <div className="kpi-label">
            <span>Renomeações / Edições</span>
            <RefreshCw size={16} color="var(--alteracao)" />
          </div>
          <div className="kpi-value tabular" style={{ color: "var(--alteracao)" }}>
            {summary.alteracao + summary.renomeacao}
          </div>
          <div className="kpi-hint">
            {summary.renomeacao} renomeações · {summary.alteracao} modificações
          </div>
        </div>

        <div className="card" style={{ cursor: "pointer" }} onClick={() => onNavigate("alerts")}>
          <div className="kpi-label">
            <span>Alertas Pendentes</span>
            <ShieldAlert size={16} color={summary.unacknowledged_alerts > 0 ? "var(--saida)" : "var(--text-muted)"} />
          </div>
          <div
            className="kpi-value tabular"
            style={{ color: summary.unacknowledged_alerts > 0 ? "var(--saida)" : "var(--text)" }}
          >
            {summary.unacknowledged_alerts}
          </div>
          <div className="kpi-hint">Exclusões em massa, disco crítico ou queda SMB</div>
        </div>
      </div>

      {/* Gráfico + Saúde de Disco */}
      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span>Fluxo Horário — Entradas vs. Saídas</span>
            <span className="badge badge-neutral">{timeline.length} janelas</span>
          </div>
          {timeline.length === 0 ? (
            <div style={{ padding: "32px 0", textAlign: "center", color: "var(--text-muted)", fontSize: 13 }}>
              Ainda sem eventos registrados nas últimas 24h. Cadastre uma pasta ou rode o Benchmark.
            </div>
          ) : (
            <div style={{ display: "flex", alignItems: "flex-end", gap: 6, height: 150, paddingTop: 12 }}>
              {timeline.slice(-18).map((point) => {
                const inH = Math.round((point.entrada / maxBar) * 110);
                const outH = Math.round((point.saida / maxBar) * 110);
                const label = point.bucket.slice(11, 16);
                return (
                  <div
                    key={point.bucket}
                    title={`${point.bucket} | Entradas: ${point.entrada}, Saídas: ${point.saida}`}
                    style={{
                      flex: 1,
                      display: "flex",
                      flexDirection: "column",
                      alignItems: "center",
                      gap: 4,
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "flex-end", gap: 2, height: 112 }}>
                      <div
                        style={{
                          width: 8,
                          height: Math.max(2, inH),
                          background: "var(--entrada)",
                          borderRadius: "3px 3px 0 0",
                        }}
                      />
                      <div
                        style={{
                          width: 8,
                          height: Math.max(2, outH),
                          background: "var(--saida)",
                          borderRadius: "3px 3px 0 0",
                        }}
                      />
                    </div>
                    <span className="mono" style={{ fontSize: 10, color: "var(--text-muted)" }}>
                      {label}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">
            <span>Capacidade e Saúde dos Discos</span>
            <HardDrive size={16} color="var(--accent)" />
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {(stats?.disks ?? []).map((d) => {
              const critical = d.used_percent >= 90;
              return (
                <div key={d.drive_path} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                    <span className="mono" style={{ fontWeight: 600 }}>
                      {d.drive_path}
                    </span>
                    <span className="tabular" style={{ color: critical ? "var(--saida)" : "var(--text-dim)" }}>
                      {d.free_gb.toLocaleString("pt-BR")} GB livres ({d.used_percent.toFixed(1)}% usado)
                    </span>
                  </div>
                  <div className="progress-track">
                    <div
                      className="progress-fill"
                      style={{
                        width: `${Math.min(100, d.used_percent)}%`,
                        background: critical ? "var(--saida)" : "var(--accent)",
                      }}
                    />
                  </div>
                  <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                    Usado: {formatBytes(d.used_bytes)} de {formatBytes(d.total_bytes)}
                  </div>
                </div>
              );
            })}
            {(stats?.disks ?? []).length === 0 && (
              <div style={{ color: "var(--text-muted)", fontSize: 13 }}>Nenhuma leitura de disco disponível.</div>
            )}
          </div>
        </div>
      </div>

      {/* Pastas Monitoradas + Feed ao Vivo */}
      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span>Pastas Monitoradas</span>
            <button className="btn btn-sm" onClick={() => onNavigate("folders")}>
              Gerenciar
            </button>
          </div>
          {(stats?.folders ?? []).length === 0 ? (
            <div style={{ color: "var(--text-muted)", fontSize: 13 }}>
              Nenhuma pasta cadastrada. Clique em "Gerenciar" para adicionar uma pasta local ou subpasta de Y:\.
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Pasta</th>
                    <th>Modo</th>
                    <th>Status</th>
                    <th>Entradas / Saídas</th>
                  </tr>
                </thead>
                <tbody>
                  {stats?.folders.map((f) => (
                    <tr key={f.id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{f.name}</div>
                        <div className="mono truncate-path" style={{ color: "var(--text-muted)" }} title={f.path}>
                          {f.path}
                        </div>
                      </td>
                      <td>
                        <span className="badge badge-info">{f.strategy}</span>
                      </td>
                      <td>
                        <span
                          className={`badge ${
                            f.status === "watching"
                              ? "badge-entrada"
                              : f.status === "paused"
                              ? "badge-neutral"
                              : "badge-saida"
                          }`}
                        >
                          {f.status}
                        </span>
                      </td>
                      <td className="tabular">
                        <span style={{ color: "var(--entrada)" }}>+{f.entradas ?? 0}</span>
                        {" / "}
                        <span style={{ color: "var(--saida)" }}>-{f.saidas ?? 0}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">
            <span>Atividade Ao Vivo (WebSocket)</span>
            <button className="btn btn-sm" onClick={() => onNavigate("audit")}>
              Ver Auditoria Completa
            </button>
          </div>
          {liveEvents.length === 0 ? (
            <div style={{ color: "var(--text-muted)", fontSize: 13 }}>
              Aguardando novos eventos de entrada ou saída...
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8, maxHeight: 320, overflowY: "auto" }}>
              {liveEvents.slice(0, 15).map((ev) => (
                <div
                  key={`${ev.id}-${ev.detected_at}`}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 10,
                    padding: "8px 10px",
                    borderRadius: 9,
                    background: "var(--bg-elevated)",
                    border: "1px solid var(--border)",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 9, minWidth: 0 }}>
                    <ItemTypeIcon type={ev.item_type} />
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontSize: 13, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {ev.filename}
                      </div>
                      <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {ev.folder_name ?? `Pasta #${ev.folder_id}`} · {formatDateTime(ev.detected_at)}
                      </div>
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
                    <span className="tabular" style={{ fontSize: 12, color: "var(--text-dim)" }}>
                      {formatBytes(ev.size_bytes)}
                    </span>
                    <DirectionBadge direction={ev.direction} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
