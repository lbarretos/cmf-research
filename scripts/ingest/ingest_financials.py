"""
Ingest de dados financeiros (IFRS) da CMF Chile — pestania=3.

Endpoint: POST entidad.php?...&pestania=3
Form: forma=F, mm (03/06/09/12), aa (ano), tipo (C=Consolidado/I=Individual), tipo_norma=IFRS

Armazena:
  cmf_financials     — 7 campos agregados (backward-compat com MCP e queries existentes)
  cmf_demonstrativos — todos os rótulos IFRS como linhas (habilita DRE/balanço completo)

Uso:
  python scripts/ingest/ingest_financials.py            # todos os trimestres disponíveis
  python scripts/ingest/ingest_financials.py --rut 90.690.000-9
  python scripts/ingest/ingest_financials.py --ano 2024 --trimestre 4
"""
import argparse
import re
import sys
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

import httpx
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, make_id, upsert
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL

REQUEST_DELAY_S = 1.5
ANOS_HISTORICO = 10
TRIMESTRES = ["12", "09", "06", "03"]

# Mapeamento de rótulos IFRS → campo no banco
# Usamos LOWER() dos rótulos para match robusto
_LABEL_MAP = {
    # Receita
    "ingresos de actividades ordinarias": "receita",
    "ingresos por ventas":                "receita",
    # Lucro líquido atribuível ao controlador
    "ganancia (pérdida) atribuible a los propietarios de la controladora": "lucro_liq",
    "ganancia (pérdida), atribuible a los propietarios de la controladora": "lucro_liq",
    "ganancia (pérdida) atribuible a propietarios de la controladora":      "lucro_liq",
    # Lucro total (fallback se acima não encontrar)
    "ganancia (pérdida)":                 "lucro_liq",
    # Total ativos
    "total de activos":                   "total_ativo",
    "activos totales":                    "total_ativo",
    # Caixa
    "efectivo y equivalentes al efectivo": "caixa",
    # Dívida CP
    "otros pasivos financieros corrientes": "_divida_cp",
    "pasivos financieros corrientes":       "_divida_cp",
    # Dívida LP
    "otros pasivos financieros no corrientes": "_divida_lp",
    "pasivos financieros no corrientes":       "_divida_lp",
}


