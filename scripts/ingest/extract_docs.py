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
from urllib.parse import urlparse

import httpx
import pdfplumber
from dotenv import load_dotenv

load_dotenv(Path(__file__).parents[2] / ".env")

sys.path.insert(0, str(Path(__file__).parent))

_DB_URL = os.environ.get("NEON_DATABASE_URL", "")
_HTTP_URL = f"https://{urlparse(_DB_URL).hostname}/sql" if _DB_URL else ""


def _sql(query: str, params: list | None = None) -> list:
    """Executa SQL via Neon HTTP API (porta 443 — funciona no Windows)."""
    resp = httpx.post(
        _HTTP_URL,
        json={"query": query, "params": params or []},
        headers={"Neon-Connection-String": _DB_URL, "Content-Type": "application/json"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("rows", [])

# OCR — opcional. Se não instalados, OCR é desabilitado graciosamente.
try:
    from pdf2image import convert_from_bytes
    import pytesseract
    _OCR_AVAILABLE = True
except ImportError:
    convert_from_bytes = None  # type: ignore
    pytesseract = None         # type: ignore
    _OCR_AVAILABLE = False

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}
REQUEST_DELAY_S = 1.5
MAX_PAGES_PDF = 30
OCR_MIN_CHARS = 50  # descarta OCR que retornou lixo (abaixo disso = falha)


def extract_text(pdf_bytes: bytes) -> tuple[str, str]:
    """Extrai texto de um PDF. Retorna (texto, metodo).

    metodo: 'pdfplumber' | 'ocr' | '' (todos falharam)

    Tenta pdfplumber primeiro. Se retornar vazio, cai para OCR com
    pytesseract. Se OCR também falhar ou retornar menos de OCR_MIN_CHARS
    caracteres úteis, retorna ('', '').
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
        images = convert_from_bytes(pdf_bytes, dpi=200, first_page=1, last_page=10)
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


def fetch_and_extract(url: str) -> tuple[str, str]:
    """Baixa PDF e extrai texto. Retorna (texto, metodo)."""
    r = httpx.get(url, headers=HEADERS, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return extract_text(r.content)


def get_pending_docs(rut: str, desde: date, limit: int, tipo: str = "",
                     retry_failed: bool = False) -> list:
    tipo_filter = "AND tipo = $3" if tipo else ""
    # retry_failed=True: inclui docs com extracao_falhou=TRUE para nova tentativa
    failed_filter = "" if retry_failed else "AND (extracao_falhou IS NULL OR extracao_falhou = FALSE)"
    params: list = [rut, str(desde)]
    if tipo:
        params.append(tipo)
    params.append(limit)
    next_param = len(params)
    query = f"""
        SELECT id, fecha::text AS fecha, tipo, descripcion, link_download
        FROM cmf_docs
        WHERE rut_empresa = $1
          AND fecha >= $2
          AND link_download IS NOT NULL
          AND texto_extraido IS NULL
          {failed_filter}
          {tipo_filter}
        ORDER BY fecha DESC
        LIMIT ${next_param}
    """
    rows = _sql(query, params)
    return [(r["id"], r["fecha"], r["tipo"], r["descripcion"], r["link_download"])
            for r in rows]


def mark_extracted(doc_id: str, texto: str, metodo: str) -> None:
    _sql(
        """UPDATE cmf_docs
           SET texto_extraido = $1, extracao_falhou = FALSE, metodo_extracao = $2
           WHERE id = $3""",
        [texto, metodo, doc_id],
    )


def mark_failed(doc_id: str) -> None:
    _sql(
        "UPDATE cmf_docs SET extracao_falhou = TRUE WHERE id = $1",
        [doc_id],
    )


def extract_for_rut(rut: str, ticker: str, desde: date, limit: int,
                    tipo: str, dry_run: bool,
                    retry_failed: bool = False) -> tuple[int, int]:
    """Extrai documentos pendentes para um RUT. Retorna (ok, falhou)."""
    docs = get_pending_docs(rut, desde, limit, tipo, retry_failed)
    tipo_label = f" [{tipo}]" if tipo else ""
    print(f"\n→ {ticker} ({rut}){tipo_label}: {len(docs)} pendentes")

    ok = falhou = 0
    for doc_id, fecha, doc_tipo, descricao, link in docs:
        print(f"  [{fecha}] {descricao[:70]}")
        if dry_run:
            print("  [dry-run] pulando")
            continue
        try:
            texto, metodo = fetch_and_extract(link)
            if metodo == "":
                print(f"  FALHOU — sem texto (pdfplumber + OCR sem resultado)", file=sys.stderr)
                mark_failed(doc_id)
                falhou += 1
            else:
                print(f"  OK [{metodo}] — {len(texto):,} chars")
                mark_extracted(doc_id, texto, metodo)
                ok += 1
        except Exception as e:
            print(f"  ERRO: {e}", file=sys.stderr)
            mark_failed(doc_id)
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
    args = parser.parse_args()

    if not _DB_URL:
        print("ERRO: NEON_DATABASE_URL não configurado.", file=sys.stderr)
        sys.exit(1)

    desde = date.fromisoformat(args.desde)

    from utils import load_watchlist
    watchlist = load_watchlist()

    if args.all_companies:
        total_ok = total_falhou = 0
        for rut, info in watchlist.items():
            ok, falhou = extract_for_rut(
                rut, info["ticker"], desde, args.limit, args.tipo,
                args.dry_run, args.retry_failed,
            )
            total_ok += ok
            total_falhou += falhou
        print(f"\nTotal: {total_ok} OK, {total_falhou} falhas.")
    else:
        ticker = watchlist.get(args.rut, {}).get("ticker", args.rut)
        ok, falhou = extract_for_rut(
            args.rut, ticker, desde, args.limit, args.tipo,
            args.dry_run, args.retry_failed,
        )
        print(f"\nConcluído: {ok} OK, {falhou} falhas.")


if __name__ == "__main__":
    main()
