"""
Extração de texto de PDFs de hechos esenciales.

Uso:
  python extract_docs.py --rut 89.862.200-2 --desde 2026-01-01
  python extract_docs.py --rut 89.862.200-2 --limit 5 --dry-run

Cadeia de extração por doc:
  1. pdfplumber  — extrai texto de PDFs digitais (rápido, sem dependências extras)
  2. pytesseract — OCR para PDFs escaneados (imagens sem camada de texto)
  Se ambos falharem, marca extracao_falhou=TRUE.

Baixa os PDFs via link_download e salva resultado em cmf_docs.texto_extraido.
"""
import argparse
import io
import os
import sys
import time
from datetime import date
from pathlib import Path
from typing import Optional

import httpx
import pdfplumber
from dotenv import load_dotenv

REPO_DIR = Path(__file__).parents[2].resolve()
load_dotenv(REPO_DIR / ".env")

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db

# Configura diretório de modelos tessdata se presente localmente
TESSDATA_DIR = REPO_DIR / "data" / "tessdata"
if TESSDATA_DIR.exists() and (TESSDATA_DIR / "spa.traineddata").exists():
    os.environ.setdefault("TESSDATA_PREFIX", str(TESSDATA_DIR.resolve()))

# OCR — tenta pdf2image (poppler) e pypdfium2 (embutido). Se pytesseract estiver disponível, OCR é habilitado.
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
REQUEST_DELAY_S = 1.5
MAX_PAGES_PDF = 30
OCR_MIN_CHARS = 50  # descarta OCR que retornou lixo (abaixo disso = falha)


def extract_text(pdf_bytes: bytes) -> tuple[str, str]:
    """Extrai texto de um PDF. Retorna (texto, metodo).

    metodo: 'pdfplumber' | 'ocr' | '' (todos falharam)

    Tenta pdfplumber primeiro. Se retornar vazio, cai para OCR com
    pytesseract (via pdf2image ou pypdfium2). Se OCR também falhar ou
    retornar menos de OCR_MIN_CHARS caracteres úteis, retorna ('', '').
    """
    # Tentativa 1: pdfplumber (PDFs digitais com camada de texto)
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            parts = []
            for page in pdf.pages[:MAX_PAGES_PDF]:
                t = page.extract_text()
                if t:
                    parts.append(t.strip())
            if parts:
                return "\n\n".join(parts), "pdfplumber"
    except Exception:
        pass

    # Tentativa 2: OCR — para PDFs escaneados (imagens sem camada de texto)
    if not _OCR_AVAILABLE:
        return "", ""
    try:
        images = None
        # 1. Se convert_from_bytes estiver disponível (ou mockado em testes), tenta ele primeiro
        if convert_from_bytes is not None:
            try:
                images = convert_from_bytes(pdf_bytes, dpi=200, first_page=1, last_page=10)
            except Exception:
                images = None

        # 2. Se falhou (ex: poppler/pdftoppm ausente no sistema), usa pypdfium2 (zero dependência externa)
        if not images and pdfium is not None:
            try:
                doc = pdfium.PdfDocument(bytes(pdf_bytes))
                num = min(len(doc), 10)
                images = [doc[i].render(scale=2).to_pil() for i in range(num)]
            except Exception:
                images = None

        if not images:
            return "", ""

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


_RUT_FRESH_LINKS_CACHE: dict[str, dict[str, str]] = {}


def refresh_links_for_rut(conn, rut: str, dias: int = 5475) -> dict[str, str]:
    """Consulta entidad.php?pestania=25 e retorna mapa {doc_id: fresh_link_download}.
    Também atualiza os links em cmf_docs no banco de dados.
    """
    try:
        from ingest_hechos import download_hechos_por_rut
        from utils import make_id
        fresh_docs = download_hechos_por_rut(rut, dias=dias)
    except Exception as e:
        print(f"  Aviso ao consultar links frescos para {rut}: {e}", file=sys.stderr)
        return {}

    id_to_link = {}
    updates = []
    for doc in fresh_docs:
        link = doc.get("link_download")
        if not link:
            continue
        doc_id = make_id(rut, str(doc["fecha"]), doc["tipo"], doc["descripcion"][:200])
        id_to_link[doc_id] = link
        updates.append((link, doc_id))

    if updates and conn:
        try:
            conn.executemany(
                "UPDATE cmf_docs SET link_download = ? WHERE id = ? AND link_download != ?",
                [(link, doc_id, link) for link, doc_id in updates],
            )
            conn.commit()
        except Exception as e:
            print(f"  Aviso ao persistir links atualizados: {e}", file=sys.stderr)

    return id_to_link


def get_fresh_link(conn, rut: str, doc_id: str, dias: int = 5475) -> Optional[str]:
    """Obtém link fresco para o doc_id consultando o portal CMF on-the-fly."""
    if rut not in _RUT_FRESH_LINKS_CACHE:
        _RUT_FRESH_LINKS_CACHE[rut] = refresh_links_for_rut(conn, rut, dias=dias)
    return _RUT_FRESH_LINKS_CACHE[rut].get(doc_id)


def fetch_and_extract(url: str, rut: str = "", doc_id: str = "", conn=None) -> tuple[str, str]:
    """Baixa PDF e extrai texto. Retorna (texto, metodo).
    Se retornar HTTP 403 e for link s567 da CMF, busca link fresco on-the-fly e retenta.
    """
    try:
        r = httpx.get(url, headers=HEADERS, timeout=30, follow_redirects=True)
        r.raise_for_status()
        return extract_text(r.content)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 403 and rut and doc_id and conn and "s567" in url:
            print(f"  Token s567 expirou/403. Consultando link fresco on-the-fly para {rut}...", file=sys.stderr)
            fresh_url = get_fresh_link(conn, rut, doc_id)
            if fresh_url and fresh_url != url:
                r2 = httpx.get(fresh_url, headers=HEADERS, timeout=30, follow_redirects=True)
                r2.raise_for_status()
                return extract_text(r2.content)
        raise


