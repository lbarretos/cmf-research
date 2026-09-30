"""
Ingest do Registro de Directores, Administradores, Liquidadores e Gerentes da CMF — pestania=46 e 47.

Endpoints:
  - pestania=46: Directores, administradores e liquidadores
  - pestania=47: Gerentes e executivos principais

Armazena em cmf_directores_ejecutivos:
  rut_empresa, ticker, tipo_persona, rut_pessoa, nombre, cargo,
  cargo_ejecutivo_principal, es_ejecutivo_principal, fecha_nombramiento

Uso:
  python scripts/ingest/ingest_directores.py              # todas as empresas da watchlist
  python scripts/ingest/ingest_directores.py --rut 93.007.000-9
  python scripts/ingest/ingest_directores.py --dry-run
"""
import argparse
import sys
import time
from pathlib import Path
from typing import Dict, List
from urllib.parse import urlencode

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, make_id, upsert, http_get
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL

REQUEST_DELAY_S = 0.8


def fetch_directores_e_gerentes(rut: str, params: dict, ticker: str = "") -> List[Dict]:
    """
    Baixa e extrai membros do conselho e executivos principais de uma empresa.
    """
    registros: List[Dict] = []

    # 1. Directores, administradores e liquidadores (pestania=46)
    url_dir = ENTITY_URL + "?" + urlencode({**params, "pestania": "46"})
    r_dir = http_get(url_dir, headers=HEADERS, timeout=20)
    if r_dir.status_code == 200:
        soup = BeautifulSoup(r_dir.text, "html.parser")
        table = soup.find("table")
        if table:
            rows = table.find_all("tr")
            for tr in rows[1:]:
                cols = [td.get_text(strip=True) for td in tr.find_all(["th", "td"])]
                if len(cols) >= 4:
                    rut_p = cols[0]
                    nome = cols[1]
                    cargo = cols[2]
                    fecha = cols[3]
                    if not rut_p or not nome:
                        continue

                    # Identifica tipo
                    cargo_upper = cargo.upper()
                    if "LIQUIDADOR" in cargo_upper:
                        tipo = "LIQUIDADOR"
                    elif "ADMINISTRADOR" in cargo_upper:
                        tipo = "ADMINISTRADOR"
                    else:
                        tipo = "DIRECTOR"

                    doc_id = make_id(rut, tipo, rut_p, cargo, fecha)
                    registros.append({
                        "id": doc_id,
                        "rut_empresa": rut,
                        "ticker": ticker,
                        "tipo_persona": tipo,
                        "rut_persona": rut_p,
                        "nombre": nome,
                        "cargo": cargo,
                        "cargo_ejecutivo_principal": None,
                        "es_ejecutivo_principal": 0,
                        "fecha_nombramiento": fecha,
                    })

    # 2. Gerentes e executivos principais (pestania=47)
    url_ger = ENTITY_URL + "?" + urlencode({**params, "pestania": "47"})
    r_ger = http_get(url_ger, headers=HEADERS, timeout=20)
    if r_ger.status_code == 200:
        soup = BeautifulSoup(r_ger.text, "html.parser")
        table = soup.find("table")
        if table:
            rows = table.find_all("tr")
            for tr in rows[1:]:
                cols = [td.get_text(strip=True) for td in tr.find_all(["th", "td"])]
                if len(cols) >= 4:
                    rut_p = cols[0]
                    nome = cols[1]
                    cargo = cols[2]
                    cargo_ejec = cols[3] if len(cols) >= 5 else None
                    fecha = cols[4] if len(cols) >= 5 else cols[3]
                    if not rut_p or not nome:
                        continue

                    tipo = "EJECUTIVO"
                    doc_id = make_id(rut, tipo, rut_p, cargo, fecha, cargo_ejec or "")
                    registros.append({
                        "id": doc_id,
                        "rut_empresa": rut,
                        "ticker": ticker,
                        "tipo_persona": tipo,
                        "rut_persona": rut_p,
                        "nombre": nome,
                        "cargo": cargo,
                        "cargo_ejecutivo_principal": cargo_ejec,
                        "es_ejecutivo_principal": 1,
                        "fecha_nombramiento": fecha,
                    })

    return registros


def main():
    parser = argparse.ArgumentParser(description="Ingest de directores e executivos da CMF (pestania=46 e 47)")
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

    print(f"Iniciando ingest de directores e gerentes para {len(target)} empresas...")
    conn = get_db() if not args.dry_run else None

    total_pessoas = 0
    for i, (rut, info) in enumerate(target.items(), 1):
        ticker = info["ticker"]
        print(f"[{i}/{len(target)}] {ticker} ({rut})...", end=" ", flush=True)

        params = get_entity_params(rut)
        if not params:
            print("entidade não encontrada no CMF")
            time.sleep(REQUEST_DELAY_S)
            continue

        try:
            pessoas = fetch_directores_e_gerentes(rut, params, ticker=ticker)
            if not pessoas:
                print("sem registros")
            elif args.dry_run:
                dirs = [p for p in pessoas if p["tipo_persona"] == "DIRECTOR"]
                execs = [p for p in pessoas if p["tipo_persona"] == "EJECUTIVO"]
                print(f"[dry-run] {len(dirs)} diretores | {len(execs)} executivos")
                for p in pessoas[:3]:
                    print(f"    {p['tipo_persona']}: {p['nombre']} ({p['cargo']}) — {p['fecha_nombramiento']}")
                total_pessoas += len(pessoas)
            else:
                upsert(conn, "cmf_directores_ejecutivos", pessoas, conflict_col="id")
                conn.commit()
                dirs = len([p for p in pessoas if p["tipo_persona"] == "DIRECTOR"])
                execs = len([p for p in pessoas if p["tipo_persona"] == "EJECUTIVO"])
                print(f"OK ({dirs} diretores, {execs} executivos)")
                total_pessoas += len(pessoas)
        except Exception as e:
            print(f"ERRO: {e}")

        time.sleep(REQUEST_DELAY_S)

    if conn:
        conn.close()
    print(f"\nFinalizado: {total_pessoas} registros de governança processados.")


if __name__ == "__main__":
    main()
