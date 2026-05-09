"""
Executa todas as migrations SQL contra o Neon PostgreSQL.
Uso: python scripts/run_migrations.py
"""
import os
import sys
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

load_dotenv(Path(__file__).parents[1] / ".env")

MIGRATIONS_DIR = Path(__file__).parents[1] / "migrations"


def main():
    url = os.environ.get("NEON_DATABASE_URL")
    if not url:
        print("ERRO: NEON_DATABASE_URL não definido em .env", file=sys.stderr)
        sys.exit(1)

    print(f"Conectando ao Neon...")
    conn = psycopg2.connect(url)
    conn.autocommit = True

    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not migration_files:
        print("Nenhuma migration encontrada em migrations/")
        return

    for f in migration_files:
        print(f"  Executando {f.name}...", end=" ")
        sql = f.read_text(encoding="utf-8")
        with conn.cursor() as cur:
            cur.execute(sql)
        print("OK")

    conn.close()
    print("\nTodas as migrations aplicadas com sucesso.")


if __name__ == "__main__":
    main()
