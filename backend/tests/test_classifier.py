"""Testes do classificador de eventos de entrada, saída, renomeação e filtros."""

from __future__ import annotations

from pathlib import Path

from app.services.event_classifier import classify_event, should_ignore


def test_classify_created_and_deleted(tmp_path: Path):
    root = str(tmp_path)
    target = str(tmp_path / "projeto.dwg")

    ev_in = classify_event("created", target, root, is_directory=False)
    assert ev_in.direction == "entrada"
    assert ev_in.raw_event == "created"
    assert ev_in.extension == ".dwg"
    assert ev_in.filename == "projeto.dwg"

    ev_out = classify_event("deleted", target, root, is_directory=False)
    assert ev_out.direction == "saida"
    assert ev_out.raw_event == "deleted"


def test_classify_moves_and_renames(tmp_path: Path):
    watched = tmp_path / "monitorada"
    outside = tmp_path / "externa"
    watched.mkdir()
    outside.mkdir()

    # Movido de fora para dentro -> entrada
    moved_in = classify_event(
        "moved",
        str(outside / "doc.pdf"),
        str(watched),
        is_directory=False,
        dest_path=str(watched / "doc.pdf"),
    )
    assert moved_in.direction == "entrada"
    assert moved_in.raw_event == "moved_in"

    # Movido de dentro para fora -> saída
    moved_out = classify_event(
        "moved",
        str(watched / "doc.pdf"),
        str(watched),
        is_directory=False,
        dest_path=str(outside / "doc.pdf"),
    )
    assert moved_out.direction == "saida"
    assert moved_out.raw_event == "moved_out"

    # Renomeado no mesmo diretório -> renomeacao
    renamed = classify_event(
        "moved",
        str(watched / "doc.pdf"),
        str(watched),
        is_directory=False,
        dest_path=str(watched / "doc_v2.pdf"),
    )
    assert renamed.direction == "renomeacao"
    assert renamed.raw_event == "renamed"


def test_ignore_temp_office_and_windows_files():
    assert should_ignore(r"Y:\Engenharia\~$Planilha.xlsx")
    assert should_ignore(r"Y:\Engenharia\Thumbs.db")
    assert should_ignore(r"Y:\Engenharia\temp.tmp")
    assert not should_ignore(r"Y:\Engenharia\desenho_final.dwg")
    assert should_ignore(r"Y:\Engenharia\arquivo.bak", custom_patterns=["*.bak"])
    # Pasta ancestral _vfm_benchmark_tmp_* não deve ignorar arquivos internos quando root_path é a própria pasta
    assert not should_ignore(
        r"Y:\Engenharia\_vfm_benchmark_tmp_1234\bench_001.txt",
        root_path=r"Y:\Engenharia\_vfm_benchmark_tmp_1234",
    )
    assert should_ignore(
        r"Y:\Engenharia\_vfm_benchmark_tmp_1234\bench_001.txt",
        root_path=r"Y:\Engenharia",
    )
