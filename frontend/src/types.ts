export type CollectorStrategy = "realtime" | "polling" | "hybrid";
export type EventDirection = "entrada" | "saida" | "alteracao" | "renomeacao";

export interface WatchedFolder {
  id: number;
  name: string;
  path: string;
  strategy: CollectorStrategy;
  poll_interval_seconds: number;
  reconcile_interval_seconds: number;
  max_depth: number;
  ignore_patterns: string[];
  enabled: boolean;
  status: string;
  last_error: string | null;
  last_sync_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface FileEventItem {
  id: number;
  folder_id: number;
  folder_name: string | null;
  direction: EventDirection;
  raw_event: string;
  item_type: "file" | "dir";
  path: string;
  old_path: string | null;
  filename: string;
  extension: string;
  size_bytes: number | null;
  ntfs_owner: string | null;
  collector_mode: string;
  detected_at: string;
}

export interface DiskMetric {
  drive_path: string;
  total_bytes: number;
  used_bytes: number;
  free_bytes: number;
  used_percent: number;
  free_gb: number;
  total_tb: number;
  used_tb: number;
  recorded_at?: string;
}

export interface StatsResponse {
  window_hours: number;
  summary: {
    entrada: number;
    saida: number;
    alteracao: number;
    renomeacao: number;
    total: number;
    unacknowledged_alerts: number;
  };
  timeline: Array<{
    bucket: string;
    entrada: number;
    saida: number;
    alteracao: number;
    renomeacao: number;
  }>;
  folders: Array<{
    id: number;
    name: string;
    path: string;
    status: string;
    strategy: CollectorStrategy;
    entradas: number | null;
    saidas: number | null;
    total: number;
  }>;
  disks: DiskMetric[];
}

export interface BenchmarkRun {
  id: number;
  target_path: string;
  mode: "synthetic" | "readonly";
  strategy: string;
  files_tested: number;
  events_expected: number;
  events_captured: number;
  capture_rate: number;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
  duration_ms: number;
  files_per_second: number | null;
  cpu_percent: number | null;
  memory_mb: number | null;
  recommendation: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AlertItem {
  id: number;
  rule_id: number | null;
  severity: string;
  title: string;
  message: string;
  webhook_status: string;
  acknowledged: boolean;
  created_at: string;
}

export interface AlertRule {
  id: number;
  name: string;
  rule_type: string;
  threshold_value: number;
  window_seconds: number;
  folder_id: number | null;
  webhook_url: string | null;
  enabled: boolean;
  created_at: string;
}

export interface BrowseResponse {
  current_path: string | null;
  parent_path: string | null;
  entries: Array<{ name: string; path: string; is_drive: boolean }>;
}
