"""Schemas Pydantic para a API REST e WebSocket."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

CollectorStrategy = Literal["realtime", "polling", "hybrid"]
EventDirection = Literal["entrada", "saida", "alteracao", "renomeacao"]


class FolderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    path: str = Field(..., min_length=1, max_length=1000)
    strategy: CollectorStrategy = "hybrid"
    poll_interval_seconds: int = Field(default=30, ge=5, le=3600)
    reconcile_interval_seconds: int = Field(default=300, ge=30, le=86400)
    max_depth: int = Field(default=5, ge=1, le=32)
    ignore_patterns: list[str] = Field(default_factory=list)
    enabled: bool = True
    confirm_drive_root: bool = False


class FolderUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    strategy: Optional[CollectorStrategy] = None
    poll_interval_seconds: Optional[int] = Field(default=None, ge=5, le=3600)
    reconcile_interval_seconds: Optional[int] = Field(default=None, ge=30, le=86400)
    max_depth: Optional[int] = Field(default=None, ge=1, le=32)
    ignore_patterns: Optional[list[str]] = None
    enabled: Optional[bool] = None


class FolderOut(BaseModel):
    id: int
    name: str
    path: str
    strategy: CollectorStrategy
    poll_interval_seconds: int
    reconcile_interval_seconds: int
    max_depth: int
    ignore_patterns: list[str]
    enabled: bool
    status: str
    last_error: Optional[str] = None
    last_sync_at: Optional[str] = None
    created_at: str
    updated_at: str


class FileEventOut(BaseModel):
    id: int
    folder_id: int
    folder_name: Optional[str] = None
    direction: EventDirection
    raw_event: str
    item_type: Literal["file", "dir"]
    path: str
    old_path: Optional[str] = None
    filename: str
    extension: str
    size_bytes: Optional[int] = None
    ntfs_owner: Optional[str] = None
    collector_mode: str
    detected_at: str


class AlertRuleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    rule_type: Literal["mass_delete", "disk_free_gb_below", "folder_offline", "extension_watch"]
    threshold_value: float = Field(..., gt=0)
    window_seconds: int = Field(default=60, ge=5, le=86400)
    folder_id: Optional[int] = None
    webhook_url: Optional[str] = None
    enabled: bool = True


class AlertRuleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    threshold_value: Optional[float] = Field(default=None, gt=0)
    window_seconds: Optional[int] = Field(default=None, ge=5, le=86400)
    webhook_url: Optional[str] = None
    enabled: Optional[bool] = None


class BenchmarkRequest(BaseModel):
    target_path: str = Field(..., min_length=1)
    mode: Literal["synthetic", "readonly"] = "synthetic"
    strategies: list[CollectorStrategy] = Field(default_factory=lambda: ["realtime", "polling", "hybrid"])
    file_count: int = Field(default=30, ge=5, le=300)
    max_files_readonly: int = Field(default=5000, ge=100, le=50000)
    max_depth: int = Field(default=3, ge=1, le=10)
