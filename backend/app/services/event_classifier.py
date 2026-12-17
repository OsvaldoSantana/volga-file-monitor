"""Classificação determinística de eventos de entrada, saída, alteração e renomeação."""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from app.config import DEFAULT_IGNORE_PATTERNS


@dataclass(frozen=True)
class ClassifiedEvent:
    direction: str  # "entrada" | "saida" | "alteracao" | "renomeacao"
    raw_event: str  # "created" | "deleted" | "moved_in" | "moved_out" | "renamed" | "modified" | "moved_internal"
    item_type: str  # "file" | "dir"
    path: str
    old_path: Optional[str]
    filename: str
    extension: str


def _normalize(p: str) -> str:
    return os.path.normcase(os.path.abspath(p))


def is_within_root(path: str, root_path: str) -> bool:
    """Retorna True se `path` estiver dentro (ou igual a) `root_path`."""
    norm_path = _normalize(path)
    norm_root = _normalize(root_path)
    try:
        return os.path.commonpath([norm_path, norm_root]) == norm_root
    except ValueError:
        return False


def should_ignore(
    path: str,
    custom_patterns: Iterable[str] = (),
    root_path: Optional[str] = None,
) -> bool:
    """Verifica se o arquivo/pasta corresponde a padrões ignorados (temporários do Windows/Office)."""
    name = os.path.basename(path)
    if not name:
        return False
    all_patterns = list(DEFAULT_IGNORE_PATTERNS) + list(custom_patterns)
    if root_path:
        try:
            rel = os.path.relpath(os.path.abspath(path), os.path.abspath(root_path))
            parts: tuple[str, ...] = () if rel in (".", "") or rel.startswith("..") else Path(rel).parts
        except ValueError:
            parts = Path(path).parts
    else:
        parts = Path(path).parts

    for pattern in all_patterns:
        pat = pattern.strip()
        if not pat:
            continue
        if fnmatch.fnmatch(name, pat) or any(fnmatch.fnmatch(part, pat) for part in parts):
            return True
    return False


def extract_filename_and_ext(path: str, item_type: str) -> tuple[str, str]:
    name = os.path.basename(path.rstrip("\\/")) or path
    if item_type == "dir":
        return name, ""
    _, ext = os.path.splitext(name)
    return name, ext.lower()


def classify_event(
    event_type: str,
    src_path: str,
    root_path: str,
    is_directory: bool,
    dest_path: Optional[str] = None,
) -> ClassifiedEvent:
    """Converte eventos do sistema de arquivos em entrada/saída/alteração/renomeação."""
    item_type = "dir" if is_directory else "file"

    if event_type == "created":
        name, ext = extract_filename_and_ext(src_path, item_type)
        return ClassifiedEvent(
            direction="entrada",
            raw_event="created",
            item_type=item_type,
            path=src_path,
            old_path=None,
            filename=name,
            extension=ext,
        )

    if event_type == "deleted":
        name, ext = extract_filename_and_ext(src_path, item_type)
        return ClassifiedEvent(
            direction="saida",
            raw_event="deleted",
            item_type=item_type,
            path=src_path,
            old_path=None,
            filename=name,
            extension=ext,
        )

    if event_type == "modified":
        name, ext = extract_filename_and_ext(src_path, item_type)
        return ClassifiedEvent(
            direction="alteracao",
            raw_event="modified",
            item_type=item_type,
            path=src_path,
            old_path=None,
            filename=name,
            extension=ext,
        )

    if event_type == "moved" and dest_path:
        src_in = is_within_root(src_path, root_path)
        dest_in = is_within_root(dest_path, root_path)

        if not src_in and dest_in:
            name, ext = extract_filename_and_ext(dest_path, item_type)
            return ClassifiedEvent(
                direction="entrada",
                raw_event="moved_in",
                item_type=item_type,
                path=dest_path,
                old_path=src_path,
                filename=name,
                extension=ext,
            )

        if src_in and not dest_in:
            name, ext = extract_filename_and_ext(src_path, item_type)
            return ClassifiedEvent(
                direction="saida",
                raw_event="moved_out",
                item_type=item_type,
                path=src_path,
                old_path=dest_path,
                filename=name,
                extension=ext,
            )

        # Ambos dentro da pasta monitorada: renomeação no mesmo diretório ou movimentação interna
        same_parent = _normalize(os.path.dirname(src_path)) == _normalize(os.path.dirname(dest_path))
        name, ext = extract_filename_and_ext(dest_path, item_type)
        if same_parent:
            return ClassifiedEvent(
                direction="renomeacao",
                raw_event="renamed",
                item_type=item_type,
                path=dest_path,
                old_path=src_path,
                filename=name,
                extension=ext,
            )
        return ClassifiedEvent(
            direction="alteracao",
            raw_event="moved_internal",
            item_type=item_type,
            path=dest_path,
            old_path=src_path,
            filename=name,
            extension=ext,
        )

    # Fallback genérico
    name, ext = extract_filename_and_ext(src_path, item_type)
    return ClassifiedEvent(
        direction="alteracao",
        raw_event=event_type,
        item_type=item_type,
        path=src_path,
        old_path=dest_path,
        filename=name,
        extension=ext,
    )
