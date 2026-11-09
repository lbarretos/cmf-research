"""
Testes unitários para o extrator de valores de multas de sanções da CMF.

Valida:
  - Extração de valores em UF com diferentes formatos e pontuações (dot-dash, U.F., etc.)
  - Extração de valores em CLP
  - Priorização estrita da seção RESUELVE sobre precedentes históricos
  - Fallback gracioso para OCR em PDFs escaneados ou com CID fonts
  - Atualização correta na tabela cmf_sanciones
"""
import io
import sqlite3
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "ingest"))
from extract_sanciones_monto import (
    _parse_uf,
    _parse_clp,
    extract_sancion_monto_from_bytes,
    update_monto,
)


class TestParseUF:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("ascendente a 20.000 Unidades de Fomento", 20000.0),
            ("ascendente a 60,00 Unidades de Fomento", 60.0),
            ("manteniendo la sanción de multa de 25.000.- Unidades de Fomento.", 25000.0),
            ("sanción de multa de UF 120", 120.0),
            ("sanción de multa de 120 U.F.", 120.0),
            ("multa de 100 U.F.", 100.0),
            ("multa de UF 200", 200.0),
            ("aplicar sanción de multa de 500 Unidades de Fomento", 500.0),
            ("reducir la multa en 300 Unidades de Fomento", 300.0),
            ("ascendente a la suma de 1.500 Unidades de Fomento", 1500.0),
            ("pena de multa de UF 75", 75.0),
            ("multa equivalente a UF 1.250", 1250.0),
            ("fijar la multa en 450 Unidades de Fomento", 450.0),
        ],
    )
    def test_parse_uf_valid_formats(self, text, expected):
        assert _parse_uf(text) == expected

    def test_parse_uf_sanity_limits(self):
        # 0 UF ou negativo deve ser ignorado
        assert _parse_uf("multa de 0 Unidades de Fomento") is None
        # > 100.000 UF deve ser ignorado por sanidade
        assert _parse_uf("multa de 200.000 Unidades de Fomento") is None

    def test_parse_uf_empty_or_no_match(self):
        assert _parse_uf("") is None
        assert _parse_uf("Esta resolución no contiene sanciones monetarias.") is None


class TestParseCLP:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("ascendente a $ 50.000.000", 50000000),
            ("multa de $15.000.000", 15000000),
            ("suma de $ 2.500.000", 2500000),
            ("multa de 10.000.000 pesos", 10000000),
        ],
    )
    def test_parse_clp_valid_formats(self, text, expected):
        assert _parse_clp(text) == expected

    def test_parse_clp_sanity_limits(self):
        # Valores abaixo de $100.000 não devem ser considerados multas CMF válidas
        assert _parse_clp("multa de $ 500") is None

    def test_parse_clp_empty(self):
        assert _parse_clp("") is None


class TestResuelvePrioritization:
    def test_prefers_resuelve_over_historical_precedents(self):
        """Precedentes citados no Considerando (ex: 105 UF) não devem sobrepor o RESUELVE (120 UF)."""
        doc_text = """
        VISTOS Y CONSIDERANDO:
        En casos análogos se aplicó sanción a Administradora Burotto de Multa UF 105.
        También a Administradora Río Claro multa de 105 Unidades de Fomento.

        RESUELVE:
        1. Aplicar a Vulion Capital S.A. sanción de multa de UF 120 por infracciones cometidas.
        2. Remítase copia.
        """
        # Cria um PDF simulado em memória usando reportlab se disponível, ou mock de pdfplumber
        mock_page = MagicMock()
        mock_page.extract_text.return_value = doc_text
        mock_pdf = MagicMock()
        mock_pdf.pages = [mock_page]

        with patch("extract_sanciones_monto.pdfplumber.open") as mock_open:
            mock_open.return_value.__enter__.return_value = mock_pdf
            uf, clp = extract_sancion_monto_from_bytes(b"%PDF-mock")

        assert uf == 120.0
        assert clp is None


class TestOcrFallback:
    def test_invokes_ocr_when_pdfplumber_has_cid_or_empty(self):
        """Quando pdfplumber retorna fontes CID ilegíveis, OCR deve ser invocado."""
        mock_page = MagicMock()
        mock_page.extract_text.return_value = "RESUELVE(cid:855) (cid:1005)(cid:856) (cid:1006)(cid:1004) Unidades"
        mock_pdf = MagicMock()
        mock_pdf.pages = [mock_page]

        with patch("extract_sanciones_monto.pdfplumber.open") as mock_open, \
             patch("extract_sanciones_monto._OCR_AVAILABLE", True), \
             patch("extract_sanciones_monto._ocr_last_pages") as mock_ocr:
            mock_open.return_value.__enter__.return_value = mock_pdf
            mock_ocr.return_value = "RESUELVE:\n1. Aplicar sanción ascendente a 20.000 Unidades de Fomento."

            uf, _ = extract_sancion_monto_from_bytes(b"%PDF-mock")

        assert uf == 20000.0


class TestDbUpdate:
    def test_update_monto_uf_and_clp(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("""
            CREATE TABLE cmf_sanciones (
                id TEXT PRIMARY KEY,
                monto_uf REAL,
                monto_clp INTEGER
            )
        """)
        conn.execute("INSERT INTO cmf_sanciones (id) VALUES ('sanc-1')")

        update_monto(conn, "sanc-1", 150.0, 5000000)
        row = conn.execute("SELECT monto_uf, monto_clp FROM cmf_sanciones WHERE id = 'sanc-1'").fetchone()
        assert row == (150.0, 5000000)

        update_monto(conn, "sanc-1", 200.0, None)
        row2 = conn.execute("SELECT monto_uf, monto_clp FROM cmf_sanciones WHERE id = 'sanc-1'").fetchone()
        assert row2[0] == 200.0
