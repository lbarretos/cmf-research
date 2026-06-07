"""
MCP Server — CMF Research Database (SQLite local)

Ferramentas disponíveis:
  listar_empresas()                        → empresas na watchlist
  buscar_documentos(rut, desde, ate, tipo) → hechos esenciales com metadados
  ler_documento(doc_id)                    → texto extraído de um doc específico
  buscar_texto(rut, termo)                 → full-text search no texto extraído (FTS5)
  buscar_sancoes(rut)                      → sanções CMF de uma empresa
  buscar_transacoes(rut, desde, ate, tipo) → transações Art. 20 (insider trading)
  buscar_movimentacoes_acionarias(rut)     → Art. 20 + Hechos Esenciales combinados
  buscar_financeiros(rut, periodo)         → dados financeiros IFRS por empresa/período
  list_tables()                            → lista tabelas do banco com contagem de linhas
  describe_table(table)                    → colunas e tipos de uma tabela
  query(sql, limit)                        → executa SELECT ad-hoc (somente leitura)
"""
import re
import sqlite3
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

# Carrega .env do repositório
_ENV_PATH = Path(__file__).parents[2] / ".env"
if _ENV_PATH.exists():
    for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            import os
            os.environ.setdefault(k.strip(), v.strip())

import os
_SQLITE_PATH = os.environ.get("SQLITE_PATH") or str(Path(__file__).parents[2] / "data" / "cmf_research.db")

if not Path(_SQLITE_PATH).exists():
    print(f"ERRO: banco SQLite não encontrado em {_SQLITE_PATH}", file=sys.stderr)
    print("Execute: python scripts/run_migrations.py && python scripts/seed_companies.py", file=sys.stderr)
    sys.exit(1)

