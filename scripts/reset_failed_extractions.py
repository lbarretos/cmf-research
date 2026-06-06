"""
Reseta documentos com extracao_falhou=1 (e texto_extraido=NULL) de volta para 0,
permitindo re-processamento com OCR disponível.

Uso:
  python scripts/reset_failed_extractions.py --dry-run
  python scripts/reset_failed_extractions.py
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "ingest"))
from utils import get_db


def main():
    parser = argparse.ArgumentParser(
        description="Reseta extracao_falhou=1 para 0 (docs sem texto), habilitando re-extração com OCR."
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="Mostra o que seria resetado sem executar o UPDATE")
    args = parser.parse_args()

    conn = get_db()

    total = conn.execute(
        "SELECT COUNT(*) FROM cmf_docs WHERE extracao_falhou = 1 AND texto_extraido IS NULL"
    ).fetchone()[0]

    amostra = conn.execute("""
        SELECT ticker, fecha, substr(descripcion, 1, 60) AS desc
        FROM cmf_docs
        WHERE extracao_falhou = 1 AND texto_extraido IS NULL
        ORDER BY fecha DESC
        LIMIT 10
    """).fetchall()

    print(f"Documentos com extracao_falhou=1 sem texto: {total:,}")
    if total == 0:
        print("Nada a resetar.")
        conn.close()
        return

    print("\nAmostra (10 mais recentes):")
    for row in amostra:
        print(f"  {row[0]:15} {row[1]}  {row[2]}")

    if args.dry_run:
        print(f"\n[dry-run] {total:,} docs seriam resetados. Nenhuma alteração feita.")
        conn.close()
        return

    print(f"\nResetando {total:,} documentos...")
    conn.execute(
        "UPDATE cmf_docs SET extracao_falhou = 0 WHERE extracao_falhou = 1 AND texto_extraido IS NULL"
    )
    conn.commit()
    conn.close()
    print(f"OK — {total:,} documentos resetados.")
    print("Próximo passo: rodar extract_docs.py --all para re-extrair com OCR.")


if __name__ == "__main__":
    main()
