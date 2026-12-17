import { ArrowDownLeft, ArrowUpRight, Edit3, FileText, Folder, RefreshCw } from "lucide-react";
import type { EventDirection } from "../types";

const LABELS: Record<EventDirection, { label: string; cls: string }> = {
  entrada: { label: "Entrada", cls: "badge badge-entrada" },
  saida: { label: "Saída", cls: "badge badge-saida" },
  alteracao: { label: "Alteração", cls: "badge badge-alteracao" },
  renomeacao: { label: "Renomeação", cls: "badge badge-renomeacao" },
};

export function DirectionBadge({ direction }: { direction: EventDirection }) {
  const cfg = LABELS[direction] ?? LABELS.alteracao;
  return (
    <span className={cfg.cls}>
      {direction === "entrada" && <ArrowDownLeft size={12} />}
      {direction === "saida" && <ArrowUpRight size={12} />}
      {direction === "alteracao" && <Edit3 size={12} />}
      {direction === "renomeacao" && <RefreshCw size={12} />}
      {cfg.label}
    </span>
  );
}

export function ItemTypeIcon({ type }: { type: "file" | "dir" }) {
  return type === "dir" ? (
    <Folder size={15} style={{ color: "var(--accent)", flexShrink: 0 }} />
  ) : (
    <FileText size={15} style={{ color: "var(--text-dim)", flexShrink: 0 }} />
  );
}
