"""
Stress Test Portão 3 — Filiais, Atas de Juntas e Auditoria Artigo 12 (Ley 18.045).

Valida:
  3.1 High Fan-Out: Processamento de holdings com dezenas de subsidiárias e relacionamentos societários complexos.
  3.2 Art. 12 Benchmark: Precisão de 100% na detecção de transações de bloco (>=10% e variações >=5%), incluindo caso Tianqi/SQM.
  3.3 Idempotência & MCP: Re-execução sem duplicação e estabilidade das ferramentas MCP.
"""
import sqlite3
import time
import pytest

from scripts.ingest.utils import get_db, make_id, upsert
from scripts.analysis.detect_art12 import detect_art12_changes
from scripts.mcp.cmf_mcp import buscar_filiais, buscar_actas, buscar_transacoes_art12


def test_stress_3_1_high_fan_out_holdings():
    """Stress Test 3.1: Holding com 50+ subsidiárias processada com alta volumetria e consultas rápidas."""
    conn = get_db()
    rut_holding = "91.705.000-7" # Quiñenco
    ticker_holding = "QUINENCO"
    periodo = "2024-12"

    conn.execute(
        "INSERT OR IGNORE INTO companies_cl (rut, ticker, nome_cmf, setor, status) VALUES (?,?,?,?,?)",
        (rut_holding, ticker_holding, "QUIÑENCO S.A.", "Holding", "ATIVO"),
    )
    conn.commit()

    # Cria lote sintético com 60 subsidiárias para testar stress de fan-out
    filiais_batch = [
        {
            "id": make_id(rut_holding, periodo, f"SUBSIDIARIA_STRESS_{i:03d}_S.A."),
            "rut_matriz": rut_holding,
            "ticker": ticker_holding,
            "periodo": periodo,
            "nombre_filial": f"SUBSIDIARIA STRESS {i:03d} S.A. (HOLDING CHILE)",
            "fecha_presentacion": "2025-03-27",
            "archivo_nome": f"fil_stress_{i:03d}.pdf",
            "link_download": f"https://www.cmfchile.cl/filial_{i:03d}.pdf",
            "tamanho_bytes": 1024 * (i + 1),
            "texto_extraido": f"Texto consolidado de teste para subsidiaria {i}",
        }
        for i in range(60)
    ]

    t0 = time.time()
    upsert(conn, "cmf_filiales_eeff", filiais_batch, conflict_col="id")
    conn.commit()
    t_insert = time.time() - t0
    assert t_insert < 2.0, f"Inserção de 60 subsidiárias demorou {t_insert:.3f}s (esperado < 2.0s)"

    # Consulta fan-out
    rows = conn.execute(
        "SELECT count(*) FROM cmf_filiales_eeff WHERE rut_matriz = ? AND nombre_filial LIKE 'SUBSIDIARIA STRESS%'",
        [rut_holding]
    ).fetchone()[0]
    assert rows == 60

    # Limpeza dos sintéticos
    conn.execute("DELETE FROM cmf_filiales_eeff WHERE rut_matriz = ? AND nombre_filial LIKE 'SUBSIDIARIA STRESS%'", [rut_holding])
    conn.commit()
    conn.close()


