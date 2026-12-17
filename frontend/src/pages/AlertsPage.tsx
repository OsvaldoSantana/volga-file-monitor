import { useEffect, useState } from "react";
import { Bell, CheckCircle2, Plus, Trash2 } from "lucide-react";
import { api, formatDateTime } from "../api";
import type { AlertItem, AlertRule } from "../types";

export function AlertsPage({ onChanged }: { onChanged: () => void }) {
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [rules, setRules] = useState<AlertRule[]>([]);
  const [name, setName] = useState("");
  const [ruleType, setRuleType] = useState("mass_delete");
  const [threshold, setThreshold] = useState(15);
  const [windowSeconds, setWindowSeconds] = useState(60);
  const [webhookUrl, setWebhookUrl] = useState("");

  const load = async () => {
    const res = await api.getAlerts();
    setAlerts(res.alerts);
    setRules(res.rules);
  };

  useEffect(() => {
    void load();
  }, []);

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.createRule({
      name: name.trim() || "Nova regra",
      rule_type: ruleType,
      threshold_value: threshold,
      window_seconds: windowSeconds,
      webhook_url: webhookUrl.trim() || undefined,
    });
    setName("");
    setWebhookUrl("");
    await load();
    onChanged();
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">Alertas e Regras de Segurança</h1>
          <p className="page-subtitle">
            Configure alertas de exclusão em massa, espaço crítico na unidade Y:\, queda de rede ou arquivos executáveis.
          </p>
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <span>Alertas Disparados ({alerts.filter((a) => !a.acknowledged).length} pendentes)</span>
          <Bell size={16} color="var(--alteracao)" />
        </div>
        {alerts.length === 0 ? (
          <div style={{ color: "var(--text-muted)", fontSize: 13 }}>Nenhum alerta disparado até o momento.</div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {alerts.map((a) => (
              <div
                key={a.id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 12,
                  padding: "10px 12px",
                  borderRadius: 10,
                  background: "var(--bg-elevated)",
                  border: "1px solid var(--border)",
                  opacity: a.acknowledged ? 0.6 : 1,
                }}
              >
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span className={`badge ${a.severity === "critical" ? "badge-saida" : "badge-alteracao"}`}>
                      {a.severity}
                    </span>
                    <strong>{a.title}</strong>
                    <span style={{ fontSize: 11.5, color: "var(--text-muted)" }}>{formatDateTime(a.created_at)}</span>
                  </div>
                  <div style={{ fontSize: 13, color: "var(--text-dim)", marginTop: 4 }}>{a.message}</div>
                </div>
                {!a.acknowledged && (
                  <button
                    className="btn btn-sm"
                    onClick={() => {
                      void api.ackAlert(a.id).then(() => {
                        void load();
                        onChanged();
                      });
                    }}
                  >
                    <CheckCircle2 size={13} /> Reconhecer
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      <form className="card" onSubmit={handleCreateRule} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div className="card-title">Nova Regra de Alerta</div>
        <div className="form-grid">
          <div>
            <label className="field-label">Nome da regra</label>
            <input className="input" required placeholder="Ex.: Exclusão crítica Engenharia" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <label className="field-label">Tipo</label>
            <select className="select" value={ruleType} onChange={(e) => setRuleType(e.target.value)}>
              <option value="mass_delete">Exclusão em massa (qtd. arquivos)</option>
              <option value="disk_free_gb_below">Espaço livre abaixo de (GB)</option>
              <option value="folder_offline">Pasta inacessível / desconectada</option>
              <option value="extension_watch">Entrada de executável/script (.exe, .ps1...)</option>
            </select>
          </div>
          <div>
            <label className="field-label">Limite (arquivos ou GB)</label>
            <input type="number" className="input" min={1} value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} />
          </div>
          <div>
            <label className="field-label">Janela (segundos)</label>
            <input type="number" className="input" min={5} value={windowSeconds} onChange={(e) => setWindowSeconds(Number(e.target.value))} />
          </div>
          <div>
            <label className="field-label">Webhook opcional (Teams / Slack)</label>
            <input className="input" placeholder="https://..." value={webhookUrl} onChange={(e) => setWebhookUrl(e.target.value)} />
          </div>
        </div>
        <div style={{ display: "flex", justifyContent: "flex-end" }}>
          <button type="submit" className="btn btn-primary">
            <Plus size={14} /> Criar Regra
          </button>
        </div>
      </form>

      <div className="card">
        <div className="card-title">Regras Ativas</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Nome</th>
                <th>Tipo</th>
                <th>Limite</th>
                <th>Janela</th>
                <th>Webhook</th>
                <th>Ativa</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {rules.map((r) => (
                <tr key={r.id}>
                  <td style={{ fontWeight: 600 }}>{r.name}</td>
                  <td>
                    <span className="badge badge-info">{r.rule_type}</span>
                  </td>
                  <td className="tabular">{r.threshold_value}</td>
                  <td className="tabular">{r.window_seconds}s</td>
                  <td className="mono truncate-path">{r.webhook_url ?? "—"}</td>
                  <td>
                    <input
                      type="checkbox"
                      checked={r.enabled}
                      onChange={() => {
                        void api.updateRule(r.id, { enabled: !r.enabled }).then(load);
                      }}
                    />
                  </td>
                  <td>
                    <button
                      className="btn btn-sm btn-danger"
                      onClick={() => {
                        void api.deleteRule(r.id).then(load);
                      }}
                    >
                      <Trash2 size={13} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
