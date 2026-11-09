"""
Script de recuperação e OCR para documentos com extracao_falhou=1 em cmf_docs.
Baixa o PDF e aplica pytesseract (OCR em espanhol) quando pdfplumber não encontra texto.
Suporta renderização de imagens via pypdfium2 (sem dependências externas) ou pdf2image (poppler),
e revalida links s567 temporários da CMF on-the-fly caso retornem HTTP 403.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import os
import sys
import threading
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

_PDFIUM_LOCK = threading.Lock()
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
            with _PDFIUM_LOCK:
                doc = pdfium.PdfDocument(bytes(pdf_bytes))
                num = min(len(doc), MAX_PAGES_OCR)
                images = [doc[i].render(scale=2).to_pil() for i in range(num)]
                doc.close()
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


def process_doc_worker(
    doc: tuple,
    client: httpx.Client,
    conn,
    download_lock: threading.Lock,
) -> tuple[str, str, str, str, str, str, Optional[str]]:
    """Baixa e extrai conteúdo de um documento com OCR. Retorna (doc_id, ticker, fecha, tipo, texto, metodo, erro)."""
    doc_id, rut, ticker, fecha, tipo, link, desc = doc

    # Download do PDF protegido por lock e delay de rate-limit
    try:
        with download_lock:
            time.sleep(REQUEST_DELAY_S)
            res = client.get(link)
            if res.status_code == 403 and "s567" in link:
                fresh_link = get_fresh_link(None, rut, doc_id)
                if fresh_link and fresh_link != link:
                    link = fresh_link
                    res = client.get(link)
    except Exception as e:
        return doc_id, ticker, fecha, tipo, "", "", f"Erro HTTP: {e}"

    if res.status_code != 200:
        return doc_id, ticker, fecha, tipo, "", "", f"HTTP {res.status_code}"

    # OCR / processamento de imagem roda em paralelo fora do lock
    try:
        texto, metodo = extract_content(res.content)
        if metodo:
            return doc_id, ticker, fecha, tipo, texto, metodo, None
        return doc_id, ticker, fecha, tipo, "", "", "PDF sem texto legível ou OCR abaixo do threshold"
    except Exception as e:
        return doc_id, ticker, fecha, tipo, "", "", f"Erro OCR: {e}"


def main():
    parser = argparse.ArgumentParser(description="Recupera documentos com extracao_falhou=1 aplicando OCR.")
    parser.add_argument("--rut", help="Filtra apenas este RUT de empresa")
    parser.add_argument("--tipo", help="Filtra por tipo de documento (ex: 'Hecho Esencial')")
    parser.add_argument("--ano", type=int, help="Filtra documentos por ano específico (ex: 2026)")
    parser.add_argument("--desde", help="Data mínima dos documentos a processar (YYYY-MM-DD)")
    parser.add_argument("--limit", type=int, default=50, help="Limite de documentos a processar (default: 50)")
    parser.add_argument("--workers", type=int, default=4, help="Número de workers paralelos para OCR (default: 4)")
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
    if args.ano:
        filters.append("substr(fecha, 1, 4) = ?")
        params.append(str(args.ano))
    elif args.desde:
        filters.append("fecha >= ?")
        params.append(args.desde)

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
    print(f"=== Iniciando Recuperação OCR de {total} Documentos com Falha (Workers: {args.workers}) ===")

    if total == 0:
        print("Nenhum documento encontrado com os filtros informados.")
        conn.close()
        return

    if args.dry_run:
        for idx, (doc_id, rut, ticker, fecha, tipo, link, desc) in enumerate(docs[:10], 1):
            print(f"[{idx}/{total}] {ticker} | {fecha} | {tipo} | {doc_id} — [dry-run]")
        conn.close()
        return

    recuperados = 0
    recuperados_pdfplumber = 0
    recuperados_ocr = 0
    falhados = 0

    client = httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True)
    download_lock = threading.Lock()
    t_inicio = time.time()

    try:
        if args.workers <= 1:
            for idx, doc in enumerate(docs, 1):
                doc_id, ticker, fecha, tipo, texto, metodo, erro = process_doc_worker(
                    doc, client, conn, download_lock
                )
                if metodo:
                    conn.execute(
                        """UPDATE cmf_docs
                           SET texto_extraido = ?, extracao_falhou = 0, metodo_extracao = ?
                           WHERE id = ?""",
                        (texto, metodo, doc_id),
                    )
                    conn.commit()
                    print(f"[{idx}/{total}] {ticker} | {fecha} | {tipo} | OK [{metodo}] — {len(texto):,} chars")
                    recuperados += 1
                    if metodo == "ocr":
                        recuperados_ocr += 1
                    else:
                        recuperados_pdfplumber += 1
                else:
                    print(f"[{idx}/{total}] {ticker} | {fecha} | {tipo} | FALHA ({erro})")
                    falhados += 1
        else:
            with ThreadPoolExecutor(max_workers=args.workers) as executor:
                futures = {
                    executor.submit(process_doc_worker, doc, client, conn, download_lock): doc
                    for doc in docs
                }
                for idx, future in enumerate(as_completed(futures), 1):
                    doc_id, ticker, fecha, tipo, texto, metodo, erro = future.result()
                    if metodo:
                        conn.execute(
                            """UPDATE cmf_docs
                               SET texto_extraido = ?, extracao_falhou = 0, metodo_extracao = ?
                               WHERE id = ?""",
                            (texto, metodo, doc_id),
                        )
                        conn.commit()
                        print(f"[{idx}/{total}] {ticker} | {fecha} | {tipo} | OK [{metodo}] — {len(texto):,} chars")
                        recuperados += 1
                        if metodo == "ocr":
                            recuperados_ocr += 1
                        else:
                            recuperados_pdfplumber += 1
                    else:
                        print(f"[{idx}/{total}] {ticker} | {fecha} | {tipo} | FALHA ({erro})")
                        falhados += 1
    finally:
        client.close()
        conn.close()

    tempo_total = time.time() - t_inicio
    print(f"\n=== Resumo da Recuperação OCR ===")
    print(f"Total processados: {total} em {tempo_total:.1f}s ({tempo_total/total:.2f}s por doc)" if total else "Nenhum")
    print(f"Recuperados com sucesso: {recuperados} ({recuperados/total*100:.1f}%)" if total else "Nenhum")
    print(f"  - via OCR tesseract (spa): {recuperados_ocr}")
    print(f"  - via pdfplumber (revalidado): {recuperados_pdfplumber}")
    print(f"Permaneceram com falha: {falhados}")


if __name__ == "__main__":
    main()
