"""
Ingest de Hechos Esenciales da CMF Chile.

Endpoint: POST entidad.php?..&pestania=25 com formulario=hechos_e
A tabela de resultados tem colunas: Fecha-Hora, Número Documento, Entidad, Materia
Os links de download apontam para /sitio/aplic/serdoc/ver_sgd.php?s567=... (PDF direto)
"""
import json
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
from utils import get_db, load_watchlist, make_id, upsert, http_get, http_post
from classify_hecho import classificar

CMF_BASE = "https://www.cmfchile.cl"
SEARCH_URL = CMF_BASE + "/institucional/mercados/consulta_busqueda.php"
ENTITY_URL = CMF_BASE + "/institucional/mercados/entidad.php"
REQUEST_DELAY_S = 1.5
DIAS_PRIMEIRA_EXECUCAO = 5475  # 15 anos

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


_ENTITY_CACHE_FILE = Path(__file__).resolve().parents[2] / "data" / "cmf_entity_cache.json"
_ENTITY_CACHE_MEM: Dict[str, Dict] = {}


def load_entity_cache() -> Dict[str, Dict]:
    """Carrega o cache persistente de parâmetros de entidades da CMF."""
    global _ENTITY_CACHE_MEM
    if _ENTITY_CACHE_MEM:
        return _ENTITY_CACHE_MEM
    if _ENTITY_CACHE_FILE.exists():
        try:
            with open(_ENTITY_CACHE_FILE, "r", encoding="utf-8") as f:
                _ENTITY_CACHE_MEM = json.load(f)
        except Exception as e:
            print(f"AVISO: Falha ao ler cache de entidades ({e})", file=sys.stderr)
            _ENTITY_CACHE_MEM = {}
    return _ENTITY_CACHE_MEM


