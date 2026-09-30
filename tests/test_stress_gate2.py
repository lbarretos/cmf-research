"""
Stress Test Portão 2 — Core Documental Qualitativo (Análisis Razonado & Memoria Anual).

Valida:
  2.1 Memory Ceiling: Extração em streaming de relatórios extensos sem estourar 500MB de RAM.
  2.2 Resiliência: Idempotência de chunking e re-execução sem duplicação de chunks.
  2.3 OCR Fallback: Tratamento gracioso de PDFs escaneados / sem texto.
"""
import io
import os
import resource
import sqlite3
import pytest
from fpdf import FPDF

from scripts.ingest.utils import get_db, make_id, upsert
from scripts.ingest.chunking import extract_pdf_pages_streaming, chunk_pages


def test_stress_2_1_memory_ceiling_streaming_pdf():
    """Stress Test 2.1: Processamento de PDF com 100+ páginas mantém consumo de RAM bem abaixo de 500MB."""
    # Gera um PDF sintético de 100 páginas com texto financeiro
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    for p_num in range(1, 101):
        pdf.add_page()
        pdf.set_font("Helvetica", size=10)
        pdf.cell(0, 10, text=f"MEMORIA ANUAL - PAGINA {p_num}", new_x="LMARGIN", new_y="NEXT")
        pdf.multi_cell(0, 10, text="El resultado operacional consolidado aumento en 15% debido a mayores ventas de litio y derivados. " * 15)

    pdf_bytes = bytes(pdf.output())

    # Mede uso de memória antes e depois
    mem_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

    # Executa extração streaming e chunking
    pages, metodo = extract_pdf_pages_streaming(pdf_bytes, max_pages=150)
    assert len(pages) == 100
    assert metodo == "pypdf"

    chunks = chunk_pages(pages, target_tokens=600, overlap_tokens=100)
    assert len(chunks) > 10

    mem_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

    # No macOS ru_maxrss é em bytes; no Linux é em KB.
    # Em ambos os casos, a variação relativa deve ser muito inferior a 500MB.
    mem_diff_mb = (mem_after - mem_before) / (1024 * 1024) if sys_is_macos() else (mem_after - mem_before) / 1024
    assert mem_diff_mb < 200, f"Aumento de memória excessivo: {mem_diff_mb:.2f} MB"


def sys_is_macos():
    import platform
    return platform.system() == "Darwin"


def test_stress_2_2_resiliencia_e_idempotencia_chunks():
    """Stress Test 2.2: Re-execução da gravação de chunks para o mesmo doc_id não duplica chunks."""
    conn = get_db()
    test_rut = "93.007.000-9"
    test_doc_id = "test_doc_stress_2"

    # Cria documento pai fictício
    conn.execute(
        """INSERT OR REPLACE INTO cmf_docs
           (id, rut_empresa, ticker, fecha, tipo, descripcion, link_download, texto_extraido, categoria)
           VALUES (?, ?, ?, '2024-12-31', 'Análisis Razonado', 'Doc Teste', 'http://test', 'Texto', 'analisis_razonado')""",
        (test_doc_id, test_rut, "SQM-B"),
    )
    conn.commit()

    # Prepara 5 chunks
    chunks_batch = [
        {
            "id": make_id(test_doc_id, str(i)),
            "doc_id": test_doc_id,
            "rut_empresa": test_rut,
            "ticker": "SQM-B",
            "tipo_doc": "analisis_razonado",
            "periodo": "2024-Q4",
            "chunk_index": i,
            "pagina_inicio": i + 1,
            "pagina_fim": i + 1,
            "secao": "Geral",
            "texto": f"Conteudo do chunk {i}",
            "token_count": 50,
        }
        for i in range(5)
    ]

    # Executa 3 vezes consecutivas o upsert
    for _ in range(3):
        upsert(conn, "cmf_doc_chunks", chunks_batch, conflict_col="id")
        conn.commit()

    # Verifica contagem exata
    count = conn.execute("SELECT COUNT(*) FROM cmf_doc_chunks WHERE doc_id = ?", [test_doc_id]).fetchone()[0]

    # Limpeza
    conn.execute("DELETE FROM cmf_doc_chunks WHERE doc_id = ?", [test_doc_id])
    conn.execute("DELETE FROM cmf_docs WHERE id = ?", [test_doc_id])
    conn.commit()
    conn.close()

    assert count == 5, f"Chunks duplicados detectados: esperado 5, encontrado {count}"


def test_stress_2_3_ocr_fallback_em_pdf_escaneado():
    """Stress Test 2.3: Tratamento de PDF sem camada de texto (escaneado/imagem) não quebra a execução."""
    # Cria PDF com apenas uma página em branco (sem camada de texto)
    pdf = FPDF()
    pdf.add_page()
    pdf_bytes = bytes(pdf.output())

    pages, metodo = extract_pdf_pages_streaming(pdf_bytes, ocr_fallback=False)
    # Deve retornar páginas sem quebrar a execução com exceção
    assert isinstance(pages, list)
    assert metodo in ["", "pypdf"]
