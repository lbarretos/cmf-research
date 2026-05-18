"""
Fixtures para testes de extração de texto de PDFs.

digital_pdf_bytes  — PDF com camada de texto (pdfplumber extrai direto)
scanned_pdf_bytes  — PDF com imagem sem texto (requer OCR)
corrupt_pdf_bytes  — bytes inválidos (não é PDF)
"""
import io
import pytest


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
