"""
Ingest de Hechos Esenciales da CMF Chile.

PENDENTE — PRE-FLIGHT OBRIGATÓRIO antes de implementar:
  1. Abrir https://www.cmfchile.cl/portal/principal/613/w3-propertyname-815.html no Chrome
  2. DevTools → Network tab → pesquisar por um RUT (ex: 93007000)
  3. Identificar o endpoint XHR (JSON? HTML? Requer cookies?)
  4. Decidir: httpx (endpoint REST) ou playwright (JS execution necessária)
  5. Preencher download_hechos_por_rut() abaixo com a lógica real

Rode primeiro: python scripts/preflight/check_cmf_portal.py
"""
import time
from datetime import date, timedelta

import httpx

from utils import get_db, load_watchlist, make_id, upsert, MAX_PAGES

# Ajustar após pre-flight
CMF_BASE_URL = "https://www.cmfchile.cl"
REQUEST_DELAY_S = 1.5  # delay entre requests para não triggar rate limiting


def download_hechos_por_rut(rut: str, desde: date | None = None) -> list[dict]:
    """
    Baixa Hechos Esenciales de uma empresa pelo RUT.
    IMPLEMENTAR após pre-flight identificar o endpoint correto.

    Returns lista de dicts com campos:
        rut_empresa, fecha, tipo, descripcion, link_download
    """
    # TODO: substituir por chamada real ao endpoint identificado no pre-flight
    raise NotImplementedError(
        "Pre-flight necessário. "
        "Rode: python scripts/preflight/check_cmf_portal.py\n"
        "Depois preencha esta função com o endpoint correto."
    )


def process(raw: list[dict], rut: str, ticker: str) -> list[dict]:
    rows = []
    for item in raw:
        fecha_str = item.get("fecha") or item.get("date") or ""
        tipo = item.get("tipo") or item.get("type") or ""
        desc = item.get("descripcion") or item.get("description") or ""
        link = item.get("link_download") or item.get("url") or ""
        rows.append({
            "id":           make_id(rut, fecha_str, tipo, desc[:200]),
            "rut_empresa":  rut,
            "ticker":       ticker,
            "fecha":        fecha_str or None,
            "tipo":         tipo or None,
            "descripcion":  desc or None,
            "link_download": link or None,
        })
    return rows


def update_ingest_state(conn, rut: str, ultima_fecha: str | None):
    upsert(
        conn,
        "cmf_ingest_state",
        [{"rut_empresa": rut, "ultima_data": ultima_fecha}],
        conflict_col="rut_empresa",
    )


def main():
    conn = get_db()
    watchlist = load_watchlist()

    for rut, info in watchlist.items():
        ticker = info["ticker"]
        print(f"\n→ {ticker} ({rut})")
        try:
            raw = download_hechos_por_rut(rut)
        except NotImplementedError as e:
            print(f"  PENDENTE: {e}")
            break
        except Exception as e:
            print(f"  ERRO ao baixar {rut}: {e}")
            continue

        if not raw:
            print(f"  AVISO: 0 Hechos Esenciales para {rut} — verificar scraper")
            raise SystemExit(1)  # smoke test: falha se 0 docs

        rows = process(raw, rut, ticker)
        n = upsert(conn, "cmf_docs", rows, conflict_col="id")
        print(f"  {n} docs upserted")

        update_ingest_state(conn, rut, rows[-1]["fecha"] if rows else None)
        time.sleep(REQUEST_DELAY_S)

    conn.close()
    print("\nIngest concluído.")


if __name__ == "__main__":
    main()
