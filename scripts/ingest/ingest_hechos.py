"""
Ingest de Hechos Esenciales da CMF Chile.

Endpoint: POST entidad.php?..&pestania=25 com formulario=hechos_e
A tabela de resultados tem colunas: Fecha-Hora, Número Documento, Entidad, Materia
Os links de download apontam para /sitio/aplic/serdoc/ver_sgd.php?s567=... (PDF direto)
"""
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, make_id, upsert

CMF_BASE = "https://www.cmfchile.cl"
SEARCH_URL = CMF_BASE + "/institucional/mercados/consulta_busqueda.php"
ENTITY_URL = CMF_BASE + "/institucional/mercados/entidad.php"
REQUEST_DELAY_S = 1.5
DIAS_PRIMEIRA_EXECUCAO = 3650  # 10 anos

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}


def _rut_sin_dv(rut: str) -> str:
    """'93.007.000-9' → '93007000'"""
    return rut.replace(".", "").replace("-", "")[:-1]


def _rut_con_dv(rut: str) -> str:
    """'93.007.000-9' → '93007000-9'"""
    limpio = rut.replace(".", "")
    partes = limpio.split("-")
    return f"{partes[0]}-{partes[1]}"


def get_entity_params(rut: str) -> Optional[Dict]:
    """
    Busca os parâmetros da URL da entidade no CMF via search endpoint.
    Retorna dict com mercado, rut, tipoentidad, vig, row, control etc.
    """
    r = httpx.get(
        SEARCH_URL,
        params={"entidad_web": "G", "valor": _rut_sin_dv(rut)},
        headers=HEADERS,
        timeout=20,
        follow_redirects=True,
    )
    soup = BeautifulSoup(r.text, "html.parser")
    link = soup.find("a", href=lambda h: h and "entidad.php" in h)
    if not link:
        return None
    href = link["href"]
    qs = parse_qs(urlparse(href).query)
    return {k: v[0] for k, v in qs.items()}


def download_hechos_por_rut(rut: str, dias: int) -> List[Dict]:
    """
    Baixa Hechos Esenciales via POST para entidad.php?pestania=25.
    Retorna lista de dicts: fecha, tipo, descripcion, link_download.
    """
    params = get_entity_params(rut)
    if not params:
        print(f"  Entidade não encontrada para {rut}", file=sys.stderr)
        return []

    url = ENTITY_URL + "?" + urlencode(params) + "&pestania=25"

    post_data = {
        "dd": "###", "mm": "###", "aa": "###",
        "dd2": "###", "mm2": "###", "aa2": "###",
        "dias": str(dias),
        "rut": _rut_con_dv(rut),
        "formulario": "hechos_e",
        "entidad": "",
    }

    r = httpx.post(url, data=post_data, headers=HEADERS, timeout=30, follow_redirects=True)
    soup = BeautifulSoup(r.text, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    results = []
    for row in table.find_all("tr")[1:]:
        cells = row.find_all(["th", "td"])
        if len(cells) < 4:
            continue

        fecha_str = cells[0].get_text(strip=True)   # "17/03/2026 19:06:18"
        materia = cells[3].get_text(strip=True)

        try:
            fecha = datetime.strptime(fecha_str.split()[0], "%d/%m/%Y").date()
        except ValueError:
            continue

        link = row.find("a", href=True)
        link_url = None
        if link:
            href = re.sub(r"&t=\d+", "", link["href"])
            link_url = CMF_BASE + href if href.startswith("/") else href

        results.append({
            "fecha": fecha,
            "tipo": "Hecho Esencial",
            "descripcion": materia,
            "link_download": link_url,
        })

    return results


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--force-historical",
        action="store_true",
        help="Ignora cmf_ingest_state e força dias=3650 para todas as empresas "
             "(re-ingest completo do histórico de 10 anos).",
    )
    parser.add_argument(
        "--rut",
        default=None,
        help="Processa apenas este RUT (ex: 76.455.830-8).",
    )
    args = parser.parse_args()

    conn = get_db()
    watchlist = load_watchlist()
    if args.rut:
        if args.rut not in watchlist:
            print(f"ERRO: RUT {args.rut!r} não encontrado na watchlist.", file=sys.stderr)
            sys.exit(1)
        watchlist = {args.rut: watchlist[args.rut]}

    errors = 0

    for rut, info in watchlist.items():
        ticker = info["ticker"]
        print(f"\n→ {ticker} ({rut})")

        with conn.cursor() as cur:
            cur.execute(
                "SELECT ultima_data FROM cmf_ingest_state WHERE rut_empresa = %s",
                (rut,),
            )
            row = cur.fetchone()

        if args.force_historical:
            dias = DIAS_PRIMEIRA_EXECUCAO
        elif row and row[0]:
            dias = (date.today() - row[0]).days + 10
        else:
            dias = DIAS_PRIMEIRA_EXECUCAO

        print(f"  Baixando últimos {dias} dias{' (force-historical)' if args.force_historical else ''}...")
        try:
            docs = download_hechos_por_rut(rut, dias=dias)
        except Exception as e:
            print(f"  ERRO: {e}", file=sys.stderr)
            errors += 1
            continue

        print(f"  {len(docs)} documentos encontrados")

        # Smoke test só na primeira execução (10 anos de histórico): empresa ativa
        # nunca deve ter zero hechos nos últimos 10 anos.
        if len(docs) == 0 and dias == DIAS_PRIMEIRA_EXECUCAO:
            print(f"  SMOKE TEST FALHOU: 0 docs para {rut}", file=sys.stderr)
            errors += 1
            time.sleep(REQUEST_DELAY_S)
            continue

        rows = [
            {
                "id": make_id(rut, str(doc["fecha"]), doc["tipo"], doc["descripcion"][:200]),
                "rut_empresa": rut,
                "ticker": ticker,
                "fecha": doc["fecha"],
                "tipo": doc["tipo"],
                "descripcion": doc["descripcion"],
                "link_download": doc["link_download"],
            }
            for doc in docs
        ]

        if rows:
            upsert(conn, "cmf_docs", rows, conflict_col="id")
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO cmf_ingest_state (rut_empresa, ultima_data)
                       VALUES (%s, %s)
                       ON CONFLICT (rut_empresa) DO UPDATE SET ultima_data = EXCLUDED.ultima_data""",
                    (rut, date.today()),
                )
            conn.commit()
        elif row:
            # Execução incremental sem novos docs: atualizar data para evitar
            # re-consultar o mesmo janela na próxima execução.
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO cmf_ingest_state (rut_empresa, ultima_data)
                       VALUES (%s, %s)
                       ON CONFLICT (rut_empresa) DO UPDATE SET ultima_data = EXCLUDED.ultima_data""",
                    (rut, date.today()),
                )
            conn.commit()

        time.sleep(REQUEST_DELAY_S)

    conn.close()

    if errors:
        print(f"\n{errors} empresa(s) falharam no smoke test", file=sys.stderr)
        sys.exit(1)

    print("\nIngest concluído.")


if __name__ == "__main__":
    main()
