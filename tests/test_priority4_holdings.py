"""
Testes automatizados para a Prioridade 4:
Mapeamento de Grupos Econômicos, Controle Societário e Interlocking Directorates.
"""
import json
import subprocess
import sys
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts" / "mcp"))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "analysis"))

from map_holdings import (
    build_conglomerate_profile,
    render_ascii_tree,
    list_conglomerates,
    detect_all_clusters,
    get_db_connection,
)
import cmf_mcp


@pytest.fixture(scope="module")
def db_conn():
    conn = get_db_connection()
    yield conn
    conn.close()


def test_list_conglomerates():
    res = list_conglomerates()
    assert "GRUPO LUKSIC" in res.upper()
    assert "GRUPO MATTE" in res.upper()
    assert "GRUPO ANGELINI" in res.upper()
    assert "GRUPO PAMPA" in res.upper()


def test_map_group_luksic(db_conn):
    profile = build_conglomerate_profile("luksic", conn=db_conn)
    assert profile["grupo_nome"] == "Grupo Luksic (Quiñenco)"
    assert set(profile["tickers"]) == {"QUINENCO", "VAPORES", "CCU", "SAAM", "VSPT"}
    assert len(profile["ownership_links"]) >= 2
    # Confirma detecção de conselheiros cruzados chave
    directors = {d["nome"] for d in profile["interlocking_directors"]}
    assert any("GRANIFO" in d for d in directors)
    assert any("HASBUN" in d or "HASBÚN" in d for d in directors)


def test_map_by_ticker_resolves_to_pampa(db_conn):
    profile = build_conglomerate_profile("SQM-B", conn=db_conn)
    assert "Pampa" in profile["grupo_nome"] or "Cascada" in profile["grupo_nome"]
    tickers = set(profile["tickers"])
    assert "SQM-B" in tickers
    assert "CALICHERA" in tickers
    assert "OROBLANCO" in tickers
    assert "NORTEGRAN" in tickers

    # Confirma presença da família Ponce Pinochet
    directors = {d["nome"] for d in profile["interlocking_directors"]}
    assert any("PONCE" in d for d in directors)


def test_map_group_angelini(db_conn):
    profile = build_conglomerate_profile("angelini", conn=db_conn)
    assert "Angelini" in profile["grupo_nome"]
    assert "COPEC" in profile["tickers"]
    assert "ANTARCHILE" in profile["tickers"]
    # Copec controlada por AntarChile
    links = profile["ownership_links"]
    assert any(lk["from"] == "ANTARCHILE" and lk["to"] == "COPEC" for lk in links)


def test_detect_all_clusters(db_conn):
    clusters = detect_all_clusters(db_conn)
    assert len(clusters) >= 5
    # Encontra cluster com Luksic ou Pampa
    cluster_strings = [" ".join(c) for c in clusters]
    assert any("QUINENCO" in cs for cs in cluster_strings)
    assert any("CALICHERA" in cs for cs in cluster_strings)


def test_mcp_mapear_grupo_economico():
    res = cmf_mcp.mapear_grupo_economico(grupo="luksic")
    assert "GRUPO LUKSIC" in res
    assert "PIRÂMIDE DE CONTROLE" in res
    assert "GOVERNANÇA CRUZADA" in res


def test_cli_execution_json():
    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts" / "analysis" / "map_holdings.py"),
        "--grupo",
        "matte",
        "--json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert "Matte" in data["grupo_nome"]
    assert "CMPC" in data["tickers"]
    assert "COLBUN" in data["tickers"]
    assert len(data["interlocking_directors"]) >= 2
