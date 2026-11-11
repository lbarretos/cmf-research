#!/usr/bin/env python3
"""Resumo financeiro compacto (trimestre isolado) de uma ou mais empresas.

Evita que o agente escreva SQL de pivô/de-acumulação a cada pergunta: uma
chamada devolve uma tabela pequena com receita, EBITDA, lucro, margens, capex,
FCF e dívida líquida por trimestre — valores em MILHARES da moeda reportada.

Uso:
  python fin_summary.py SQM-B                      # últimos 8 trimestres
  python fin_summary.py COPEC CMPC --n 12          # várias empresas
  python fin_summary.py FALABELLA --desde 2023-Q1  # a partir de um período
  python fin_summary.py SQM-B --ytd                # acumulado no ano (como reportado)
  python fin_summary.py SQM-B --json               # saída JSON
"""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

# Skill instalada em ~/.claude/skills não está dentro do projeto: usa o caminho fixo
# do projeto como fallback (SQLITE_PATH sempre tem precedência).
_CANDIDATES = [
    Path("/Volumes/BARRETO_DBS/cmf_research.db"),
    Path(__file__).resolve().parents[3] / "data" / "cmf_research.db",
    Path("/Users/lucasbarreto/Documents/Coding/cmf-research/data/cmf_research.db"),
]
DEFAULT_DB = next((c for c in _CANDIDATES if c.exists()), _CANDIDATES[-1])


def connect():
    db = Path(os.environ.get("SQLITE_PATH") or DEFAULT_DB)
    if not db.exists():
        sys.exit(f"Banco não encontrado: {db} (defina SQLITE_PATH)")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def resolve(conn, key):
    k = key.strip()
    r = conn.execute(
        "SELECT rut, ticker FROM companies_cl WHERE upper(ticker)=upper(?) OR rut=? "
        "OR lower(nome_cmf) LIKE lower(?) LIMIT 5", (k, k, f"%{k}%")).fetchall()
    if not r:
        r = conn.execute(
            "SELECT c.rut, c.ticker FROM company_aliases a JOIN companies_cl c ON c.rut=a.rut_holding "
            "WHERE a.alias LIKE lower(?) LIMIT 5", (f"%{k}%",)).fetchall()
    if not r:
        sys.exit(f"Empresa não encontrada: {key}")
    if len(r) > 1 and not any(x["ticker"].upper() == k.upper() for x in r):
        sys.exit(f"Ambíguo '{key}': " + ", ".join(f"{x['ticker']} ({x['rut']})" for x in r))
    return next((x for x in r if x["ticker"].upper() == k.upper()), r[0])


def fmt(v, pct=False):
    if v is None:
        return "—"
    return f"{v * 100:.1f}%" if pct else f"{v:,.0f}"


def run(conn, rut, ytd, desde, n, tipo):
    dre = "vw_dre_ytd_cl" if ytd else "vw_dre_tri_cl"
    dfc = "vw_dfc_ytd_cl" if ytd else "vw_dfc_tri_cl"
    where = "d.rut_empresa=? AND d.tipo=?" + (" AND d.periodo>=?" if desde else "")
    args = [rut, tipo] + ([desde] if desde else [])
    rows = conn.execute(f"""
        SELECT d.periodo, d.moeda, d.receita, d.ebitda, d.lucro_liq,
               f.capex, f.fcf_operacional, f.fcf_livre,
               b.total_ativo, b.caixa,
               COALESCE(b.divida_cp,0)+COALESCE(b.divida_lp,0) AS divida_bruta,
               b.patrimonio
        FROM {dre} d
        LEFT JOIN {dfc} f ON f.rut_empresa=d.rut_empresa AND f.periodo=d.periodo AND f.tipo=d.tipo
        LEFT JOIN vw_balanco_cl b ON b.rut_empresa=d.rut_empresa AND b.periodo=d.periodo AND b.tipo=d.tipo
        WHERE {where}
        ORDER BY d.periodo DESC LIMIT ?""", args + [n]).fetchall()
    out = []
    for r in reversed(rows):
        rec, ebitda, ll = r["receita"], r["ebitda"], r["lucro_liq"]
        out.append({
            "periodo": r["periodo"], "moeda": r["moeda"],
            "receita": rec, "ebitda": ebitda, "lucro_liq": ll,
            "mg_ebitda": ebitda / rec if rec and ebitda is not None else None,
            "mg_liq": ll / rec if rec and ll is not None else None,
            "capex": r["capex"], "fcf_livre": r["fcf_livre"],
            "caixa": r["caixa"], "divida_bruta": r["divida_bruta"] or None,
            "divida_liq": (r["divida_bruta"] - r["caixa"]) if r["divida_bruta"] and r["caixa"] is not None else None,
            "patrimonio": r["patrimonio"],
        })
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("empresas", nargs="+")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--desde")
    ap.add_argument("--ytd", action="store_true")
    ap.add_argument("--tipo", default="consolidado", choices=["consolidado", "individual"])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    conn = connect()
    result = {}
    for e in a.empresas:
        c = resolve(conn, e)
        result[c["ticker"]] = run(conn, c["rut"], a.ytd, a.desde, a.n, a.tipo)

    if a.json:
        print(json.dumps(result, ensure_ascii=False))
        return
    cols = ["periodo", "receita", "ebitda", "mg_ebitda", "lucro_liq", "mg_liq", "capex", "fcf_livre", "divida_liq"]
    for tk, rows in result.items():
        if not rows:
            print(f"## {tk}: sem dados ({a.tipo})\n")
            continue
        modo = "acumulado no ano (YTD)" if a.ytd else "trimestre isolado"
        print(f"## {tk} — {rows[0]['moeda']} milhares — {modo}")
        print("| " + " | ".join(cols) + " |")
        print("|" + "---|" * len(cols))
        for r in rows:
            print("| " + " | ".join(
                r["periodo"] if c == "periodo" else fmt(r[c], pct=c.startswith("mg_")) for c in cols) + " |")
        print()


if __name__ == "__main__":
    main()
