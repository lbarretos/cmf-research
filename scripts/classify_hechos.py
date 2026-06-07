"""
Backfill de classificação temática para hechos já no banco.

Classifica todos os cmf_docs com categoria IS NULL usando o classificador
de palavras-chave. Idempotente — pula docs já classificados.

Uso:
  python scripts/classify_hechos.py           # classifica todos os pendentes
  python scripts/classify_hechos.py --dry-run # mostra sem salvar
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "ingest"))
from utils import get_db
from classify_hecho import classificar


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    conn = get_db()
    pendentes = conn.execute(
        "SELECT id, descripcion FROM cmf_docs WHERE categoria IS NULL"
    ).fetchall()

    print(f"{len(pendentes)} docs sem categoria")

    if args.dry_run:
        from collections import Counter
        contagem: Counter = Counter()
        for doc_id, desc in pendentes:
            contagem[classificar(desc)] += 1
        print("Distribuição prévia:")
        for cat, n in sorted(contagem.items(), key=lambda x: -x[1]):
            print(f"  {cat}: {n}")
        return

    updates = [(classificar(desc), doc_id) for doc_id, desc in pendentes]
    conn.executemany("UPDATE cmf_docs SET categoria = ? WHERE id = ?", updates)
    conn.commit()
    conn.close()

    from collections import Counter
    contagem = Counter(cat for cat, _ in updates)
    print("Classificação concluída:")
    for cat, n in sorted(contagem.items(), key=lambda x: -x[1]):
        print(f"  {cat}: {n}")


if __name__ == "__main__":
    main()
