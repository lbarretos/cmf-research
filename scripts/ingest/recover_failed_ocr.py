"""
Script de recuperação e OCR para documentos com extracao_falhou=1 em cmf_docs.
Baixa o PDF e aplica pytesseract (OCR em espanhol) quando pdfplumber não encontra texto.
Suporta renderização de imagens via pypdfium2 (sem dependências externas) ou pdf2image (poppler),
e revalida links s567 temporários da CMF on-the-fly caso retornem HTTP 403.
"""
import argparse
import io
import os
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
from extract_docs import get_fresh_link

# Configura diretório tessdata local para o modelo de língua espanhola (spa)
TESSDATA_DIR = REPO / "data" / "tessdata"
if TESSDATA_DIR.exists() and (TESSDATA_DIR / "spa.traineddata").exists():
    os.environ.setdefault("TESSDATA_PREFIX", str(TESSDATA_DIR.resolve()))

try:
    from pdf2image import convert_from_bytes
except ImportError:
    convert_from_bytes = None  # type: ignore

try:
    import pypdfium2 as pdfium
except ImportError:
    pdfium = None  # type: ignore

try:
    import pytesseract
    _OCR_AVAILABLE = True
except ImportError:
    pytesseract = None         # type: ignore
    _OCR_AVAILABLE = False

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
    "Referer": "https://www.cmfchile.cl/institucional/mercados/entidad.php",
}
REQUEST_DELAY_S = 0.8
MAX_PAGES_OCR = 12
OCR_MIN_CHARS = 50


def extract_content(pdf_bytes: bytes) -> tuple[str, str]:
    # 1. Tentativa rápida via pdfplumber (para docs digitais que haviam falhado por 403)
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

    # 2. OCR via tesseract em espanhol (PDFs escaneados)
    if not _OCR_AVAILABLE:
        return "", ""

    images = None
    # 2.1 Tenta pdf2image se disponível
    if convert_from_bytes is not None:
        try:
            images = convert_from_bytes(pdf_bytes, dpi=150, first_page=1, last_page=MAX_PAGES_OCR)
        except Exception:
            images = None

    # 2.2 Fallback para pypdfium2 (independente de poppler do sistema)
    if not images and pdfium is not None:
        try:
            doc = pdfium.PdfDocument(bytes(pdf_bytes))
            num = min(len(doc), MAX_PAGES_OCR)
            images = [doc[i].render(scale=2).to_pil() for i in range(num)]
        except Exception:
            images = None

    if not images:
        return "", ""

    try:
        parts = []
        for img in images:
            try:
                t = pytesseract.image_to_string(img, lang="spa")
            except Exception:
                t = pytesseract.image_to_string(img, lang="eng")
            if t and t.strip():
                parts.append(t.strip())
        texto = "\n\n".join(parts)
        if len(texto) >= OCR_MIN_CHARS:
            return texto, "ocr"
    except Exception:
        pass

    return "", ""


def main():
    parser = argparse.ArgumentParser(description="Recupera documentos com extracao_falhou=1 aplicando OCR.")
    parser.add_argument("--rut", help="Filtra apenas este RUT de empresa")
    parser.add_argument("--tipo", help="Filtra por tipo de documento (ex: 'Hecho Esencial')")
    parser.add_argument("--limit", type=int, default=50, help="Limite de documentos a processar (default: 50)")
    parser.add_argument("--all", action="store_true", help="Processa todos os documentos pendentes sem limite")
    parser.add_argument("--dry-run", action="store_true", help="Apenas simula o processo sem gravar no banco")
    args = parser.parse_args()

    if not _OCR_AVAILABLE:
        print("ERRO: pytesseract não disponível no ambiente.", file=sys.stderr)
        sys.exit(1)

    conn = get_db()
    cur = conn.cursor()

    filters = ["extracao_falhou = 1", "link_download IS NOT NULL"]
    params = []
    if args.rut:
        filters.append("rut_empresa = ?")
        params.append(args.rut)
    if args.tipo:
        filters.append("tipo = ?")
        params.append(args.tipo)

    where_clause = " AND ".join(filters)
    limit_clause = f"LIMIT {args.limit}" if (args.limit and not args.all) else ""

    query = f"""
        SELECT id, rut_empresa, ticker, fecha, tipo, link_download, substr(descripcion, 1, 60)
        FROM cmf_docs
        WHERE {where_clause}
        ORDER BY fecha DESC
        {limit_clause}
    """
    cur.execute(query, params)
    docs = cur.fetchall()
    total = len(docs)
    print(f"=== Iniciando Recuperação OCR de {total} Documentos com Falha ===")

    recuperados = 0
    falhados = 0

    client = httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True)

    try:
        for idx, (doc_id, rut, ticker, fecha, tipo, link, desc) in enumerate(docs, 1):
            print(f"[{idx}/{total}] {ticker} | {fecha} | {tipo} | {doc_id}...")
            if args.dry_run:
                print("   [dry-run] pulando")
                continue

            try:
                res = client.get(link)
                # Se 403 e link s567, tenta revalidar link fresco on-the-fly
                if res.status_code == 403 and "s567" in link:
                    print("   HTTP 403 detectado em link s567. Re-consultando token fresco on-the-fly...")
                    fresh_link = get_fresh_link(conn, rut, doc_id)
                    if fresh_link and fresh_link != link:
                        link = fresh_link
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

    print(f"\n=== Resumo da Recuperação OCR ===")
    print(f"Total processados: {total}")
    print(f"Recuperados com sucesso: {recuperados} ({recuperados/total*100:.1f}%)" if total else "Nenhum")
    print(f"Permaneceram com falha: {falhados}")


if __name__ == "__main__":
    main()
