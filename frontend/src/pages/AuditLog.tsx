import { useEffect, useState } from "react";
import { Download, Search } from "lucide-react";
import { api, formatBytes, formatDateTime } from "../api";
import { DirectionBadge, ItemTypeIcon } from "../components/DirectionBadge";
import type { FileEventItem, WatchedFolder } from "../types";

export function AuditLog({ folders }: { folders: WatchedFolder[] }) {
  const [items, setItems] = useState<FileEventItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);

  const [folderId, setFolderId] = useState<string>("");
  const [direction, setDirection] = useState<string>("");
  const [extension, setExtension] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [offset, setOffset] = useState(0);
  const limit = 40;

  const filterParams = {
    folder_id: folderId || undefined,
    direction: direction || undefined,
    extension: extension || undefined,
    search: search || undefined,
  };

  const load = async (targetOffset = offset) => {
    setLoading(true);
    try {
      const res = await api.getEvents({ ...filterParams, limit, offset: targetOffset });
      setItems(res.items);
      setTotal(res.total);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(0);
    setOffset(0);
  }, [folderId, direction, extension]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">Auditoria de Entrada e Saída</h1>
          <p className="page-subtitle">
            Histórico detalhado de arquivos e subpastas monitoradas com exportação em CSV e Excel.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <a className="btn" href={api.exportUrl("csv", filterParams)} download>
            <Download size={14} /> Exportar CSV
          </a>
          <a className="btn btn-primary" href={api.exportUrl("xlsx", filterParams)} download>
            <Download size={14} /> Exportar Excel (.xlsx)
          </a>
        </div>
      </div>

      <div className="notice-box">
        <strong>Nota sobre autoria na rede:</strong> Sem acesso administrativo ao servidor <span className="mono">FILESERVER</span>, o proprietário NTFS é consultado para arquivos existentes (entradas/modificações). Em exclusões, exibe-se <span className="mono">N/A (sem auditoria no servidor)</span>, preservando o último tamanho conhecido no snapshot.
      </div>

      <div className="card">
        <div className="form-grid" style={{ marginBottom: 14 }}>
          <div>
            <label className="field-label">Pasta monitorada</label>
            <select className="select" value={folderId} onChange={(e) => setFolderId(e.target.value)}>
              <option value="">Todas as pastas</option>
              {folders.map((f) => (
                <option key={f.id} value={String(f.id)}>
                  {f.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="field-label">Direção</label>
            <select className="select" value={direction} onChange={(e) => setDirection(e.target.value)}>
              <option value="">Todas</option>
              <option value="entrada">Entrada</option>
              <option value="saida">Saída</option>
              <option value="renomeacao">Renomeação</option>
              <option value="alteracao">Alteração</option>
            </select>
          </div>
          <div>
            <label className="field-label">Extensão (ex.: .pdf, .dwg)</label>
            <input
              className="input"
              placeholder=".dwg"
              value={extension}
              onChange={(e) => setExtension(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Buscar nome ou caminho</label>
            <div style={{ display: "flex", gap: 6 }}>
              <input
                className="input"
                placeholder="Digite parte do nome..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    setOffset(0);
                    void load(0);
                  }
                }}
              />
              <button
                className="btn"
                onClick={() => {
                  setOffset(0);
                  void load(0);
                }}
              >
                <Search size={14} />
              </button>
            </div>
          </div>
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Data/Hora</th>
                <th>Direção</th>
                <th>Arquivo / Pasta</th>
                <th>Tamanho</th>
                <th>Proprietário NTFS</th>
                <th>Modo</th>
                <th>Caminho</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={7} style={{ textAlign: "center", padding: 24, color: "var(--text-dim)" }}>
                    Carregando eventos...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={7} style={{ textAlign: "center", padding: 24, color: "var(--text-muted)" }}>
                    Nenhum evento encontrado com os filtros aplicados.
                  </td>
                </tr>
              ) : (
                items.map((ev) => (
                  <tr key={ev.id}>
                    <td className="tabular" style={{ whiteSpace: "nowrap", fontSize: 12 }}>
                      {formatDateTime(ev.detected_at)}
                    </td>
                    <td>
                      <DirectionBadge direction={ev.direction} />
                    </td>
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                        <ItemTypeIcon type={ev.item_type} />
                        <div>
                          <div style={{ fontWeight: 600 }}>{ev.filename}</div>
                          <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                            {ev.folder_name ?? `Pasta #${ev.folder_id}`} · {ev.raw_event}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="tabular">{formatBytes(ev.size_bytes)}</td>
                    <td style={{ fontSize: 12, color: ev.ntfs_owner ? "var(--text)" : "var(--text-muted)" }}>
                      {ev.ntfs_owner ?? "N/A (sem auditoria)"}
                    </td>
                    <td>
                      <span className="badge badge-neutral">{ev.collector_mode}</span>
                    </td>
                    <td>
                      <div className="mono truncate-path" title={ev.path}>
                        {ev.path}
                      </div>
                      {ev.old_path && (
                        <div className="mono truncate-path" style={{ color: "var(--text-muted)", fontSize: 11 }} title={ev.old_path}>
                          de: {ev.old_path}
                        </div>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 14, fontSize: 12.5, color: "var(--text-dim)" }}>
          <span className="tabular">
            Exibindo {items.length} de {total} registros
          </span>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              className="btn btn-sm"
              disabled={offset === 0}
              onClick={() => {
                const next = Math.max(0, offset - limit);
                setOffset(next);
                void load(next);
              }}
            >
              Anterior
            </button>
            <button
              className="btn btn-sm"
              disabled={offset + limit >= total}
              onClick={() => {
                const next = offset + limit;
                setOffset(next);
                void load(next);
              }}
            >
              Próxima
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
