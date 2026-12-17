import { useState } from "react";
import { FolderSearch, Pause, Play, Plus, RefreshCw, Trash2 } from "lucide-react";
import { api, formatDateTime } from "../api";
import { FolderPickerModal } from "../components/FolderPickerModal";
import type { CollectorStrategy, WatchedFolder } from "../types";

interface Props {
  folders: WatchedFolder[];
  onChanged: () => void;
}

export function FoldersConfig({ folders, onChanged }: Props) {
  const [name, setName] = useState("");
  const [path, setPath] = useState("");
  const [strategy, setStrategy] = useState<CollectorStrategy>("hybrid");
  const [pollInterval, setPollInterval] = useState(30);
  const [reconcileInterval, setReconcileInterval] = useState(300);
  const [maxDepth, setMaxDepth] = useState(5);
  const [patterns, setPatterns] = useState("~$*, *.tmp");
  const [confirmRoot, setConfirmRoot] = useState(false);

  const [pickerOpen, setPickerOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setFeedback(null);
    try {
      await api.createFolder({
        name: name.trim() || path.split(/[\\/]/).filter(Boolean).pop() || "Pasta Monitorada",
        path: path.trim(),
        strategy,
        poll_interval_seconds: pollInterval,
        reconcile_interval_seconds: reconcileInterval,
        max_depth: maxDepth,
        ignore_patterns: patterns
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        confirm_drive_root: confirmRoot,
      });
      setName("");
      setPath("");
      setConfirmRoot(false);
      setFeedback({ kind: "ok", text: "Pasta cadastrada e monitoramento iniciado." });
      onChanged();
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : "Erro ao cadastrar pasta." });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">Pastas Monitoradas</h1>
          <p className="page-subtitle">
            Adicione pastas locais de teste ou subpastas específicas da unidade Y:\ e escolha a estratégia ideal.
          </p>
        </div>
      </div>

      <div className="warning-box">
        <strong>Boas práticas para a unidade Y:\ (~8,88 TB):</strong> evite adicionar a raiz inteira <span className="mono">Y:\</span>. Selecione apenas as pastas operacionais desejadas (ex.: <span className="mono">Y:\Projetos</span>, <span className="mono">Y:\Entrada</span>) e ajuste a profundidade máxima (<span className="mono">max_depth</span>).
      </div>

      <form className="card" onSubmit={handleCreate} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div className="card-title">Adicionar Nova Pasta ao Monitoramento</div>

        <div className="form-grid">
          <div>
            <label className="field-label">Apelido da pasta</label>
            <input
              className="input"
              placeholder="Ex.: Engenharia / Projetos"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>

          <div style={{ gridColumn: "span 2" }}>
            <label className="field-label">Caminho completo (local ou Y:\...)</label>
            <div style={{ display: "flex", gap: 8 }}>
              <input
                className="input mono"
                required
                placeholder="Ex.: Y:\Projetos ou C:\Temp\teste"
                value={path}
                onChange={(e) => setPath(e.target.value)}
              />
              <button type="button" className="btn" onClick={() => setPickerOpen(true)}>
                <FolderSearch size={15} /> Procurar
              </button>
            </div>
          </div>

          <div>
            <label className="field-label">Estratégia de Coleta</label>
            <select className="select" value={strategy} onChange={(e) => setStrategy(e.target.value as CollectorStrategy)}>
              <option value="hybrid">Híbrido (Tempo real + Reconciliação)</option>
              <option value="realtime">Tempo Real (ReadDirectoryChangesW)</option>
              <option value="polling">Polling Incremental (os.scandir)</option>
            </select>
          </div>

          <div>
            <label className="field-label">Profundidade máxima</label>
            <input
              type="number"
              min={1}
              max={32}
              className="input"
              value={maxDepth}
              onChange={(e) => setMaxDepth(Number(e.target.value))}
            />
          </div>

          <div>
            <label className="field-label">Intervalo Polling (s)</label>
            <input
              type="number"
              min={5}
              max={3600}
              className="input"
              value={pollInterval}
              onChange={(e) => setPollInterval(Number(e.target.value))}
            />
          </div>

          <div>
            <label className="field-label">Reconciliação Híbrida (s)</label>
            <input
              type="number"
              min={30}
              max={86400}
              className="input"
              value={reconcileInterval}
              onChange={(e) => setReconcileInterval(Number(e.target.value))}
            />
          </div>

          <div>
            <label className="field-label">Padrões ignorados (glob)</label>
            <input
              className="input mono"
              value={patterns}
              onChange={(e) => setPatterns(e.target.value)}
            />
          </div>
        </div>

        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5, color: "var(--text-dim)" }}>
          <input type="checkbox" checked={confirmRoot} onChange={(e) => setConfirmRoot(e.target.checked)} />
          Confirmar explicitamente caso o caminho seja a raiz de uma unidade (ex.: Y:\)
        </label>

        {feedback && (
          <div className={feedback.kind === "ok" ? "notice-box" : "warning-box"}>{feedback.text}</div>
        )}

        <div style={{ display: "flex", justifyContent: "flex-end" }}>
          <button type="submit" className="btn btn-primary" disabled={submitting}>
            <Plus size={15} /> {submitting ? "Cadastrando..." : "Adicionar Pasta"}
          </button>
        </div>
      </form>

      <div className="card">
        <div className="card-title">Pastas Configuradas ({folders.length})</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Nome / Caminho</th>
                <th>Estratégia</th>
                <th>Profundidade</th>
                <th>Status</th>
                <th>Último evento/sync</th>
                <th>Ações</th>
              </tr>
            </thead>
            <tbody>
              {folders.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: "center", padding: 24, color: "var(--text-muted)" }}>
                    Nenhuma pasta cadastrada ainda.
                  </td>
                </tr>
              ) : (
                folders.map((f) => (
                  <tr key={f.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{f.name}</div>
                      <div className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                        {f.path}
                      </div>
                      {f.last_error && (
                        <div style={{ fontSize: 11.5, color: "var(--saida)", marginTop: 2 }}>{f.last_error}</div>
                      )}
                    </td>
                    <td>
                      <select
                        className="select"
                        style={{ width: 140 }}
                        value={f.strategy}
                        onChange={(e) => {
                          void api
                            .updateFolder(f.id, { strategy: e.target.value as CollectorStrategy })
                            .then(onChanged);
                        }}
                      >
                        <option value="hybrid">hybrid</option>
                        <option value="realtime">realtime</option>
                        <option value="polling">polling</option>
                      </select>
                    </td>
                    <td className="tabular">{f.max_depth} níveis</td>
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
                    <td style={{ fontSize: 12 }}>{formatDateTime(f.last_sync_at)}</td>
                    <td>
                      <div style={{ display: "flex", gap: 6 }}>
                        <button
                          className="btn btn-sm"
                          title={f.enabled ? "Pausar" : "Retomar"}
                          onClick={() => {
                            void api.updateFolder(f.id, { enabled: !f.enabled }).then(onChanged);
                          }}
                        >
                          {f.enabled ? <Pause size={13} /> : <Play size={13} />}
                        </button>
                        <button
                          className="btn btn-sm"
                          title="Reconciliar agora"
                          onClick={() => {
                            void api.syncFolder(f.id).then((res) => {
                              setFeedback({
                                kind: "ok",
                                text: `Sincronização manual de '${f.name}': ${res.items_scanned} itens varridos, ${res.events_detected} diferenças.`,
                              });
                              onChanged();
                            });
                          }}
                        >
                          <RefreshCw size={13} />
                        </button>
                        <button
                          className="btn btn-sm btn-danger"
                          title="Remover"
                          onClick={() => {
                            void api.deleteFolder(f.id).then(onChanged);
                          }}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <FolderPickerModal
        open={pickerOpen}
        initialPath={path || undefined}
        onSelect={(selected) => {
          setPath(selected);
          if (!name) {
            setName(selected.split(/[\\/]/).filter(Boolean).pop() || selected);
          }
        }}
        onClose={() => setPickerOpen(false)}
      />
    </div>
  );
}
