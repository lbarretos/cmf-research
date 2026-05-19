"""
MCP Server — CMF Research Database
Conecta ao Neon via HTTP API (porta 443) para evitar restrições de firewall.

Ferramentas disponíveis:
  listar_empresas()                        → empresas na watchlist
  buscar_documentos(rut, desde, ate, tipo) → hechos esenciales com metadados
  ler_documento(doc_id)                    → texto extraído de um doc específico
  buscar_texto(rut, termo)                 → full-text search no texto extraído
  buscar_sancoes(rut)                      → sanções CMF de uma empresa
"""
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx
from mcp.server.fastmcp import FastMCP

# Carrega .env do repositório
_ENV_PATH = Path(__file__).parents[2] / ".env"
if _ENV_PATH.exists():
    for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

_DB_URL = os.environ.get("NEON_DATABASE_URL", "")
if not _DB_URL:
    print("ERRO: NEON_DATABASE_URL não configurado", file=sys.stderr)
    sys.exit(1)

_parsed = urlparse(_DB_URL)
_HTTP_URL = f"https://{_parsed.hostname}/sql"

mcp = FastMCP("cmf-research")


def _sql(query: str, params: list = None) -> list[dict]:
    """Executa SQL via Neon HTTP API (porta 443)."""
    resp = httpx.post(
        _HTTP_URL,
        json={"query": query, "params": params or []},
        headers={
            "Neon-Connection-String": _DB_URL,
            "Content-Type": "application/json",
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json().get("rows", [])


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
    limit: int = 50,
) -> str:
    """
    Lista hechos esenciales de uma empresa por RUT.
    Parâmetros:
      rut   — RUT no formato 89.862.200-2
      desde — data inicial YYYY-MM-DD (padrão: 2023-01-01 — 2 anos de contexto)
      ate   — data final YYYY-MM-DD
      tipo  — filtro de tipo ('Hecho Esencial', 'Información de Interés', etc.)
      limit — máximo de resultados (padrão: 50)

    Dica: para dividendos, use buscar_texto(rut, 'dividendo') que busca no
    conteúdo extraído dos PDFs e distingue provisórios de definitivos.
    Para cobrir anúncios do exercício anterior, use desde='2022-01-01'.
    """
    tipo_filter = "AND tipo = $4" if tipo else ""
    params = [rut, desde, ate, limit] if not tipo else [rut, desde, ate, tipo, limit]
    limit_param = "$5" if tipo else "$4"
    rows = _sql(
        f"""
        SELECT id, fecha, tipo, descripcion,
               texto_extraido IS NOT NULL AS tem_texto,
               link_download
        FROM cmf_docs
        WHERE rut_empresa = $1
          AND fecha BETWEEN $2 AND $3
          {tipo_filter}
        ORDER BY fecha DESC
        LIMIT {limit_param}
        """,
        params,
    )
    if not rows:
        return f"Nenhum documento encontrado para RUT {rut} no período."
    lines = []
    for r in rows:
        tem = "✓" if r["tem_texto"] else "·"
        lines.append(f"[{r['fecha']}] {tem} {r['tipo'][:30]:30} {r['descricao'][:60] if 'descricao' in r else r['descripcion'][:60]}")
        lines.append(f"  id={r['id']}  link={r['link_download'] or 'N/A'}")
    return f"{len(rows)} documentos encontrados:\n\n" + "\n".join(lines)


@mcp.tool()
def ler_documento(doc_id: str) -> str:
    """
    Retorna o texto completo extraído de um hecho esencial pelo seu ID.
    Use buscar_documentos() primeiro para obter o ID.
    """
    rows = _sql(
        "SELECT fecha, tipo, descripcion, texto_extraido, link_download FROM cmf_docs WHERE id = $1",
        [doc_id],
    )
    if not rows:
        return f"Documento {doc_id} não encontrado."
    r = rows[0]
    if not r["texto_extraido"]:
        return (
            f"Documento {doc_id} ainda não tem texto extraído.\n"
            f"Link: {r['link_download']}\n"
            f"Para extrair, rode o workflow Extract Test no GitHub Actions."
        )
    return (
        f"Data: {r['fecha']}\n"
        f"Tipo: {r['tipo']}\n"
        f"Descrição: {r['descripcion']}\n"
        f"{'─'*60}\n"
        f"{r['texto_extraido']}"
    )


@mcp.tool()
def buscar_texto(rut: str, termo: str, limit: int = 10) -> str:
    """
    Busca um termo no texto extraído dos documentos de uma empresa.
    Útil para encontrar menções a tópicos específicos (ex: 'dividendo', 'reorganización').
    Parâmetros:
      rut   — RUT da empresa (ex: 89.862.200-2)
      termo — palavra ou frase a buscar
      limit — máximo de resultados (padrão: 10)

    Para dividendos: busque 'dividendo definitivo' para separar do provisório.
    O definitivo é aprovado em Junta Ordinária (abril-maio) e cancela/complementa
    o provisório declarado ao longo do ano. Se retornar vazio, tente 'dividendo'.
    """
    rows = _sql(
        """
        SELECT id, fecha, tipo, descripcion,
               LEFT(texto_extraido, 500) AS preview
        FROM cmf_docs
        WHERE rut_empresa = $1
          AND texto_extraido ILIKE $2
        ORDER BY fecha DESC
        LIMIT $3
        """,
        [rut, f"%{termo}%", limit],
    )
    if not rows:
        return f"Nenhum documento com '{termo}' encontrado para RUT {rut}."
    lines = []
    for r in rows:
        lines.append(f"[{r['fecha']}] {r['tipo']} — {r['descripcion'][:60]}")
        lines.append(f"  id={r['id']}")
        if r["preview"]:
            snippet = r["preview"].replace("\n", " ")
            lines.append(f"  ...{snippet[:200]}...")
        lines.append("")
    return f"{len(rows)} documento(s) com '{termo}':\n\n" + "\n".join(lines)


@mcp.tool()
def buscar_sancoes(rut: str = "") -> str:
    """
    Retorna sanções CMF. Se rut for informado, filtra pela empresa da watchlist
    e por todas as suas subsidiárias/marcas registradas na tabela company_aliases.
    Sem rut, retorna as 30 sanções mais recentes de toda a base.
    """
    if rut:
        rows = _sql(
            """
            SELECT s.fecha_sancion, s.tipo_sancion, s.monto_clp, s.descripcion,
                   s.entidade_sancionada
            FROM cmf_sanciones s
            WHERE s.rut_empresa_watchlist = $1
            UNION
            SELECT s.fecha_sancion, s.tipo_sancion, s.monto_clp, s.descripcion,
                   s.entidade_sancionada
            FROM cmf_sanciones s
            WHERE EXISTS (
                SELECT 1 FROM company_aliases a
                WHERE a.rut_holding = $1
                  AND s.descripcion ILIKE '%' || a.alias || '%'
            )
            ORDER BY fecha_sancion DESC
            """,
            [rut],
        )
        header = f"Sanções para RUT {rut} (holding + subsidiárias):"
    else:
        rows = _sql(
            """
            SELECT fecha_sancion, entidade_sancionada, tipo_sancion, monto_clp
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
        monto = f"CLP {r['monto_clp']:,}" if r.get("monto_clp") else "—"
        entidade = r.get("entidade_sancionada", r.get("descripcion", ""))[:60]
        lines.append(f"[{r['fecha_sancion']}] {r['tipo_sancion']:20} {monto:15} {entidade}")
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
    tipo_filter = "AND tipo_transacao = $4" if tipo else ""
    params = [rut, desde, ate, limit] if not tipo else [rut, desde, ate, tipo, limit]
    limit_param = "$5" if tipo else "$4"
    rows = _sql(
        f"""
        SELECT fecha_transacao, tipo_transacao, nome_sujeto, rut_sujeto,
               relacion, nemotecnico, num_acciones, precio_unitario,
               monto_transacao, en_bolsa, observaciones
        FROM cmf_art20
        WHERE rut_empresa = $1
          AND fecha_transacao BETWEEN $2 AND $3
          {tipo_filter}
        ORDER BY fecha_transacao DESC
        LIMIT {limit_param}
        """,
        params,
    )
    if not rows:
        return f"Nenhuma transação Art. 20 encontrada para RUT {rut} no período."

    TIPO_LABEL = {"E": "VENDA", "A": "COMPRA"}
    lines = []
    for r in rows:
        tipo_label = TIPO_LABEL.get(r["tipo_transacao"], r["tipo_transacao"])
        acciones = f"{r['num_acciones']:,}" if r.get("num_acciones") else "—"
        monto = f"CLP {r['monto_transacao']:,}" if r.get("monto_transacao") else "—"
        bolsa = "bolsa" if r.get("en_bolsa") else "fora da bolsa"
        lines.append(
            f"[{r['fecha_transacao']}] {tipo_label:6} {r['relacion']:4} "
            f"{r['nome_sujeto'][:35]:35} {r['nemotecnico']:8} {acciones:>12} ações  {monto}"
        )
        if r.get("observaciones"):
            lines.append(f"  obs: {r['observaciones'][:120]}")
    header = f"{len(rows)} transação(ões) Art. 20 para RUT {rut}:"
    return header + "\n" + "-" * 100 + "\n" + "\n".join(lines)


if __name__ == "__main__":
    mcp.run()
