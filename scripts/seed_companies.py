"""
Popula a tabela companies_cl com os dados da watchlist_cl.csv.
Usar: python scripts/seed_companies.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "ingest"))
from utils import get_db, load_watchlist

def main():
    conn = get_db()
    watchlist = load_watchlist()

    rows = []
    for rut, info in watchlist.items():
        rows.append((
            rut,
            info["ticker"],
            info["nome_cmf"],
            info["setor"],
            info.get("status", "ATIVO"),
        ))

    with conn.cursor() as cur:
        for rut, ticker, nome, setor, status in rows:
            cur.execute(
                """INSERT INTO companies_cl (rut, ticker, nome_cmf, setor, status)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (rut) DO UPDATE SET
                     ticker   = EXCLUDED.ticker,
                     nome_cmf = EXCLUDED.nome_cmf,
                     setor    = EXCLUDED.setor,
                     status   = EXCLUDED.status""",
                (rut, ticker, nome, setor, status),
            )
            print(f"  {ticker} ({rut})")

    conn.commit()
    conn.close()
    print(f"\n{len(rows)} empresas upserted em companies_cl.")

if __name__ == "__main__":
    main()
