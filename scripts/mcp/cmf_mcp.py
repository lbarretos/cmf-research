"""
MCP Server — CMF Research Database (SQLite local)

Ferramentas disponíveis:
  listar_empresas()                              → empresas na watchlist
  buscar_documentos(rut, desde, ate, tipo)       → hechos esenciales com metadados
  ler_documento(doc_id)                          → texto extraído de um doc específico
  buscar_texto(termo, rut?)                      → full-text search; sem rut = todas empresas
  buscar_sancoes(rut)                            → sanções CMF de uma empresa
  buscar_transacoes(rut, desde, ate, tipo, cat)  → transações Art. 20 (insider trading)
  buscar_movimentacoes_acionarias(rut)           → Art. 20 + Hechos Esenciales combinados
  buscar_financeiros(rut, periodo)               → dados financeiros IFRS por empresa/período
  buscar_serie_financeira(rut, conta, ...)       → série temporal de um campo financeiro
  buscar_constitucion(rut)                       → dados de constituição legal
  buscar_accionistas(rut, periodo, serie)        → 12 maiores acionistas / estrutura societária
  buscar_directores(rut, tipo)                   → registro de directores e gerentes
  list_tables()                                  → lista tabelas do banco com contagem de linhas
  describe_table(table)                          → colunas e tipos de uma tabela
  query(sql, limit)                              → executa SELECT ad-hoc (somente leitura)
"""
import functools
import os
import re
import sqlite3
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

sys.path.insert(0, str(Path(__file__).parents[1] / "analysis"))
from map_holdings import (
    build_conglomerate_profile,
    render_ascii_tree,
    list_conglomerates,
)
from hybrid_search import search_hybrid

# Carrega .env do repositório
_ENV_PATH = Path(__file__).parents[2] / ".env"
if _ENV_PATH.exists():
    for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())
_SQLITE_PATH = os.environ.get("SQLITE_PATH") or str(Path(__file__).parents[2] / "data" / "cmf_research.db")


def _check_db_accessible() -> tuple[bool, str]:
    p = Path(_SQLITE_PATH).expanduser()
    try:
        resolved = p.resolve()
    except Exception:
        resolved = p
    parts = resolved.parts
    if len(parts) >= 3 and parts[1] == "Volumes":
        vol_path = Path("/Volumes") / parts[2]
        if not vol_path.exists() or not os.path.ismount(str(vol_path)):
            return False, f"O disco removível '{vol_path.name}' não está conectado ou montado."
    if not p.exists():
        return False, f"Banco SQLite não encontrado em {_SQLITE_PATH}."
    return True, ""


_ok, _err = _check_db_accessible()
if not _ok:
    print(f"AVISO: {_err}", file=sys.stderr)
    print("Execute: python scripts/run_migrations.py && python scripts/seed_companies.py (ou conecte o disco)", file=sys.stderr)

mcp = FastMCP("cmf-research")


