"""
Testes para todas as ferramentas MCP contra um SQLite in-memory isolado.

A estratégia:
  1. Antes de importar cmf_mcp, cria um arquivo temporário com o schema completo
     e define SQLITE_PATH — evita o sys.exit() na inicialização do módulo.
  2. Cada teste injeta um SQLite in-memory com dados de fixture via monkeypatch
     em cmf_mcp._sql, sem tocar no banco real.
"""
import atexit
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest

PROJ = Path(__file__).resolve().parent.parent

# ── Bootstrap: cria DB temporário antes de importar cmf_mcp ─────────────────
_tmpdir = tempfile.mkdtemp(prefix="cmf_mcp_test_")
_TEST_DB = os.path.join(_tmpdir, "bootstrap.db")


def _bootstrap():
    conn = sqlite3.connect(_TEST_DB)
    for f in sorted((PROJ / "migrations" / "sqlite").glob("*.sql")):
        try:
            conn.executescript(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    conn.close()


_bootstrap()
os.environ["SQLITE_PATH"] = _TEST_DB
atexit.register(lambda: __import__("shutil").rmtree(_tmpdir, ignore_errors=True))

sys.path.insert(0, str(PROJ / "scripts" / "mcp"))
sys.path.insert(0, str(PROJ / "scripts" / "ingest"))
import cmf_mcp  # noqa: E402 — importado após setar SQLITE_PATH


# ── Fixtures ─────────────────────────────────────────────────────────────────

FIXTURE_RUT = "89.862.200-2"
FIXTURE_RUT2 = "93.007.000-9"


def _make_conn() -> sqlite3.Connection:
    """In-memory DB com schema completo + dados de fixture."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    for f in sorted((PROJ / "migrations" / "sqlite").glob("*.sql")):
        try:
            conn.executescript(f.read_text(encoding="utf-8"))
        except Exception:
            pass

    conn.execute(
        "INSERT OR IGNORE INTO companies_cl (ticker,rut,nome_cmf,setor,status) VALUES (?,?,?,?,?)",
        ("LATAM", FIXTURE_RUT, "LATAM AIRLINES GROUP S.A.", "Transporte Aereo", "ATIVO"),
    )
    conn.execute(
        "INSERT OR IGNORE INTO companies_cl (ticker,rut,nome_cmf,setor,status) VALUES (?,?,?,?,?)",
        ("SQM-B", FIXTURE_RUT2, "SOCIEDAD QUIMICA Y MINERA S.A.", "Mineracao", "ATIVO"),
    )
    conn.execute(
        """INSERT OR IGNORE INTO cmf_docs
           (id,rut_empresa,ticker,fecha,tipo,descripcion,link_download,texto_extraido,categoria)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        ("doc001", FIXTURE_RUT, "LATAM", "2024-03-01", "Hecho Esencial",
         "Reparto de utilidades (pago de dividendos)", "https://example.com/doc001.pdf",
         "La compañía acordó repartir dividendos por CLP 5.000 millones.", "dividendo"),
    )
    conn.execute(
        """INSERT OR IGNORE INTO cmf_docs
           (id,rut_empresa,ticker,fecha,tipo,descripcion,link_download,texto_extraido,categoria)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        ("doc002", FIXTURE_RUT, "LATAM", "2023-06-15", "Hecho Esencial",
         "Cambio en la propiedad accionaria", "https://example.com/doc002.pdf",
         "Se informa cambio en la propiedad de acciones.", "accionario"),
    )
    conn.execute(
        """INSERT OR IGNORE INTO cmf_financials
           (id,rut_empresa,ticker,periodo,tipo,moeda,receita,lucro_liq,total_ativo,caixa,divida_liq)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        ("fin001", FIXTURE_RUT, "LATAM", "2024-Q4", "consolidado", "USD",
         5_000_000, 200_000, 15_000_000, 800_000, 3_000_000),
    )
    conn.execute(
        """INSERT OR IGNORE INTO cmf_sanciones
           (id,entidade_sancionada,rut_empresa_watchlist,fecha_sancion,tipo_sancion,descripcion)
           VALUES (?,?,?,?,?,?)""",
        ("san001", "LATAM AIRLINES GROUP S.A.", FIXTURE_RUT, "2023-06-15",
         "Multa", "Infracción normativa art. 10"),
    )
    conn.execute(
        """INSERT OR IGNORE INTO cmf_art20
           (id,rut_empresa,ticker,tipo_persona,rut_sujeto,nome_sujeto,relacion,
            fecha_transacao,tipo_transacao,tipo_valor,nemotecnico,num_acciones,monto_transacao,en_bolsa,
            categoria)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("art001", FIXTURE_RUT, "LATAM", "persona_natural",
         "12.345.678-9", "Juan Pérez", "D", "2024-02-15", "A", "Acciones",
         "LATAM", 10_000, 50_000_000, 1, "compra_diretoria"),
    )
    conn.execute(
        """INSERT OR IGNORE INTO cmf_demonstrativos
           (id,rut_empresa,ticker,periodo,tipo,moeda,conta,valor)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("dem001", FIXTURE_RUT, "LATAM", "2024-Q4", "consolidado", "USD",
         "ingresos de actividades ordinarias", 5_000_000),
    )
    conn.commit()
    return conn


