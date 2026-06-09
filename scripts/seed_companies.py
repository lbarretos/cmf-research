"""
Popula a tabela companies_cl com os dados da watchlist_cl.csv.
Usar: python scripts/seed_companies.py
"""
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
            info.get("country", "CL"),
        ))

    cur = conn.cursor()
    for rut, ticker, nome, setor, status, country in rows:
        cur.execute(
            """INSERT INTO companies_cl (rut, ticker, nome_cmf, setor, status, country)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT (rut) DO UPDATE SET
                 ticker   = excluded.ticker,
                 nome_cmf = excluded.nome_cmf,
                 setor    = excluded.setor,
                 status   = excluded.status,
                 country  = excluded.country""",
            (rut, ticker, nome, setor, status, country),
        )
        print(f"  {ticker} ({rut})")
    cur.close()

    conn.commit()
    conn.close()
    print(f"\n{len(rows)} empresas upserted em companies_cl.")

if __name__ == "__main__":
    main()
