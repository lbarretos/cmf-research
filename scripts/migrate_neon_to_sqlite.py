"""
Migra todos os dados do Neon PostgreSQL para o banco SQLite local.

Lê cada tabela em chunks via psycopg2 e insere no SQLite.
Preserva texto_extraido (PDFs já extraídos — re-OCR levaria dias).

Uso:
  python scripts/migrate_neon_to_sqlite.py
  python scripts/migrate_neon_to_sqlite.py --dry-run     # conta linhas, não migra
  python scripts/migrate_neon_to_sqlite.py --table cmf_docs  # migra só uma tabela
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv
import os

load_dotenv(Path(__file__).parents[1] / ".env")

sys.path.insert(0, str(Path(__file__).resolve().parent / "ingest"))
from utils import get_db, get_sqlite_path

CHUNK = 1000

# Mapeamento: tabela → coluna PK (para ON CONFLICT)
TABLES = {
    "companies_cl":    "rut",
    "cmf_docs":        "id",
    "cmf_ingest_state": "rut_empresa",
    "cmf_sanciones":   "id",
    "cmf_art20":       "id",
    "company_aliases": None,   # PK composta — usa INSERT OR IGNORE
}


def get_neon_conn():
    url = os.environ.get("NEON_DATABASE_URL")
    if not url:
        print("ERRO: NEON_DATABASE_URL não definido em .env", file=sys.stderr)
        sys.exit(1)
    return psycopg2.connect(url, cursor_factory=psycopg2.extras.RealDictCursor)


def table_exists_in_sqlite(sqlite_conn: sqlite3.Connection, table: str) -> bool:
    return sqlite_conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()[0] > 0


def migrate_table(pg_conn, sqlite_conn: sqlite3.Connection, table: str, pk: str, dry_run: bool):
    pg_cur = pg_conn.cursor()

    try:
        pg_cur.execute(f"SELECT COUNT(*) FROM {table}")
    except Exception as e:
        pg_conn.rollback()
        print(f"\n  {table}: tabela não existe no Neon ({e.__class__.__name__}), pulando")
        return
    total = pg_cur.fetchone()["count"]
    print(f"\n  {table}: {total:,} linhas no Neon", end="")

    if dry_run:
        print(" (dry-run, pulando)")
        return

    if not table_exists_in_sqlite(sqlite_conn, table):
        print(f" — tabela não existe no SQLite, execute run_migrations.py primeiro", file=sys.stderr)
        return

    # Para company_aliases (PK composta), usa INSERT OR IGNORE
    use_ignore = pk is None

    pg_cur.execute(f"SELECT * FROM {table} LIMIT 1")
    if pg_cur.fetchone() is None:
        print(" — vazia, pulando")
        return

    pg_cur.execute(f"SELECT * FROM {table}")

    inserted = skipped = 0
    batch = []

    def flush(batch):
        nonlocal inserted, skipped
        if not batch:
            return
        cols = list(batch[0].keys())
        placeholders = ", ".join(["?"] * len(cols))

        if use_ignore:
            sql = f"INSERT OR IGNORE INTO {table} ({', '.join(cols)}) VALUES ({placeholders})"
        else:
            updates = ", ".join(f"{c} = excluded.{c}" for c in cols if c != pk)
            sql = (
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders}) "
                f"ON CONFLICT ({pk}) DO UPDATE SET {updates}"
            )

        # Convert Postgres booleans/types to SQLite-friendly values
        from decimal import Decimal
        rows = []
        for row in batch:
            converted = []
            for col in cols:
                v = row[col]
                if isinstance(v, bool):
                    converted.append(1 if v else 0)
                elif isinstance(v, Decimal):
                    converted.append(float(v))
                elif hasattr(v, 'isoformat'):
                    converted.append(v.isoformat())
                else:
                    converted.append(v)
            rows.append(tuple(converted))

        sqlite_conn.executemany(sql, rows)
        inserted += len(batch)

    for row in pg_cur:
        batch.append(dict(row))
        if len(batch) >= CHUNK:
            flush(batch)
            batch = []
            print(".", end="", flush=True)

    flush(batch)
    sqlite_conn.commit()
    print(f"\n    → {inserted:,} linhas migradas")


def main():
    parser = argparse.ArgumentParser(description="Migra Neon → SQLite")
    parser.add_argument("--dry-run", action="store_true", help="Conta linhas, não migra")
    parser.add_argument("--table", help="Migra só essa tabela")
    args = parser.parse_args()

    db_path = get_sqlite_path()
    print(f"Destino SQLite: {db_path}")
    if not db_path.exists() and not args.dry_run:
        print("ERRO: banco SQLite não encontrado. Execute run_migrations.py primeiro.", file=sys.stderr)
        sys.exit(1)

    print("Conectando ao Neon...")
    pg_conn = get_neon_conn()

    sqlite_conn = get_db()
    sqlite_conn.execute("PRAGMA foreign_keys=OFF")

    if args.table and args.table not in TABLES:
        print(f"ERRO: tabela desconhecida: {args.table!r}. Opções: {', '.join(TABLES)}", file=sys.stderr)
        sys.exit(1)
    tables_to_migrate = TABLES if not args.table else {args.table: TABLES[args.table]}

    for table, pk in tables_to_migrate.items():
        migrate_table(pg_conn, sqlite_conn, table, pk, args.dry_run)

    if not args.dry_run:
        # Validação final: comparar contagens
        print("\n── Validação ──")
        pg_cur = pg_conn.cursor()
        all_ok = True
        for table in tables_to_migrate:
            try:
                pg_cur.execute(f"SELECT COUNT(*) FROM {table}")
                pg_count = pg_cur.fetchone()["count"]
            except Exception:
                pg_conn.rollback()
                print(f"  {table:25} (não existe no Neon, ignorado)")
                continue
            try:
                sq_count = sqlite_conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except Exception:
                sq_count = -1
            status = "OK" if pg_count == sq_count else "DIVERGE"
            if status != "OK":
                all_ok = False
            print(f"  {table:25} Neon={pg_count:6,}  SQLite={sq_count:6,}  {status}")

        if all_ok:
            print("\nMigração concluída com sucesso.")
        else:
            print("\nAVISO: algumas tabelas divergem. Verifique acima.", file=sys.stderr)
            sys.exit(1)

    pg_conn.close()
    sqlite_conn.execute("PRAGMA foreign_keys=ON")
    sqlite_conn.close()


if __name__ == "__main__":
    main()