def save_entity_cache(cache: Dict[str, Dict]) -> None:
    """Salva atomicamente o cache de entidades em disco."""
    try:
        _ENTITY_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = _ENTITY_CACHE_FILE.with_suffix(".tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2, ensure_ascii=False)
        tmp_file.replace(_ENTITY_CACHE_FILE)
    except Exception as e:
        print(f"AVISO: Falha ao salvar cache de entidades ({e})", file=sys.stderr)


def get_entity_params(
    rut: str,
    max_retries: int = 3,
    retry_delay: float = 1.5,
    force_refresh: bool = False,
) -> Optional[Dict]:
    """
    Busca os parâmetros da URL da entidade no CMF via cache ou search endpoint.
    Retorna dict com mercado, rut, tipoentidad, vig, row, control etc.
    Inclui retries com backoff e fallback resiliente ao cache em caso de erro de rede.
    """
    cache = load_entity_cache()
    if not force_refresh and rut in cache:
        return cache[rut]

    last_error: Optional[Exception] = None
    for attempt in range(max_retries):
        if attempt > 0:
            time.sleep(retry_delay * (2 ** (attempt - 1)))
        try:
            r = http_get(
                SEARCH_URL,
                params={"entidad_web": "G", "valor": _rut_sin_dv(rut)},
                headers=HEADERS,
                timeout=20,
            )
            soup = BeautifulSoup(r.text, "html.parser")
            link = soup.find("a", href=lambda h: h and "entidad.php" in h)
            if link:
                href = link["href"]
                qs = parse_qs(urlparse(href).query)
                params = {k: v[0] for k, v in qs.items()}
                cache[rut] = params
                save_entity_cache(cache)
                return params
        except Exception as e:
            last_error = e

    # Fallback se CMF falhou mas temos parâmetros prévios em cache
    if rut in cache:
        print(f"  AVISO: Falha ao consultar CMF para {rut} ({last_error}), usando cache.", file=sys.stderr)
        return cache[rut]

    if last_error:
        print(f"  ERRO ao consultar parâmetros da entidade para {rut}: {last_error}", file=sys.stderr)
    return None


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

    r = http_post(url, data=post_data, headers=HEADERS, timeout=30)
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

    network_errors = 0
    data_errors = 0
    consecutive_failures = 0
    MAX_CONSECUTIVE_FAILURES = 10
    FAILURE_THRESHOLD = 0.15  # fail workflow only if >15% of companies fail
    RETRY_DELAYS = [5, 10]    # seconds between retry attempts (2 retries after first try)

    total = len(watchlist)

    for rut, info in watchlist.items():
        ticker = info["ticker"]
        print(f"\n→ {ticker} ({rut})")

        cur = conn.cursor()
        cur.execute(
            "SELECT ultima_data FROM cmf_ingest_state WHERE rut_empresa = ?",
            (rut,),
        )
        row = cur.fetchone()
        cur.close()

        if args.force_historical:
            dias = DIAS_PRIMEIRA_EXECUCAO
        elif row and row[0]:
            ultima = date.fromisoformat(row[0]) if isinstance(row[0], str) else row[0]
            dias = (date.today() - ultima).days + 10
        else:
            dias = DIAS_PRIMEIRA_EXECUCAO

        print(f"  Baixando últimos {dias} dias{' (force-historical)' if args.force_historical else ''}...")

        docs = None
        for attempt, delay in enumerate([0] + RETRY_DELAYS):
            if delay:
                time.sleep(delay)
            try:
                docs = download_hechos_por_rut(rut, dias=dias)
                break
            except (httpx.RemoteProtocolError, httpx.TimeoutException, httpx.ConnectError) as e:
                if attempt < len(RETRY_DELAYS):
                    print(f"  AVISO: {e} (tentativa {attempt + 1}/3, aguardando {RETRY_DELAYS[attempt]}s...)", file=sys.stderr)
                else:
                    print(f"  ERRO de rede: {e}", file=sys.stderr)
                    network_errors += 1
                    consecutive_failures += 1
                    if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                        print(
                            f"\nCircuit breaker: {MAX_CONSECUTIVE_FAILURES} falhas consecutivas de rede — portal CMF inacessível. Abortando.",
                            file=sys.stderr,
                        )
                        conn.close()
                        sys.exit(1)
            except Exception as e:
                # Erro inesperado (ex: bug de parsing HTML, mudança na estrutura do portal).
                # Não incrementa consecutive_failures — o circuit breaker é só para falhas de rede,
                # não para erros de parsing que seriam diagnosticados erroneamente como "portal inacessível".
                print(f"  ERRO inesperado: {e}", file=sys.stderr)
                network_errors += 1
                break

        if docs is None:
            time.sleep(REQUEST_DELAY_S)
            continue

        consecutive_failures = 0
        print(f"  {len(docs)} documentos encontrados")

        # Smoke test só na primeira execução (10 anos de histórico): empresa ativa
        # nunca deve ter zero hechos nos últimos 10 anos.
        if len(docs) == 0 and dias == DIAS_PRIMEIRA_EXECUCAO:
            print(f"  SMOKE TEST FALHOU: 0 docs para {rut}", file=sys.stderr)
            data_errors += 1
            time.sleep(REQUEST_DELAY_S)
            continue

        rows = [
            {
                "id": make_id(rut, str(doc["fecha"]), doc["tipo"], doc["descripcion"][:200]),
                "rut_empresa": rut,
                "ticker": ticker,
                "fecha": doc["fecha"].isoformat() if hasattr(doc["fecha"], "isoformat") else doc["fecha"],
                "tipo": doc["tipo"],
                "descripcion": doc["descripcion"],
                "link_download": doc["link_download"],
                "categoria": classificar(doc["descripcion"]),
            }
            for doc in docs
        ]

        if rows:
            upsert(conn, "cmf_docs", rows, conflict_col="id")
            conn.execute(
                """INSERT INTO cmf_ingest_state (rut_empresa, ultima_data)
                   VALUES (?, ?)
                   ON CONFLICT (rut_empresa) DO UPDATE SET ultima_data = excluded.ultima_data""",
                (rut, date.today().isoformat()),
            )
            conn.commit()
        elif row:
            # Execução incremental sem novos docs: atualizar data para evitar
            # re-consultar o mesmo janela na próxima execução.
            conn.execute(
                """INSERT INTO cmf_ingest_state (rut_empresa, ultima_data)
                   VALUES (?, ?)
                   ON CONFLICT (rut_empresa) DO UPDATE SET ultima_data = excluded.ultima_data""",
                (rut, date.today().isoformat()),
            )
            conn.commit()

        time.sleep(REQUEST_DELAY_S)

    conn.close()

    total_errors = network_errors + data_errors
    if network_errors:
        print(f"\n{network_errors} erro(s) de rede (portal CMF inacessível para essas empresas)", file=sys.stderr)
    if data_errors:
        print(f"{data_errors} empresa(s) com 0 documentos no smoke test (primeiro ingest)", file=sys.stderr)

    if total > 0 and total_errors / total > FAILURE_THRESHOLD:
        print(
            f"\nFalha crítica: {total_errors}/{total} empresas falharam ({100 * total_errors / total:.0f}% > threshold de {100 * FAILURE_THRESHOLD:.0f}%)",
            file=sys.stderr,
        )
        sys.exit(1)
    elif total_errors:
        print(f"\nIngest concluído com {total_errors} falha(s) não crítica(s) ({100 * total_errors / total:.0f}% ≤ threshold de {100 * FAILURE_THRESHOLD:.0f}%).")
    else:
        print("\nIngest concluído.")


if __name__ == "__main__":
    main()
