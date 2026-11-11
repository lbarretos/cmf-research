"""
Testes automatizados para o Sprint 7: RAG 3.0 Vetorial Híbrido (BM25 + Dense Embeddings + RRF).
Valida:
  1. Extração de termos e expansão semântica em espanhol financeiro.
  2. Cálculo de similaridade densa vetorial em numpy.
  3. Propriedades matemáticas do algoritmo Reciprocal Rank Fusion (RRF).
  4. Integração fim a fim de busca híbrida com citação de página.
  5. Integração com o MCP Server e utilitário CLI rag_search.
"""
import json
import subprocess
import sys
from pathlib import Path
import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts" / "analysis"))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "mcp"))

from hybrid_search import (
    DEFAULT_RRF_K,
    compute_dense_similarity,
    expand_query_semantics,
    extract_key_terms,
    normalize_query_text,
    reciprocal_rank_fusion,
    search_hybrid,
)
import cmf_mcp


def test_normalize_and_extract_key_terms():
    raw = "Las ventas de litio en el Salar de Atacama y producción"
    norm = normalize_query_text(raw)
    assert norm == "las ventas de litio en el salar de atacama y produccion"

    terms = extract_key_terms(raw)
    # Stopwords ("las", "de", "en", "el", "y") devem ser filtradas
    assert "ventas" in terms
    assert "litio" in terms
    assert "salar" in terms
    assert "atacama" in terms
    assert "produccion" in terms
    assert "de" not in terms
    assert "las" not in terms


def test_expand_query_semantics():
    exp_descarb = expand_query_semantics("plan de descarbonizacion")
    assert any("emisiones" in s or "huella de carbono" in s for s in exp_descarb)

    exp_deuda = expand_query_semantics("endeudamiento financiero")
    assert any("pasivos" in s or "bonos" in s for s in exp_deuda)

    exp_litio = expand_query_semantics("produccion de litio")
    assert any("salmuera" in s or "carbonato" in s for s in exp_litio)


def test_compute_dense_similarity():
    query = "descarbonizacion y reduccion de huella de carbono"
    corpus = [
        "La empresa reporto avances en la reduccion de huella de carbono y emisiones de CO2.",
        "El directorio aprobo dividendos provisorios para los accionistas serie A.",
        "Se incrementaron las ventas de insumos de construccion en el mercado local.",
    ]
    sims = compute_dense_similarity(query, corpus)
    assert len(sims) == 3
    # O chunk sobre carbono/emissões deve ter similaridade estritamente superior aos irrelevantes
    assert sims[0] > 0.2
    assert sims[0] > sims[1]
    assert sims[0] > sims[2]


def test_reciprocal_rank_fusion_math():
    """Valida que documentos presentes em ambos os fluxos (BM25 + denso) pontuam mais alto."""
    bm25_items = [
        {"id": "doc1", "ticker": "SQM-B", "texto": "Texto 1"},
        {"id": "doc2", "ticker": "SQM-B", "texto": "Texto 2"},
        {"id": "doc3", "ticker": "SQM-B", "texto": "Texto 3"},
    ]
    dense_items = [
        {"id": "doc2", "ticker": "SQM-B", "texto": "Texto 2"}, # Presente em ambos
        {"id": "doc4", "ticker": "SQM-B", "texto": "Texto 4"},
        {"id": "doc1", "ticker": "SQM-B", "texto": "Texto 1"}, # Presente em ambos
    ]

    fused = reciprocal_rank_fusion(bm25_items, dense_items, k=60)
    assert len(fused) == 4

    top_ids = [d["id"] for d in fused[:2]]
    # doc1 e doc2 devem estar no topo por casamento híbrido
    assert "doc1" in top_ids
    assert "doc2" in top_ids

    # Confirma cálculo exato de doc1: 1/(60+1) + 1/(60+3) = 1/61 + 1/63 ≈ 0.01639 + 0.01587 = 0.03227
    expected_doc1_rrf = round(1.0 / 61.0 + 1.0 / 63.0, 5)
    doc1_entry = next(d for d in fused if d["id"] == "doc1")
    assert abs(doc1_entry["rrf_score"] - expected_doc1_rrf) < 0.0001
    assert doc1_entry["match_type"] == "Híbrido (BM25 + Semântico)"


def test_hybrid_search_end_to_end():
    # Executa busca no banco de teste isolado
    results, engine = search_hybrid(
        query="ventas de litio en Asia",
        target_rut="93.007.000-9",
        limit=3,
        sql_fn=cmf_mcp._sql,
    )
    assert len(results) >= 1
    top = results[0]
    assert top["ticker"] == "SQM-B"
    assert "93%" in top["texto"] or "Asia" in top["texto"]
    assert "rrf_score" in top
    assert engine in ["Híbrido RRF (BM25 + Vetorial)", "FTS5 BM25", "Semântico Conceitual"]


def test_mcp_buscar_trecho_analitico_hybrid():
    res = cmf_mcp.buscar_trecho_analitico(
        query="carbonato de litio Salar de Atacama",
        rut="SQM-B",
        limit=2,
    )
    assert "Resultados da Busca Analítica" in res
    assert "[SQM-B]" in res
    assert "Citação ID:" in res
    assert "Tokens: ~" in res


def test_rag_search_cli_execution():
    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts" / "analysis" / "rag_search.py"),
        "litio",
        "--ticker",
        "SQM-B",
        "--limit",
        "2",
        "--json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["query"] == "litio"
    assert "SQM-B" in data["resultado_texto"]
    assert "Resultados da Busca Analítica" in data["resultado_texto"]
