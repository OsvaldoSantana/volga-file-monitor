import type {
  AlertItem,
  AlertRule,
  BenchmarkRun,
  BrowseResponse,
  CollectorStrategy,
  FileEventItem,
  StatsResponse,
  WatchedFolder,
} from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    let detail = `Erro HTTP ${resp.status}`;
    try {
      const body = await resp.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignora erro de parse
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  getStats: (hours = 24) => request<StatsResponse>(`/api/events/stats?hours=${hours}`),

  getEvents: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return request<{ total: number; items: FileEventItem[] }>(`/api/events?${qs.toString()}`);
  },

  exportUrl: (fmt: "csv" | "xlsx", params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams({ fmt });
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return `/api/events/export?${qs.toString()}`;
  },

  getFolders: () => request<WatchedFolder[]>("/api/folders"),

  browseDirs: (path?: string) =>
    request<BrowseResponse>(path ? `/api/folders/browse?path=${encodeURIComponent(path)}` : "/api/folders/browse"),

  createFolder: (payload: {
    name: string;
    path: string;
    strategy: CollectorStrategy;
    poll_interval_seconds: number;
    reconcile_interval_seconds: number;
    max_depth: number;
    ignore_patterns: string[];
    confirm_drive_root?: boolean;
  }) => request<WatchedFolder>("/api/folders", { method: "POST", body: JSON.stringify(payload) }),

  updateFolder: (id: number, payload: Partial<WatchedFolder>) =>
    request<WatchedFolder>(`/api/folders/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),

  deleteFolder: (id: number) => request<{ deleted: boolean }>(`/api/folders/${id}`, { method: "DELETE" }),

  syncFolder: (id: number) =>
    request<{ folder_id: number; items_scanned: number; events_detected: number }>(`/api/folders/${id}/sync`, {
      method: "POST",
    }),

  refreshDisk: () => request<{ disks: StatsResponse["disks"] }>("/api/disk/refresh", { method: "POST" }),

  runBenchmark: (payload: {
    target_path: string;
    mode: "synthetic" | "readonly";
    strategies: CollectorStrategy[];
    file_count: number;
    max_files_readonly: number;
    max_depth: number;
  }) => request<{ runs: BenchmarkRun[] }>("/api/benchmark/run", { method: "POST", body: JSON.stringify(payload) }),

  getBenchmarkHistory: () => request<{ items: BenchmarkRun[] }>("/api/benchmark/history"),

  getAlerts: () => request<{ alerts: AlertItem[]; rules: AlertRule[] }>("/api/alerts"),

  ackAlert: (id: number) => request<{ acknowledged: boolean }>(`/api/alerts/${id}/ack`, { method: "POST" }),

  updateRule: (id: number, payload: Partial<AlertRule>) =>
    request<AlertRule>(`/api/alerts/rules/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),

  createRule: (payload: {
    name: string;
    rule_type: string;
    threshold_value: number;
    window_seconds: number;
    webhook_url?: string;
  }) => request<AlertRule>("/api/alerts/rules", { method: "POST", body: JSON.stringify(payload) }),

  deleteRule: (id: number) => request<{ deleted: boolean }>(`/api/alerts/rules/${id}`, { method: "DELETE" }),
};

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let idx = 0;
  let val = bytes;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx += 1;
  }
  return `${val.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("pt-BR");
}