def test_stress_3_2_art12_benchmark_regras_regulatorias():
    """Stress Test 3.2: Benchmark de 100% de precisão nas regras de controle do Artigo 12 da Ley 18.045."""
    # Usa banco em memória isolado para teste unitário determinístico das regras
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE cmf_accionistas (
            id TEXT PRIMARY KEY,
            rut_empresa TEXT,
            ticker TEXT,
            periodo TEXT,
            ranking INTEGER,
            nombre_accionista TEXT,
            rut_accionista TEXT,
            pct_propiedad REAL,
            serie TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE cmf_docs (
            id TEXT PRIMARY KEY,
            rut_empresa TEXT,
            ticker TEXT,
            fecha TEXT,
            tipo TEXT,
            descripcion TEXT,
            categoria TEXT
        )
    """)

    test_rut = "93.007.000-9"
    test_ticker = "SQM-B"

    # Configura cenário temporal com 3 trimestres:
    # 2018-09 (T1): Nutrien detém 23.77%, Tianqi detém 0%
    # 2018-12 (T2): Tianqi adquire pacote da Nutrien -> Tianqi 23.77% (CRUZO_10_PCT), Nutrien 0% (CRUZO_10_PCT_BAIXA)
    # 2019-03 (T3):
    #   - Tianqi sobe para 29.00% (+5.23% -> VARIACAO_5_PCT)
    #   - Pampa Calichera oscila de 15.00% para 15.30% (+0.30% -> SEM EVENTO, ruído normal)
    #   - Fundo Menor oscila de 2.0% para 7.5% (+5.5% mas não atinge 10% -> SEM EVENTO ART 12)
    mock_data = [
        # T1: 2018-09
        ("t1_nutrien", test_rut, test_ticker, "2018-09", 1, "NUTRIEN INC", "59.100.000-1", 23.77, "TOTAL"),
        ("t1_pampa", test_rut, test_ticker, "2018-09", 2, "PAMPA CALICHERA", "91.500.000-2", 15.00, "TOTAL"),
        ("t1_menor", test_rut, test_ticker, "2018-09", 3, "FUNDO MENOR", "99.000.000-3", 2.00, "TOTAL"),

        # T2: 2018-12
        ("t2_tianqi", test_rut, test_ticker, "2018-12", 1, "TIANQI LITHIUM CORP (TLC)", "59.200.000-4", 23.77, "TOTAL"),
        ("t2_pampa", test_rut, test_ticker, "2018-12", 2, "PAMPA CALICHERA", "91.500.000-2", 15.00, "TOTAL"),
        ("t2_menor", test_rut, test_ticker, "2018-12", 3, "FUNDO MENOR", "99.000.000-3", 2.00, "TOTAL"),

        # T3: 2019-03
        ("t3_tianqi", test_rut, test_ticker, "2019-03", 1, "TIANQI LITHIUM CORP (TLC)", "59.200.000-4", 29.00, "TOTAL"),
        ("t3_pampa", test_rut, test_ticker, "2019-03", 2, "PAMPA CALICHERA", "91.500.000-2", 15.30, "TOTAL"),
        ("t3_menor", test_rut, test_ticker, "2019-03", 3, "FUNDO MENOR", "99.000.000-3", 7.50, "TOTAL"),
    ]
    conn.executemany("INSERT INTO cmf_accionistas VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", mock_data)
    conn.commit()

    # Executa detecção
    eventos = detect_art12_changes(conn, rut_empresa=test_rut)

    # 1. Valida entrada histórica da Tianqi
    tianqi_entry = [e for e in eventos if "TIANQI" in e["nombre_accionista"] and e["periodo_atual"] == "2018-12"]
    assert len(tianqi_entry) == 1
    assert tianqi_entry[0]["tipo_evento"] == "CRUZO_10_PCT"
    assert tianqi_entry[0]["pct_atual"] == 23.77

    # 2. Valida saída da Nutrien
    nutrien_exit = [e for e in eventos if "NUTRIEN" in e["nombre_accionista"] and e["periodo_atual"] == "2018-12"]
    assert len(nutrien_exit) == 1
    assert nutrien_exit[0]["tipo_evento"] == "CRUZO_10_PCT"
    assert nutrien_exit[0]["delta_pct"] == -23.77

    # 3. Valida variação em bloco de 5% da Tianqi em 2019-03 (de 23.77% para 29.00% = +5.23%)
    tianqi_variation = [e for e in eventos if "TIANQI" in e["nombre_accionista"] and e["periodo_atual"] == "2019-03"]
    assert len(tianqi_variation) == 1
    assert tianqi_variation[0]["tipo_evento"] == "VARIACAO_5_PCT"
    assert tianqi_variation[0]["delta_pct"] == 5.23

    # 4. Valida que ruído de 0.30% da Pampa Calichera NÃO gerou evento
    pampa_events_t3 = [e for e in eventos if "PAMPA" in e["nombre_accionista"] and e["periodo_atual"] == "2019-03"]
    assert len(pampa_events_t3) == 0

    # 5. Valida que Fundo Menor (que subiu 5.5% mas foi de 2% para 7.5%) NÃO gerou evento Art. 12
    menor_events = [e for e in eventos if "MENOR" in e["nombre_accionista"]]
    assert len(menor_events) == 0

    conn.close()


def test_stress_3_3_idempotencia_e_mcp_tools():
    """Stress Test 3.3: Idempotência de filiais e estabilidade das ferramentas MCP."""
    conn = get_db()
    rut = "91.705.000-7"
    periodo = "2024-12"

    conn.execute(
        "INSERT OR IGNORE INTO companies_cl (rut, ticker, nome_cmf, setor, status) VALUES (?,?,?,?,?)",
        (rut, "QUINENCO", "QUIÑENCO S.A.", "Holding", "ATIVO"),
    )
    conn.commit()

    filial_teste = [{
        "id": make_id(rut, periodo, "FILIAL_IDEMPOTENTE_TESTE"),
        "rut_matriz": rut,
        "ticker": "QUINENCO",
        "periodo": periodo,
        "nombre_filial": "FILIAL IDEMPOTENTE TESTE S.A.",
        "fecha_presentacion": "2025-03-27",
        "archivo_nome": "teste.pdf",
        "link_download": "http://cmf.cl/teste.pdf",
        "tamanho_bytes": 100,
        "texto_extraido": "Teste",
    }]

    # 3 upserts seguidos
    for _ in range(3):
        upsert(conn, "cmf_filiales_eeff", filial_teste, conflict_col="id")
        conn.commit()

    count = conn.execute(
        "SELECT count(*) FROM cmf_filiales_eeff WHERE id = ?",
        [filial_teste[0]["id"]]
    ).fetchone()[0]
    assert count == 1, "Idempotência falhou: filial duplicada"

    conn.execute("DELETE FROM cmf_filiales_eeff WHERE id = ?", [filial_teste[0]["id"]])
    conn.commit()
    conn.close()

    # Valida MCP tools não explodem com filtros vazios ou inexistentes
    res_filiais = buscar_filiais("EMPRESA_INEXISTENTE")
    assert "Nenhuma filial encontrada" in res_filiais

    res_actas = buscar_actas("EMPRESA_INEXISTENTE")
    assert "Nenhuma ata" in res_actas

    res_art12 = buscar_transacoes_art12("EMPRESA_INEXISTENTE")
    assert "Nenhum evento do Artigo 12" in res_art12