def _parse_number(s: str) -> Optional[float]:
    """Parse Chilean/IFRS number: '2.070.930' or '-' or '' → float or None."""
    s = s.strip().replace("\xa0", "").replace(" ", "")
    if not s or s == "-":
        return None
    # Remove thousand separators (dots in Chilean format)
    s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def fetch_financials(rut: str, params: dict, ano: str, mm: str, tipo: str = "C") -> Optional[dict]:
    """
    Baixa dados financeiros para um período. Retorna dict com campos do banco ou None.
    """
    url = ENTITY_URL + "?" + urlencode(params) + "&pestania=3"
    post_data = {
        "forma": "F",
        "mm": mm,
        "aa": ano,
        "tipo": tipo,
        "tipo_norma": "IFRS",
    }
    r = httpx.post(url, data=post_data, headers=HEADERS, timeout=30, follow_redirects=True)
    soup = BeautifulSoup(r.text, "html.parser")
    tables = soup.find_all("table")
    if len(tables) < 3:
        return None

    # Determine currency/scale from first data table header
    moeda = None
    header_text = tables[1].get_text(" ", strip=True)
    if "usd" in header_text.lower():
        moeda = "USD"
    elif "clp" in header_text.lower() or "peso" in header_text.lower():
        moeda = "CLP"

    # CMF HTML has <td> cells floating outside <tr> wrappers — find_all("tr")
    # returns only the header row and misses all data. Collect <td> elements
    # directly: section headers have colspan="3" (skip); data rows come in
    # groups of 3 (label, current value, prior value).
    label_values: dict[str, float] = {}
    for table in tables[1:6]:
        tds = [td for td in table.find_all("td") if not td.get("colspan")]
        i = 0
        while i + 2 < len(tds):
            label = tds[i].get_text(strip=True).lower()
            val = _parse_number(tds[i + 1].get_text(strip=True))
            if val is not None and label not in label_values:
                label_values[label] = val
            i += 3

    if not label_values:
        return None

    result: dict[str, Optional[float]] = {
        "receita": None, "lucro_liq": None, "total_ativo": None,
        "caixa": None, "_divida_cp": None, "_divida_lp": None,
    }

    for label, campo in _LABEL_MAP.items():
        if campo in result and result[campo] is None:
            if label in label_values:
                result[campo] = label_values[label]

    # Calculate net debt: total_debt - cash
    divida_total = (result.pop("_divida_cp") or 0) + (result.pop("_divida_lp") or 0)
    caixa = result.get("caixa") or 0
    result["divida_liq"] = (divida_total - caixa) if divida_total else None

    result["moeda"] = moeda
    result["_all_labels"] = label_values  # para cmf_demonstrativos
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rut", help="Processar apenas este RUT")
    parser.add_argument("--ano", type=int, help="Ano (ex: 2024)")
    parser.add_argument("--trimestre", type=int, choices=[1, 2, 3, 4], help="Trimestre (1-4)")
    args = parser.parse_args()

    conn = get_db()
    watchlist = load_watchlist()

    if args.rut:
        if args.rut not in watchlist:
            print(f"ERRO: RUT {args.rut!r} não encontrado na watchlist.", file=sys.stderr)
            sys.exit(1)
        watchlist = {args.rut: watchlist[args.rut]}

    from datetime import date
    anos_disponiveis = list(range(date.today().year, date.today().year - ANOS_HISTORICO, -1))
    if args.ano:
        anos_disponiveis = [args.ano]

    trimestres_disponiveis = TRIMESTRES
    if args.trimestre:
        trimestres_disponiveis = [f"{args.trimestre * 3:02d}"]

    total_inserted = 0

    for rut, info in watchlist.items():
        ticker = info["ticker"]
        print(f"\n→ {ticker} ({rut})")

        params = get_entity_params(rut)
        if not params:
            print(f"  Entidade não encontrada no CMF", file=sys.stderr)
            continue

        for ano in anos_disponiveis:
            for mm in trimestres_disponiveis:
                periodo = f"{ano}-Q{int(mm) // 3}"
                try:
                    data = fetch_financials(rut, params, str(ano), mm)
                except Exception as e:
                    print(f"  ERRO {periodo}: {e}", file=sys.stderr)
                    time.sleep(REQUEST_DELAY_S)
                    continue

                if not data or all(v is None for k, v in data.items() if k != "moeda"):
                    time.sleep(REQUEST_DELAY_S)
                    continue

                all_labels = data.pop("_all_labels", {})
                row = {
                    "id": make_id(rut, periodo, "consolidado"),
                    "rut_empresa": rut,
                    "ticker": ticker,
                    "periodo": periodo,
                    "tipo": "consolidado",
                    "moeda": data.get("moeda"),
                    "receita": data.get("receita"),
                    "ebitda": None,  # não disponível diretamente no portal
                    "lucro_liq": data.get("lucro_liq"),
                    "total_ativo": data.get("total_ativo"),
                    "divida_liq": data.get("divida_liq"),
                    "caixa": data.get("caixa"),
                    "capex": None,  # requereria demonstração de fluxo de caixa
                }
                upsert(conn, "cmf_financials", [row], conflict_col="id")

                # Armazena todos os rótulos IFRS em cmf_demonstrativos
                moeda = data.get("moeda")
                dem_rows = [
                    {
                        "id": make_id(rut, periodo, "consolidado", label),
                        "rut_empresa": rut,
                        "ticker": ticker,
                        "periodo": periodo,
                        "tipo": "consolidado",
                        "moeda": moeda,
                        "conta": label,
                        "valor": valor,
                    }
                    for label, valor in all_labels.items()
                ]
                if dem_rows:
                    upsert(conn, "cmf_demonstrativos", dem_rows, conflict_col="id")

                conn.commit()
                total_inserted += 1

                receita_str = f"receita={data['receita']:,.0f}" if data.get("receita") else "sem receita"
                n_contas = len(all_labels)
                print(f"  {periodo}: {receita_str} {data.get('moeda') or ''} ({n_contas} contas)")

                time.sleep(REQUEST_DELAY_S)

    conn.close()
    print(f"\nIngest financials concluído. {total_inserted} períodos inseridos/atualizados.")


if __name__ == "__main__":
    main()