@pytest.fixture
def db_conn():
    conn = _make_conn()
    yield conn
    conn.close()


@pytest.fixture(autouse=True)
def patch_mcp(db_conn, monkeypatch):
    """Redireciona todas as chamadas de BD do MCP para o banco in-memory de testes."""
    def fake_sql(query, params=None):
        cur = db_conn.execute(query, params or [])
        return [dict(r) for r in cur.fetchall()]

    monkeypatch.setattr(cmf_mcp, "_sql", fake_sql)
    monkeypatch.setattr(cmf_mcp, "_fts5_available", lambda: False)


# ── Testes ───────────────────────────────────────────────────────────────────

class TestListarEmpresas:
    def test_retorna_tabela(self):
        result = cmf_mcp.listar_empresas()
        assert "LATAM" in result
        assert FIXTURE_RUT in result

    def test_sem_empresas(self, monkeypatch):
        monkeypatch.setattr(cmf_mcp, "_sql", lambda q, p=None: [])
        assert cmf_mcp.listar_empresas() == "Nenhuma empresa encontrada."


class TestBuscarDocumentos:
    def test_retorna_resultados(self):
        result = cmf_mcp.buscar_documentos(FIXTURE_RUT)
        assert "dividendos" in result.lower()
        assert "doc001" in result

    def test_filtro_categoria(self):
        result = cmf_mcp.buscar_documentos(FIXTURE_RUT, categoria="accionario")
        assert "doc002" in result
        assert "doc001" not in result

    def test_rut_sem_docs(self):
        result = cmf_mcp.buscar_documentos("00.000.000-0")
        assert "Nenhum documento" in result

    def test_filtro_tipo(self):
        result = cmf_mcp.buscar_documentos(FIXTURE_RUT, tipo="Hecho Esencial")
        assert "doc001" in result


class TestLerDocumento:
    def test_retorna_texto(self):
        result = cmf_mcp.ler_documento("doc001")
        assert "dividendos" in result.lower()
        assert "2024-03-01" in result

    def test_nao_encontrado(self):
        result = cmf_mcp.ler_documento("nao_existe")
        assert "não encontrado" in result

    def test_sem_texto_extraido(self, monkeypatch):
        monkeypatch.setattr(cmf_mcp, "_sql", lambda q, p=None: [
            {"fecha": "2024-01-01", "tipo": "Hecho Esencial",
             "descripcion": "Teste", "texto_extraido": None,
             "link_download": "https://example.com/x.pdf"}
        ])
        result = cmf_mcp.ler_documento("qualquer")
        assert "ainda não tem texto" in result


