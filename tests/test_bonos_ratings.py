"""
Testes automatizados do Módulo de Dívida Corporativa, Bonos & Ratings CMF (Sprint 6).
Valida isolamento hermético, migrations 022, scrapers de bonos/ratings, idempotência e ferramentas MCP.
"""
import sqlite3
import pytest
from bs4 import BeautifulSoup

from scripts.ingest.ingest_bonos import (
    _parse_fecha,
    fetch_bonos_prospectos,
    fetch_bonos_inscripciones,
    _RE_SERIE,
    _RE_LINEA,
)
from scripts.ingest.ingest_ratings import (
    _parse_certificate_text,
    fetch_ratings_empresa,
)
from scripts.ingest.utils import upsert, make_id
from scripts.mcp.cmf_mcp import (
    buscar_titulos_divida,
    buscar_rating_credito,
    _sql,
)


# ==============================================================================
# 1. Validação de Schema (Migration 022)
# ==============================================================================

def test_migration_022_tables_and_indexes_exist():
    """Verifica se as tabelas cmf_bonos_emisiones e cmf_ratings_credito e seus índices foram criados."""
    tables = [r["name"] for r in _sql("SELECT name FROM sqlite_master WHERE type='table'")]
    assert "cmf_bonos_emisiones" in tables
    assert "cmf_ratings_credito" in tables

    # Colunas de cmf_bonos_emisiones
    cols_bonos = {r["name"] for r in _sql("PRAGMA table_info(cmf_bonos_emisiones)")}
    expected_bonos = {
        "id", "rut_empresa", "ticker", "nro_inscripcion", "numero_cmf",
        "nemotecnico", "serie", "linea_bonos", "tipo_bono", "moneda",
        "monto_colocado", "tasa_caratula", "plazo", "fecha_emision",
        "fecha_vencimiento", "tipo_documento", "descripcion", "link_documento",
        "data_ingest",
    }
    assert expected_bonos.issubset(cols_bonos)

    # Colunas de cmf_ratings_credito
    cols_ratings = {r["name"] for r in _sql("PRAGMA table_info(cmf_ratings_credito)")}
    expected_ratings = {
        "id", "rut_empresa", "ticker", "agencia", "categoria", "tendencia",
        "fecha_clasificacion", "tipo_instrumento", "serie_o_instrumento",
        "nro_inscripcion", "fundamento", "link_documento", "data_ingest",
    }
    assert expected_ratings.issubset(cols_ratings)

    # Índices
    indexes = [r["name"] for r in _sql("SELECT name FROM sqlite_master WHERE type='index'")]
    assert "idx_bonos_rut_fecha" in indexes
    assert "idx_bonos_ticker" in indexes
    assert "idx_ratings_rut_fecha" in indexes
    assert "idx_ratings_agencia" in indexes


# ==============================================================================
# 2. Testes de Parsing e Regex de Bonos (pestania=42 e pestania=100)
# ==============================================================================

def test_parse_fecha():
    assert _parse_fecha("02/05/2022") == "2022-05-02"
    assert _parse_fecha("26/10/2022") == "2022-10-26"
    assert _parse_fecha("2024-12-31") == "2024-12-31"
    assert _parse_fecha("") is None


def test_regex_bonos_serie_and_linea():
    desc1 = "PROSPECTO REFERIDO A EMISIÓN DE BONOS SERIE AE EMITIDOS CON CARGO A LA LÍNEA N°857"
    m_serie = _RE_SERIE.search(desc1)
    m_linea = _RE_LINEA.search(desc1)
    assert m_serie and m_serie.group(1).strip() == "AE"
    assert m_linea and m_linea.group(1).strip() == "857"

    desc2 = "PROSPECTO EMISIÓN BONOS SERIES Q, R, S, T Y R CON CARGO A LÍNEA 846"
    m_serie2 = _RE_SERIE.search(desc2)
    m_linea2 = _RE_LINEA.search(desc2)
    assert m_serie2 and "Q" in m_serie2.group(1)
    assert m_linea2 and m_linea2.group(1).strip() == "846"


