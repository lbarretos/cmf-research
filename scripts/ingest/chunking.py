"""
Engine de chunking estruturado para relatórios financeiros longos (Análisis Razonado, Memoria Anual, Atas).

Características:
  1. Extração em streaming página por página via pypdf (memória baixa, sem leaks).
  2. Preservação de metadados: número de página (início e fim) e cabeçalhos de seção detectados.
  3. Janelas deslizantes de ~600 tokens (aproximadamente 2.400 caracteres) com overlap de ~100 tokens.
  4. Fallback suave para OCR em páginas escaneadas.
"""
import io
import re
from typing import Dict, List, Optional, Tuple

import pypdf

import os
from pathlib import Path

# Configura diretório tessdata local para o modelo de língua espanhola (spa)
REPO_DIR = Path(__file__).parents[2].resolve()
TESSDATA_DIR = REPO_DIR / "data" / "tessdata"
if TESSDATA_DIR.exists() and (TESSDATA_DIR / "spa.traineddata").exists():
    os.environ.setdefault("TESSDATA_PREFIX", str(TESSDATA_DIR.resolve()))

# OCR — opcional (suporta pdf2image com poppler e pypdfium2 autônomo)
try:
    from pdf2image import convert_from_bytes
except ImportError:
    convert_from_bytes = None

try:
    import pypdfium2 as pdfium
except ImportError:
    pdfium = None

try:
    import pytesseract
    _OCR_AVAILABLE = True
except ImportError:
    pytesseract = None
    _OCR_AVAILABLE = False

# Heurística para cabeçalhos de seção (linhas curtas em maiúsculas ou numeradas)
RE_SECTION_HEADER = re.compile(
    r"^(?:[0-9IVXLCDM]+[\.\)]\s+|[A-ZÁÉÍÓÚÑ\s]{4,}:?\s*$)",
    re.MULTILINE,
)


def extract_pdf_pages_streaming(
    pdf_bytes: bytes,
    max_pages: int = 600,
    ocr_fallback: bool = True,
) -> Tuple[List[Tuple[int, str]], str]:
    """
    Extrai o texto de um PDF página por página de forma eficiente em memória.
    Retorna (lista_de_paginas, metodo), onde lista_de_paginas é [(pagina_num, texto)].
    """
    pages: List[Tuple[int, str]] = []
    total_chars = 0

    try:
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        num_pages = min(len(reader.pages), max_pages)

        for p_idx in range(num_pages):
            p = reader.pages[p_idx]
            txt = p.extract_text() or ""
            # Sanitiza caracteres surrogates inválidos para utf-8
            txt_clean = txt.encode("utf-8", "ignore").decode("utf-8").strip()
            total_chars += len(txt_clean)
            pages.append((p_idx + 1, txt_clean))

        if total_chars >= 50:
            return pages, "pypdf"
    except Exception:
        pass

    # Fallback OCR para PDFs escaneados
    if ocr_fallback and _OCR_AVAILABLE:
        try:
            images = None
            if convert_from_bytes is not None:
                try:
                    images = convert_from_bytes(pdf_bytes, dpi=150, first_page=1, last_page=min(max_pages, 30))
                except Exception:
                    images = None
            if not images and pdfium is not None:
                try:
                    doc = pdfium.PdfDocument(bytes(pdf_bytes))
                    num = min(len(doc), max_pages, 30)
                    images = [doc[i].render(scale=2).to_pil() for i in range(num)]
                except Exception:
                    images = None

            if images:
                pages = []
                for idx, img in enumerate(images, 1):
                    try:
                        t = pytesseract.image_to_string(img, lang="spa") or ""
                    except Exception:
                        t = pytesseract.image_to_string(img, lang="eng") or ""
                    pages.append((idx, t.strip()))
                return pages, "ocr"
        except Exception:
            pass

    return pages, ""


def chunk_pages(
    pages: List[Tuple[int, str]],
    target_tokens: int = 600,
    overlap_tokens: int = 100,
) -> List[Dict]:
    """
    Agrupa páginas e parágrafos em chunks com janelas deslizantes.
    Preserva pagina_inicio, pagina_fim e seção identificada.
    """
    # Aproximação: 1 token ~= 4 caracteres ou 0.75 palavras
    target_chars = target_tokens * 4
    overlap_chars = overlap_tokens * 4

    chunks: List[Dict] = []
    current_text_parts: List[str] = []
    current_pages: List[int] = []
    current_chars = 0
    current_section = "Introducción / General"

    def flush_chunk(idx: int):
        nonlocal current_text_parts, current_pages, current_chars
        if not current_text_parts:
            return None
        text_joined = "\n\n".join(current_text_parts).strip()
        if not text_joined:
            return None

        p_start = min(current_pages) if current_pages else 1
        p_end = max(current_pages) if current_pages else p_start
        approx_tokens = len(text_joined.split())

        chunk = {
            "chunk_index": idx,
            "pagina_inicio": p_start,
            "pagina_fim": p_end,
            "secao": current_section[:120],
            "texto": text_joined,
            "token_count": approx_tokens,
        }

        # Prepara overlap para o próximo chunk
        if len(text_joined) > overlap_chars:
            overlap_text = text_joined[-overlap_chars:]
            # Tenta quebrar em frase ou parágrafo limpo
            cut_idx = overlap_text.find(". ")
            if cut_idx != -1 and cut_idx < len(overlap_text) - 10:
                overlap_text = overlap_text[cut_idx + 2:]
            current_text_parts = [overlap_text]
            current_chars = len(overlap_text)
            current_pages = [p_end]
        else:
            current_text_parts = []
            current_chars = 0
            current_pages = []

        return chunk

    chunk_idx = 0
    for page_num, page_text in pages:
        if not page_text:
            continue

        # Detecta possível cabeçalho de seção
        for line in page_text.splitlines()[:5]:
            line_str = line.strip()
            if 4 <= len(line_str) <= 80 and (line_str.isupper() or RE_SECTION_HEADER.match(line_str)):
                current_section = line_str
                break

        # Divide página por parágrafos
        paragraphs = [p.strip() for p in page_text.split("\n\n") if p.strip()]
        if not paragraphs:
            paragraphs = [page_text]

        for para in paragraphs:
            current_text_parts.append(para)
            current_pages.append(page_num)
            current_chars += len(para)

            if current_chars >= target_chars:
                chk = flush_chunk(chunk_idx)
                if chk:
                    chunks.append(chk)
                    chunk_idx += 1

    # Flush final
    if current_text_parts:
        chk = flush_chunk(chunk_idx)
        if chk:
            chunks.append(chk)

    return chunks