class TestBuscarTexto:
    def test_fallback_like(self):
        result = cmf_mcp.buscar_texto("dividendos", FIXTURE_RUT)
        assert "doc001" in result
        assert "[LIKE]" in result

    def test_sem_resultado(self):
        result = cmf_mcp.buscar_texto("xyzinexistente", FIXTURE_RUT)
        assert "Nenhum documento" in result

    def test_fts5_ativo(self, monkeypatch):
        monkeypatch.setattr(cmf_mcp, "_fts5_available", lambda: True)
        called_with = []

        def spy_sql(q, p=None):
            called_with.append(q)
            return []

        monkeypatch.setattr(cmf_mcp, "_sql", spy_sql)
        cmf_mcp.buscar_texto("dividendos", FIXTURE_RUT)
        assert any("MATCH" in q for q in called_with)

    def test_cross_empresa_sem_rut(self):
        # Busca sem RUT deve encontrar doc001 (de LATAM) pelo texto
        result = cmf_mcp.buscar_texto("dividendos")
        assert "doc001" in result
        assert "todas as empresas" in result

    def test_cross_empresa_sem_resultado(self):
        result = cmf_mcp.buscar_texto("xyzinexistente")
        assert "todas as empresas" in result


class TestBuscarSancoes:
    def test_com_rut(self):
        result = cmf_mcp.buscar_sancoes(FIXTURE_RUT)
        assert "Multa" in result

    def test_sem_rut(self):
        result = cmf_mcp.buscar_sancoes()
        assert isinstance(result, str)

    def test_rut_sem_sancoes(self):
        result = cmf_mcp.buscar_sancoes("00.000.000-0")
        assert "Nenhuma sanção" in result


class TestBuscarTransacoes:
    def test_retorna_compra(self):
        result = cmf_mcp.buscar_transacoes(FIXTURE_RUT)
        assert "Juan Pérez" in result
        assert "COMPRA" in result

    def test_filtro_tipo_venda(self):
        result = cmf_mcp.buscar_transacoes(FIXTURE_RUT, tipo="E")
        assert "Nenhuma transação" in result

    def test_rut_sem_transacoes(self):
        result = cmf_mcp.buscar_transacoes("00.000.000-0")
        assert "Nenhuma transação" in result


class TestBuscarMovimentacoesAcionarias:
    def test_retorna_combinado(self):
        result = cmf_mcp.buscar_movimentacoes_acionarias(FIXTURE_RUT)
        # Art.20 inclui a transação de fixture; HE pode incluir doc002 (accionario)
        assert isinstance(result, str)

    def test_sem_resultado(self):
        result = cmf_mcp.buscar_movimentacoes_acionarias("00.000.000-0")
        assert "Nenhuma movimentação" in result


class TestBuscarFinanceiros:
    def test_retorna_dados(self):
        result = cmf_mcp.buscar_financeiros(FIXTURE_RUT)
        assert "2024-Q4" in result
        assert "USD" in result

    def test_filtro_periodo_existente(self):
        result = cmf_mcp.buscar_financeiros(FIXTURE_RUT, "2024-Q4")
        assert "5,000,000" in result

    def test_filtro_periodo_inexistente(self):
        result = cmf_mcp.buscar_financeiros(FIXTURE_RUT, "1900-Q1")
        assert "Nenhum dado" in result

    def test_rut_sem_dados(self):
        result = cmf_mcp.buscar_financeiros("00.000.000-0")
        assert "Nenhum dado" in result


class TestListTables:
    def test_lista_tabelas_principais(self):
        result = cmf_mcp.list_tables()
        assert "companies_cl" in result
        assert "cmf_docs" in result
        assert "cmf_financials" in result

    def test_mostra_contagem(self):
        result = cmf_mcp.list_tables()
        assert "linhas" in result

    def test_sem_tabelas(self, monkeypatch):
        monkeypatch.setattr(cmf_mcp, "_sql", lambda q, p=None: [])
        assert cmf_mcp.list_tables() == "Nenhuma tabela encontrada."


class TestDescribeTable:
    def test_tabela_conhecida(self):
        result = cmf_mcp.describe_table("companies_cl")
        assert "ticker" in result
        assert "rut" in result

    def test_tabela_inexistente(self):
        result = cmf_mcp.describe_table("tabela_que_nao_existe")
        assert "não encontrada" in result

    def test_exibe_indices(self):
        result = cmf_mcp.describe_table("cmf_docs")
        assert "Índices" in result


