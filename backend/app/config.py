"""Configurações centrais do Volga File Monitor."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("VFM_DATA_DIR", str(BASE_DIR / "data")))
DB_PATH = Path(os.environ.get("VFM_DB_PATH", str(DATA_DIR / "volga_monitor.db")))
FRONTEND_DIST_DIR = BASE_DIR.parent / "frontend" / "dist"

DEFAULT_IGNORE_PATTERNS = [
    "~$*",
    "*.tmp",
    "*.temp",
    "*.crdownload",
    "*.part",
    "Thumbs.db",
    "desktop.ini",
    ".DS_Store",
    "_vfm_benchmark_tmp*",
]

DEFAULT_POLL_INTERVAL_SECONDS = 30
DEFAULT_HYBRID_RECONCILE_SECONDS = 300
DEFAULT_MODIFIED_DEBOUNCE_SECONDS = 1.5
DEFAULT_DISK_CHECK_SECONDS = 60
DEFAULT_MONITORED_DRIVE = "Y:\\"
