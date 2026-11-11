#!/usr/bin/env python3
"""O que existe na base para uma empresa — rode ANTES de analisar.

Mostra, por fonte, o intervalo de períodos e a contagem de registros, mais a
moeda reportada. Evita queries às cegas e respostas "sem dados" erradas.

Uso:
  python coverage.py SQM-B
  python coverage.py 93.007.000-9
"""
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


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    db = Path(os.environ.get("SQLITE_PATH") or DEFAULT_DB)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    k = sys.argv[1]
    row = conn.execute(
        "SELECT rut, ticker, nome_cmf, setor, status FROM companies_cl "
        "WHERE upper(ticker)=upper(?) OR rut=? OR lower(nome_cmf) LIKE lower(?) LIMIT 1",
        (k, k, f"%{k}%")).fetchone()
    if not row:
        sys.exit(f"Empresa não encontrada: {k}")
    rut, ticker, nome, setor, status = row
    print(f"{ticker} | {nome} | RUT {rut} | setor {setor} | status {status}\n")

    q = [
        ("demonstrativos (contas XBRL)", "SELECT min(periodo),max(periodo),count(*) FROM cmf_demonstrativos WHERE rut_empresa=? AND tipo='consolidado'"),
        ("cmf_financials (KPIs)", "SELECT min(periodo),max(periodo),count(*) FROM cmf_financials WHERE rut_empresa=? AND tipo='consolidado'"),
        ("chunks memoria (anual)", "SELECT min(periodo),max(periodo),count(*) FROM cmf_doc_chunks WHERE rut_empresa=? AND tipo_doc='memoria'"),
        ("chunks analisis_razonado", "SELECT min(periodo),max(periodo),count(*) FROM cmf_doc_chunks WHERE rut_empresa=? AND tipo_doc='analisis_razonado'"),
        ("chunks acta_junta", "SELECT min(periodo),max(periodo),count(*) FROM cmf_doc_chunks WHERE rut_empresa=? AND tipo_doc='acta_junta'"),
        ("hechos/docs", "SELECT min(fecha),max(fecha),count(*) FROM cmf_docs WHERE rut_empresa=?"),
        ("insiders art.20", "SELECT min(fecha_transacao),max(fecha_transacao),count(*) FROM cmf_art20 WHERE rut_empresa=?"),
        ("art.12 eventos", "SELECT NULL,NULL,count(*) FROM cmf_art12_eventos WHERE rut_empresa=?"),
        ("bonos / divida", "SELECT min(fecha_emision),max(fecha_emision),count(*) FROM cmf_bonos_emisiones WHERE rut_empresa=?"),
        ("ratings de credito", "SELECT min(fecha_clasificacion),max(fecha_clasificacion),count(*) FROM cmf_ratings_credito WHERE rut_empresa=?"),
        ("acionistas", "SELECT min(periodo),max(periodo),count(*) FROM cmf_accionistas WHERE rut_empresa=?"),
        ("diretores/executivos", "SELECT NULL,NULL,count(*) FROM cmf_directores_ejecutivos WHERE rut_empresa=?"),
        ("filiais", "SELECT NULL,NULL,count(*) FROM cmf_filiales_eeff WHERE rut_matriz=?"),
    ]
    print(f"{'fonte':32} {'de':>10} {'ate':>10} {'n':>8}")
    for label, sql in q:
        try:
            a, b, n = conn.execute(sql, (rut,)).fetchone()
        except sqlite3.Error as e:
            a, b, n = "?", "?", f"erro:{str(e)[:30]}"
        print(f"{label:32} {str(a or '-'):>10} {str(b or '-'):>10} {n:>8}")
    m = conn.execute("SELECT DISTINCT moeda FROM cmf_demonstrativos WHERE rut_empresa=?", (rut,)).fetchall()
    print("\nmoeda reportada:", ", ".join(x[0] for x in m if x[0]) or "n/d")
    ind = conn.execute("SELECT count(*) FROM cmf_demonstrativos WHERE rut_empresa=? AND tipo='individual'", (rut,)).fetchone()[0]
    print("tem 'individual':", "sim" if ind else "não (use consolidado)")


if __name__ == "__main__":
    main()
