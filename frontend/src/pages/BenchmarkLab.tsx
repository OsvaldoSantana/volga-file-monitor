import { useEffect, useState } from "react";
import { FolderSearch, Gauge, Play } from "lucide-react";
import { api, formatDateTime } from "../api";
import { FolderPickerModal } from "../components/FolderPickerModal";
import type { BenchmarkRun, CollectorStrategy } from "../types";

export function BenchmarkLab() {
  const [targetPath, setTargetPath] = useState("");
  const [mode, setMode] = useState<"synthetic" | "readonly">("readonly");
  const [strategies, setStrategies] = useState<CollectorStrategy[]>(["realtime", "polling", "hybrid"]);
  const [fileCount, setFileCount] = useState(25);
  const [maxFilesReadonly, setMaxFilesReadonly] = useState(5000);
  const [maxDepth, setMaxDepth] = useState(3);

  const [pickerOpen, setPickerOpen] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [latestRuns, setLatestRuns] = useState<BenchmarkRun[]>([]);
  const [history, setHistory] = useState<BenchmarkRun[]>([]);

  const loadHistory = async () => {
    const res = await api.getBenchmarkHistory();
    setHistory(res.items);
  };

  useEffect(() => {
    void loadHistory();
  }, []);

  const toggleStrategy = (s: CollectorStrategy) => {
    setStrategies((prev) => (prev.includes(s) ? prev.filter((item) => item !== s) : [...prev, s]));
  };

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setRunning(true);
    try {
      const res = await api.runBenchmark({
        target_path: targetPath.trim(),
        mode,
        strategies: strategies.length > 0 ? strategies : ["hybrid"],
        file_count: fileCount,
        max_files_readonly: maxFilesReadonly,
        max_depth: maxDepth,
      });
      setLatestRuns(res.runs);
      await loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao executar benchmark.");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">Laboratório de Eficiência (Benchmark)</h1>
          <p className="page-subtitle">
            Teste empiricamente qual estratégia oferece menor latência e maior taxa de captura antes de monitorar pastas críticas em Y:\.
          </p>
        </div>
      </div>

      <div className="notice-box">
        <strong>Qual modo escolher no teste?</strong>
        <ul style={{ marginLeft: 18, marginTop: 6 }}>
          <li>
            <strong>Read-Only (Recomendado em pastas reais de produção em Y:\):</strong> não cria nem apaga nada; mede apenas quantos arquivos/segundo a rede SMB entrega via <span className="mono">os.scandir</span> e recomenda a estratégia ideal.
          </li>
          <li>
            <strong>Teste Sintético Controlado (Pasta local ou subpasta de teste em Y:\):</strong> cria arquivos temporários em <span className="mono">_vfm_benchmark_tmp_*</span>, apaga em rajada e compara latência real, taxa de captura (%), CPU e RAM entre <span className="mono">realtime</span>, <span className="mono">polling</span> e <span className="mono">hybrid</span>.
          </li>
        </ul>
      </div>

      <form className="card" onSubmit={handleRun} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div className="card-title">
          <span>Configurar Teste de Desempenho</span>
          <Gauge size={16} color="var(--accent)" />
        </div>

        <div className="form-grid">
          <div style={{ gridColumn: "span 2" }}>
            <label className="field-label">Pasta alvo para o teste</label>
            <div style={{ display: "flex", gap: 8 }}>
              <input
                className="input mono"
                required
                placeholder="Ex.: C:\Temp\teste ou Y:\Subpasta"
                value={targetPath}
                onChange={(e) => setTargetPath(e.target.value)}
              />
              <button type="button" className="btn" onClick={() => setPickerOpen(true)}>
                <FolderSearch size={15} /> Procurar
              </button>
            </div>
          </div>

          <div>
            <label className="field-label">Tipo de Benchmark</label>
            <select
              className="select"
              value={mode}
              onChange={(e) => setMode(e.target.value as "synthetic" | "readonly")}
            >
              <option value="readonly">Read-Only (apenas leitura SMB/local)</option>
              <option value="synthetic">Sintético (cria e apaga arquivos de teste)</option>
            </select>
          </div>

          {mode === "readonly" ? (
            <>
              <div>
                <label className="field-label">Limite de itens varridos</label>
                <input
                  type="number"
                  min={100}
                  max={50000}
                  className="input"
                  value={maxFilesReadonly}
                  onChange={(e) => setMaxFilesReadonly(Number(e.target.value))}
                />
              </div>
              <div>
                <label className="field-label">Profundidade máxima</label>
                <input
                  type="number"
                  min={1}
                  max={10}
                  className="input"
                  value={maxDepth}
                  onChange={(e) => setMaxDepth(Number(e.target.value))}
                />
              </div>
            </>
          ) : (
            <div>
              <label className="field-label">Arquivos por estratégia</label>
              <input
                type="number"
                min={5}
                max={300}
                className="input"
                value={fileCount}
                onChange={(e) => setFileCount(Number(e.target.value))}
              />
            </div>
          )}
        </div>

        {mode === "synthetic" && (
          <div style={{ display: "flex", gap: 16, flexWrap: "wrap", fontSize: 13 }}>
            {(["realtime", "polling", "hybrid"] as CollectorStrategy[]).map((s) => (
              <label key={s} style={{ display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                <input type="checkbox" checked={strategies.includes(s)} onChange={() => toggleStrategy(s)} />
                <span className="mono">{s}</span>
              </label>
            ))}
          </div>
        )}

        {error && <div className="warning-box">{error}</div>}

        <div style={{ display: "flex", justifyContent: "flex-end" }}>
          <button type="submit" className="btn btn-primary" disabled={running}>
            <Play size={15} /> {running ? "Executando Benchmark..." : "Executar Benchmark"}
          </button>
        </div>
      </form>

      {latestRuns.length > 0 && (
        <div className="card">
          <div className="card-title">Resultado da Última Execução</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 12 }}>
            {latestRuns.map((r) => (
              <div
                key={r.id}
                style={{
                  padding: 14,
                  borderRadius: 10,
                  background: "var(--bg-elevated)",
                  border: "1px solid var(--border)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 8,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span className="badge badge-info">{r.strategy}</span>
                  <span className="badge badge-entrada tabular">{r.capture_rate}% captura</span>
                </div>
                <div className="tabular" style={{ fontSize: 13, color: "var(--text-dim)" }}>
                  Latência média: <strong>{r.avg_latency_ms ?? "—"} ms</strong> · P95:{" "}
                  <strong>{r.p95_latency_ms ?? "—"} ms</strong>
                </div>
                <div className="tabular" style={{ fontSize: 13, color: "var(--text-dim)" }}>
                  Duração: <strong>{r.duration_ms} ms</strong> · Taxa:{" "}
                  <strong>{r.files_per_second ?? "—"} itens/s</strong>
                </div>
                <div className="tabular" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                  CPU: {r.cpu_percent ?? 0}% · Memória: {r.memory_mb ?? 0} MB
                </div>
                {r.recommendation && (
                  <div style={{ fontSize: 12.5, color: "#bae6fd", marginTop: 4 }}>{r.recommendation}</div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-title">Histórico de Benchmarks</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Data/Hora</th>
                <th>Pasta Alvo</th>
                <th>Tipo</th>
                <th>Estratégia</th>
                <th>Captura</th>
                <th>Latência Média</th>
                <th>Itens/s</th>
                <th>Recomendação</th>
              </tr>
            </thead>
            <tbody>
              {history.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ textAlign: "center", padding: 24, color: "var(--text-muted)" }}>
                    Nenhum benchmark executado ainda.
                  </td>
                </tr>
              ) : (
                history.map((h) => (
                  <tr key={h.id}>
                    <td className="tabular" style={{ fontSize: 12, whiteSpace: "nowrap" }}>
                      {formatDateTime(h.created_at)}
                    </td>
                    <td className="mono truncate-path" title={h.target_path}>
                      {h.target_path}
                    </td>
                    <td>{h.mode}</td>
                    <td>
                      <span className="badge badge-info">{h.strategy}</span>
                    </td>
                    <td className="tabular">{h.capture_rate}%</td>
                    <td className="tabular">{h.avg_latency_ms !== null ? `${h.avg_latency_ms} ms` : "—"}</td>
                    <td className="tabular">{h.files_per_second ?? "—"}</td>
                    <td style={{ fontSize: 12, color: "var(--text-dim)" }}>{h.recommendation}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <FolderPickerModal
        open={pickerOpen}
        initialPath={targetPath || undefined}
        onSelect={(selected) => setTargetPath(selected)}
        onClose={() => setPickerOpen(false)}
      />
    </div>
  );
}
