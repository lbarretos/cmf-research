"""
Ingest de dados de constituição legal da CMF Chile — pestania=2.

Endpoint: GET entidad.php?...&pestania=2
Armazena dados cadastrais em cmf_constitucion_legal (escritura, notaria, registro, fojas, data).

Uso:
  python scripts/ingest/ingest_constitucion.py              # todas as empresas da watchlist
  python scripts/ingest/ingest_constitucion.py --rut 93.007.000-9
  python scripts/ingest/ingest_constitucion.py --dry-run
"""
import argparse
import sys
import time
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import urlencode

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, upsert, http_get
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL

REQUEST_DELAY_S = 0.8

_FIELD_MAP = {
    "razón social": "razon_social",
    "razon social": "razon_social",
    "notaría": "notaria",
    "notaria": "notaria",
    "de": "ciudad_notaria",
    "fecha de escritura": "fecha_escritura",
    "inscripción en registro de comercio de": "registro_comercio_ciudad",
    "inscripcion en registro de comercio de": "registro_comercio_ciudad",
    "a fojas": "fojas",
    "número": "numero",
    "numero": "numero",
    "fecha": "fecha_registro",
    "publicación en diario oficial": "publicacion_diario_oficial",
    "publicacion en diario oficial": "publicacion_diario_oficial",
    "domicilio señalado en estatutos": "domicilio_estatutos",
    "domicilio senalado en estatutos": "domicilio_estatutos",
    "organismo que autorizó existencia": "organismo_autorizo",
    "organismo que autorizo existencia": "organismo_autorizo",
    "nro. decreto o resolución": "nro_decreto_resolucion",
    "nro. decreto o resolucion": "nro_decreto_resolucion",
}


def fetch_constitucion(rut: str, params: dict, ticker: str = "") -> Optional[Dict]:
    """Baixa e extrai dados cadastrais de constituição legal de uma empresa."""
    url = ENTITY_URL + "?" + urlencode({**params, "pestania": "2"})
    r = http_get(url, headers=HEADERS, timeout=20)
    if r.status_code != 200:
        return None

    soup = BeautifulSoup(r.text, "html.parser")
    table = soup.find("table")
    if not table:
        return None

    record = {
        "rut_empresa": rut,
        "ticker": ticker,
        "razon_social": None,
        "notaria": None,
        "ciudad_notaria": None,
        "fecha_escritura": None,
        "registro_comercio_ciudad": None,
        "fojas": None,
        "numero": None,
        "fecha_registro": None,
        "publicacion_diario_oficial": None,
        "domicilio_estatutos": None,
        "organismo_autorizo": None,
        "nro_decreto_resolucion": None,
    }

    found_any = False
    for tr in table.find_all("tr"):
        cells = [td.get_text(strip=True) for td in tr.find_all(["th", "td"])]
        if len(cells) >= 2:
            key_clean = " ".join(cells[0].lower().split())
            val = cells[1].strip() or None
            mapped_col = _FIELD_MAP.get(key_clean)
            if mapped_col:
                record[mapped_col] = val
                found_any = True

    return record if found_any else None


def main():
    parser = argparse.ArgumentParser(description="Ingest de constituição legal da CMF (pestania=2)")
    parser.add_argument("--rut", help="Processa apenas este RUT")
    parser.add_argument("--dry-run", action="store_true", help="Mostra extração sem salvar")
    args = parser.parse_args()

    watchlist = load_watchlist()
    if args.rut:
        if args.rut not in watchlist:
            print(f"RUT {args.rut} não está na watchlist.")
            sys.exit(1)
        target = {args.rut: watchlist[args.rut]}
    else:
        target = watchlist

    print(f"Iniciando ingest de constituição legal para {len(target)} empresas...")
    conn = get_db() if not args.dry_run else None

    total_salvos = 0
    for i, (rut, info) in enumerate(target.items(), 1):
        ticker = info["ticker"]
        print(f"[{i}/{len(target)}] {ticker} ({rut})...", end=" ", flush=True)

        params = get_entity_params(rut)
        if not params:
            print("entidade não encontrada no CMF")
            time.sleep(REQUEST_DELAY_S)
            continue

        try:
            record = fetch_constitucion(rut, params, ticker=ticker)
            if not record:
                print("sem dados de constituição")
            elif args.dry_run:
                print(f"[dry-run] Escritura: {record['fecha_escritura']} | Notaría: {record['notaria']}")
                total_salvos += 1
            else:
                upsert(conn, "cmf_constitucion_legal", [record], conflict_col="rut_empresa")
                conn.commit()
                print(f"OK (Escritura: {record['fecha_escritura']}, Notaría: {record['notaria']})")
                total_salvos += 1
        except Exception as e:
            print(f"ERRO: {e}")

        time.sleep(REQUEST_DELAY_S)

    if conn:
        conn.close()
    print(f"\nFinalizado: {total_salvos} empresas com constituição legal processadas.")


if __name__ == "__main__":
    main()