def test_fetch_bonos_prospectos_mock(monkeypatch):
    """Valida extração estruturada de pestania=42 a partir de HTML simulado."""
    html = """
    <table>
        <tr>
            <th>Fecha</th><th>Número</th><th>Sociedad</th><th>Entidad</th><th>Descripción</th>
        </tr>
        <tr>
            <td>02/05/2022</td>
            <td>2022050170587</td>
            <td>FALABELLA S.A.</td>
            <td>FALABELLA S.A.</td>
            <td><a href="/sitio/serdoc/prospecto_ae.pdf">PROSPECTO REFERIDO A EMISIÓN DE BONOS SERIE AE EMITIDOS CON CARGO A LA LÍNEA N°857</a></td>
        </tr>
    </table>
    """
    class MockResp:
        status_code = 200
        text = html

    monkeypatch.setattr("scripts.ingest.ingest_bonos.http_get", lambda *a, **kw: MockResp())

    bonos = fetch_bonos_prospectos("90.749.000-9", {}, ticker="FALABELLA")
    assert len(bonos) == 1
    b = bonos[0]
    assert b["rut_empresa"] == "90.749.000-9"
    assert b["ticker"] == "FALABELLA"
    assert b["serie"] == "AE"
    assert b["linea_bonos"] == "857"
    assert b["nemotecnico"] == "BFALA-AE"
    assert b["fecha_emision"] == "2022-05-02"
    assert "prospecto_ae.pdf" in b["link_documento"]


def test_fetch_bonos_inscripciones_mock(monkeypatch):
    """Valida extração hierárquica de inscrições e escrituras de pestania=100."""
    html = """
    <table>
        <tr><th>N° Inscripción</th><th>Fecha Inscripción</th><th>Tipo Documento</th><th>ARCHIVO</th></tr>
        <tr><td>- 1123</td><td></td><td></td><td></td></tr>
        <tr>
            <td></td>
            <td>26/10/2022</td>
            <td>Copia digitalizada de escritura pública de la emisión.</td>
            <td><a href="/sitio/serdoc/escritura_1123.pdf">Descargar</a></td>
        </tr>
        <tr>
            <td></td>
            <td>26/10/2022</td>
            <td>Copia digitalizada del o los certificados de clasificación de riesgo.</td>
            <td><a href="/sitio/serdoc/rating.pdf">Descargar</a></td>
        </tr>
    </table>
    """
    class MockResp:
        status_code = 200
        text = html

    monkeypatch.setattr("scripts.ingest.ingest_bonos.http_get", lambda *a, **kw: MockResp())

    bonos = fetch_bonos_inscripciones("90.749.000-9", {}, ticker="FALABELLA")
    # Deve ignorar o certificado de classificação (fica para ingest_ratings) e capturar a escritura
    assert len(bonos) == 1
    assert bonos[0]["nro_inscripcion"] == "1123"
    assert bonos[0]["tipo_documento"] == "ESCRITURA_PUBLICA"
    assert bonos[0]["fecha_emision"] == "2022-10-26"


# ==============================================================================
# 3. Testes de Parsing de Ratings e Certificados
# ==============================================================================

def test_parse_certificate_text():
    texto_fitch = """
    Santiago, 25 de octubre de 2022
    Cumplo con informar a Ud. que en acuerdo adoptado por Fitch Chile Clasificadora de Riesgo Ltda.,
    la línea de bonos por hasta UF 5.000.000 obtuvo la siguiente clasificación:
    Línea de Bonos Categoría ‘AA’(cl)
    Perspectiva Estable
    """
    agencia, cat, tend, fund = _parse_certificate_text(texto_fitch)
    assert agencia == "Fitch Ratings"
    assert "AA" in cat
    assert tend == "Estable"

    texto_feller = """
    Feller Rate Clasificadora de Riesgo
    Clasificación de Solvencia: Categoría AAA
    Tendencia Favorable
    """
    agencia2, cat2, tend2, fund2 = _parse_certificate_text(texto_feller)
    assert agencia2 == "Feller Rate"
    assert "AAA" in cat2
    assert tend2 == "Positiva"


