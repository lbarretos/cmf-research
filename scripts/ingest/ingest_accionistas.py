"""
Ingest de estrutura acionária e 12 maiores acionistas da CMF Chile — pestania=5.

Endpoint: GET / POST entidad.php?...&pestania=5
Armazena dados em cmf_accionistas:
  - Tabela 2: 12 maiores acionistas consolidados (serie='TOTAL')
  - Tabela 3 (quando presente): detalhamento por classe/série de ações (serie='AA', 'B', etc.)

Uso:
  python scripts/ingest/ingest_accionistas.py              # todas as empresas (último período)
  python scripts/ingest/ingest_accionistas.py --rut 93.007.000-9
  python scripts/ingest/ingest_accionistas.py --ano 2024 --mes 12
  python scripts/ingest/ingest_accionistas.py --dry-run
"""
import argparse
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlencode

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, make_id, upsert, http_get, http_post
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL

REQUEST_DELAY_S = 0.8
RE_PERIODO = re.compile(r"per[íi]odo:\s*(\d{1,2})\s*/\s*(\d{4})", re.IGNORECASE)


def _parse_num(s: str) -> Optional[float]:
    """'62.556.568' -> 62556568.0, '-' -> None"""
    s = s.strip().replace("\xa0", "").replace(" ", "")
    if not s or s == "-":
        return None
    s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _parse_pct(s: str) -> Optional[float]:
    """'21,90%' ou '21,90070' -> 21.90"""
    s = s.strip().replace("\xa0", "").replace(" ", "").replace("%", "")
    if not s or s == "-":
        return None
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def fetch_accionistas(
    rut: str,
    params: dict,
    ticker: str = "",
    ano: str = "",
    mes: str = "",
) -> Tuple[Optional[str], List[Dict]]:
    """
    Baixa e extrai os 12 maiores acionistas para uma empresa.
    Retorna (periodo, lista_de_registros).
    """
    url = ENTITY_URL + "?" + urlencode({**params, "pestania": "5"})

    if ano and mes:
        r = http_post(url, data={"mm": mes.zfill(2), "aa": ano}, headers=HEADERS, timeout=20)
    else:
        r = http_get(url, headers=HEADERS, timeout=20)

    if r.status_code != 200:
        return None, []

    soup = BeautifulSoup(r.text, "html.parser")
    tables = soup.find_all("table")
    if not tables:
        return None, []

    # 1. Extrai período do cabeçalho
    periodo = None
    page_text = soup.get_text()
    m = RE_PERIODO.search(page_text)
    if m:
        mes_str = m.group(1).zfill(2)
        ano_str = m.group(2)
        periodo = f"{ano_str}-{mes_str}"
    elif ano and mes:
        periodo = f"{ano}-{mes.zfill(2)}"
    else:
        periodo = "ATUAL"

    registros: List[Dict] = []

    # 2. Localiza as tabelas de acionistas
    # Tabela consolidada (sem coluna Serie) e Tabela por série (com coluna Serie)
    for table in tables:
        rows = table.find_all("tr")
        if not rows:
            continue
        header = [td.get_text(strip=True).lower() for td in rows[0].find_all(["th", "td"])]
        if not any("nombre" in h or "apellido" in h for h in header):
            continue

        tem_serie = any("serie" in h for h in header)
        is_consolidada = not tem_serie

        for ranking_idx, tr in enumerate(rows[1:], 1):
            cols = [td.get_text(strip=True) for td in tr.find_all(["th", "td"])]
            if len(cols) < 4:
                continue

            if is_consolidada:
                # Cols: [Nombre, Acciones Suscritas, Acciones Pagadas, % Propiedad]
                nome = cols[0]
                suscritas = _parse_num(cols[1])
                pagadas = _parse_num(cols[2])
                pct = _parse_pct(cols[3])
                serie = "TOTAL"
            else:
                # Cols: [Nombre, Serie, Acciones Suscritas, Acciones Pagadas, % Propiedad]
                nome = cols[0]
                serie = cols[1] if len(cols) >= 5 else "UNICA"
                suscritas = _parse_num(cols[2]) if len(cols) >= 5 else _parse_num(cols[1])
                pagadas = _parse_num(cols[3]) if len(cols) >= 5 else _parse_num(cols[2])
                pct = _parse_pct(cols[4]) if len(cols) >= 5 else _parse_pct(cols[3])

            if not nome or (suscritas is None and pct is None):
                continue

            doc_id = make_id(rut, periodo, serie, str(ranking_idx), nome)
            registros.append({
                "id": doc_id,
                "rut_empresa": rut,
                "ticker": ticker,
                "periodo": periodo,
                "ranking": ranking_idx,
                "nombre_accionista": nome,
                "rut_accionista": None,
                "num_acciones_suscritas": suscritas,
                "num_acciones_pagadas": pagadas,
                "pct_propiedad": pct,
                "serie": serie,
                "fonte": "12_mayores",
            })

    return periodo, registros


def main():
    parser = argparse.ArgumentParser(description="Ingest de 12 maiores acionistas da CMF (pestania=5)")
    parser.add_argument("--rut", help="Processa apenas este RUT")
    parser.add_argument("--ano", help="Ano histórico (ex: 2024)")
    parser.add_argument("--mes", help="Mês histórico (ex: 12, 09, 06, 03)")
    parser.add_argument("--desde-ano", type=int, help="Ano inicial para faixa histórica (ex: 2018)")
    parser.add_argument("--ate-ano", type=int, help="Ano final para faixa histórica (ex: 2025)")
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

    if args.desde_ano and args.ate_ano:
        consultas = [(str(a), "12") for a in range(args.ate_ano, args.desde_ano - 1, -1)]
    elif args.ano:
        consultas = [(str(args.ano), args.mes or "12")]
    else:
        consultas = [("", "")]  # Período mais recente padrão

    print(f"Iniciando ingest de acionistas para {len(target)} empresas | {len(consultas)} período(s)...")
    conn = get_db() if not args.dry_run else None

    total_registros = 0
    for i, (rut, info) in enumerate(target.items(), 1):
        ticker = info["ticker"]
        print(f"\n[{i}/{len(target)}] {ticker} ({rut}):")

        params = get_entity_params(rut)
        if not params:
            print("  entidade não encontrada no CMF")
            time.sleep(REQUEST_DELAY_S)
            continue

        for ano_c, mes_c in consultas:
            label = f"{ano_c}-{mes_c}" if ano_c else "recente"
            print(f"  Período {label}...", end=" ", flush=True)
            try:
                periodo, rows = fetch_accionistas(rut, params, ticker=ticker, ano=ano_c, mes=mes_c)
                if not rows:
                    print("sem dados")
                elif args.dry_run:
                    print(f"[dry-run] {periodo} — {len(rows)} linhas")
                    total_registros += len(rows)
                else:
                    upsert(conn, "cmf_accionistas", rows, conflict_col="id")
                    conn.commit()
                    print(f"OK ({periodo} — {len(rows)} acionistas/séries)")
                    total_registros += len(rows)
            except Exception as e:
                print(f"ERRO: {e}")

            time.sleep(REQUEST_DELAY_S)

    if conn:
        conn.close()
    print(f"\nFinalizado: {total_registros} registros de acionistas processados.")


if __name__ == "__main__":
    main()
