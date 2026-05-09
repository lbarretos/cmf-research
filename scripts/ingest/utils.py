"""
Helpers compartilhados: conexão Neon (PostgreSQL) e carregamento da watchlist.
"""
import csv
import hashlib
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

load_dotenv(Path(__file__).parents[2] / ".env")

WATCHLIST_PATH = Path(__file__).parents[2] / "watchlist_cl.csv"

MAX_PAGES = 50  # guarda contra loop infinito no scraper


def load_watchlist() -> dict[str, dict]:
    """Retorna dict rut -> {ticker, nome_cmf, setor}."""
    watchlist = {}
    with open(WATCHLIST_PATH, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            watchlist[row["rut"]] = {
                "ticker":   row["ticker"],
                "nome_cmf": row["nome_cmf"],
                "setor":    row["setor"],
            }
    return watchlist


def watchlist_ruts() -> list[str]:
    return list(load_watchlist().keys())


def get_db():
    """Abre e retorna conexão psycopg2 para o Neon PostgreSQL."""
    url = os.environ.get("NEON_DATABASE_URL")
    if not url:
        print("ERRO: NEON_DATABASE_URL não configurado.", file=sys.stderr)
        sys.exit(1)
    try:
        conn = psycopg2.connect(url)
        return conn
    except psycopg2.OperationalError as e:
        print(f"ERRO: não foi possível conectar ao Neon — {e}", file=sys.stderr)
        sys.exit(1)


def upsert(conn, table: str, rows: list[dict], conflict_col: str, batch: int = 500):
    """
    Faz INSERT ... ON CONFLICT DO UPDATE para uma lista de dicts.
    Equivalente ao .upsert() do supabase-py.
    """
    if not rows:
        return 0
    cols = list(rows[0].keys())
    placeholders = ", ".join(["%s"] * len(cols))
    updates = ", ".join(
        f"{c} = EXCLUDED.{c}" for c in cols if c != conflict_col
    )
    sql = (
        f"INSERT INTO {table} ({', '.join(cols)}) "
        f"VALUES ({placeholders}) "
        f"ON CONFLICT ({conflict_col}) DO UPDATE SET {updates}"
    )
    total = 0
    with conn.cursor() as cur:
        for i in range(0, len(rows), batch):
            chunk = rows[i : i + batch]
            psycopg2.extras.execute_batch(
                cur, sql, [tuple(r[c] for c in cols) for r in chunk]
            )
            total += len(chunk)
    conn.commit()
    return total


def make_id(*parts: str) -> str:
    """Gera ID determinístico (MD5[:16]) a partir de campos do registro."""
    raw = "||".join(str(p) for p in parts)
    return hashlib.md5(raw.encode()).hexdigest()[:16]
