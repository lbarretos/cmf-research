"""
Script de recuperação e OCR para documentos com extracao_falhou=1 em cmf_docs.
Baixa o PDF e aplica pytesseract (OCR em espanhol) quando pdfplumber não encontra texto.
"""
import io
import sys
import time
from pathlib import Path

import httpx
import pdfplumber
from dotenv import load_dotenv

REPO = Path(__file__).parents[2].resolve()
load_dotenv(REPO / ".env")

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db

try:
    from pdf2image import convert_from_bytes
    import pytesseract
    _OCR_AVAILABLE = True
except ImportError:
    _OCR_AVAILABLE = False

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}
REQUEST_DELAY_S = 0.8
MAX_PAGES_OCR = 12
OCR_MIN_CHARS = 50


def extract_content(pdf_bytes: bytes) -> tuple[str, str]:
    # 1. Tentativa rápida via pdfplumber
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            parts = []
            for page in pdf.pages[:MAX_PAGES_OCR]:
                t = page.extract_text()
                if t and t.strip():
                    parts.append(t.strip())
            if parts:
                texto = "\n\n".join(parts)
                if len(texto) >= OCR_MIN_CHARS:
                    return texto, "pdfplumber"
    except Exception:
        pass

    # 2. OCR via tesseract em espanhol
    if not _OCR_AVAILABLE:
        return "", ""

    try:
        images = convert_from_bytes(pdf_bytes, dpi=150, first_page=1, last_page=MAX_PAGES_OCR)
        parts = []
        for img in images:
            t = pytesseract.image_to_string(img, lang="spa")
            if t and t.strip():
                parts.append(t.strip())
        texto = "\n\n".join(parts)
        if len(texto) >= OCR_MIN_CHARS:
            return texto, "ocr"
    except Exception:
        pass

    return "", ""


def main():
    if not _OCR_AVAILABLE:
        print("ERRO: pytesseract ou pdf2image não disponíveis no ambiente.", file=sys.stderr)
        sys.exit(1)

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """SELECT id, ticker, fecha, tipo, link_download, substr(descripcion, 1, 60)
           FROM cmf_docs
           WHERE extracao_falhou = 1 AND link_download IS NOT NULL
           ORDER BY fecha DESC"""
    )
    docs = cur.fetchall()
    total = len(docs)
    print(f"=== Iniciando Recuperação OCR de {total} Documentos com Falha ===")

    recuperados = 0
    falhados = 0

    client = httpx.Client(headers=HEADERS, timeout=25, follow_redirects=True)

    try:
        for idx, (doc_id, ticker, fecha, tipo, link, desc) in enumerate(docs, 1):
            print(f"[{idx}/{total}] {ticker} | {fecha} | {tipo} | {doc_id}...")
            try:
                res = client.get(link)
                if res.status_code != 200:
                    print(f"   HTTP {res.status_code} — mantido como falha")
                    falhados += 1
                    continue

                texto, metodo = extract_content(res.content)
                if metodo:
                    conn.execute(
                        """UPDATE cmf_docs
                           SET texto_extraido = ?, extracao_falhou = 0, metodo_extracao = ?
                           WHERE id = ?""",
                        (texto, metodo, doc_id),
                    )
                    conn.commit()
                    print(f"   OK [{metodo}] — {len(texto):,} caracteres extraídos")
                    recuperados += 1
                else:
                    print("   FALHA — PDF sem texto legível ou imagens ilegíveis")
                    falhados += 1

            except Exception as e:
                print(f"   ERRO: {e}")
                falhados += 1

            time.sleep(REQUEST_DELAY_S)

    finally:
        client.close()
        conn.close()

    print(f"\n=== Resumo do OCR ===")
    print(f"Total processados: {total}")
    print(f"Recuperados com sucesso: {recuperados} ({recuperados/total*100:.1f}%)" if total else "Nenhum")
    print(f"Permaneceram com falha: {falhados}")


if __name__ == "__main__":
    main()
