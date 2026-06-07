"""
Executa todas as migrations SQL contra o banco SQLite local.
Uso: python scripts/run_migrations.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "ingest"))
from utils import get_db, get_sqlite_path

MIGRATIONS_DIR = Path(__file__).parents[1] / "migrations" / "sqlite"


def main():
    db_path = get_sqlite_path()
    print(f"Banco: {db_path}")

    conn = get_db()
    conn.execute("PRAGMA foreign_keys=OFF")

    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not migration_files:
        print(f"Nenhuma migration encontrada em {MIGRATIONS_DIR}")
        return

    for f in migration_files:
        print(f"  Executando {f.name}...", end=" ")
        sql = f.read_text(encoding="utf-8")
        try:
            conn.executescript(sql)
            print("OK")
        except Exception as e:
            # ALTER TABLE ADD COLUMN lança erro se a coluna já existe — idempotente
            if "duplicate column" in str(e).lower():
                print("já existe (ok)")
            else:
                raise

    conn.execute("PRAGMA foreign_keys=ON")
    conn.commit()
    conn.close()
    print("\nTodas as migrations aplicadas com sucesso.")


if __name__ == "__main__":
    main()
