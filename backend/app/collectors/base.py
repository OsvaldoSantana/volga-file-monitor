"""Base comum para coletores e utilitários Win32/NTFS."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from functools import lru_cache
from typing import Callable, Optional

from app.services.event_classifier import ClassifiedEvent

EventCallback = Callable[[int, ClassifiedEvent, Optional[int], Optional[str], str], None]
StatusCallback = Callable[[int, str, Optional[str]], None]

try:
    import win32security  # type: ignore
except Exception:  # pragma: no cover - fallback fora do Windows
    win32security = None


@lru_cache(maxsize=512)
def _lookup_sid(sid_bytes: bytes) -> Optional[str]:
    if win32security is None:
        return None
    try:
        sid = win32security.SID(sid_bytes)
        name, domain, _ = win32security.LookupAccountSid(None, sid)
        return f"{domain}\\{name}" if domain else str(name)
    except Exception:
        return None


def resolve_ntfs_owner(path: str) -> Optional[str]:
    """Tenta resolver o proprietário NTFS (DOMINIO\\usuario) para arquivos existentes."""
    if win32security is None or not path or not os.path.exists(path):
        return None
    try:
        sd = win32security.GetFileSecurity(path, win32security.OWNER_SECURITY_INFORMATION)
        owner_sid = sd.GetSecurityDescriptorOwner()
        if owner_sid is None:
            return None
        return _lookup_sid(bytes(owner_sid))
    except Exception:
        return None


def safe_file_size(path: str, is_dir: bool = False) -> Optional[int]:
    """Retorna o tamanho em bytes se o arquivo estiver acessível."""
    if is_dir or not path:
        return None
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def relative_depth(path: str, root_path: str) -> int:
    """Calcula a profundidade relativa de `path` em relação a `root_path`."""
    try:
        rel = os.path.relpath(os.path.abspath(path), os.path.abspath(root_path))
    except ValueError:
        return 0
    if rel in (".", ""):
        return 0
    return len([part for part in rel.split(os.sep) if part and part != "."])


class BaseCollector(ABC):
    """Contrato para coletores de uma pasta monitorada."""

    def __init__(
        self,
        folder_id: int,
        name: str,
        path: str,
        max_depth: int,
        ignore_patterns: list[str],
        on_event: EventCallback,
        on_status: StatusCallback,
    ) -> None:
        self.folder_id = folder_id
        self.name = name
        self.path = path
        self.max_depth = max_depth
        self.ignore_patterns = ignore_patterns
        self.on_event = on_event
        self.on_status = on_status

    @abstractmethod
    def start(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        raise NotImplementedError
