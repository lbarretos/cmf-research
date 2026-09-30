"""
Ingest de Demonstrações Financeiras de Filiais / Subsidiárias da CMF Chile — pestania=33.

Mapeia todas as subsidiárias que prestam demonstrações financeiras separadas para cada holding/empresa aberta.
Armazena metadados e links em `cmf_filiales_eeff`.

Uso:
  python scripts/ingest/ingest_filiales.py                     # todas as holdings da watchlist
  python scripts/ingest/ingest_filiales.py --rut 91.705.000-7 # apenas Quiñenco
  python scripts/ingest/ingest_filiales.py --dry-run
"""
import argparse
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import urlencode, urljoin

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, upsert, make_id, http_get
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL

BASE_URL = "https://www.cmfchile.cl/institucional/mercados/"
REQUEST_DELAY_S = 0.8

_ROW_PATTERN = re.compile(
    r"^(.*?)\s*-\s*Periodo\s*:\s*(\d{6})\s*-\s*Descargar Archivo PDF\s*-\s*\((.*?)\)",
    re.IGNORECASE,
)


def fetch_filiales_empresa(
    rut: str,
    params: dict,
    ticker: str = "",
    year: str = "2024",
    month: str = "12",
) -> List[Dict]:
    """Consulta pestania=33 via POST e extrai todas as filiais com balanços arquivados."""
    url = ENTITY_URL + "?" + urlencode({**params, "pestania": "33"})

    payload = {"mm": month, "aa": year}
    try:
        r = requests.post(url, data=payload, headers=HEADERS, timeout=25)
    except Exception as e:
        print(f"    [ERRO] Falha de conexão ao buscar filiais ({rut}): {e}")
        return []

    if r.status_code != 200:
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    filiales = []
    rows = table.find_all("tr")
    for row in rows:
        tds = row.find_all("td")
        if not tds:
            continue

        a_tag = row.find("a")
        if not a_tag or not a_tag.get("href"):
            continue

        href = a_tag["href"].strip()
        link_download = urljoin(BASE_URL, href)
        archivo_nome = href.split("archivo=")[-1] if "archivo=" in href else ""

        # O texto descritivo costuma estar na segunda td ou no texto do tr
        full_text = " ".join(td.get_text(strip=True) for td in tds)
        # Remove a palavra 'Descarga' do início se presente
        if full_text.startswith("Descarga"):
            full_text = full_text[len("Descarga"):].strip()

        m = _ROW_PATTERN.search(full_text)
        if m:
            nombre_filial = m.group(1).strip()
            periodo_raw = m.group(2).strip()
            fecha_raw = m.group(3).strip()

            # Converte YYYYMM -> YYYY-MM
            periodo_fmt = f"{periodo_raw[:4]}-{periodo_raw[4:6]}" if len(periodo_raw) == 6 else periodo_raw

            # Converte DD/MM/YYYY -> YYYY-MM-DD
            fecha_fmt = None
            if "/" in fecha_raw:
                parts = fecha_raw.split("/")
                if len(parts) == 3:
                    fecha_fmt = f"{parts[2]}-{parts[1]}-{parts[0]}"
        else:
            nombre_filial = full_text
            periodo_fmt = f"{year}-{month}"
            fecha_fmt = None

        if not nombre_filial:
            continue

        record_id = make_id(rut, periodo_fmt, nombre_filial)
        filiales.append({
            "id": record_id,
            "rut_matriz": rut,
            "ticker": ticker,
            "periodo": periodo_fmt,
            "nombre_filial": nombre_filial,
            "fecha_presentacion": fecha_fmt,
            "archivo_nome": archivo_nome,
            "link_download": link_download,
            "tamanho_bytes": None,
            "texto_extraido": None,
        })

    return filiales


def ingest_filiales(rut_filter: Optional[str] = None, dry_run: bool = False, year: str = "2024"):
    watchlist = load_watchlist()
    if rut_filter:
        if rut_filter not in watchlist:
            print(f"[ERRO] RUT {rut_filter} não encontrado na watchlist.")
            sys.exit(1)
        target_ruts = [rut_filter]
    else:
        target_ruts = list(watchlist.keys())

    print(f"Iniciando ingestão de EEFF Filiais para {len(target_ruts)} empresas (Ano base: {year})...")
    conn = get_db()
    total_saved = 0
    total_filiales = 0

    for i, rut in enumerate(target_ruts, 1):
        info = watchlist[rut]
        ticker = info.get("ticker", "")
        params = get_entity_params(rut)

        if not params:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — parâmetros de entidade não encontrados")
            continue

        filiales = fetch_filiales_empresa(rut, params, ticker=ticker, year=year, month="12")
        time.sleep(REQUEST_DELAY_S)

        # Se não encontrou em 2024, tenta 2023
        if not filiales and year == "2024":
            filiales = fetch_filiales_empresa(rut, params, ticker=ticker, year="2023", month="12")
            time.sleep(REQUEST_DELAY_S)

        if not filiales:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — nenhuma filial com EEFF separada")
            continue

        total_filiales += len(filiales)
        if dry_run:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} [DRY-RUN] — {len(filiales)} filiais detectadas:")
            for f in filiales[:3]:
                print(f"      - {f['nombre_filial']} ({f['periodo']}) -> {f['archivo_nome']}")
        else:
            upsert(conn, "cmf_filiales_eeff", filiales, conflict_col="id")
            conn.commit()
            total_saved += len(filiales)
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — {len(filiales)} filiais salvas com sucesso.")

    conn.close()
    print(f"\nIngestão concluída. Total de subsidiárias encontradas: {total_filiales}. Salvas: {total_saved}.")


def main():
    parser = argparse.ArgumentParser(description="Ingestão de EEFF Filiais da CMF")
    parser.add_argument("--rut", help="Filtrar por RUT específico (ex: 91.705.000-7)")
    parser.add_argument("--year", default="2024", help="Ano base para consulta (padrão: 2024)")
    parser.add_argument("--dry-run", action="store_true", help="Apenas exibe os dados sem salvar")
    args = parser.parse_args()

    ingest_filiales(rut_filter=args.rut, dry_run=args.dry_run, year=args.year)


if __name__ == "__main__":
    main()
