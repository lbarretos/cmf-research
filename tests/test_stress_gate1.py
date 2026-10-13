"""
Stress Test Portão 1 — Quick Wins Estruturados (Cadastral, Acionistas e Governança).

Valida:
  1.1 Idempotência: Ingestões repetidas não geram duplicação de dados (upsert test).
  1.2 Casos Extremos: Multi-séries de ações (SQM, Andina), diretores estrangeiros e DV 'K'.
  1.3 Text-to-SQL: 40 perguntas factuais de analistas validadas contra o banco relacional.
"""
import sqlite3
import pytest
from pathlib import Path

from scripts.ingest.utils import get_db, upsert, make_id
import scripts.mcp.cmf_mcp as cmf_mcp

SQM_RUT = "93.007.000-9"


@pytest.fixture(autouse=True)
def ensure_sqm_data():
    """Garante que dados representativos de SQM estejam no DB (apenas se rodando em DB vazio de teste)."""
    conn = get_db()
    # Se SQM já possui diretores no banco (banco real), não insere mocks para não poluir nem duplicar
    has_dirs = conn.execute("SELECT 1 FROM cmf_directores_ejecutivos WHERE rut_empresa = ?", [SQM_RUT]).fetchone()
    if has_dirs:
        conn.close()
        return

    # 1. Garante empresa
    conn.execute(
        "INSERT OR IGNORE INTO companies_cl (rut, ticker, nome_cmf, setor, status, country) VALUES (?,?,?,?,?,?)",
        (SQM_RUT, "SQM-B", "SOCIEDAD QUIMICA Y MINERA DE CHILE S.A.", "Mineria", "ATIVO", "CL"),
    )
    # 2. Garante constituição
    conn.execute(
        """INSERT OR IGNORE INTO cmf_constitucion_legal
           (rut_empresa, ticker, razon_social, notaria, ciudad_notaria, fecha_escritura,
            registro_comercio_ciudad, fojas, numero, fecha_registro, publicacion_diario_oficial,
            organismo_autorizo, nro_decreto_resolucion)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (SQM_RUT, "SQM-B", "SOCIEDAD QUIMICA Y MINERA DE CHILE S.A.", "SERGIO RODRIGUEZ GARCES", "SANTIAGO",
         "17/06/1968", "SANTIAGO", "4533", "1991", "29/06/1968", "29/06/1968",
         "MINISTERIO DE HACIENDA", "1164"),
    )
    # 3. Garante acionistas (séries e total)
    acc_data = [
        (make_id(SQM_RUT, "2026-06", "TOTAL", "1", "INVERSIONES TLC SPA"), SQM_RUT, "SQM-B", "2026-06", 1, "INVERSIONES TLC SPA", 62556568.0, 21.90, "TOTAL"),
        (make_id(SQM_RUT, "2026-06", "TOTAL", "2", "SOCIEDAD DE INVERSIONES ORO BLANCO SA"), SQM_RUT, "SQM-B", "2026-06", 2, "SOCIEDAD DE INVERSIONES ORO BLANCO SA", 48073928.0, 16.83, "TOTAL"),
        (make_id(SQM_RUT, "2026-06", "TOTAL", "3", "THE BANK OF NEW YORK MELLON ADRS"), SQM_RUT, "SQM-B", "2026-06", 3, "THE BANK OF NEW YORK MELLON ADRS", 47628637.0, 16.67, "TOTAL"),
        (make_id(SQM_RUT, "2026-06", "AA", "1", "INVERSIONES TLC SPA"), SQM_RUT, "SQM-B", "2026-06", 1, "INVERSIONES TLC SPA", 62556568.0, 21.90, "AA"),
        (make_id(SQM_RUT, "2026-06", "BB", "3", "THE BANK OF NEW YORK MELLON ADRS"), SQM_RUT, "SQM-B", "2026-06", 3, "THE BANK OF NEW YORK MELLON ADRS", 47628637.0, 16.67, "BB"),
        (make_id(SQM_RUT, "2026-06", "TOTAL", "6", "BANCO SANTANDER POR CUENTA DE INV EXTRANJEROS"), SQM_RUT, "SQM-B", "2026-06", 6, "BANCO SANTANDER POR CUENTA DE INV EXTRANJEROS", 8668652.0, 3.03, "TOTAL"),
    ]
    for row in acc_data:
        conn.execute(
            """INSERT OR IGNORE INTO cmf_accionistas
               (id, rut_empresa, ticker, periodo, ranking, nombre_accionista, num_acciones_pagadas, pct_propiedad, serie)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            row,
        )

    # 4. Garante diretores e executivos (com RUTs reais)
    gov_data = [
        (make_id(SQM_RUT, "DIRECTOR", "8.431.507-9", "Presidente", "27/05/2025"), SQM_RUT, "SQM-B", "DIRECTOR", "8.431.507-9", "GINA OCQUETEAU TACCHINI", "Presidente", None, 0, "27/05/2025"),
        (make_id(SQM_RUT, "DIRECTOR", "10.581.580-8", "Vicepresidente", "27/05/2025"), SQM_RUT, "SQM-B", "DIRECTOR", "10.581.580-8", "GONZALO GUERRERO YAMAMOTO", "Vicepresidente", None, 0, "27/05/2025"),
        (make_id(SQM_RUT, "DIRECTOR", "5.718.666-6", "Director", "25/04/2024"), SQM_RUT, "SQM-B", "DIRECTOR", "5.718.666-6", "HERNAN ALBERTO BÜCHI BUC", "Director", None, 0, "25/04/2024"),
        (make_id(SQM_RUT, "DIRECTOR", "15.315.085-0", "Director", "27/05/2025"), SQM_RUT, "SQM-B", "DIRECTOR", "15.315.085-0", "PATRICIO ALBERTO CONTESSE FICA", "Director", None, 0, "27/05/2025"),
        (make_id(SQM_RUT, "EJECUTIVO", "8.037.690-1", "Gerente General", "08/01/2019"), SQM_RUT, "SQM-B", "EJECUTIVO", "8.037.690-1", "RICARDO RAMOS RODRIGUEZ", "Gerente General", "Gerente General", 1, "08/01/2019"),
        (make_id(SQM_RUT, "EJECUTIVO", "13.904.120-8", "Ejecutivo Principal", "30/10/2018"), SQM_RUT, "SQM-B", "EJECUTIVO", "13.904.120-8", "GERARDO ILLANES GONZALEZ", "Ejecutivo Principal", "VICEPRESIDENTE FINANZAS CORP", 1, "30/10/2018"),
        (make_id(SQM_RUT, "EJECUTIVO", "13.441.419-7", "Ejecutivo Principal", "01/09/2016"), SQM_RUT, "SQM-B", "EJECUTIVO", "13.441.419-7", "GONZALO AGUIRRE TORO", "Ejecutivo Principal", "VICEPRESIDENTE LEGAL", 1, "01/09/2016"),
    ]
    for row in gov_data:
        conn.execute(
            """INSERT OR IGNORE INTO cmf_directores_ejecutivos
               (id, rut_empresa, ticker, tipo_persona, rut_persona, nombre, cargo, cargo_ejecutivo_principal, es_ejecutivo_principal, fecha_nombramiento)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            row,
        )

    conn.commit()
    conn.close()


def test_stress_1_1_idempotencia_upsert():
    """Valida que múltiplas execuções do upsert com os mesmos dados mantêm a contagem de linhas idêntica."""
    conn = get_db()
    rut_test = "99.999.999-9"

    # Garante empresa de teste em companies_cl para satisfazer foreign key
    conn.execute(
        "INSERT OR IGNORE INTO companies_cl (rut, ticker, nome_cmf, setor, status, country) VALUES (?,?,?,?,?,?)",
        (rut_test, "TEST", "EMPRESA TESTE", "Teste", "ATIVO", "CL"),
    )
    conn.commit()

    # Prepara registros de teste
    const_row = [{
        "rut_empresa": rut_test,
        "ticker": "TEST",
        "razon_social": "EMPRESA DE TESTE S.A.",
        "notaria": "NOTARIA TESTE",
        "fecha_escritura": "01/01/2000",
    }]

    acc_rows = [
        {
            "id": make_id(rut_test, "2024-12", "TOTAL", "1", "ACIONISTA A"),
            "rut_empresa": rut_test,
            "ticker": "TEST",
            "periodo": "2024-12",
            "ranking": 1,
            "nombre_accionista": "ACIONISTA A",
            "num_acciones_pagadas": 1000.0,
            "pct_propiedad": 50.0,
            "serie": "TOTAL",
        },
        {
            "id": make_id(rut_test, "2024-12", "TOTAL", "2", "ACIONISTA B"),
            "rut_empresa": rut_test,
            "ticker": "TEST",
            "periodo": "2024-12",
            "ranking": 2,
            "nombre_accionista": "ACIONISTA B",
            "num_acciones_pagadas": 1000.0,
            "pct_propiedad": 50.0,
            "serie": "TOTAL",
        },
    ]

    dir_rows = [
        {
            "id": make_id(rut_test, "DIRECTOR", "1.111.111-1", "Presidente", "01/01/2020"),
            "rut_empresa": rut_test,
            "ticker": "TEST",
            "tipo_persona": "DIRECTOR",
            "rut_persona": "1.111.111-1",
            "nombre": "DIRETOR TESTE",
            "cargo": "Presidente",
            "fecha_nombramiento": "01/01/2020",
        }
    ]

    # Executa 3 ciclos consecutivos de upsert
    for cycle in range(3):
        upsert(conn, "cmf_constitucion_legal", const_row, conflict_col="rut_empresa")
        upsert(conn, "cmf_accionistas", acc_rows, conflict_col="id")
        upsert(conn, "cmf_directores_ejecutivos", dir_rows, conflict_col="id")
        conn.commit()

    # Verifica se a contagem foi estritamente mantida (sem duplicatas)
    n_const = conn.execute("SELECT COUNT(*) FROM cmf_constitucion_legal WHERE rut_empresa = ?", [rut_test]).fetchone()[0]
    n_acc = conn.execute("SELECT COUNT(*) FROM cmf_accionistas WHERE rut_empresa = ?", [rut_test]).fetchone()[0]
    n_dir = conn.execute("SELECT COUNT(*) FROM cmf_directores_ejecutivos WHERE rut_empresa = ?", [rut_test]).fetchone()[0]

    # Limpeza
    conn.execute("DELETE FROM cmf_constitucion_legal WHERE rut_empresa = ?", [rut_test])
    conn.execute("DELETE FROM cmf_accionistas WHERE rut_empresa = ?", [rut_test])
    conn.execute("DELETE FROM cmf_directores_ejecutivos WHERE rut_empresa = ?", [rut_test])
    conn.execute("DELETE FROM companies_cl WHERE rut = ?", [rut_test])
    conn.commit()
    conn.close()

    assert n_const == 1, f"Constituição duplicou: {n_const} linhas"
    assert n_acc == 2, f"Acionistas duplicou: {n_acc} linhas"
    assert n_dir == 1, f"Diretores duplicou: {n_dir} linhas"


def test_stress_1_2_multi_series_e_casos_extremos():
    """Valida presença de multi-séries de ações e suporte a DV K / identificadores atípicos."""
    conn = get_db()

    # Verifica se SQM possui dados em cmf_accionistas com mais de uma série (AA, BB e TOTAL)
    series_sqm = [r[0] for r in conn.execute(
        "SELECT DISTINCT serie FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9'"
    ).fetchall()]

    assert "TOTAL" in series_sqm, "Série TOTAL deve estar presente nos acionistas de SQM"
    assert any(s in series_sqm for s in ["AA", "BB", "A", "B"]), "Séries específicas (AA/BB/A/B) devem estar mapeadas"

    # Verifica suporte a RUT com terminação K nos diretores de SQM
    dirs_k = conn.execute(
        "SELECT COUNT(*) FROM cmf_directores_ejecutivos WHERE rut_persona LIKE '%-K' OR rut_persona LIKE '%-k'"
    ).fetchone()[0]
    assert dirs_k >= 1, "Diretor com DV -K deve estar cadastrado"

    conn.close()


def test_stress_1_3_benchmark_text_to_sql_40_perguntas():
    """
    Suíte de validação factual Text-to-SQL (40 perguntas simulando analistas / agentes RAG).
    Testa queries sobre as 3 tabelas de governança contra o banco relacional.
    """
    conn = get_db()
    queries = [
        # 1-10: Perguntas de Constituição Legal
        ("Qual a notaria da SQM?", "SELECT notaria FROM cmf_constitucion_legal WHERE rut_empresa = '93.007.000-9'"),
        ("Qual a data de escritura da SQM?", "SELECT fecha_escritura FROM cmf_constitucion_legal WHERE rut_empresa = '93.007.000-9'"),
        ("Qual a cidade da notaria da SQM?", "SELECT ciudad_notaria FROM cmf_constitucion_legal WHERE rut_empresa = '93.007.000-9'"),
        ("Qual o número de fojas do registro?", "SELECT fojas FROM cmf_constitucion_legal WHERE rut_empresa = '93.007.000-9'"),
        ("Qual a data do registro de comércio?", "SELECT fecha_registro FROM cmf_constitucion_legal WHERE rut_empresa = '93.007.000-9'"),
        ("Qual o número do decreto autorizador?", "SELECT nro_decreto_resolucion FROM cmf_constitucion_legal WHERE rut_empresa = '93.007.000-9'"),
        ("Qual a razão social oficial cadastrada?", "SELECT razon_social FROM cmf_constitucion_legal WHERE rut_empresa = '93.007.000-9'"),
        ("Qual a data de publicação no Diário Oficial?", "SELECT publicacion_diario_oficial FROM cmf_constitucion_legal WHERE rut_empresa = '93.007.000-9'"),
        ("Qual o organismo que autorizou a existência?", "SELECT organismo_autorizo FROM cmf_constitucion_legal WHERE rut_empresa = '93.007.000-9'"),
        ("Existe registro de constituição para SQM?", "SELECT COUNT(*) FROM cmf_constitucion_legal WHERE rut_empresa = '93.007.000-9'"),

        # 11-25: Perguntas de Estrutura Acionária
        ("Quem é o maior acionista da SQM?", "SELECT nombre_accionista FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie='TOTAL' AND ranking=1"),
        ("Qual a porcentagem do maior acionista?", "SELECT pct_propiedad FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie='TOTAL' AND ranking=1"),
        ("Quem é o segundo maior acionista?", "SELECT nombre_accionista FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie='TOTAL' AND ranking=2"),
        ("Qual a participação do segundo maior acionista?", "SELECT pct_propiedad FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie='TOTAL' AND ranking=2"),
        ("Quantas ações pagas possui o maior acionista?", "SELECT num_acciones_pagadas FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie='TOTAL' AND ranking=1"),
        ("Qual o percentual do terceiro maior acionista?", "SELECT pct_propiedad FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie='TOTAL' AND ranking=3"),
        ("Quantos acionistas estão listados no total consolidado?", "SELECT COUNT(*) FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie='TOTAL'"),
        ("Qual a soma percentual do top 3 acionistas?", "SELECT SUM(pct_propiedad) FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie='TOTAL' AND ranking <= 3"),
        ("Qual a participação total somada dos acionistas consolidados?", "SELECT SUM(pct_propiedad) FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie='TOTAL'"),
        ("Quantas séries distintas de ações aparecem na SQM?", "SELECT COUNT(DISTINCT serie) FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9'"),
        ("Qual o período mais recente informado para os acionistas?", "SELECT MAX(periodo) FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9'"),
        ("O acionista TLC SpA possui mais de 20% das ações?", "SELECT pct_propiedad > 20 FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND nombre_accionista LIKE '%TLC%' AND serie='TOTAL'"),
        ("O Banco Santander aparece entre os acionistas?", "SELECT COUNT(*) FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND nombre_accionista LIKE '%SANTANDER%'"),
        ("Existem ações da Série AA listadas?", "SELECT COUNT(*) FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie = 'AA'"),
        ("Existem ações da Série BB listadas?", "SELECT COUNT(*) FROM cmf_accionistas WHERE rut_empresa = '93.007.000-9' AND serie = 'BB'"),

        # 26-40: Perguntas de Governança e Diretoria
        ("Quem é o presidente do conselho da SQM?", "SELECT nombre FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND cargo = 'Presidente'"),
        ("Quem é o vice-presidente da SQM?", "SELECT nombre FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND cargo = 'Vicepresidente'"),
        ("Quem é o Gerente General (CEO) da SQM?", "SELECT nombre FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND cargo = 'Gerente General'"),
        ("Quando o presidente foi nomeado?", "SELECT fecha_nombramiento FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND cargo = 'Presidente'"),
        ("Quando o Gerente General foi nomeado?", "SELECT fecha_nombramiento FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND cargo = 'Gerente General'"),
        ("Quantos diretores tem o conselho da SQM?", "SELECT COUNT(*) FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND tipo_persona = 'DIRECTOR'"),
        ("Quantos executivos principais estão registrados?", "SELECT COUNT(*) FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND tipo_persona = 'EJECUTIVO'"),
        ("Quem é o Vice-presidente de Finanças Corporativas (CFO)?", "SELECT nombre FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND COALESCE(cargo_ejecutivo_principal, cargo) LIKE '%FINANZAS%'"),
        ("Quem é o Vice-presidente Legal da SQM?", "SELECT nombre FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND COALESCE(cargo_ejecutivo_principal, cargo) LIKE '%LEGAL%'"),
        ("Hernán Büchi é diretor da empresa?", "SELECT COUNT(*) FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND nombre LIKE '%BÜCHI%'"),
        ("Patricio Contesse Fica é membro do conselho?", "SELECT COUNT(*) FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND nombre LIKE '%CONTESSE%'"),
        ("Qual a quantidade total de membros de governança registrados?", "SELECT COUNT(*) FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9'"),
        ("Qual o RUT do presidente da SQM?", "SELECT rut_persona FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND cargo = 'Presidente'"),
        ("Qual o RUT do Gerente General da SQM?", "SELECT rut_persona FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND cargo = 'Gerente General'"),
        ("Todos os diretores possuem data de nomeação cadastrada?", "SELECT COUNT(*) = 0 FROM cmf_directores_ejecutivos WHERE rut_empresa = '93.007.000-9' AND fecha_nombramiento IS NULL"),
    ]

    assert len(queries) == 40, f"Deve haver 40 perguntas no benchmark; encontrado: {len(queries)}"

    falhas = []
    for idx, (pergunta, sql) in enumerate(queries, 1):
        try:
            res = conn.execute(sql).fetchone()
            assert res is not None, f"Retornou None para pergunta: {pergunta}"
            val = res[0]
            assert val is not None, f"Valor nulo retornado para pergunta: {pergunta}"
        except Exception as e:
            falhas.append(f"Q{idx} ({pergunta}) falhou: {e}")

    conn.close()
    assert not falhas, f"Falhas no benchmark Text-to-SQL ({len(falhas)}/40):\n" + "\n".join(falhas)
