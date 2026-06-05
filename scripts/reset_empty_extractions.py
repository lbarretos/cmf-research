"""
Reseta documentos com texto_extraido = '' de volta para NULL,
permitindo que sejam re-processados pelo extrator com OCR.

Uso:
  python scripts/reset_empty_extractions.py --dry-run   # prévia sem salvar
  python scripts/reset_empty_extractions.py             # executa de fato
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "ingest"))
from utils import get_db


def main():
    parser = argparse.ArgumentParser(
        description="Reseta texto_extraido='' para NULL, habilitando re-extração com OCR."
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Mostra o que seria resetado sem executar o UPDATE"
    )
    args = parser.parse_args()

    conn = get_db()

    total = conn.execute(
        "SELECT COUNT(*) FROM cmf_docs WHERE texto_extraido = ''"
    ).fetchone()[0]

    amostra = conn.execute("""
        SELECT ticker, fecha, substr(descripcion, 1, 60) AS desc
        FROM cmf_docs
        WHERE texto_extraido = ''
        ORDER BY fecha DESC
        LIMIT 10
    """).fetchall()

    print(f"Documentos com texto_extraido vazio: {total:,}")
    if total == 0:
        print("Nada a resetar.")
        conn.close()
        return

    print("\nAmostra (10 mais recentes):")
    for row in amostra:
        print(f"  {row[0]:15} {row[1]}  {row[2]}")

    if args.dry_run:
        print(f"\n[dry-run] {total:,} docs seriam resetados para NULL. Nenhuma alteração feita.")
        conn.close()
        return

    print(f"\nResetando {total:,} documentos...")
    conn.execute("""
        UPDATE cmf_docs
        SET texto_extraido = NULL,
            extracao_falhou = 0,
            metodo_extracao = NULL
        WHERE texto_extraido = ''
    """)
    conn.commit()
    conn.close()
    print(f"OK — {total:,} documentos resetados para NULL.")
    print("Próximo passo: rodar extract_docs.py --all para re-extrair com OCR.")


if __name__ == "__main__":
    main()
