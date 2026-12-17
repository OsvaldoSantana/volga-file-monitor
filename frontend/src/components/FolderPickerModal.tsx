import { useEffect, useState } from "react";
import { ArrowUp, Folder, HardDrive, X } from "lucide-react";
import { api } from "../api";
import type { BrowseResponse } from "../types";

interface Props {
  open: boolean;
  initialPath?: string;
  onSelect: (path: string) => void;
  onClose: () => void;
}

export function FolderPickerModal({ open, initialPath, onSelect, onClose }: Props) {
  const [data, setData] = useState<BrowseResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async (target?: string) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.browseDirs(target);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao listar pastas.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) {
      void load(initialPath || undefined);
    }
  }, [open, initialPath]);

  if (!open) return null;

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        background: "rgba(4, 8, 15, 0.78)",
        display: "grid",
        placeItems: "center",
        zIndex: 50,
        padding: 16,
      }}
    >
      <div className="card" style={{ width: "100%", maxWidth: 620, maxHeight: "82vh", display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <div style={{ fontWeight: 700, fontSize: 16 }}>Selecionar Pasta (Local ou Rede Y:\)</div>
            <div className="mono" style={{ color: "var(--text-dim)", marginTop: 2 }}>
              {data?.current_path ?? "Unidades disponíveis"}
            </div>
          </div>
          <button className="btn btn-sm" onClick={onClose} aria-label="Fechar">
            <X size={15} />
          </button>
        </div>

        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn btn-sm" onClick={() => void load(undefined)}>
            <HardDrive size={14} /> Unidades
          </button>
          <button
            className="btn btn-sm"
            disabled={!data?.current_path}
            onClick={() => void load(data?.parent_path ?? undefined)}
          >
            <ArrowUp size={14} /> Subir nível
          </button>
        </div>

        {error && <div className="warning-box">{error}</div>}

        <div
          style={{
            flex: 1,
            overflowY: "auto",
            border: "1px solid var(--border)",
            borderRadius: 10,
            background: "var(--bg-elevated)",
            minHeight: 240,
          }}
        >
          {loading ? (
            <div style={{ padding: 20, color: "var(--text-dim)" }}>Carregando diretórios...</div>
          ) : data?.entries.length === 0 ? (
            <div style={{ padding: 20, color: "var(--text-muted)" }}>Nenhuma subpasta encontrada.</div>
          ) : (
            data?.entries.map((item) => (
              <div
                key={item.path}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "9px 12px",
                  borderBottom: "1px solid rgba(37, 50, 74, 0.5)",
                }}
              >
                <button
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    background: "none",
                    border: "none",
                    color: "var(--text)",
                    cursor: "pointer",
                    fontSize: 13.5,
                    textAlign: "left",
                    flex: 1,
                  }}
                  onClick={() => void load(item.path)}
                >
                  {item.is_drive ? <HardDrive size={15} color="#38bdf8" /> : <Folder size={15} color="#38bdf8" />}
                  <span>{item.name}</span>
                </button>
                <button
                  className="btn btn-sm"
                  onClick={() => {
                    onSelect(item.path);
                    onClose();
                  }}
                >
                  Selecionar
                </button>
              </div>
            ))
          )}
        </div>

        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          {data?.current_path && (
            <button
              className="btn btn-primary"
              onClick={() => {
                onSelect(data.current_path!);
                onClose();
              }}
            >
              Usar pasta atual
            </button>
          )}
          <button className="btn" onClick={onClose}>
            Cancelar
          </button>
        </div>
      </div>
    </div>
  );
}
