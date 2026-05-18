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
