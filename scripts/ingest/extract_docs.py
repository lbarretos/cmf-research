"""
Extração de texto de PDFs de hechos esenciales.

Uso:
  python extract_docs.py --rut 89.862.200-2 --desde 2026-01-01
  python extract_docs.py --rut 89.862.200-2 --limit 5 --dry-run

Baixa os PDFs via link_download, extrai texto com pdfplumber e salva
em cmf_docs.texto_extraido. Marca extracao_falhou=True se falhar.
"""
import argparse
import io
import sys
import time
from datetime import date
from pathlib import Path

import httpx
import pdfplumber

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}
REQUEST_DELAY_S = 1.5
MAX_PAGES_PDF = 30  # extrai no máximo 30 páginas por doc


def fetch_pdf_text(url: str) -> str:
    r = httpx.get(url, headers=HEADERS, timeout=30, follow_redirects=True)
    r.raise_for_status()
    with pdfplumber.open(io.BytesIO(r.content)) as pdf:
        pages = pdf.pages[:MAX_PAGES_PDF]
        parts = []
        for page in pages:
            text = page.extract_text()
            if text:
                parts.append(text.strip())
        return "\n\n".join(parts)


def get_pending_docs(conn, rut: str, desde: date, limit: int, tipo: str = ""):
    tipo_filter = "AND tipo = %s" if tipo else ""
    params = [rut, desde]
    if tipo:
        params.append(tipo)
    params.append(limit)
    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT id, fecha, tipo, descripcion, link_download
            FROM cmf_docs
            WHERE rut_empresa = %s
              AND fecha >= %s
              AND link_download IS NOT NULL
              AND texto_extraido IS NULL
              AND (extracao_falhou IS NULL OR extracao_falhou = FALSE)
              {tipo_filter}
            ORDER BY fecha DESC
            LIMIT %s
            """,
            params,
        )
        return cur.fetchall()


def mark_extracted(conn, doc_id: str, texto: str):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE cmf_docs SET texto_extraido = %s, extracao_falhou = FALSE WHERE id = %s",
            (texto, doc_id),
        )
    conn.commit()


def mark_failed(conn, doc_id: str):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE cmf_docs SET extracao_falhou = TRUE WHERE id = %s",
            (doc_id,),
        )
    conn.commit()


def extract_for_rut(conn, rut: str, ticker: str, desde: date, limit: int,
                    tipo: str, dry_run: bool) -> tuple[int, int]:
    """Extrai documentos pendentes para um RUT. Retorna (ok, falhou)."""
    docs = get_pending_docs(conn, rut, desde, limit, tipo)
    tipo_label = f" [{tipo}]" if tipo else ""
    print(f"\n→ {ticker} ({rut}){tipo_label}: {len(docs)} pendentes")

    ok = falhou = 0
    for doc_id, fecha, doc_tipo, descricao, link in docs:
        print(f"  [{fecha}] {descricao[:70]}")
        if dry_run:
            print("  [dry-run] pulando")
            continue
        try:
            texto = fetch_pdf_text(link)
            print(f"  OK — {len(texto):,} chars")
            mark_extracted(conn, doc_id, texto)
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
    args = parser.parse_args()

    desde = date.fromisoformat(args.desde)
    conn = get_db()

    if args.all_companies:
        from utils import load_watchlist
        watchlist = load_watchlist()
        total_ok = total_falhou = 0
        for rut, info in watchlist.items():
            ok, falhou = extract_for_rut(
                conn, rut, info["ticker"], desde, args.limit, args.tipo, args.dry_run
            )
            total_ok += ok
            total_falhou += falhou
        conn.close()
        print(f"\nTotal: {total_ok} OK, {total_falhou} falhas.")
    else:
        from utils import load_watchlist
        watchlist = load_watchlist()
        ticker = watchlist.get(args.rut, {}).get("ticker", args.rut)
        ok, falhou = extract_for_rut(
            conn, args.rut, ticker, desde, args.limit, args.tipo, args.dry_run
        )
        conn.close()
        print(f"\nConcluído: {ok} OK, {falhou} falhas.")


if __name__ == "__main__":
    main()