def _db() -> sqlite3.Connection:
    ok, err = _check_db_accessible()
    if not ok:
        raise RuntimeError(f"ERRO: {err} Conecte o disco para consultar a base CMF.")
    conn = sqlite3.connect(_SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def _sql(query: str, params: list = None) -> list[dict]:
    conn = _db()
    try:
        cur = conn.execute(query, params or [])
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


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
    rut = _resolve_rut(rut)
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


@functools.lru_cache(maxsize=1)
def _fts5_available() -> bool:
    """Verifica se a tabela FTS5 cmf_docs_fts existe no banco."""
    rows = _sql(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='cmf_docs_fts'"
    )
    return bool(rows)


def _table_exists(table: str) -> bool:
    """Verifica se uma tabela existe no banco."""
    rows = _sql(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        [table],
    )
    return bool(rows)


def _resolve_rut(ident: str) -> str:
    """Resolve ticker, alias ou RUT para o RUT padrão da empresa."""
    ident = (ident or "").strip()
    if not ident:
        return ""
    # 1. Se já é um RUT direto
    r = _sql("SELECT rut FROM companies_cl WHERE rut = ?", [ident])
    if r:
        return r[0]["rut"]
    # 2. Busca por ticker exato
    r = _sql("SELECT rut FROM companies_cl WHERE upper(ticker) = upper(?)", [ident])
    if r:
        return r[0]["rut"]
    # 3. Busca por alias em company_aliases
    if _table_exists("company_aliases"):
        r = _sql("SELECT ca.rut_holding as rut FROM company_aliases ca WHERE upper(ca.alias) = upper(?)", [ident])
        if r:
            return r[0]["rut"]
    # 4. Busca por prefixo do ticker (ex: SQM -> SQM-B)
    r = _sql("SELECT rut FROM companies_cl WHERE upper(ticker) LIKE upper(?)", [f"{ident}%"])
    if r:
        return r[0]["rut"]
    # 5. Busca por substring do nome oficial
    r = _sql("SELECT rut FROM companies_cl WHERE upper(nome_cmf) LIKE upper(?)", [f"%{ident}%"])
    if r:
        return r[0]["rut"]
    return ident


_TIPO_LABEL = {"E": "VENDA", "A": "COMPRA"}


def _fmt_number(v, width: int = 12) -> str:
    if v is None:
        return f"{'—':>{width}}"
    try:
        return f"{float(v):>{width},.0f}"
    except (TypeError, ValueError):
        return f"{str(v):>{width}}"


@mcp.tool()
def buscar_texto(termo: str, rut: str = "", limit: int = 10) -> str:
    """
    Busca rápida em comunicados e Hechos Esenciales brutos (tabela cmf_docs).
    ATENÇÃO LLM: Esta ferramenta é voltada para localizar fatos relevantes pontuais.
    Para relatórios aprofundados (Análisis Razonado / MD&A, Memoria Anual, Atas de Juntas) com
    citação de página e controle de tokens, PREFIRA 'buscar_trecho_analitico'.

    Dica para LLMs: Converta consultas em português ou inglês para a terminologia técnica
    em espanhol chileno (ex: 'fato relevante dividendo' -> 'dividendo', 'reparto utilidades').

    Parâmetros:
      termo — palavra ou frase em espanhol (ex: 'dividendo' ou '"junta ordinaria"')
      rut   — RUT ou Ticker da empresa (ex: 'SQM-B' ou 89.862.200-2); se omitido busca em todas
      limit — máximo de resultados (padrão: 10)
    """
    lim = int(limit)
    cross = not rut  # sem rut = busca cross-empresa

    if _fts5_available():
        if cross:
            rows = _sql(
                f"""
                SELECT c.id, c.rut_empresa, co.ticker, co.nome_cmf,
                       c.fecha, c.tipo, c.descripcion,
                       snippet(cmf_docs_fts, 0, '>>>', '<<<', '...', 20) AS preview
                FROM cmf_docs_fts fts
                JOIN cmf_docs c ON c.rowid = fts.rowid
                JOIN companies_cl co ON co.rut = c.rut_empresa
                WHERE cmf_docs_fts MATCH ?
                ORDER BY rank
                LIMIT {lim}
                """,
                [termo],
            )
        else:
            rows = _sql(
                f"""
                SELECT c.id, c.rut_empresa, '' AS ticker, '' AS nome_cmf,
                       c.fecha, c.tipo, c.descripcion,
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
        if cross:
            rows = _sql(
                f"""
                SELECT d.id, d.rut_empresa, c.ticker, c.nome_cmf,
                       d.fecha, d.tipo, d.descripcion,
                       substr(d.texto_extraido, 1, 500) AS preview
                FROM cmf_docs d
                JOIN companies_cl c ON c.rut = d.rut_empresa
                WHERE d.texto_extraido IS NOT NULL
                  AND lower(d.texto_extraido) LIKE lower(?)
                ORDER BY d.fecha DESC
                LIMIT {lim}
                """,
                [f"%{termo}%"],
            )
        else:
            rows = _sql(
                f"""
                SELECT id, rut_empresa, '' AS ticker, '' AS nome_cmf,
                       fecha, tipo, descripcion,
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
        scope = "todas as empresas" if cross else f"RUT {rut}"
        return f"Nenhum documento com '{termo}' encontrado em {scope}."

    lines = []
    for r in rows:
        empresa = f"[{r['ticker']}] " if r.get("ticker") else ""
        lines.append(f"[{r['fecha']}] {empresa}{r['tipo']} — {r['descripcion'][:60]}")
        lines.append(f"  id={r['id']}  rut={r['rut_empresa']}")
        if r.get("preview"):
            snippet = r["preview"].replace("\n", " ")
            lines.append(f"  ...{snippet[:200]}...")
        lines.append("")

    scope = "todas as empresas" if cross else f"RUT {rut}"
    return f"{len(rows)} documento(s) com '{termo}' em {scope} [{motor}]:\n\n" + "\n".join(lines)


@mcp.tool()
def buscar_sancoes(rut: str = "") -> str:
    """
    Retorna sanções CMF. Se rut for informado, filtra pela empresa da watchlist
    e por todas as suas subsidiárias/marcas (via company_aliases).
    Sem rut, retorna as 30 sanções mais recentes.
    """
    if rut:
        rut = _resolve_rut(rut)
        if _table_exists("company_aliases"):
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
        else:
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
    categoria: str = "",
    limit: int = 50,
) -> str:
    """
    Retorna transações Art. 20 (insider trading) de uma empresa.
    Parâmetros:
      rut       — RUT da empresa (ex: 93.007.000-9)
      desde     — data inicial YYYY-MM-DD (padrão: 2020-01-01)
      ate       — data final YYYY-MM-DD
      tipo      — 'E' (venda) ou 'A' (compra); vazio = todos
      categoria — compra_diretoria | venda_diretoria | compra_majoritario |
                  venda_majoritario | outro; vazio = todos
      limit     — máximo de resultados (padrão: 50)
    Relações: D=Director, G=Gerente, AM=Accionista Mayoritario, C=Cónyuge, EDI=Entidad
    """
    rut = _resolve_rut(rut)
    extra_filters = []
    params: list = [rut, desde, ate]
    if tipo:
        extra_filters.append("AND tipo_transacao = ?")
        params.append(tipo)
    if categoria:
        extra_filters.append("AND categoria = ?")
        params.append(categoria)
    params.append(int(limit))
    rows = _sql(
        f"""
        SELECT fecha_transacao, tipo_transacao, nome_sujeto, rut_sujeto,
               relacion, nemotecnico, num_acciones, precio_unitario,
               monto_transacao, en_bolsa, observaciones, categoria
        FROM cmf_art20
        WHERE rut_empresa = ?
          AND fecha_transacao BETWEEN ? AND ?
          {' '.join(extra_filters)}
        ORDER BY fecha_transacao DESC
        LIMIT ?
        """,
        params,
    )
    if not rows:
        return f"Nenhuma transação Art. 20 encontrada para RUT {rut} no período."

    lines = []
    for r in rows:
        tipo_label = _TIPO_LABEL.get(r["tipo_transacao"], r["tipo_transacao"])
        acciones = f"{int(r['num_acciones']):,}" if r.get("num_acciones") else "—"
        monto = f"CLP {int(r['monto_transacao']):,}" if r.get("monto_transacao") else "—"
        cat = f" [{r['categoria']}]" if r.get("categoria") else ""
        lines.append(
            f"[{r['fecha_transacao']}] {tipo_label:6} {r['relacion'] or '?':4} "
            f"{(r['nome_sujeto'] or '')[:35]:35} {r['nemotecnico'] or '':8} {acciones:>12} ações  {monto}{cat}"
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
    rut = _resolve_rut(rut)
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
        lines.append(f"── Art. 20 ({len(art20_rows)} registros) ──")
        for r in art20_rows:
            tipo_label = _TIPO_LABEL.get(r["tipo_transacao"], r["tipo_transacao"] or "?")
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
    rut = _resolve_rut(rut)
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

    lines = []
    for r in rows:
        moeda = r["moeda"] or "?"
        lines.append(
            f"\n[{r['periodo']}] {r['tipo']}  (moeda: {moeda}, valores em milhares)"
        )
        lines.append(f"  Receita:      {_fmt_number(r['receita'])}")
        lines.append(f"  EBITDA:       {_fmt_number(r['ebitda'])}")
        lines.append(f"  Lucro líq:    {_fmt_number(r['lucro_liq'])}")
        lines.append(f"  Total ativo:  {_fmt_number(r['total_ativo'])}")
        lines.append(f"  Dívida líq:   {_fmt_number(r['divida_liq'])}")
        lines.append(f"  Caixa:        {_fmt_number(r['caixa'])}")
        lines.append(f"  Capex:        {_fmt_number(r['capex'])}")

    header = f"Dados financeiros para RUT {rut} ({len(rows)} período(s)):"
    return header + "\n" + "─" * 55 + "\n".join(lines)


# Campos disponíveis diretamente em cmf_financials (pivotados)
_FINANCIALS_FIELDS = frozenset(
    ("receita", "ebitda", "lucro_liq", "total_ativo", "divida_liq", "caixa", "capex")
)


@mcp.tool()
def buscar_serie_financeira(
    rut: str,
    conta: str,
    desde: str = "",
    ate: str = "",
    tipo: str = "consolidado",
) -> str:
    """
    Retorna série temporal de um campo financeiro ou rótulo IFRS para uma empresa.
    Parâmetros:
      rut   — RUT da empresa (ex: 93.007.000-9)
      conta — campo de cmf_financials (receita | ebitda | lucro_liq | total_ativo |
              divida_liq | caixa | capex) OU rótulo IFRS de cmf_demonstrativos
              (ex: 'ingresos de actividades ordinarias')
      desde — período inicial no formato 'YYYY-QN' (ex: '2022-Q1'); opcional
      ate   — período final (ex: '2024-Q4'); opcional
      tipo  — 'consolidado' (padrão) ou 'individual'
    """
    rut = _resolve_rut(rut)
    conta_norm = conta.strip().lower()
    period_filters = []
    params: list = [rut, tipo]
    if desde:
        period_filters.append("AND periodo >= ?")
        params.append(desde)
    if ate:
        period_filters.append("AND periodo <= ?")
        params.append(ate)
    pf = " ".join(period_filters)

    if conta_norm in _FINANCIALS_FIELDS:
        # Consulta direta a cmf_financials (campo já pivotado)
        rows = _sql(
            f"""
            SELECT periodo, tipo, {conta_norm} AS valor, moeda
            FROM cmf_financials
            WHERE rut_empresa = ? AND tipo = ?
              {pf}
            ORDER BY periodo
            """,
            params,
        )
        fonte = "cmf_financials"
        label = conta_norm
    else:
        # Busca rótulo IFRS em cmf_demonstrativos (match exato primeiro, LIKE fallback)
        # conta_norm deve vir ANTES dos params de período (correspondente ao placeholder
        # "AND lower(conta) = ?" que aparece antes de {pf} no SQL).
        period_values = params[2:]  # [desde, ate] ou subset; params = [rut, tipo, ...]
        params_exact = [rut, tipo, conta_norm] + period_values
        rows = _sql(
            f"""
            SELECT periodo, tipo, conta AS label, valor, moeda
            FROM cmf_demonstrativos
            WHERE rut_empresa = ? AND tipo = ?
              AND lower(conta) = ?
              {pf}
            ORDER BY periodo
            """,
            params_exact,
        )
        if not rows:
            params_like = [rut, tipo, f"%{conta_norm}%"] + period_values
            rows = _sql(
                f"""
                SELECT periodo, tipo, conta AS label, valor, moeda
                FROM cmf_demonstrativos
                WHERE rut_empresa = ? AND tipo = ?
                  AND lower(conta) LIKE ?
                  {pf}
                ORDER BY periodo
                """,
                params_like,
            )
        fonte = "cmf_demonstrativos"
        label = rows[0].get("label", conta) if rows else conta

    if not rows:
        return f"Nenhum dado para '{conta}' / RUT {rut} ({tipo})."

    moeda = rows[0].get("moeda") or "?"
    header = f"Série: {label}  |  RUT {rut}  |  {tipo}  |  moeda: {moeda} (milhares)  [fonte: {fonte}]"
    sep = "─" * len(header)
    lines = [header, sep]
    for r in rows:
        lines.append(f"  {r['periodo']}   {_fmt_number(r['valor'], 14)}")

    return "\n".join(lines)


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
    if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", table):
        return f"Erro: nome de tabela inválido: '{table}'."
    if not _table_exists(table):
        return f"Tabela '{table}' não encontrada."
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
    # Subquery wrapper garante o LIMIT mesmo quando o usuário inclui LIMIT próprio
    wrapped = f"SELECT * FROM ({sql.rstrip().rstrip(';')}) LIMIT {limit}"

    try:
        rows = _sql(wrapped)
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


@mcp.tool()
def buscar_constitucion(rut: str) -> str:
    """
    Retorna dados de constituição legal de uma empresa por RUT ou Ticker.
    Parâmetros:
      rut — RUT no formato 89.862.200-2 ou Ticker (ex: SQM-B, COPEC)
    """
    target_rut = _resolve_rut(rut)
    rows = _sql(
        """
        SELECT c.*, co.ticker as company_ticker, co.nome_cmf
        FROM cmf_constitucion_legal c
        JOIN companies_cl co ON co.rut = c.rut_empresa
        WHERE c.rut_empresa = ?
        """,
        [target_rut],
    )
    if not rows:
        return f"Dados de constituição legal não encontrados para '{rut}'."
    r = rows[0]
    lines = [
        f"Empresa: {r['razon_social']} ({r['company_ticker']} — RUT: {r['rut_empresa']})",
        "─" * 60,
        f"Notaría:                     {r['notaria'] or '—'} ({r['ciudad_notaria'] or '—'})",
        f"Data da Escritura:           {r['fecha_escritura'] or '—'}",
        f"Registro de Comércio:        {r['registro_comercio_ciudad'] or '—'} | Fojas: {r['fojas'] or '—'} | Nro: {r['numero'] or '—'}",
        f"Data de Registro:            {r['fecha_registro'] or '—'}",
        f"Publicação Diário Oficial:   {r['publicacion_diario_oficial'] or '—'}",
        f"Domicílio Estatutos:         {r['domicilio_estatutos'] or '—'}",
        f"Organismo Autorizador:       {r['organismo_autorizo'] or '—'} (Dec/Res: {r['nro_decreto_resolucion'] or '—'})",
    ]
    return "\n".join(lines)


@mcp.tool()
def buscar_accionistas(rut: str, periodo: str = "", serie: str = "") -> str:
    """
    Retorna os maiores acionistas de uma empresa por RUT ou Ticker.
    Parâmetros:
      rut     — RUT (ex: 93.007.000-9) ou Ticker (ex: SQM-B)
      periodo — YYYY-MM (se omitido, usa o período mais recente)
      serie   — filtro por série de ações (ex: 'TOTAL', 'AA', 'B', etc.)
    """
    target_rut = _resolve_rut(rut)

    if not periodo:
        p_row = _sql("SELECT MAX(periodo) as p FROM cmf_accionistas WHERE rut_empresa = ?", [target_rut])
        if p_row and p_row[0]["p"]:
            periodo = p_row[0]["p"]
        else:
            return f"Nenhum registro de acionistas encontrado para '{rut}'."

    filters = ["rut_empresa = ?", "periodo = ?"]
    params = [target_rut, periodo]
    if serie:
        filters.append("serie = ?")
        params.append(serie)

    query_sql = f"""
        SELECT ranking, nombre_accionista, serie, num_acciones_pagadas, pct_propiedad
        FROM cmf_accionistas
        WHERE {' AND '.join(filters)}
        ORDER BY serie, ranking
    """
    rows = _sql(query_sql, params)
    if not rows:
        return f"Nenhum registro de acionistas para '{rut}' no período {periodo}."

    lines = [f"Estrutura Acionária ({periodo}) — RUT: {target_rut}", "─" * 75]
    lines.append(f"{'#':3} {'SÉRIE':6} {'%':>7} {'AÇÕES PAGAS':>16}  {'ACIONISTA'}")
    lines.append("─" * 75)
    for r in rows:
        pct_str = f"{r['pct_propiedad']:.2f}%" if r['pct_propiedad'] is not None else "—"
        acoes_str = f"{r['num_acciones_pagadas']:,.0f}" if r['num_acciones_pagadas'] is not None else "—"
        lines.append(f"{r['ranking'] or 0:<3} {r['serie']:<6} {pct_str:>7} {acoes_str:>16}  {r['nombre_accionista']}")

    return "\n".join(lines)


@mcp.tool()
def buscar_directores(rut: str, tipo: str = "") -> str:
    """
    Retorna o registro de diretores, gerentes e executivos de uma empresa por RUT ou Ticker.
    Parâmetros:
      rut  — RUT (ex: 93.007.000-9) ou Ticker (ex: SQM-B)
      tipo — filtro: 'DIRECTOR', 'EJECUTIVO', 'LIQUIDADOR' (ou vazio para todos)
    """
    target_rut = _resolve_rut(rut)

    filters = ["rut_empresa = ?"]
    params = [target_rut]
    if tipo:
        filters.append("tipo_persona = ?")
        params.append(tipo.upper())

    query_sql = f"""
        SELECT tipo_persona, rut_persona, nombre, cargo, cargo_ejecutivo_principal, fecha_nombramiento
        FROM cmf_directores_ejecutivos
        WHERE {' AND '.join(filters)}
        ORDER BY tipo_persona, cargo
    """
    rows = _sql(query_sql, params)
    if not rows:
        return f"Nenhum membro de governança encontrado para '{rut}'."

    lines = [f"Governança Corporativa (Diretoria e Executivos) — RUT: {target_rut}", "─" * 80]
    lines.append(f"{'TIPO':9} {'CARGO':28} {'NOME':32} {'DATA':10}")
    lines.append("─" * 80)
    for r in rows:
        cargo_disp = r['cargo_ejecutivo_principal'] or r['cargo']
        lines.append(f"{r['tipo_persona']:<9} {cargo_disp[:28]:<28} {r['nombre'][:32]:<32} {r['fecha_nombramiento'] or '—':<10}")

    return "\n".join(lines)


@mcp.tool()
def buscar_filiais(rut: str, periodo: str = "") -> str:
    """
    Retorna as filiais e subsidiárias com demonstrações financeiras (EEFF Filiales - pestania=33).
    Parâmetros:
      rut     — RUT (ex: 91.705.000-7) ou Ticker (ex: QUINENCO, FALABELLA)
      periodo — Período opcional (ex: '2024-12')
    """
    target_rut = _resolve_rut(rut)
    filters = ["rut_matriz = ?"]
    params = [target_rut]
    if periodo:
        filters.append("periodo = ?")
        params.append(periodo)

    query_sql = f"""
        SELECT periodo, nombre_filial, fecha_presentacion, link_download
        FROM cmf_filiales_eeff
        WHERE {' AND '.join(filters)}
        ORDER BY periodo DESC, nombre_filial ASC
    """
    rows = _sql(query_sql, params)
    if not rows:
        return f"Nenhuma filial encontrada para '{rut}'" + (f" no período {periodo}." if periodo else ".")

    lines = [f"Subsidiárias com EEFF Arquivadas — RUT Matriz: {target_rut}", "─" * 80]
    lines.append(f"{'PERÍODO':9} {'DATA':10}  {'NOME DA FILIAL'}")
    lines.append("─" * 80)
    for r in rows:
        lines.append(f"{r['periodo']:<9} {r['fecha_presentacion'] or '—':<10}  {r['nombre_filial']}")
        lines.append(f"          Download: {r['link_download']}")

    return "\n".join(lines)


@mcp.tool()
def buscar_actas(rut: str, tipo_junta: str = "", limit: int = 10) -> str:
    """
    Retorna o histórico de Atas de Juntas de Acionistas (Ordinárias e Extraordinárias).
    Parâmetros:
      rut        — RUT (ex: 93.007.000-9) ou Ticker (ex: SQM-B)
      tipo_junta — 'Ordinaria' ou 'Extraordinaria' (ou vazio para ambas)
      limit      — Quantidade máxima de registros (padrão: 10)
    """
    target_rut = _resolve_rut(rut)
    filters = ["rut_empresa = ?", "categoria = 'junta'"]
    params = [target_rut]
    if tipo_junta:
        filters.append("lower(tipo) LIKE ?")
        params.append(f"%{tipo_junta.lower()}%")

    query_sql = f"""
        SELECT fecha, tipo, descripcion, link_download
        FROM cmf_docs
        WHERE {' AND '.join(filters)}
        ORDER BY fecha DESC
        LIMIT ?
    """
    params.append(limit)
    rows = _sql(query_sql, params)
    if not rows:
        return f"Nenhuma ata de junta encontrada para '{rut}'."

    lines = [f"Atas de Juntas de Acionistas — RUT: {target_rut}", "─" * 80]
    for r in rows:
        lines.append(f"• [{r['fecha']}] {r['tipo']}")
        lines.append(f"  {r['descripcion']}")
        lines.append(f"  Link: {r['link_download']}")
    return "\n".join(lines)


@mcp.tool()
def buscar_transacoes_art12(rut: str = "", tipo_evento: str = "", limit: int = 15) -> str:
    """
    Retorna eventos de participação relevante sob o Artigo 12 da Ley 18.045
    (cruzamento do limiar de 10%, variações em bloco de >= 5% ou fatos relevantes de controle).
    Parâmetros:
      rut         — RUT ou Ticker (opcional, vazio traz todas as empresas)
      tipo_evento — Filtro: 'CRUZO_10_PCT', 'VARIACAO_5_PCT', 'HECHO_ESENCIAL_ART12' (ou vazio)
      limit       — Quantidade máxima de registros (padrão: 15)
    """
    filters = []
    params = []
    if rut:
        target_rut = _resolve_rut(rut)
        filters.append("rut_empresa = ?")
        params.append(target_rut)

    if tipo_evento:
        filters.append("tipo_evento = ?")
        params.append(tipo_evento.upper())

    where_sql = f"WHERE {' AND '.join(filters)}" if filters else ""
    query_sql = f"""
        SELECT ticker, periodo_atual, tipo_evento, nombre_accionista, delta_pct, pct_atual, descricao_evento
        FROM cmf_art12_eventos
        {where_sql}
        ORDER BY periodo_atual DESC, abs(delta_pct) DESC
        LIMIT ?
    """
    params.append(limit)
    rows = _sql(query_sql, params)
    if not rows:
        return "Nenhum evento do Artigo 12 encontrado com os critérios fornecidos."

    lines = ["Eventos Relevantes de Participação Acionária (Art. 12 Ley 18.045)", "─" * 80]
    for r in rows:
        ticker_str = f"[{r['ticker']}]" if r['ticker'] else ""
        delta_str = f"({r['delta_pct']:+.2f}%)" if r['delta_pct'] else ""
        lines.append(f"• {r['periodo_atual']} {ticker_str:<12} | {r['tipo_evento']}")
        lines.append(f"  Acionista: {r['nombre_accionista']} {delta_str}")
        lines.append(f"  Detalhe: {r['descricao_evento']}")
    return "\n".join(lines)


def _chunks_fts5_available() -> bool:
    """Verifica se a tabela virtual FTS5 cmf_doc_chunks_fts existe e está acessível."""
    try:
        rows = _sql("SELECT 1 FROM cmf_doc_chunks_fts LIMIT 1")
        return True
    except Exception:
        return False


@mcp.tool()
def buscar_trecho_analitico(
    query: str,
    rut: str = "",
    tipo_doc: str = "",
    periodo: str = "",
    limit: int = 5,
    max_tokens_budget: int = 2000,
) -> str:
    """
    FERRAMENTA RAG PADRÃO: Busca trechos analíticos qualificados (chunks) de relatórios e
    documentos corporativos da CMF (Análisis Razonado / MD&A, Memoria Anual, Atas de Juntas).
    Utiliza indexação FTS5 BM25 com metadados detalhados de citação (páginas de origem, empresa, período e seção).
    Garante respeito estrito ao orçamento de tokens (Context Budget) para LLMs.

    ORIENTAÇÃO CRUCIAL PARA LLMs:
    1. O índice textual foi construído em ESPANHOL. SEMPRE formule ou traduza a 'query' para
       termos técnicos em espanhol chileno (ex: 'investimento em fábricas' -> 'propiedades planta y equipo',
       'contrato de arrendamento' -> 'contrato de arrendamiento', 'acordo de acionistas' -> 'pacto de accionistas',
       'venda de lítio' -> 'ventas de litio').
    2. 'rut' aceita tanto RUT (ex: '93.007.000-9') quanto Ticker ('SQM', 'FALABELLA', 'CCU') ou nome parcial.
    3. Para citações em respostas ao usuário, SEMPRE utilize o formato fornecido no cabeçalho
       do trecho: [TICKER] [tipo_doc] (período) — Pág. X-Y | Seção: Z.

    Parâmetros:
      query             — Termo ou frase de pesquisa em ESPANHOL (ex: 'ventas litio Salar', 'capex', 'dividendos')
      rut               — RUT, Ticker ou Nome da empresa para filtrar (ex: 'SQM', 'FALABELLA')
      tipo_doc          — Filtro por tipo: 'analisis_razonado', 'memoria', 'acta_junta' (ou vazio para todos;
                          'memoria_anual' é aceito como sinônimo de 'memoria')
      periodo           — Período opcional (ex: '2024-Q4', '2024')
      limit             — Máximo de trechos a retornar (padrão: 5, máx: 15)
      max_tokens_budget — Orçamento máximo de tokens no contexto retornado (padrão: 2000)
    """
    lim = max(1, min(int(limit), 15))
    budget = int(max_tokens_budget)

    target_rut = _resolve_rut(rut) if rut else None
    if tipo_doc == "memoria_anual":
        tipo_doc = "memoria"

    rows, fonte = search_hybrid(
        query=query,
        target_rut=target_rut,
        tipo_doc=tipo_doc,
        periodo=periodo,
        limit=lim,
        sql_fn=_sql,
    )

    if not rows:
        return f"Nenhum trecho analítico encontrado para a busca '{query}' com os filtros informados."

    lines = [f"Resultados da Busca Analítica — [{len(rows)} trechos via {fonte}]", "═" * 80]
    total_tokens_consumed = 0

    for idx, r in enumerate(rows, 1):
        chunk_tokens = r.get("token_count") or (len(r["texto"].split()))
        if total_tokens_consumed + chunk_tokens > budget:
            remaining_tokens = budget - total_tokens_consumed
            if remaining_tokens >= 50 and idx == 1:
                words = r["texto"].split()[:remaining_tokens]
                r["texto"] = " ".join(words) + "\n[... trecho truncado para respeitar teto de tokens ...]"
                chunk_tokens = len(words)
                total_tokens_consumed += chunk_tokens

                ticker_disp = f"[{r['ticker']}] " if r.get("ticker") else ""
                doc_disp = r.get("tipo_doc") or "Documento"
                periodo_disp = f" ({r['periodo']})" if r.get("periodo") else ""
                p_inicio = r.get("pagina_inicio") or "?"
                p_fim = r.get("pagina_fim") or "?"
                pag_disp = f"Pág. {p_inicio}" if p_inicio == p_fim else f"Págs. {p_inicio}–{p_fim}"
                secao_disp = f" | Seção: {r['secao']}" if r.get("secao") else ""

                lines.append(f"\n── [{idx}/{len(rows)}] {ticker_disp}{doc_disp}{periodo_disp} — {pag_disp}{secao_disp} ──")
                lines.append(f"Citação ID: {r['id']} | Tokens: ~{chunk_tokens}")
                lines.append(r["texto"].strip())

            lines.append(f"\n[Aviso: Orçamento de contexto atingido ({total_tokens_consumed}/{budget} tokens). Chunks restantes omitidos.]")
            break

        total_tokens_consumed += chunk_tokens
        ticker_disp = f"[{r['ticker']}] " if r.get("ticker") else ""
        doc_disp = r.get("tipo_doc") or "Documento"
        periodo_disp = f" ({r['periodo']})" if r.get("periodo") else ""
        p_inicio = r.get("pagina_inicio") or "?"
        p_fim = r.get("pagina_fim") or "?"
        pag_disp = f"Pág. {p_inicio}" if p_inicio == p_fim else f"Págs. {p_inicio}–{p_fim}"
        secao_disp = f" | Seção: {r['secao']}" if r.get("secao") else ""

        lines.append(f"\n── [{idx}/{len(rows)}] {ticker_disp}{doc_disp}{periodo_disp} — {pag_disp}{secao_disp} ──")
        lines.append(f"Citação ID: {r['id']} | Tokens: ~{chunk_tokens}")
        lines.append(r["texto"].strip())

    return "\n".join(lines)


@mcp.tool()
def mapear_grupo_economico(grupo: str = "", ticker: str = "") -> str:
    """
    FERRAMENTA DE GOVERNANÇA E CONTROLE SOCIETÁRIO:
    Mapeia a estrutura societária piramidal, participações cruzadas, interlocking directorates
    (conselheiros cruzados em múltiplos boards) e eventos do Artigo 12 para os grandes
    conglomerados econômicos chilenos ou a partir de uma empresa cotada (ticker/RUT).

    Parâmetros:
      grupo   — Chave ou nome do conglomerado (ex: 'luksic', 'matte', 'angelini', 'pampa',
                'paulmann', 'cap', 'claro', 'enel'). Se vazio, passe 'ticker'.
      ticker  — Ticker ou RUT da empresa (ex: 'SQM-B', 'VAPORES', 'CCU', 'CMPC', 'COPEC', 'CENCOSUD').
                O algoritmo detectará automaticamente o grupo controlador e suas empresas irmãs/subsidiárias.
    """
    target = grupo.strip() or ticker.strip()
    if not target:
        return list_conglomerates()

    # Se target for RUT, tenta resolver para Ticker
    if re.match(r"^\d{1,2}\.\d{3}\.\d{3}-[\dkK]$", target):
        rows = _sql("SELECT ticker FROM companies_cl WHERE rut = ?", [target])
        if rows and rows[0].get("ticker"):
            target = rows[0]["ticker"]

    try:
        profile = build_conglomerate_profile(target, sql_fn=_sql)
        return render_ascii_tree(profile)
    except Exception as e:
        return f"Erro ao mapear grupo econômico '{target}': {e}"


@mcp.tool()
def buscar_titulos_divida(
    ticker_ou_rut: str,
    limit: int = 20,
) -> str:
    """
    FERRAMENTA DE DÍVIDA CORPORATIVA E BONOS CMF:
    Consulta títulos de dívida corporativa, linhas de bonos autorizadas, séries emitidas,
    prospectos de emissão e escrituras públicas arquivadas na CMF Chile (pestanias 42 e 100).

    Permite analisar a estrutura de financiamento de longo prazo, perfil de séries (ex: Séries AE, AC),
    moeda de emissão (UF, USD, CLP), linhas registradas e links de download oficiais dos prospectos.

    Parâmetros:
      ticker_ou_rut — Ticker (ex: 'FALABELLA', 'SQM-B', 'CENCOSUD') ou RUT da empresa emissora.
      limit         — Máximo de títulos/emissões a retornar (padrão: 20, máx: 50).
    """
    target_rut = _resolve_rut(ticker_ou_rut)
    co_rows = _sql("SELECT ticker, nome_cmf FROM companies_cl WHERE rut = ?", [target_rut])
    if not co_rows:
        return f"Empresa '{ticker_ou_rut}' não encontrada na base de dados."

    lim = max(1, min(int(limit), 50))
    ticker = co_rows[0]["ticker"] if co_rows and co_rows[0].get("ticker") else ticker_ou_rut
    nome = co_rows[0]["nome_cmf"] if co_rows and co_rows[0].get("nome_cmf") else ticker

    rows = _sql(
        """SELECT * FROM cmf_bonos_emisiones
           WHERE rut_empresa = ?
           ORDER BY fecha_emision DESC, nro_inscripcion DESC
           LIMIT ?""",
        [target_rut, lim],
    )

    if not rows:
        return f"Nenhum título de dívida ou prospecto de bônus encontrado para {ticker} ({target_rut})."

    lines = [
        f"Estrutura de Dívida e Bonos Corporativos — {ticker} ({nome})",
        f"RUT: {target_rut} | Total de títulos/registros exibidos: {len(rows)}",
        "═" * 80,
    ]

    for idx, r in enumerate(rows, 1):
        tipo_doc = r.get("tipo_documento") or "TITULO_DIVIDA"
        serie = r.get("serie") or "S/S"
        linea = r.get("nro_inscripcion") or r.get("linea_bonos") or "S/N"
        nemotecnico = f"Nemotécnico: {r['nemotecnico']} | " if r.get("nemotecnico") else ""
        fecha_em = r.get("fecha_emision") or "Data N/D"
        fecha_venc = f" | Vcto: {r['fecha_vencimiento']}" if r.get("fecha_vencimiento") else ""
        moneda = r.get("moneda") or "UF"
        monto = f" | Montante: {moneda} {r['monto_colocado']:,.2f}" if r.get("monto_colocado") else f" | Moeda: {moneda}"
        tasa = f" | Taxa: {r['tasa_caratula']}" if r.get("tasa_caratula") else ""
        plazo = f" | Prazo: {r['plazo']}" if r.get("plazo") else ""
        link = f"\nDocumento: {r['link_documento']}" if r.get("link_documento") else ""

        lines.append(f"\n[{idx}] [{tipo_doc}] Série: {serie} | Linha N°: {linea} | Data: {fecha_em}{fecha_venc}")
        lines.append(f"{nemotecnico}Tipo: {r.get('tipo_bono', 'CORPORATIVO')}{monto}{tasa}{plazo}")
        lines.append(f"Descrição: {r['descripcion']}{link}")

    return "\n".join(lines)


@mcp.tool()
def buscar_rating_credito(
    ticker_ou_rut: str,
    limit: int = 20,
) -> str:
    """
    FERRAMENTA DE RATINGS DE CRÉDITO E CLASSIFICAÇÕES DE RISCO CMF:
    Consulta o histórico de classificações de risco de crédito emitidas pelas agências reguladas
    (Fitch Ratings, Feller Rate, ICR Chile, Humphreys) para a empresa ou suas linhas de bonos.

    Exibe agência, nota de rating (ex: AAA, AA+, AA, AA-, A+, BBB+), perspectiva/tendência
    (Estable, Positiva, Negativa, En Observación), instrumento associado, data e fundamentação analítica.

    Parâmetros:
      ticker_ou_rut — Ticker (ex: 'FALABELLA', 'SQM-B', 'CENCOSUD') ou RUT da empresa avaliada.
      limit         — Máximo de classificações a retornar (padrão: 20, máx: 50).
    """
    target_rut = _resolve_rut(ticker_ou_rut)
    co_rows = _sql("SELECT ticker, nome_cmf FROM companies_cl WHERE rut = ?", [target_rut])
    if not co_rows:
        return f"Empresa '{ticker_ou_rut}' não encontrada na base de dados."

    lim = max(1, min(int(limit), 50))
    ticker = co_rows[0]["ticker"] if co_rows and co_rows[0].get("ticker") else ticker_ou_rut
    nome = co_rows[0]["nome_cmf"] if co_rows and co_rows[0].get("nome_cmf") else ticker

    rows = _sql(
        """SELECT * FROM cmf_ratings_credito
           WHERE rut_empresa = ?
           ORDER BY fecha_clasificacion DESC, id DESC
           LIMIT ?""",
        [target_rut, lim],
    )

    if not rows:
        return f"Nenhuma classificação de risco encontrada para {ticker} ({target_rut})."

    lines = [
        f"Classificações de Risco e Ratings de Crédito — {ticker} ({nome})",
        f"RUT: {target_rut} | Total de ratings exibidos: {len(rows)}",
        "═" * 80,
        f"{'Data':12s} | {'Agência':15s} | {'Rating':10s} | {'Tendência':15s} | {'Instrumento / Série'}",
        "─" * 80,
    ]

    for r in rows:
        fecha = r.get("fecha_clasificacion") or "N/D"
        agencia = r.get("agencia") or "N/D"
        cat = r.get("categoria") or "N/D"
        tend = r.get("tendencia") or "N/D"
        inst = r.get("serie_o_instrumento") or r.get("tipo_instrumento") or "Geral"
        lines.append(f"{fecha:12s} | {agencia[:15]:15s} | {cat[:10]:10s} | {tend[:15]:15s} | {inst}")

    # Detalhar fundamentos ou links quando disponíveis
    com_fundamento = [r for r in rows if r.get("fundamento") or r.get("link_documento")]
    if com_fundamento:
        lines.append("\n" + "─" * 30 + " Detalhes Analíticos / Certificados " + "─" * 30)
        for idx, r in enumerate(com_fundamento[:5], 1):
            ag = r.get("agencia", "Agência")
            cat = r.get("categoria", "")
            data_r = r.get("fecha_clasificacion", "")
            lines.append(f"\n[{idx}] {ag} ({cat}) — {data_r} [{r.get('serie_o_instrumento', '')}]")
            if r.get("fundamento"):
                lines.append(f"    Fundamento: {r['fundamento']}")
            if r.get("link_documento"):
                lines.append(f"    Certificado: {r['link_documento']}")

    return "\n".join(lines)


if __name__ == "__main__":
    mcp.run()

