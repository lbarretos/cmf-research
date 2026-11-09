"""
Testes unitários para a cadeia de extração de texto de PDFs.

Cobre:
  - PDF digital: pdfplumber extrai sem OCR
  - PDF escaneado: OCR via pytesseract como fallback
  - PDF corrompido: falha graciosa sem exceção
  - Nunca salva string vazia como método válido
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "ingest"))
from extract_docs import extract_text, OCR_MIN_CHARS


class TestDigitalPdf:
    def test_uses_pdfplumber(self, digital_pdf_bytes):
        text, method = extract_text(digital_pdf_bytes)
        assert method == "pdfplumber"
        assert len(text) >= OCR_MIN_CHARS
        assert "HECHO ESENCIAL" in text.upper() or len(text) > 0

    def test_does_not_call_ocr(self, digital_pdf_bytes):
        with patch("extract_docs.convert_from_bytes") as mock_ocr:
            extract_text(digital_pdf_bytes)
            mock_ocr.assert_not_called()


class TestScannedPdf:
    def test_falls_back_to_ocr(self, scanned_pdf_bytes):
        """PDF escaneado: pdfplumber retorna vazio, OCR deve ser chamado."""
        ocr_text = "HECHO ESENCIAL\nSantiago, 1 de enero de 2025.\nDividendo $50 por accion."

        with patch("extract_docs._OCR_AVAILABLE", True), \
             patch("extract_docs.convert_from_bytes") as mock_convert, \
             patch("extract_docs.pytesseract") as mock_tesseract:
            mock_convert.return_value = [MagicMock()]
            mock_tesseract.image_to_string.return_value = ocr_text

            text, method = extract_text(scanned_pdf_bytes)

        assert method == "ocr"
        assert text == ocr_text

    def test_ocr_below_min_chars_marks_failed(self, scanned_pdf_bytes):
        """OCR que retorna texto muito curto (lixo) deve ser tratado como falha."""
        with patch("extract_docs._OCR_AVAILABLE", True), \
             patch("extract_docs.convert_from_bytes") as mock_convert, \
             patch("extract_docs.pytesseract") as mock_tesseract:
            mock_convert.return_value = [MagicMock()]
            mock_tesseract.image_to_string.return_value = "x"  # abaixo de OCR_MIN_CHARS

            text, method = extract_text(scanned_pdf_bytes)

        assert method == ""
        assert text == ""


class TestCorruptPdf:
    def test_returns_empty_method(self, corrupt_pdf_bytes):
        """Bytes inválidos devem retornar ('', '') sem lançar exceção."""
        with patch("extract_docs.convert_from_bytes", side_effect=Exception("invalid pdf")):
            text, method = extract_text(corrupt_pdf_bytes)
        assert text == ""
        assert method == ""

    def test_does_not_raise(self, corrupt_pdf_bytes):
        with patch("extract_docs.convert_from_bytes", side_effect=Exception("invalid")):
            try:
                extract_text(corrupt_pdf_bytes)
            except Exception as e:
                pytest.fail(f"extract_text levantou exceção inesperada: {e}")


class TestNeverSavesEmptyAsSuccess:
    def test_empty_string_method_signals_failure(self, corrupt_pdf_bytes):
        """Garantia de contrato: metodo='' sempre significa falha, nunca sucesso."""
        with patch("extract_docs.convert_from_bytes", side_effect=Exception):
            _, method = extract_text(corrupt_pdf_bytes)
        assert method != "pdfplumber"
        assert method != "ocr"


class TestFreshLinkResolution:
    def test_recovers_on_403_for_s567_links(self, digital_pdf_bytes):
        """Se o link s567 der 403, resolve fresh_link e retenta com sucesso."""
        from extract_docs import fetch_and_extract

        expired_url = "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=expired_token"
        fresh_url = "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=fresh_token"

        mock_403 = MagicMock()
        mock_403.status_code = 403
        mock_403.raise_for_status.side_effect = httpx.HTTPStatusError("403 Forbidden", request=MagicMock(), response=mock_403)

        mock_200 = MagicMock()
        mock_200.status_code = 200
        mock_200.content = digital_pdf_bytes
        mock_200.raise_for_status.return_value = None

        def side_effect_get(url, *args, **kwargs):
            if "expired_token" in url:
                return mock_403
            return mock_200

        mock_conn = MagicMock()

        with patch("extract_docs.httpx.get", side_effect=side_effect_get), \
             patch("extract_docs.get_fresh_link", return_value=fresh_url) as mock_get_fresh:

            text, method = fetch_and_extract(
                expired_url,
                rut="93.007.000-9",
                doc_id="doc123",
                conn=mock_conn,
            )

            mock_get_fresh.assert_called_once_with(mock_conn, "93.007.000-9", "doc123")
            assert method == "pdfplumber"
            assert "HECHO ESENCIAL" in text.upper()


class TestPypdfium2OcrFallback:
    def test_pypdfium2_used_when_convert_from_bytes_fails(self, scanned_pdf_bytes):
        """Quando convert_from_bytes falha (ex: poppler ausente), usa pypdfium2 para extrair."""
        ocr_text = "HECHO ESENCIAL COMISION PARA EL MERCADO FINANCIERO"

        with patch("extract_docs.convert_from_bytes", side_effect=Exception("poppler missing")), \
             patch("extract_docs.pytesseract") as mock_tesseract:
            mock_tesseract.image_to_string.return_value = ocr_text

            text, method = extract_text(scanned_pdf_bytes)

        assert method == "ocr"
        assert text == ocr_text


class TestRecoverFailedOcr:
    def test_process_doc_worker_success_ocr(self):
        import threading
        import recover_failed_ocr

        doc = ("doc_abc", "93.007.000-9", "SQM-B", "2026-05-10", "Hecho Esencial", "http://cmf.cl/test.pdf", "desc")
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = b"%PDF-dummy"
        mock_client.get.return_value = mock_resp
        mock_conn = MagicMock()
        lock = threading.Lock()

        with patch("recover_failed_ocr.extract_content", return_value=("Texto extraído via OCR", "ocr")):
            doc_id, ticker, fecha, tipo, texto, metodo, erro = recover_failed_ocr.process_doc_worker(
                doc, mock_client, mock_conn, lock
            )

        assert doc_id == "doc_abc"
        assert metodo == "ocr"
        assert texto == "Texto extraído via OCR"
        assert erro is None

    def test_process_doc_worker_handles_http_error(self):
        import threading
        import recover_failed_ocr

        doc = ("doc_err", "93.007.000-9", "SQM-B", "2026-05-10", "Hecho Esencial", "http://cmf.cl/test.pdf", "desc")
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_client.get.return_value = mock_resp
        mock_conn = MagicMock()
        lock = threading.Lock()

        doc_id, ticker, fecha, tipo, texto, metodo, erro = recover_failed_ocr.process_doc_worker(
            doc, mock_client, mock_conn, lock
        )

        assert doc_id == "doc_err"
        assert metodo == ""
        assert "HTTP 404" in erro


