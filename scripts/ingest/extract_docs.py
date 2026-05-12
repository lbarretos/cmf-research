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


def get_pending_docs(conn, rut: str, desde: date, limit: int):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, fecha, tipo, descripcion, link_download
            FROM cmf_docs
            WHERE rut_empresa = %s
              AND fecha >= %s
              AND link_download IS NOT NULL
              AND texto_extraido IS NULL
              AND (extracao_falhou IS NULL OR extracao_falhou = FALSE)
            ORDER BY fecha DESC
            LIMIT %s
            """,
            (rut, desde, limit),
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rut", required=True)
    parser.add_argument("--desde", default=f"{date.today().year}-01-01")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--dry-run", action="store_true", help="Não salva no banco")
    args = parser.parse_args()

    desde = date.fromisoformat(args.desde)
    conn = get_db()

    docs = get_pending_docs(conn, args.rut, desde, args.limit)
    print(f"Documentos pendentes ({args.rut}, desde {desde}): {len(docs)}")

    ok = falhou = 0
    for doc_id, fecha, tipo, descricao, link in docs:
        print(f"\n  [{fecha}] {descricao[:80]}")
        print(f"  {link}")
        if args.dry_run:
            print("  [dry-run] pulando extração")
            continue
        try:
            texto = fetch_pdf_text(link)
            char_count = len(texto)
            preview = texto[:300].replace("\n", " ")
            print(f"  OK — {char_count} chars extraídos")
            print(f"  Preview: {preview}...")
            mark_extracted(conn, doc_id, texto)
            ok += 1
        except Exception as e:
            print(f"  ERRO: {e}", file=sys.stderr)
            mark_failed(conn, doc_id)
            falhou += 1
        time.sleep(REQUEST_DELAY_S)

    conn.close()
    print(f"\nConcluído: {ok} OK, {falhou} falhas.")


if __name__ == "__main__":
    main()
