"""
Ingest de dados financeiros (IFRS) da CMF Chile — pestania=3.

Endpoint: POST entidad.php?...&pestania=3
Form: forma=F, mm (03/06/09/12), aa (ano), tipo (C=Consolidado/I=Individual), tipo_norma=IFRS

Coleta TODAS as tabelas da página (DRE, Balanço e DFC) e armazena:
  cmf_financials     — campos agregados (receita, ebitda, capex, lucro_liq, …)
  cmf_demonstrativos — todos os rótulos IFRS como linhas (habilitam vw_dre_cl / vw_dfc_cl)

Por padrão processa tipo=C (consolidado) e tipo=I (individual).
EBITDA = EBIT + D&A quando ambos disponíveis; quando D&A ausente, EBITDA = EBIT (aproximação).
D&A vem da seção de método indireto da DFC (IAS 7.20). Empresas que adotam método direto ainda
devem publicar essa reconciliação; se a tabela da reconciliação tiver estrutura diferente de
3 colunas, o parser pode não capturar D&A — ver comentário em fetch_financials().
Capex = abs(compras de propiedades, plantas y equipos) da DFC.

Uso:
  python scripts/ingest/ingest_financials.py            # todos os trimestres disponíveis
  python scripts/ingest/ingest_financials.py --rut 90.690.000-9
  python scripts/ingest/ingest_financials.py --ano 2024 --trimestre 4
  python scripts/ingest/ingest_financials.py --apenas-consolidado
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
from utils import get_db, load_watchlist, make_id, upsert, http_post
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL

REQUEST_DELAY_S = 1.5
ANOS_HISTORICO = 10
TRIMESTRES = ["12", "09", "06", "03"]

# Mapeamento de rótulos IFRS → campo no banco (DRE, Balanço e DFC)
# Usamos LOWER() dos rótulos para match robusto; primeiro match vence.
_LABEL_MAP = {
    # ── DRE ──────────────────────────────────────────────────────────────────
    # Receita
    "ingresos de actividades ordinarias":                            "receita",
    "ingresos por actividades ordinarias":                           "receita",  # sem "de"
    "ingresos por ventas":                                           "receita",
    "ingresos de la operación":                                      "receita",  # utilities
    "ingresos operacionales":                                        "receita",
    "ingresos totales":                                              "receita",  # holdings
    # EBIT (resultado operacional — intermediário para EBITDA)
    "ganancias (pérdidas) de actividades operacionales":             "_ebit",
    "ganancia (pérdida) de actividades operacionales":               "_ebit",
    "resultado operacional":                                         "_ebit",
    "resultado de explotación":                                      "_ebit",  # terminologia antiga
    "utilidad (pérdida) de operación":                               "_ebit",
    "utilidad (pérdida) operacional":                                "_ebit",
    "resultado antes de resultados no operacionales":                "_ebit",
    # Lucro líquido atribuível ao controlador
    "ganancia (pérdida) atribuible a los propietarios de la controladora":  "lucro_liq",
    "ganancia (pérdida), atribuible a los propietarios de la controladora": "lucro_liq",
    "ganancia (pérdida) atribuible a propietarios de la controladora":      "lucro_liq",
    # Lucro total (fallback)
    "ganancia (pérdida)":                                            "lucro_liq",
    # ── Balanço ───────────────────────────────────────────────────────────────
    # Total ativos
    "total de activos":                                              "total_ativo",
    "activos totales":                                               "total_ativo",
    "total activos":                                                 "total_ativo",
    # Caixa
    "efectivo y equivalentes al efectivo":                           "caixa",
    "efectivo y equivalentes de efectivo":                           "caixa",  # variante
    # Dívida CP
    "otros pasivos financieros corrientes":                          "_divida_cp",
    "pasivos financieros corrientes":                                "_divida_cp",
    # Dívida LP
    "otros pasivos financieros no corrientes":                       "_divida_lp",
    "pasivos financieros no corrientes":                             "_divida_lp",
    # ── DFC (Demonstração de Fluxo de Caixa) ─────────────────────────────────
    # D&A — componente para derivar EBITDA = EBIT + D&A
    "depreciación y amortización":                                   "_da",
    "gastos por depreciaciones y amortizaciones":                    "_da",
    "depreciación, amortización y agotamiento":                      "_da",  # mineração
    "agotamiento, depreciación y amortización":                      "_da",  # variante mineração
    "depreciación y amortización de propiedades, plantas y equipos": "_da",
    "gasto por depreciación y amortización":                         "_da",
    "gastos de depreciación y amortización":                         "_da",
    "cargo por depreciación y amortización":                         "_da",
    "depreciación del período":                                      "_da",
    "depreciación del ejercicio":                                    "_da",
    "amortización del período":                                      "_da",
    "amortización del ejercicio":                                    "_da",
    # D&A — componentes IFRS 16 (ativo de direito de uso) presentes em energia/varejo
    "depreciación de activos por derecho de uso":                    "_da",
    "depreciación de activos de uso por derecho":                    "_da",
    "depreciación activos por derecho de uso":                       "_da",
    # Capex — compras de PP&E (valor tipicamente negativo na DFC; armazenamos abs)
    # CMF usa singular ("planta y equipo") e plural ("plantas y equipos")
    "compras de propiedades, planta y equipo":                       "_capex",
    "compras de propiedades, plantas y equipos":                     "_capex",
    "adquisiciones de propiedades, plantas y equipos":               "_capex",
    "adquisiciones de propiedades, planta y equipo":                 "_capex",
    "pagos por compra de propiedades, plantas y equipos":            "_capex",
    "pagos para adquirir propiedades, planta y equipo":              "_capex",
    "adquisicion de propiedades, plantas y equipos":                 "_capex",
    "inversiones en propiedades, planta y equipo":                   "_capex",  # energia
    "inversiones en propiedades, plantas y equipos":                 "_capex",
    "desembolsos para adquirir propiedades, planta y equipo":        "_capex",
    "adquisición de propiedades de inversión":                       "_capex",  # imobiliário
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
    r = http_post(url, data=post_data, headers=HEADERS, timeout=30)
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
    # Lemos TODAS as tabelas da página (tables[1:]) para capturar DRE,
    # Balanço e DFC numa única passagem.
    #
    # Algumas tabelas (ex: nota de reconciliação método indireto, IAS 7.20, e
    # demonstração de mutações do patrimônio) têm estrutura diferente de 3 colunas.
    # Nessas tabelas o i+=3 desalinha e células de valor ficam na posição de label,
    # produzindo labels numéricos (ex: '114.870': 3838162). O guard
    # `_parse_number(label) is None` descarta esses pares inválidos.
    # TODO: detectar número de colunas por tabela para capturar D&A da reconciliação.
    label_values: dict[str, float] = {}
    for table in tables[1:]:
        tds = [td for td in table.find_all("td") if not td.get("colspan")]
        i = 0
        while i + 2 < len(tds):
            label = tds[i].get_text(strip=True).lower()
            val = _parse_number(tds[i + 1].get_text(strip=True))
            if val is not None and label not in label_values and _parse_number(label) is None:
                label_values[label] = val
            i += 3

    if not label_values:
        return None

    result: dict[str, Optional[float]] = {
        "receita": None, "lucro_liq": None, "total_ativo": None,
        "caixa": None,
        "_divida_cp": None, "_divida_lp": None,
        "_ebit": None, "_da": None, "_capex": None,
    }

    for label, campo in _LABEL_MAP.items():
        if campo in result and result[campo] is None:
            if label in label_values:
                result[campo] = label_values[label]

    # Dívida líquida
    divida_total = (result.pop("_divida_cp") or 0) + (result.pop("_divida_lp") or 0)
    caixa = result.get("caixa") or 0
    result["divida_liq"] = (divida_total - caixa) if divida_total else None

    # EBITDA = EBIT + D&A. Quando D&A ausente (método direto sem reconciliação
    # capturada), usa EBIT como aproximação — campo ebitda reflete isso.
    ebit = result.pop("_ebit") or 0
    da   = result.pop("_da")   or 0
    result["ebitda"] = (ebit + da) if (ebit or da) else None

    # Capex — abs() porque DFC registra saídas como negativo
    capex_raw = result.pop("_capex")
    result["capex"] = abs(capex_raw) if capex_raw else None

    result["moeda"] = moeda
    result["_all_labels"] = label_values  # para cmf_demonstrativos
    return result


_TIPOS = [("C", "consolidado"), ("I", "individual")]


def _upsert_periodo(conn, rut: str, ticker: str, periodo: str,
                    tipo_code: str, tipo_nome: str, data: dict) -> int:
    """Persiste um período em cmf_financials e cmf_demonstrativos. Retorna 1."""
    all_labels = data.pop("_all_labels", {})

    row = {
        "id":          make_id(rut, periodo, tipo_nome),
        "rut_empresa": rut,
        "ticker":      ticker,
        "periodo":     periodo,
        "tipo":        tipo_nome,
        "moeda":       data.get("moeda"),
        "receita":     data.get("receita"),
        "ebitda":      data.get("ebitda"),
        "lucro_liq":   data.get("lucro_liq"),
        "total_ativo": data.get("total_ativo"),
        "divida_liq":  data.get("divida_liq"),
        "caixa":       data.get("caixa"),
        "capex":       data.get("capex"),
    }
    upsert(conn, "cmf_financials", [row], conflict_col="id")

    if all_labels:
        moeda = data.get("moeda")
        dem_rows = [
            {
                "id":          make_id(rut, periodo, tipo_nome, label),
                "rut_empresa": rut,
                "ticker":      ticker,
                "periodo":     periodo,
                "tipo":        tipo_nome,
                "moeda":       moeda,
                "conta":       label,
                "valor":       valor,
            }
            for label, valor in all_labels.items()
        ]
        upsert(conn, "cmf_demonstrativos", dem_rows, conflict_col="id")

    conn.commit()
    return 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rut", help="Processar apenas este RUT")
    parser.add_argument("--ano", type=int, help="Ano (ex: 2024)")
    parser.add_argument("--trimestre", type=int, choices=[1, 2, 3, 4], help="Trimestre (1-4)")
    parser.add_argument("--apenas-consolidado", action="store_true",
                        help="Não busca demonstrativos individuais (tipo=I)")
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

    tipos = [("C", "consolidado")] if args.apenas_consolidado else _TIPOS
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
                for tipo_code, tipo_nome in tipos:
                    try:
                        data = fetch_financials(rut, params, str(ano), mm, tipo=tipo_code)
                    except Exception as e:
                        print(f"  ERRO {periodo} [{tipo_nome}]: {e}", file=sys.stderr)
                        time.sleep(REQUEST_DELAY_S)
                        continue

                    skip_keys = {"moeda", "_all_labels"}
                    if not data or all(v is None for k, v in data.items() if k not in skip_keys):
                        time.sleep(REQUEST_DELAY_S)
                        continue

                    n_contas = len(data.get("_all_labels", {}))
                    receita_str = f"receita={data.get('receita'):,.0f}" if data.get("receita") else "sem receita"
                    ebitda_str  = f"  ebitda={data.get('ebitda'):,.0f}" if data.get("ebitda") else ""
                    total_inserted += _upsert_periodo(
                        conn, rut, ticker, periodo, tipo_code, tipo_nome, data
                    )
                    print(f"  {periodo} [{tipo_nome[:3]}]: {receita_str}{ebitda_str} {data.get('moeda') or ''} ({n_contas} contas)")

                    time.sleep(REQUEST_DELAY_S)

    conn.close()
    print(f"\nIngest financials concluído. {total_inserted} períodos inseridos/atualizados.")


if __name__ == "__main__":
    main()
