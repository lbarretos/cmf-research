"""
Ingest de Actas de Juntas (Ordinarias e Extraordinarias) da CMF Chile.

Endpoint: GET entidad.php?...&pestania=78&tipo_junta=O&tipo_documento=A
Retorna 1 link por empresa: a ata mais recente celebrada.

- pestania=78 + tipo_junta=O → Acta Junta Ordinaria
- pestania=79 + tipo_junta=E → Acta Junta Extraordinaria

Cobertura (verificada mai/2026): todas as 88 empresas da watchlist têm Acta Ordinaria
via pestania=78. 10 empresas não têm Acta Extraordinaria arquivada via pestania=79
(ANDINA, ENAEX, CAP, FORUS, BESALCO, SONDA, ELECMETAL, INVERCAP, SOCOVESA, FEPASA).
Para elas, o script loga um aviso mas continua sem erro.
"""
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

import httpx
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, make_id, upsert
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL, CMF_BASE

REQUEST_DELAY_S = 1.5

JUNTAS = [
    ("78", "O", "Acta Junta Ordinaria"),
    ("79", "E", "Acta Junta Extraordinaria"),
]

_DATE_PATTERN = re.compile(r"(\d{2}/\d{2}/\d{4})")


def _parse_fecha(text: str) -> Optional[datetime.date]:
    m = _DATE_PATTERN.search(text)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%d/%m/%Y").date()
    except ValueError:
        return None


def fetch_acta(rut: str, pestania: str, tipo_junta: str) -> Optional[dict]:
    """
    Retorna dict {fecha, tipo, descripcion, link_download} ou None.
    Faz GET para pestania=78/79 com tipo_junta=O/E&tipo_documento=A.
    """
    params = get_entity_params(rut)
    if not params:
        return None

    url = ENTITY_URL + "?" + urlencode({
        **params,
        "pestania": pestania,
        "tipo_junta": tipo_junta,
        "tipo_documento": "A",
    })

    r = httpx.get(url, headers=HEADERS, timeout=20, follow_redirects=True)
    soup = BeautifulSoup(r.text, "html.parser")

    link = soup.find("a", href=lambda h: h and "ver_sgd" in h)
    if not link:
        return None

    text = link.get_text(strip=True)
    href = link["href"]
    link_url = CMF_BASE + href if href.startswith("/") else href
    fecha = _parse_fecha(text)
    if not fecha:
        return None

    tipo_label = JUNTAS[[p[0] for p in JUNTAS].index(pestania)][2]
    return {
        "fecha": fecha,
        "tipo": tipo_label,
        "descripcion": text,
        "link_download": link_url,
    }


def main():
    conn = get_db()
    watchlist = load_watchlist()
    found = 0
    skipped = 0

    for rut, info in watchlist.items():
        ticker = info["ticker"]
        print(f"\n→ {ticker} ({rut})")

        for pestania, tipo_junta, tipo_label in JUNTAS:
            try:
                doc = fetch_acta(rut, pestania, tipo_junta)
            except Exception as e:
                print(f"  ERRO {tipo_label}: {e}", file=sys.stderr)
                continue

            if not doc:
                print(f"  {tipo_label}: sem ata arquivada via pestania={pestania}")
                skipped += 1
                time.sleep(REQUEST_DELAY_S)
                continue

            print(f"  {tipo_label}: {doc['fecha']} — {doc['descripcion'][:60]}")

            row = {
                "id": make_id(rut, str(doc["fecha"]), doc["tipo"], doc["descripcion"][:200]),
                "rut_empresa": rut,
                "ticker": ticker,
                "fecha": doc["fecha"].isoformat() if hasattr(doc["fecha"], "isoformat") else doc["fecha"],
                "tipo": doc["tipo"],
                "descripcion": doc["descripcion"],
                "link_download": doc["link_download"],
            }
            upsert(conn, "cmf_docs", [row], conflict_col="id")
            conn.commit()
            found += 1
            time.sleep(REQUEST_DELAY_S)

    conn.close()
    print(f"\nConcluído: {found} ata(s) upsertadas, {skipped} empresa(s) sem ata no canal padrão.")


if __name__ == "__main__":
    main()
