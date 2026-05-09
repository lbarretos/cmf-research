"""
Ingest de Sanções CMF Chile.
Fonte: https://www.cmfchile.cl/institucional/sanciones/sanciones_mercados_entidad.php

PENDENTE — PRE-FLIGHT: verificar se a tabela de sanções é HTML estático
ou carregada via AJAX. Se HTML estático, httpx + BeautifulSoup4 funciona diretamente.
"""
import time

import httpx
from bs4 import BeautifulSoup

from utils import get_db, load_watchlist, make_id, upsert

SANCIONES_URL = (
    "https://www.cmfchile.cl/institucional/sanciones/sanciones_mercados_entidad.php"
)
REQUEST_DELAY_S = 1.5


def download_sanciones() -> list[dict]:
    """
    Baixa a tabela pública de sanções CMF.
    IMPLEMENTAR após verificar estrutura HTML no pre-flight.

    A tabela provavelmente tem colunas:
        entidade_sancionada, rut_sancionado, fecha_sancion, tipo_sancion, monto, descripcion
    """
    # TODO: substituir por parsing real após inspecionar o HTML
    raise NotImplementedError(
        "Pre-flight necessário. "
        "Abra https://www.cmfchile.cl/institucional/sanciones/sanciones_mercados_entidad.php "
        "e verifique a estrutura da tabela HTML."
    )


def process(raw: list[dict], watchlist_ruts: set[str]) -> list[dict]:
    rows = []
    for item in raw:
        rut_san = item.get("rut_sancionado", "")
        rows.append({
            "id":                   make_id(rut_san, item.get("fecha_sancion", ""), item.get("descripcion", "")[:100]),
            "entidade_sancionada":  item.get("entidade_sancionada"),
            "rut_sancionado":       rut_san or None,
            "rut_empresa_watchlist": rut_san if rut_san in watchlist_ruts else None,
            "es_watchlist":         rut_san in watchlist_ruts,
            "fecha_sancion":        item.get("fecha_sancion") or None,
            "tipo_sancion":         item.get("tipo_sancion") or None,
            "monto_clp":            item.get("monto_clp") or None,
            "descripcion":          item.get("descripcion") or None,
        })
    return rows


def main():
    conn = get_db()
    watchlist = load_watchlist()
    watchlist_ruts = set(watchlist.keys())

    print("→ Baixando tabela de sanções CMF...")
    try:
        raw = download_sanciones()
    except NotImplementedError as e:
        print(f"  PENDENTE: {e}")
        return

    rows = process(raw, watchlist_ruts)
    n = upsert(conn, "cmf_sanciones", rows, conflict_col="id")
    print(f"  {n} sanções upserted")

    conn.close()
    print("Ingest concluído.")


if __name__ == "__main__":
    main()
