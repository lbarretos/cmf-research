"""
Fixtures e hooks globais para a suíte de testes CMF Research.
Configura isolamento hermético em banco temporário para que nenhum teste
toque no banco de produção nem dependa de volumes externos montados.
"""
import io
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
import pytest

from tests.seed_test_db import init_test_db, seed_test_data

_TMP_DIR = None
_TEST_DB = None
_ORIG_SQLITE_PATH = os.environ.get("SQLITE_PATH")


def pytest_configure(config):
    """
    Hook executado antes da coleta de testes.
    Cria um banco SQLite temporário com o schema completo e seeds de teste.
    Se TEST_REAL_DB=1 for definido, utiliza o banco configurado no ambiente.
    """
    global _TMP_DIR, _TEST_DB
    if os.environ.get("TEST_REAL_DB") == "1":
        return

    _TMP_DIR = tempfile.mkdtemp(prefix="cmf_suite_test_")
    _TEST_DB = Path(_TMP_DIR) / "cmf_test.db"

    conn = sqlite3.connect(str(_TEST_DB))
    init_test_db(conn)
    seed_test_data(conn)
    conn.close()

    os.environ["SQLITE_PATH"] = str(_TEST_DB)

    # Propaga o caminho para módulos caso já tenham sido importados
    try:
        import scripts.mcp.cmf_mcp as cmf_mcp
        cmf_mcp._SQLITE_PATH = str(_TEST_DB)
    except Exception:
        pass


def pytest_unconfigure(config):
    """Limpa o diretório temporário após a execução dos testes."""
    global _TMP_DIR
    if _ORIG_SQLITE_PATH is not None:
        os.environ["SQLITE_PATH"] = _ORIG_SQLITE_PATH
    else:
        os.environ.pop("SQLITE_PATH", None)

    if _TMP_DIR and os.path.exists(_TMP_DIR):
        shutil.rmtree(_TMP_DIR, ignore_errors=True)


@pytest.fixture
def test_db_path():
    """Retorna o caminho do banco SQLite de teste isolado."""
    return str(_TEST_DB) if _TEST_DB else os.environ.get("SQLITE_PATH")


@pytest.fixture
def digital_pdf_bytes():
    """PDF digital com texto extraível via pdfplumber. Criado com fpdf2."""
    fpdf = pytest.importorskip("fpdf", reason="fpdf2 não instalado (pip install fpdf2)")
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, "HECHO ESENCIAL")
    pdf.ln()
    pdf.cell(0, 10, "Santiago, 1 de enero de 2025.")
    pdf.ln()
    pdf.multi_cell(0, 8, (
        "La sociedad informa que el Directorio acordó el pago de un dividendo "
        "provisorio de $50 por acción con cargo a las utilidades del ejercicio 2024."
    ))
    return bytes(pdf.output())


@pytest.fixture
def scanned_pdf_bytes():
    """PDF escaneado: imagem sem camada de texto. Criado com Pillow."""
    Image = pytest.importorskip("PIL.Image", reason="Pillow não instalado")
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (600, 400), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((50, 80),  "HECHO ESENCIAL",           fill="black")
    draw.text((50, 120), "Santiago, 1 de enero de 2025.", fill="black")
    draw.text((50, 160), "La sociedad informa dividendo $50 por accion.", fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PDF")
    return buf.getvalue()


@pytest.fixture
def corrupt_pdf_bytes():
    """Bytes que não são um PDF válido."""
    return b"NOT_A_PDF_JUST_GARBAGE_BYTES"
