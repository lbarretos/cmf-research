"""
Helpers compartilhados: conexão Neon (PostgreSQL) e carregamento da watchlist.
"""
import csv
import hashlib
import os
import sys
from pathlib import Path
from typing import Dict, List

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

load_dotenv(Path(__file__).parents[2] / ".env")

WATCHLIST_PATH = Path(__file__).parents[2] / "watchlist_cl.csv"

MAX_PAGES = 50  # guarda contra loop infinito no scraper


def load_watchlist(skip_pending: bool = True) -> Dict:
    """
    Retorna dict rut -> {ticker, nome_cmf, setor, status_cmf}.
    Por padrão ignora empresas com status_cmf=PENDENTE.
    """
    watchlist = {}
    with open(WATCHLIST_PATH, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            status = row.get("status_cmf", "ATIVO").strip().upper()
            if skip_pending and status == "PENDENTE":
                continue
            watchlist[row["rut"]] = {
                "ticker":     row["ticker"],
                "nome_cmf":   row["nome_cmf"],
                "setor":      row["setor"],
                "status_cmf": status,
            }
    return watchlist


def watchlist_ruts() -> List:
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


def upsert(conn, table: str, rows: List, conflict_col: str, batch: int = 500):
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


def make_id(*parts) -> str:
    """Gera ID determinístico (MD5[:16]) a partir de campos do registro."""
    raw = "||".join(str(p) for p in parts)
    return hashlib.md5(raw.encode()).hexdigest()[:16]