def get_pending_docs(conn, rut: str, desde: date, limit: int, tipo: str = "",
                     retry_failed: bool = False) -> list:
    tipo_filter = "AND tipo = ?" if tipo else ""
    failed_filter = "" if retry_failed else "AND (extracao_falhou IS NULL OR extracao_falhou = 0)"
    params: list = [rut, str(desde)]
    if tipo:
        params.append(tipo)
    params.append(limit)
    query = f"""
        SELECT id, fecha, tipo, descripcion, link_download
        FROM cmf_docs
        WHERE rut_empresa = ?
          AND fecha >= ?
          AND link_download IS NOT NULL
          AND texto_extraido IS NULL
          {failed_filter}
          {tipo_filter}
        ORDER BY fecha DESC
        LIMIT ?
    """
    cur = conn.cursor()
    cur.execute(query, params)
    rows = cur.fetchall()
    cur.close()
    return [(r[0], r[1], r[2], r[3], r[4]) for r in rows]


def mark_extracted(conn, doc_id: str, texto: str, metodo: str) -> None:
    conn.execute(
        """UPDATE cmf_docs
           SET texto_extraido = ?, extracao_falhou = 0, metodo_extracao = ?
           WHERE id = ?""",
        (texto, metodo, doc_id),
    )
    conn.commit()


def mark_failed(conn, doc_id: str) -> None:
    conn.execute(
        "UPDATE cmf_docs SET extracao_falhou = 1 WHERE id = ?",
        (doc_id,),
    )
    conn.commit()


def extract_for_rut(conn, rut: str, ticker: str, desde: date, limit: int,
                    tipo: str, dry_run: bool,
                    retry_failed: bool = False,
                    refresh_links: bool = False) -> tuple[int, int]:
    """Extrai documentos pendentes para um RUT. Retorna (ok, falhou)."""
    if refresh_links:
        print(f"  Atualizando links de download CMF previamente para {rut}...")
        refresh_links_for_rut(conn, rut)

    docs = get_pending_docs(conn, rut, desde, limit, tipo, retry_failed)
    tipo_label = f" [{tipo}]" if tipo else ""
    print(f"\n→ {ticker} ({rut}){tipo_label}: {len(docs)} pendentes")

    ok = falhou = 0
    for doc_id, fecha, doc_tipo, descricao, link in docs:
        print(f"  [{fecha}] {descricao[:70]}")
        if dry_run:
            print("  [dry-run] pulando")
            continue
        try:
            texto, metodo = fetch_and_extract(link, rut=rut, doc_id=doc_id, conn=conn)
            if metodo == "":
                print(f"  FALHOU — sem texto (pdfplumber + OCR sem resultado)", file=sys.stderr)
                mark_failed(conn, doc_id)
                falhou += 1
            else:
                print(f"  OK [{metodo}] — {len(texto):,} chars")
                mark_extracted(conn, doc_id, texto, metodo)
                ok += 1
        except Exception as e:
            print(f"  ERRO: {e}", file=sys.stderr)
            mark_failed(conn, doc_id)
            falhou += 1
        time.sleep(REQUEST_DELAY_S)

    return ok, falhou


def main():
    parser = argparse.ArgumentParser(
        description="Extrai texto de PDFs de cmf_docs e salva em texto_extraido."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--rut", help="Processa apenas este RUT (ex: 89.862.200-2)")
    group.add_argument("--all", dest="all_companies", action="store_true",
                       help="Processa toda a watchlist")
    parser.add_argument("--desde", default="2016-01-01",
                       help="Data mínima dos documentos (default: 2016-01-01)")
    parser.add_argument("--limit", type=int, default=50,
                       help="Máximo de docs por empresa (default: 50)")
    parser.add_argument("--tipo", default="Hecho Esencial",
                       help="Filtrar por tipo de documento "
                            "(default: 'Hecho Esencial'; '' = todos os tipos)")
    parser.add_argument("--dry-run", action="store_true",
                       help="Mostra o que seria extraído sem salvar")
    parser.add_argument("--retry-failed", action="store_true",
                       help="Retentar documentos marcados com extracao_falhou=TRUE")
    parser.add_argument("--refresh-links", action="store_true",
                       help="Consulta links frescos no portal CMF antes da extração")
    args = parser.parse_args()

    desde = date.fromisoformat(args.desde)

    from utils import load_watchlist
    watchlist = load_watchlist()
    conn = get_db()

    if args.all_companies:
        total_ok = total_falhou = 0
        for rut, info in watchlist.items():
            ok, falhou = extract_for_rut(
                conn, rut, info["ticker"], desde, args.limit, args.tipo,
                args.dry_run, args.retry_failed, args.refresh_links,
            )
            total_ok += ok
            total_falhou += falhou
        print(f"\nTotal: {total_ok} OK, {total_falhou} falhas.")
    else:
        ticker = watchlist.get(args.rut, {}).get("ticker", args.rut)
        ok, falhou = extract_for_rut(
            conn, args.rut, ticker, desde, args.limit, args.tipo,
            args.dry_run, args.retry_failed, args.refresh_links,
        )
        print(f"\nConcluído: {ok} OK, {falhou} falhas.")

    conn.close()


if __name__ == "__main__":
    main()