def test_fetch_ratings_empresa_mock(monkeypatch):
    """Valida extração de certificados de classificação em pestania=100."""
    html = """
    <table>
        <tr><th>N° Inscripción</th><th>Fecha Inscripción</th><th>Tipo Documento</th><th>ARCHIVO</th></tr>
        <tr><td>- 1123</td><td></td><td></td><td></td></tr>
        <tr>
            <td></td>
            <td>26/10/2022</td>
            <td>Copia digitalizada del o los certificados de clasificación de riesgo.</td>
            <td><a href="/sitio/serdoc/cert_1123.pdf">Descargar</a></td>
        </tr>
    </table>
    """
    class MockResp:
        status_code = 200
        text = html

    monkeypatch.setattr("scripts.ingest.ingest_ratings.http_get", lambda *a, **kw: MockResp())
    monkeypatch.setattr(
        "scripts.ingest.ingest_ratings.extract_pdf_data",
        lambda link: ("Fitch Ratings", "AA(cl)", "Estable", "Fundamento resumido de prueba"),
    )

    ratings = fetch_ratings_empresa("90.749.000-9", {}, ticker="FALABELLA", parse_pdf=True)
    assert len(ratings) == 1
    r = ratings[0]
    assert r["agencia"] == "Fitch Ratings"
    assert r["categoria"] == "AA(cl)"
    assert r["tendencia"] == "Estable"
    assert r["nro_inscripcion"] == "1123"
    assert r["fecha_clasificacion"] == "2022-10-26"


# ==============================================================================
# 4. Idempotência de Gravação no SQLite
# ==============================================================================

def test_idempotence_bonos_and_ratings():
    """Valida que múltiplas inserções idênticas não duplicam registros no banco."""
    conn = sqlite3.connect(_sql.__globals__["_SQLITE_PATH"])

    reg_bono = [{
        "id": "test_idemp_bono_01",
        "rut_empresa": "90.749.000-9",
        "ticker": "FALABELLA",
        "nro_inscripcion": "999",
        "serie": "Z",
        "tipo_documento": "PROSPECTO",
        "descripcion": "Bono teste idempotência",
        "fecha_emision": "2025-01-01",
    }]
    upsert(conn, "cmf_bonos_emisiones", reg_bono, conflict_col="id")
    upsert(conn, "cmf_bonos_emisiones", reg_bono, conflict_col="id")
    conn.commit()

    rows_b = conn.execute("SELECT COUNT(*) FROM cmf_bonos_emisiones WHERE id = 'test_idemp_bono_01'").fetchone()[0]
    assert rows_b == 1

    reg_rating = [{
        "id": "test_idemp_rat_01",
        "rut_empresa": "90.749.000-9",
        "ticker": "FALABELLA",
        "agencia": "Feller Rate",
        "categoria": "AA+",
        "tendencia": "Estable",
        "fecha_clasificacion": "2025-01-01",
    }]
    upsert(conn, "cmf_ratings_credito", reg_rating, conflict_col="id")
    upsert(conn, "cmf_ratings_credito", reg_rating, conflict_col="id")
    conn.commit()

    rows_r = conn.execute("SELECT COUNT(*) FROM cmf_ratings_credito WHERE id = 'test_idemp_rat_01'").fetchone()[0]
    assert rows_r == 1
    conn.close()


# ==============================================================================
# 5. Ferramentas MCP (buscar_titulos_divida e buscar_rating_credito)
# ==============================================================================

def test_mcp_buscar_titulos_divida_by_ticker():
    res = buscar_titulos_divida("FALABELLA")
    assert "FALABELLA" in res
    assert "Série: AE" in res
    assert "Linha N°: 857" in res
    assert "BFALA-AE" in res
    assert "2022-05-02" in res


def test_mcp_buscar_titulos_divida_by_rut():
    res = buscar_titulos_divida("93.007.000-9")  # SQM
    assert "SQM-B" in res
    assert "BSQMB-R" in res
    assert "USD" in res


def test_mcp_buscar_titulos_divida_empty():
    res = buscar_titulos_divida("LATAM")
    assert "Nenhum título de dívida" in res


def test_mcp_buscar_titulos_divida_invalid():
    res = buscar_titulos_divida("EMPRESA_INEXISTENTE_XYZ")
    assert "não encontrada" in res


def test_mcp_buscar_rating_credito_by_ticker():
    res = buscar_rating_credito("FALABELLA")
    assert "Fitch Ratings" in res
    assert "Feller Rate" in res
    assert "AA(cl)" in res or "AA" in res
    assert "Estable" in res


def test_mcp_buscar_rating_credito_by_rut():
    res = buscar_rating_credito("93.007.000-9")  # SQM
    assert "SQM-B" in res
    assert "Fitch Ratings" in res
    assert "BBB+" in res
    assert "ICR Chile" in res


def test_mcp_buscar_rating_credito_empty():
    res = buscar_rating_credito("LATAM")
    assert "Nenhuma classificação de risco" in res
