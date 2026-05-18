"""
Reseta documentos com extracao_falhou=TRUE (e texto_extraido=NULL) de volta para FALSE,
permitindo re-processamento com OCR disponível.

Uso:
  python scripts/reset_failed_extractions.py --dry-run
  python scripts/reset_failed_extractions.py
"""
import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).parents[1] / ".env")

_DB_URL = os.environ.get("NEON_DATABASE_URL", "")
_HTTP_URL = f"https://{urlparse(_DB_URL).hostname}/sql" if _DB_URL else ""


def _sql(query: str, params: list | None = None) -> list:
    resp = httpx.post(
        _HTTP_URL,
        json={"query": query, "params": params or []},
        headers={"Neon-Connection-String": _DB_URL, "Content-Type": "application/json"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("rows", [])


def main():
    parser = argparse.ArgumentParser(
        description="Reseta extracao_falhou=TRUE para FALSE (docs sem texto), habilitando re-extração com OCR."
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="Mostra o que seria resetado sem executar o UPDATE")
    args = parser.parse_args()

    if not _DB_URL:
        print("ERRO: NEON_DATABASE_URL não configurado.", file=sys.stderr)
        sys.exit(1)

    rows = _sql("SELECT COUNT(*) AS n FROM cmf_docs WHERE extracao_falhou = TRUE AND texto_extraido IS NULL")
    total = int(rows[0]["n"])

    amostra = _sql("""
        SELECT ticker, fecha::date AS fecha, LEFT(descripcion, 60) AS desc
        FROM cmf_docs
        WHERE extracao_falhou = TRUE AND texto_extraido IS NULL
        ORDER BY fecha DESC
        LIMIT 10
    """)

    print(f"Documentos com extracao_falhou=TRUE sem texto: {total:,}")
    if total == 0:
        print("Nada a resetar.")
        return

    print("\nAmostra (10 mais recentes):")
    for row in amostra:
        print(f"  {row['ticker']:15} {row['fecha']}  {row['desc']}")

    if args.dry_run:
        print(f"\n[dry-run] {total:,} docs seriam resetados. Nenhuma alteração feita.")
        return

    print(f"\nResetando {total:,} documentos...")
    _sql("""
        UPDATE cmf_docs
        SET extracao_falhou = FALSE
        WHERE extracao_falhou = TRUE AND texto_extraido IS NULL
    """)
    print(f"OK — {total:,} documentos resetados.")
    print("Próximo passo: rodar extract_docs.py --all para re-extrair com OCR.")


if __name__ == "__main__":
    main()