class TestQuery:
    def test_select_valido(self):
        result = cmf_mcp.query("SELECT ticker FROM companies_cl")
        assert "LATAM" in result

    def test_bloqueia_insert(self):
        result = cmf_mcp.query("INSERT INTO companies_cl VALUES (1,2,3,4,5)")
        assert "Erro" in result

    def test_bloqueia_drop(self):
        result = cmf_mcp.query("DROP TABLE companies_cl")
        assert "Erro" in result

    def test_bloqueia_delete(self):
        result = cmf_mcp.query("DELETE FROM companies_cl")
        assert "Erro" in result

    def test_sem_resultados(self):
        result = cmf_mcp.query("SELECT * FROM companies_cl WHERE ticker='XXXXXXXXX'")
        assert "Nenhuma linha" in result

    def test_cte_permitida(self):
        result = cmf_mcp.query("WITH x AS (SELECT 1 AS n) SELECT n FROM x")
        assert isinstance(result, str)
        assert "Erro" not in result

    def test_cte_com_nome_contendo_delete_permitida(self):
        # Regressão: substring 'DELETE' em nome de CTE não deve bloquear query legítima
        result = cmf_mcp.query("WITH delete_stats AS (SELECT COUNT(*) AS n FROM companies_cl) SELECT n FROM delete_stats")
        assert "Erro" not in result

    def test_cte_com_nome_contendo_update_permitida(self):
        result = cmf_mcp.query("WITH update_log AS (SELECT 1 AS n) SELECT n FROM update_log")
        assert "Erro" not in result

    def test_limit_informado_no_resultado(self):
        result = cmf_mcp.query("SELECT ticker FROM companies_cl", limit=1)
        assert "(1 linhas)" in result


class TestBuscarSerieFinanceira:
    def test_campo_financials_direto(self):
        # 'receita' é campo de cmf_financials
        result = cmf_mcp.buscar_serie_financeira(FIXTURE_RUT, "receita")
        assert "2024-Q4" in result
        assert "5,000,000" in result

    def test_label_demonstrativos(self):
        # Rótulo IFRS exato em cmf_demonstrativos
        result = cmf_mcp.buscar_serie_financeira(
            FIXTURE_RUT, "ingresos de actividades ordinarias"
        )
        assert "2024-Q4" in result
        assert "5,000,000" in result

    def test_filtro_desde_ate(self):
        result = cmf_mcp.buscar_serie_financeira(
            FIXTURE_RUT, "receita", desde="2024-Q1", ate="2024-Q4"
        )
        assert "2024-Q4" in result

    def test_sem_dados(self):
        result = cmf_mcp.buscar_serie_financeira("00.000.000-0", "receita")
        assert "Nenhum dado" in result

    def test_conta_inexistente(self):
        result = cmf_mcp.buscar_serie_financeira(FIXTURE_RUT, "conta_que_nao_existe_xyz")
        assert "Nenhum dado" in result

    def test_label_demonstrativos_com_filtro_desde_ate(self):
        # Regression test: param order bug — conta_norm deve ser bound antes dos
        # params de período (desde/ate) no path cmf_demonstrativos.
        # Antes da correção, os params ficavam na ordem errada e a query retornava vazio.
        result = cmf_mcp.buscar_serie_financeira(
            FIXTURE_RUT,
            "ingresos de actividades ordinarias",
            desde="2024-Q1",
            ate="2024-Q4",
        )
        assert "2024-Q4" in result
        assert "5,000,000" in result


class TestBuscarTransacoesCategoria:
    def test_filtro_categoria_compra_diretoria(self):
        result = cmf_mcp.buscar_transacoes(FIXTURE_RUT, categoria="compra_diretoria")
        assert "Juan Pérez" in result
        assert "compra_diretoria" in result

    def test_filtro_categoria_sem_resultado(self):
        result = cmf_mcp.buscar_transacoes(FIXTURE_RUT, categoria="venda_majoritario")
        assert "Nenhuma transação" in result

    def test_categoria_exibida_na_listagem(self):
        # categoria deve aparecer na linha de saída do buscar_transacoes
        result = cmf_mcp.buscar_transacoes(FIXTURE_RUT)
        assert "compra_diretoria" in result
