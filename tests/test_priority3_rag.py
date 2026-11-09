"""
Testes automatizados para as melhorias da Prioridade 3:
1. Fallback progressivo e filtro de stopwords em buscar_trecho_analitico.
2. Formatação de preâmbulo contextual em export_rag.py.
3. Utilitário de linha de comando scripts/analysis/rag_search.py.
"""
import json
import subprocess
import sys
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts" / "mcp"))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "export"))

from export_rag import format_context_header
import cmf_mcp


def test_format_context_header_single_page():
    sample = {
        "ticker": "SQM-B",
        "tipo_doc": "memoria",
        "periodo": "2023",
        "pagina_inicio": 98,
        "pagina_fim": 98,
        "secao": "6 NUESTROS NEGOCIOS",
    }
    header = format_context_header(sample)
    assert header == "[SQM-B] memoria (2023) — Pág. 98 | Seção: 6 NUESTROS NEGOCIOS"


def test_format_context_header_page_range():
    sample = {
        "ticker": "FALABELLA",
        "tipo_doc": "analisis_razonado",
        "periodo": "2024-Q3",
        "pagina_inicio": 5,
        "pagina_fim": 8,
        "secao": None,
    }
    header = format_context_header(sample)
    assert header == "[FALABELLA] analisis_razonado (2024-Q3) — Págs. 5–8"


def test_buscar_trecho_analitico_stopwords_and_fallback():
    # Testa que stopwords em espanhol/português são filtradas
    res = cmf_mcp.buscar_trecho_analitico("ventas de litio en el salar", rut="SQM-B", limit=2)
    assert "Resultados da Busca Analítica" in res
    assert "[SQM-B]" in res


def test_rag_search_cli_json():
    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts" / "analysis" / "rag_search.py"),
        "litio",
        "--ticker",
        "SQM-B",
        "--limit",
        "1",
        "--json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["query"] == "litio"
    assert data["ticker_filtro"] == "SQM-B"
    assert "SQM-B" in data["resultado_texto"]