mcp = FastMCP("cmf-research")


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(_SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def _sql(query: str, params: list = None) -> list[dict]:
    conn = _db()
    cur = conn.execute(query, params or [])
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


@mcp.tool()
def listar_empresas() -> str:
    """Lista todas as empresas na watchlist CMF com ticker, RUT e setor."""
    rows = _sql(
        "SELECT ticker, rut, nome_cmf, setor, status FROM companies_cl ORDER BY ticker"
    )
    if not rows:
        return "Nenhuma empresa encontrada."
    lines = [f"{r['ticker']:12} {r['rut']:15} {r['setor']:25} {r['status']}" for r in rows]
    header = f"{'TICKER':12} {'RUT':15} {'SETOR':25} STATUS"
    return header + "\n" + "-" * 70 + "\n" + "\n".join(lines)


@mcp.tool()
def buscar_documentos(
    rut: str,
    desde: str = "2023-01-01",
    ate: str = "2099-12-31",
    tipo: str = "",
    categoria: str = "",
    limit: int = 50,
) -> str:
    """
    Lista hechos esenciales de uma empresa por RUT.
    Parâmetros:
      rut       — RUT no formato 89.862.200-2
      desde     — data inicial YYYY-MM-DD (padrão: 2023-01-01)
      ate       — data final YYYY-MM-DD
      tipo      — filtro de tipo ('Hecho Esencial', 'Información de Interés', etc.)
      categoria — filtro temático: dividendo | junta | directorio | m_a | capital |
                  accionario | credito | outro
      limit     — máximo de resultados (padrão: 50)
    """
    filters = []
    params: list = [rut, desde, ate]
    if tipo:
        filters.append("AND tipo = ?")
        params.append(tipo)
    if categoria:
        filters.append("AND categoria = ?")
        params.append(categoria)
    params.append(int(limit))
    rows = _sql(
        f"""
        SELECT id, fecha, tipo, descripcion, categoria,
               texto_extraido IS NOT NULL AS tem_texto,
               link_download
        FROM cmf_docs
        WHERE rut_empresa = ?
          AND fecha BETWEEN ? AND ?
          {' '.join(filters)}
        ORDER BY fecha DESC
        LIMIT ?
        """,
        params,
    )
    if not rows:
        return f"Nenhum documento encontrado para RUT {rut} no período."
    lines = []
    for r in rows:
        tem = "✓" if r["tem_texto"] else "·"
        cat = f"[{r['categoria']}]" if r["categoria"] else ""
        lines.append(f"[{r['fecha']}] {tem} {cat:12} {r['descripcion'][:55]}")
        lines.append(f"  id={r['id']}  link={r['link_download'] or 'N/A'}")
    return f"{len(rows)} documentos encontrados:\n\n" + "\n".join(lines)


@mcp.tool()
def ler_documento(doc_id: str) -> str:
    """
    Retorna o texto completo extraído de um hecho esencial pelo seu ID.
    Use buscar_documentos() primeiro para obter o ID.
    """
    rows = _sql(
        "SELECT fecha, tipo, descripcion, texto_extraido, link_download FROM cmf_docs WHERE id = ?",
        [doc_id],
    )
    if not rows:
        return f"Documento {doc_id} não encontrado."
    r = rows[0]
    if not r["texto_extraido"]:
        return (
            f"Documento {doc_id} ainda não tem texto extraído.\n"
            f"Link: {r['link_download']}\n"
            f"Para extrair: python scripts/ingest/extract_docs.py --rut <RUT>"
        )
    return (
        f"Data: {r['fecha']}\n"
        f"Tipo: {r['tipo']}\n"
        f"Descrição: {r['descripcion']}\n"
        f"{'─'*60}\n"
        f"{r['texto_extraido']}"
    )


def _fts5_available() -> bool:
    """Verifica se a tabela FTS5 cmf_docs_fts existe no banco."""
    rows = _sql(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='cmf_docs_fts'"
    )
    return bool(rows)


@mcp.tool()
def buscar_texto(rut: str, termo: str, limit: int = 10) -> str:
    """
    Busca um termo no texto extraído dos documentos de uma empresa.
    Usa FTS5 (rápido) se disponível, caso contrário cai para LIKE (O(n)).
    Parâmetros:
      rut   — RUT da empresa (ex: 89.862.200-2)
      termo — palavra ou frase a buscar (ex: 'dividendo' ou '"junta ordinaria"')
      limit — máximo de resultados (padrão: 10)
    """
    lim = int(limit)
    if _fts5_available():
        rows = _sql(
            f"""
            SELECT c.id, c.fecha, c.tipo, c.descripcion,
                   snippet(cmf_docs_fts, 0, '>>>', '<<<', '...', 20) AS preview
            FROM cmf_docs_fts fts
            JOIN cmf_docs c ON c.rowid = fts.rowid
            WHERE cmf_docs_fts MATCH ?
              AND c.rut_empresa = ?
            ORDER BY rank
            LIMIT {lim}
            """,
            [termo, rut],
        )
        motor = "FTS5"
    else:
        rows = _sql(
            f"""
            SELECT id, fecha, tipo, descripcion,
                   substr(texto_extraido, 1, 500) AS preview
            FROM cmf_docs
            WHERE rut_empresa = ?
              AND lower(texto_extraido) LIKE lower(?)
            ORDER BY fecha DESC
            LIMIT {lim}
            """,
            [rut, f"%{termo}%"],
        )
        motor = "LIKE"

    if not rows:
        return f"Nenhum documento com '{termo}' encontrado para RUT {rut}."
    lines = []
    for r in rows:
        lines.append(f"[{r['fecha']}] {r['tipo']} — {r['descripcion'][:60]}")
        lines.append(f"  id={r['id']}")
        if r.get("preview"):
            snippet = r["preview"].replace("\n", " ")
            lines.append(f"  ...{snippet[:200]}...")
        lines.append("")
    return f"{len(rows)} documento(s) com '{termo}' [{motor}]:\n\n" + "\n".join(lines)


@mcp.tool()
def buscar_sancoes(rut: str = "") -> str:
    """
    Retorna sanções CMF. Se rut for informado, filtra pela empresa da watchlist
    e por todas as suas subsidiárias/marcas (via company_aliases).
    Sem rut, retorna as 30 sanções mais recentes.
    """
    if rut:
        try:
            rows = _sql(
                """
                SELECT s.fecha_sancion, s.tipo_sancion, s.monto_uf, s.monto_clp,
                       s.descripcion, s.entidade_sancionada
                FROM cmf_sanciones s
                WHERE s.rut_empresa_watchlist = ?
                UNION
                SELECT s.fecha_sancion, s.tipo_sancion, s.monto_uf, s.monto_clp,
                       s.descripcion, s.entidade_sancionada
                FROM cmf_sanciones s
                WHERE EXISTS (
                    SELECT 1 FROM company_aliases a
                    WHERE a.rut_holding = ?
                      AND lower(s.descripcion) LIKE '%' || lower(a.alias) || '%'
                )
                ORDER BY fecha_sancion DESC
                """,
                [rut, rut],
            )
            header = f"Sanções para RUT {rut} (holding + subsidiárias):"
        except Exception:
            rows = _sql(
                """
                SELECT fecha_sancion, tipo_sancion, monto_uf, monto_clp,
                       descripcion, entidade_sancionada
                FROM cmf_sanciones
                WHERE rut_empresa_watchlist = ?
                ORDER BY fecha_sancion DESC
                """,
                [rut],
            )
            header = f"Sanções para RUT {rut}:"
    else:
        rows = _sql(
            """
            SELECT fecha_sancion, entidade_sancionada, tipo_sancion, monto_uf, monto_clp
            FROM cmf_sanciones
            ORDER BY fecha_sancion DESC
            LIMIT 30
            """
        )
        header = "30 sanções mais recentes:"
    if not rows:
        return "Nenhuma sanção encontrada."
    lines = []
    for r in rows:
        if r.get("monto_uf"):
            monto = f"UF {float(r['monto_uf']):,.2f}"
        elif r.get("monto_clp"):
            monto = f"CLP {int(r['monto_clp']):,}"
        else:
            monto = "—"
        entidade = r.get("entidade_sancionada", r.get("descripcion", ""))[:60]
        lines.append(f"[{r['fecha_sancion']}] {r['tipo_sancion']:20} {monto:18} {entidade}")
    return header + "\n" + "-" * 80 + "\n" + "\n".join(lines)


@mcp.tool()
def buscar_transacoes(
    rut: str,
    desde: str = "2020-01-01",
    ate: str = "2099-12-31",
    tipo: str = "",
    limit: int = 50,
) -> str:
    """
    Retorna transações Art. 20 (insider trading) de uma empresa.
    Parâmetros:
      rut   — RUT da empresa (ex: 93.007.000-9)
      desde — data inicial YYYY-MM-DD (padrão: 2020-01-01)
      ate   — data final YYYY-MM-DD
      tipo  — 'E' (venda/Enajenación) ou 'A' (compra/Adquisición); vazio = todos
      limit — máximo de resultados (padrão: 50)
    Relações comuns: D=Director, G=Gerente, AM=Accionista Mayoritario, C=Cónyuge
    """
    tipo_filter = "AND tipo_transacao = ?" if tipo else ""
    params = [rut, desde, ate] if not tipo else [rut, desde, ate, tipo]
    params.append(int(limit))
    rows = _sql(
        f"""
        SELECT fecha_transacao, tipo_transacao, nome_sujeto, rut_sujeto,
               relacion, nemotecnico, num_acciones, precio_unitario,
               monto_transacao, en_bolsa, observaciones
        FROM cmf_art20
        WHERE rut_empresa = ?
          AND fecha_transacao BETWEEN ? AND ?
          {tipo_filter}
        ORDER BY fecha_transacao DESC
        LIMIT ?
        """,
        params,
    )
    if not rows:
        return f"Nenhuma transação Art. 20 encontrada para RUT {rut} no período."

    TIPO_LABEL = {"E": "VENDA", "A": "COMPRA"}
    lines = []
    for r in rows:
        tipo_label = TIPO_LABEL.get(r["tipo_transacao"], r["tipo_transacao"])
        acciones = f"{int(r['num_acciones']):,}" if r.get("num_acciones") else "—"
        monto = f"CLP {int(r['monto_transacao']):,}" if r.get("monto_transacao") else "—"
        lines.append(
            f"[{r['fecha_transacao']}] {tipo_label:6} {r['relacion'] or '?':4} "
            f"{(r['nome_sujeto'] or '')[:35]:35} {r['nemotecnico'] or '':8} {acciones:>12} ações  {monto}"
        )
        if r.get("observaciones"):
            lines.append(f"  obs: {r['observaciones'][:120]}")
    header = f"{len(rows)} transação(ões) Art. 20 para RUT {rut}:"
    return header + "\n" + "-" * 100 + "\n" + "\n".join(lines)


@mcp.tool()
def buscar_movimentacoes_acionarias(
    rut: str,
    desde: str = "2020-01-01",
    ate: str = "2099-12-31",
    limit: int = 30,
) -> str:
    """
    Retorna movimentações acionárias combinando Art. 20 e Hechos Esenciales.
    Use quando buscar_transacoes retornar poucos resultados — holdings grandes
    frequentemente reportam movimentações via Hecho Esencial.
    """
    art20_rows = _sql(
        f"""
        SELECT fecha_transacao AS fecha, 'Art.20' AS fonte,
               tipo_transacao, nome_sujeto, relacion,
               nemotecnico, num_acciones, monto_transacao, observaciones
        FROM cmf_art20
        WHERE rut_empresa = ?
          AND fecha_transacao BETWEEN ? AND ?
        ORDER BY fecha_transacao DESC
        LIMIT {int(limit)}
        """,
        [rut, desde, ate],
    )

    he_rows = _sql(
        f"""
        SELECT fecha, 'HE' AS fonte,
               tipo, descripcion, id, link_download
        FROM cmf_docs
        WHERE rut_empresa = ?
          AND fecha BETWEEN ? AND ?
          AND (
            lower(descripcion) LIKE '%paquete accion%'
            OR lower(descripcion) LIKE '%enajenaci_n%'
            OR lower(descripcion) LIKE '%adquisici_n de acciones%'
            OR lower(descripcion) LIKE '%cambio en la propiedad%'
            OR lower(descripcion) LIKE '%accionista relevante%'
            OR lower(descripcion) LIKE '%accionista mayoritario%'
            OR lower(descripcion) LIKE '%participaci_n accionaria%'
            OR lower(descripcion) LIKE '%oferta de adquisici_n%'
            OR lower(descripcion) LIKE '% opa %'
            OR lower(descripcion) LIKE '%cambio de control%'
            OR lower(descripcion) LIKE '%desinversi_n%'
          )
        ORDER BY fecha DESC
        LIMIT {int(limit)}
        """,
        [rut, desde, ate],
    )

    if not art20_rows and not he_rows:
        return f"Nenhuma movimentação acionária encontrada para RUT {rut} no período."

    lines = []
    if art20_rows:
        TIPO_LABEL = {"E": "VENDA", "A": "COMPRA"}
        lines.append(f"── Art. 20 ({len(art20_rows)} registros) ──")
        for r in art20_rows:
            tipo_label = TIPO_LABEL.get(r["tipo_transacao"], r["tipo_transacao"] or "?")
            acciones = f"{int(r['num_acciones']):,}" if r.get("num_acciones") else "—"
            monto = f"CLP {int(r['monto_transacao']):,}" if r.get("monto_transacao") else "—"
            lines.append(
                f"[{r['fecha']}] {tipo_label:6} {(r['relacion'] or '?'):4} "
                f"{(r['nome_sujeto'] or '')[:35]:35} {acciones:>14} ações  {monto}"
            )
            if r.get("observaciones"):
                lines.append(f"  obs: {r['observaciones'][:120]}")

    if he_rows:
        lines.append("")
        lines.append(f"── Hechos Esenciales com movimentação acionária ({len(he_rows)} registros) ──")
        for r in he_rows:
            lines.append(f"[{r['fecha']}] {r['tipo'][:30]:30} {r['descripcion'][:70]}")
            lines.append(f"  id={r['id']}")

    return f"Movimentações acionárias para RUT {rut}:\n\n" + "\n".join(lines)


@mcp.tool()
def buscar_financeiros(rut: str, periodo: str = "") -> str:
    """
    Retorna dados financeiros IFRS de uma empresa por RUT.
    Parâmetros:
      rut     — RUT no formato 93.007.000-9
      periodo — filtro de período no formato 'YYYY-QN' (ex: '2024-Q4'); vazio = todos
    Campos: receita, ebitda, lucro_liq, total_ativo, divida_liq, caixa, capex (em milhares)
    """
    params: list = [rut]
    periodo_filter = ""
    if periodo:
        periodo_filter = "AND periodo = ?"
        params.append(periodo)
    rows = _sql(
        f"""
        SELECT periodo, tipo, moeda, receita, ebitda, lucro_liq,
               total_ativo, divida_liq, caixa, capex
        FROM cmf_financials
        WHERE rut_empresa = ?
          {periodo_filter}
        ORDER BY periodo DESC, tipo
        """,
        params,
    )
    if not rows:
        msg = f"Nenhum dado financeiro para RUT {rut}"
        if periodo:
            msg += f" no período {periodo}"
        return msg + "."

    def fmt(v):
        if v is None:
            return "        —"
        try:
            return f"{float(v):>12,.0f}"
        except (TypeError, ValueError):
            return f"{str(v):>12}"

    lines = []
    for r in rows:
        moeda = r["moeda"] or "?"
        lines.append(
            f"\n[{r['periodo']}] {r['tipo']}  (moeda: {moeda}, valores em milhares)"
        )
        lines.append(f"  Receita:      {fmt(r['receita'])}")
        lines.append(f"  EBITDA:       {fmt(r['ebitda'])}")
        lines.append(f"  Lucro líq:    {fmt(r['lucro_liq'])}")
        lines.append(f"  Total ativo:  {fmt(r['total_ativo'])}")
        lines.append(f"  Dívida líq:   {fmt(r['divida_liq'])}")
        lines.append(f"  Caixa:        {fmt(r['caixa'])}")
        lines.append(f"  Capex:        {fmt(r['capex'])}")

    header = f"Dados financeiros para RUT {rut} ({len(rows)} período(s)):"
    return header + "\n" + "─" * 55 + "\n".join(lines)


@mcp.tool()
def list_tables() -> str:
    """Lista todas as tabelas do banco CMF com contagem de linhas."""
    rows = _sql(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    if not rows:
        return "Nenhuma tabela encontrada."
    lines = []
    for r in rows:
        tbl = r["name"]
        count_rows = _sql(f"SELECT COUNT(*) AS n FROM [{tbl}]")
        n = count_rows[0]["n"] if count_rows else "?"
        lines.append(f"  {tbl:<40} {n:>10,} linhas")
    return "Tabelas no banco cmf_research.db:\n" + "\n".join(lines)


@mcp.tool()
def describe_table(table: str) -> str:
    """
    Retorna colunas, tipos e constraints de uma tabela.
    Parâmetros:
      table — nome da tabela (ex: 'cmf_docs', 'companies_cl')
    """
    rows = _sql(f"PRAGMA table_info([{table}])")
    if not rows:
        return f"Tabela '{table}' não encontrada."
    lines = [f"Colunas de '{table}':\n"]
    lines.append(f"  {'#':<4} {'nome':<30} {'tipo':<20} {'notnull':<8} {'default':<15} pk")
    lines.append("  " + "─" * 82)
    for r in rows:
        pk = "PK" if r["pk"] else ""
        nn = "NOT NULL" if r["notnull"] else ""
        dflt = str(r["dflt_value"]) if r["dflt_value"] is not None else ""
        lines.append(
            f"  {r['cid']:<4} {r['name']:<30} {r['type']:<20} {nn:<8} {dflt:<15} {pk}"
        )
    # Mostra índices também
    idx_rows = _sql(f"PRAGMA index_list([{table}])")
    if idx_rows:
        lines.append(f"\nÍndices em '{table}':")
        for ix in idx_rows:
            lines.append(f"  [{ix['seq']}] {ix['name']}  unique={ix['unique']}")
    return "\n".join(lines)


@mcp.tool()
def query(sql: str, limit: int = 500) -> str:
    """
    Executa um SELECT SQL ad-hoc contra o banco CMF (somente leitura).
    Parâmetros:
      sql   — instrução SELECT (não permite INSERT/UPDATE/DELETE/DROP)
      limit — máximo de linhas retornadas (padrão: 500)
    Exemplo: SELECT rut_empresa, COUNT(*) FROM cmf_docs GROUP BY rut_empresa ORDER BY 2 DESC
    """
    normalized = sql.strip().lstrip(";").upper()
    if not normalized.startswith("SELECT") and not normalized.startswith("WITH"):
        return "Erro: apenas instruções SELECT ou WITH (CTE) são permitidas."
    # Word-boundary check: evita falso positivo em nomes como 'delete_stats' ou 'create_date'
    if re.search(r'\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH)\b', normalized):
        return "Erro: instrução não permitida. Use apenas SELECT."

    limit = max(1, min(int(limit), 5000))
    # Injeta LIMIT se não houver
    if "LIMIT" not in normalized:
        sql = sql.rstrip().rstrip(";") + f" LIMIT {limit}"

    try:
        rows = _sql(sql)
    except Exception as e:
        return f"Erro SQL: {e}"

    if not rows:
        return "Nenhuma linha retornada."

    rows = rows[:limit]
    cols = list(rows[0].keys())
    # Header
    col_widths = [max(len(c), max((len(str(r.get(c, ""))) for r in rows), default=0)) for c in cols]
    col_widths = [min(w, 40) for w in col_widths]

    def cell(v, w):
        s = str(v) if v is not None else "NULL"
        return s[:w].ljust(w)

    header = "  ".join(c.ljust(w) for c, w in zip(cols, col_widths))
    sep = "  ".join("─" * w for w in col_widths)
    data_lines = [
        "  ".join(cell(r.get(c), w) for c, w in zip(cols, col_widths))
        for r in rows
    ]
    return f"{header}\n{sep}\n" + "\n".join(data_lines) + f"\n\n({len(rows)} linhas)"


if __name__ == "__main__":
    mcp.run()
