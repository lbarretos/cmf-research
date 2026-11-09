"""
Mapeamento de Grupos Econômicos & Controle Societário (Chilean Holdings & Corporate Control).

Analisa a estrutura societária piramidal, participações cruzadas, interlocking directorates
(conselheiros cruzados) e eventos regulatórios do Artigo 12 da Ley de Mercado de Valores.

Exemplos de uso:
  python scripts/analysis/map_holdings.py --grupo luksic
  python scripts/analysis/map_holdings.py --ticker SQM-B
  python scripts/analysis/map_holdings.py --grupo matte --json
  python scripts/analysis/map_holdings.py --list
  python scripts/analysis/map_holdings.py --detect-all
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).parents[2].resolve()
DATA_DIR = REPO_ROOT / "data"
_ENV_PATH = REPO_ROOT / ".env"


def get_db_path() -> Path:
    """Retorna o caminho do SQLite via os.environ, .env ou default data/cmf_research.db."""
    p = os.environ.get("SQLITE_PATH")
    if p and "cmf_mcp_test_" not in p:
        return Path(p).expanduser()
    if _ENV_PATH.exists():
        for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and line.startswith("SQLITE_PATH="):
                val = line.split("=", 1)[1].strip().strip('"\'')
                if val:
                    return Path(val).expanduser()
    return DATA_DIR / "cmf_research.db"


DEFAULT_DB_PATH = get_db_path()





def normalize_text(s: Optional[str]) -> str:
    """Normaliza strings removendo acentos, pontuação e padronizando sufixos corporativos (S.A. -> SA)."""
    if not s:
        return ""
    nfkd = unicodedata.normalize("NFKD", s)
    ascii_str = nfkd.encode("ASCII", "ignore").decode("utf-8").upper()
    for ch in [".", ",", "-", ";", ":", "/", "'", '"']:
        ascii_str = ascii_str.replace(ch, " ")
    ascii_str = " ".join(ascii_str.split())
    # Normaliza variações frequentes de sufixos societários no Chile
    ascii_str = re.sub(r"\bS\s+A\b", "SA", ascii_str)
    ascii_str = re.sub(r"\bS\s+P\s+A\b", "SPA", ascii_str)
    ascii_str = re.sub(r"\bLTDA\b", "LIMITADA", ascii_str)
    ascii_str = re.sub(r"\bC\s+DE\s+B\b", "CORREDORES DE BOLSA", ascii_str)
    return " ".join(ascii_str.split())


CANONICAL_GROUPS = {
    "luksic": {
        "id": "luksic",
        "nome": "Grupo Luksic (Quiñenco)",
        "controlador": "Família Luksic (via Andsberg Inversiones, Ruana Copper, Inversiones Río Claro)",
        "descricao": "Maior conglomerado multissetorial do Chile (Finanças, Logística Global, Bebidas, Mineração e Indústria).",
        "tickers": ["QUINENCO", "VAPORES", "CCU", "SAAM", "VSPT"],
    },
    "matte": {
        "id": "matte",
        "nome": "Grupo Matte (CMPC / Colbún / Bicecorp)",
        "controlador": "Família Matte (via Forestal O'Higgins, Forestal Bureo, Forestal Cominco, Servicios y Consultoría)",
        "descricao": "Tradicional grupo financeiro e industrial (Papel e Celulose, Geração Elétrica, Banco BICE e Telecom).",
        "tickers": ["CMPC", "COLBUN", "BICECORP", "MINERA", "PASUR", "ENTEL"],
    },
    "angelini": {
        "id": "angelini",
        "nome": "Grupo Angelini (AntarChile / Empresas Copec)",
        "controlador": "Família Angelini (via Inversiones Angelini y Cía. Ltda., Golfo Blanco)",
        "descricao": "Líder em recursos naturais, celulose e energia (Arauco, Copec, Abastible, Pesca e Combustíveis).",
        "tickers": ["ANTARCHILE", "COPEC", "ARAUCO"],
    },
    "pampa": {
        "id": "pampa",
        "nome": "Grupo Pampa / Sociedades Cascada (SQM)",
        "controlador": "Julio Ponce Lerou e Família Ponce Pinochet (via Inversiones SQYA SpA, Pampa Investments)",
        "descricao": "Estrutura piramidal das Sociedades Cascada que controla a SQM (Lítio, Nutrição Vegetal e Iodo).",
        "tickers": ["SQM-B", "CALICHERA", "OROBLANCO", "NORTEGRAN", "POTASIOS", "NITRATOS"],
    },
    "paulmann": {
        "id": "paulmann",
        "nome": "Grupo Paulmann (Cencosud)",
        "controlador": "Família Paulmann (via PK ONE Limited / Inversiones Quinchamalí)",
        "descricao": "Conglomerado de varejo multinacional (Supermercados, Lojas de Departamento e Shopping Centers).",
        "tickers": ["CENCOSUD", "CENCOSHOPP"],
    },
    "claro": {
        "id": "claro",
        "nome": "Grupo Claro (Elecmetal / Cristales)",
        "controlador": "Grupo Claro (via Hendaya, Santa Rita, Elecmetal)",
        "descricao": "Grupo com presença metalúrgica, vinícola (Santa Rita) e vidro/embalagens (Cristalerías de Chile).",
        "tickers": ["ELECMETAL", "CRISTALES", "SANTARITA"],
    },
    "cap": {
        "id": "cap",
        "nome": "Grupo CAP / Invercap",
        "controlador": "Invercap S.A. e Acionistas de Referência",
        "descricao": "Cadeia integrada de mineração de ferro, siderurgia (Huachipato) e processamento de aço (Cintac).",
        "tickers": ["INVERCAP", "CAP", "CINTAC"],
    },
    "enel": {
        "id": "enel",
        "nome": "Grupo Enel Chile",
        "controlador": "Enel S.p.A. (Itália)",
        "descricao": "Maior empresa integrada de energia elétrica do Chile (Geração renovável, transmissão e distribuição).",
        "tickers": ["ENELCHILE", "ENELGXCH", "PEHUENCHE"],
    },
}


def get_db_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    if db_path is None:
        db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_sql_fn(conn: Optional[sqlite3.Connection] = None, sql_fn: Optional[Any] = None):
    if sql_fn is not None:
        return sql_fn
    if conn is None:
        conn = get_db_connection()
    return lambda q, p=None: [dict(r) for r in conn.execute(q, p or []).fetchall()]


def get_company_info(ticker: str, sql_fn: Any) -> Optional[Dict[str, Any]]:
    rows = sql_fn(
        "SELECT rut, ticker, nome_cmf, setor, status FROM companies_cl WHERE ticker = ?",
        [ticker],
    )
    return rows[0] if rows else None


def find_group_key(term: str) -> Optional[str]:
    """Identifica se o termo fornecido corresponde a um grupo pré-definido."""
    term_clean = term.lower().strip()
    for key, data in CANONICAL_GROUPS.items():
        if key == term_clean or term_clean in data["nome"].lower():
            return key
    return None


def detect_group_for_ticker(
    ticker: str,
    conn: Optional[sqlite3.Connection] = None,
    sql_fn: Optional[Any] = None,
) -> Tuple[Optional[str], Set[str]]:
    """
    Detecta se o ticker pertence a um grupo canônico ou infere seus parceiros de grupo
    via acionistas controladores comuns, ligações diretas de filial e interlocking directorates.
    """
    _sql = _ensure_sql_fn(conn, sql_fn)
    target = ticker.upper().strip()

    # 1. Checa grupos canônicos
    for key, data in CANONICAL_GROUPS.items():
        if target in data["tickers"]:
            return key, set(data["tickers"])

    # 2. Heurística de descoberta:
    companies = _sql("SELECT ticker, nome_cmf FROM companies_cl")
    ticker_by_norm = {normalize_text(r["nome_cmf"]): r["ticker"] for r in companies}
    ticker_by_norm[target] = target

    related_tickers: Set[str] = {target}

    # a) O ticker é acionista de outra empresa da watchlist?
    for r in _sql(
        """SELECT a.ticker, a.pct_propiedad
           FROM cmf_accionistas a
           JOIN companies_cl c ON lower(trim(c.nome_cmf)) = lower(trim(a.nombre_accionista))
           WHERE c.ticker = ? AND a.pct_propiedad >= 5.0""",
        [target],
    ):
        related_tickers.add(r["ticker"])

    # b) Outra empresa da watchlist é acionista deste ticker?
    for r in _sql(
        """SELECT c.ticker
           FROM cmf_accionistas a
           JOIN companies_cl c ON lower(trim(c.nome_cmf)) = lower(trim(a.nombre_accionista))
           WHERE a.ticker = ? AND a.pct_propiedad >= 5.0""",
        [target],
    ):
        related_tickers.add(r["ticker"])

    # c) Compartilham o mesmo controlador (> 20%)?
    for r in _sql(
        """SELECT a2.ticker
           FROM cmf_accionistas a1
           JOIN cmf_accionistas a2 ON lower(trim(a1.nombre_accionista)) = lower(trim(a2.nombre_accionista))
           WHERE a1.ticker = ? AND a1.pct_propiedad >= 20.0 AND a2.pct_propiedad >= 20.0
             AND a1.ticker != a2.ticker""",
        [target],
    ):
        related_tickers.add(r["ticker"])

    # d) Interlocking directorates: compartilham >= 2 diretores?
    for r in _sql(
        """SELECT d2.ticker, count(DISTINCT d1.rut_persona) as common_directors
           FROM cmf_directores_ejecutivos d1
           JOIN cmf_directores_ejecutivos d2 ON d1.rut_persona = d2.rut_persona
           WHERE d1.ticker = ? AND d1.tipo_persona = 'DIRECTOR' AND d2.tipo_persona = 'DIRECTOR'
             AND d1.rut_persona != '' AND d1.ticker != d2.ticker
           GROUP BY d2.ticker
           HAVING common_directors >= 2""",
        [target],
    ):
        related_tickers.add(r["ticker"])

    return None, related_tickers


def build_conglomerate_profile(
    group_or_ticker: str,
    conn: Optional[sqlite3.Connection] = None,
    sql_fn: Optional[Any] = None,
) -> Dict[str, Any]:
    """Constrói o perfil societário detalhado do grupo econômico ou ticker."""
    _sql = _ensure_sql_fn(conn, sql_fn)
    query = group_or_ticker.strip()
    canon_key = find_group_key(query)

    if canon_key:
        group_meta = CANONICAL_GROUPS[canon_key]
        group_name = group_meta["nome"]
        controlador = group_meta["controlador"]
        descricao = group_meta["descricao"]
        tickers = list(group_meta["tickers"])
    else:
        detected_key, detected_tickers = detect_group_for_ticker(query.upper(), sql_fn=_sql)
        if detected_key:
            group_meta = CANONICAL_GROUPS[detected_key]
            group_name = group_meta["nome"]
            controlador = group_meta["controlador"]
            descricao = group_meta["descricao"]
            tickers = list(group_meta["tickers"])
        else:
            group_name = f"Conglomerado / Rede Corporativa: {query.upper()}"
            controlador = "Acionistas de Referência Detectados via CMF"
            descricao = f"Rede societária identificada dinamicamente a partir do nó central {query.upper()}."
            tickers = sorted(list(detected_tickers))

    # 1. Informações das empresas participantes
    companies_data = []
    for t in tickers:
        info = get_company_info(t, _sql)
        if info:
            companies_data.append(info)
        else:
            companies_data.append({"ticker": t, "nome_cmf": t, "rut": "", "setor": ""})

    # 2. Pirâmide Acionária (Holdings, Controladores e Laços Cruzados)
    ownership_links = []
    major_shareholders = {}

    placeholders = ",".join(["?"] * len(tickers))

    # Acionistas principais de cada empresa
    all_accionistas = _sql(
        f"""
        SELECT ticker, ranking, nombre_accionista, pct_propiedad, serie, periodo
        FROM cmf_accionistas
        WHERE ticker IN ({placeholders}) AND serie = 'TOTAL'
        ORDER BY ticker, ranking ASC
        """,
        tickers,
    )

    for t in tickers:
        acc_list = [a for a in all_accionistas if a["ticker"] == t]
        major_shareholders[t] = acc_list[:8]

    # Identifica laços onde uma empresa do grupo (ou sua filial) é acionista de outra
    norm_to_ticker = {}
    for c in companies_data:
        norm_to_ticker[normalize_text(c["nome_cmf"])] = c["ticker"]
        norm_to_ticker[normalize_text(c["ticker"])] = c["ticker"]

    # Busca filiais de empresas do grupo
    filiais_rows = _sql(
        f"""
        SELECT ticker, nombre_filial
        FROM cmf_filiales_eeff
        WHERE ticker IN ({placeholders})
        """,
        tickers,
    )
    filiais_map = {}
    for r in filiais_rows:
        filiais_map[normalize_text(r["nombre_filial"])] = r["ticker"]

    for acc in all_accionistas:
        acc_norm = normalize_text(acc["nombre_accionista"])
        target_ticker = acc["ticker"]
        pct = acc["pct_propiedad"]

        if pct < 0.5:
            continue

        # Link direto
        if acc_norm in norm_to_ticker and norm_to_ticker[acc_norm] != target_ticker:
            parent = norm_to_ticker[acc_norm]
            ownership_links.append({
                "from": parent,
                "to": target_ticker,
                "pct": pct,
                "via": "Participação Direta",
            })
        # Link via filial
        elif acc_norm in filiais_map and filiais_map[acc_norm] != target_ticker:
            parent = filiais_map[acc_norm]
            ownership_links.append({
                "from": parent,
                "to": target_ticker,
                "pct": pct,
                "via": f"Filial: {acc['nombre_accionista']}",
            })

    # Deduplica ownership_links mantendo maior porcentagem
    dedup_links = {}
    for lk in ownership_links:
        key = (lk["from"], lk["to"], lk["via"])
        if key not in dedup_links or lk["pct"] > dedup_links[key]["pct"]:
            dedup_links[key] = lk
    ownership_links = sorted(list(dedup_links.values()), key=lambda x: (x["from"], -x["pct"]))

    # 3. Interlocking Directorates (Conselheiros que sentam em múltiplos boards do grupo)
    directores_rows = _sql(
        f"""
        SELECT rut_persona, nombre, group_concat(DISTINCT ticker) as tickers, count(DISTINCT ticker) as n_boards
        FROM cmf_directores_ejecutivos
        WHERE ticker IN ({placeholders}) AND tipo_persona = 'DIRECTOR' AND rut_persona != ''
        GROUP BY rut_persona
        HAVING n_boards > 1
        ORDER BY n_boards DESC, nombre ASC
        """,
        tickers,
    )
    interlocking_directors = []
    for r in directores_rows:
        interlocking_directors.append({
            "rut": r["rut_persona"],
            "nome": r["nombre"].strip(),
            "n_boards": r["n_boards"],
            "tickers": r["tickers"].split(","),
        })

    # 4. Eventos Regulatórios Recentes do Artigo 12 (alterações acionárias de limiares)
    art12_events = _sql(
        f"""
        SELECT ticker, nombre_accionista, periodo_atual, delta_pct, pct_atual, tipo_evento, descricao_evento
        FROM cmf_art12_eventos
        WHERE ticker IN ({placeholders})
        ORDER BY periodo_atual DESC, abs(delta_pct) DESC
        LIMIT 10
        """,
        tickers,
    )

    return {
        "grupo_nome": group_name,
        "controlador": controlador,
        "descricao": descricao,
        "tickers": tickers,
        "empresas": companies_data,
        "ownership_links": ownership_links,
        "principais_acionistas": major_shareholders,
        "interlocking_directors": interlocking_directors,
        "art12_eventos": art12_events,
    }



def render_ascii_tree(profile: Dict[str, Any]) -> str:
    """Renderiza a estrutura corporativa em ASCII Tree / Markdown estruturado."""
    lines = []
    lines.append(f"╔════════════════════════════════════════════════════════════════════════════════╗")
    lines.append(f"║ {profile['grupo_nome'].upper():<78} ║")
    lines.append(f"╚════════════════════════════════════════════════════════════════════════════════╝")
    lines.append(f"Controlador Principal : {profile['controlador']}")
    lines.append(f"Descrição             : {profile['descricao']}")
    lines.append(f"Empresas Integrantes  : {', '.join(profile['tickers'])}\n")

    # 1. Pirâmide de Controle Societário
    lines.append("┌── [1] PIRÂMIDE DE CONTROLE & PARTICIPAÇÕES CRUZADAS ──────────────────────────")
    if profile["ownership_links"]:
        # Agrupa vínculos por matriz
        links_by_parent: Dict[str, List[Dict[str, Any]]] = {}
        for lk in profile["ownership_links"]:
            links_by_parent.setdefault(lk["from"], []).append(lk)

        for parent, children in links_by_parent.items():
            lines.append(f"│  🏢 [{parent}]")
            for idx, ch in enumerate(children):
                is_last = (idx == len(children) - 1)
                prefix = "└──" if is_last else "├──"
                lines.append(f"│     {prefix} ({ch['pct']:.2f}%) ➔ [{ch['to']}] via {ch['via']}")
            lines.append("│")
    else:
        lines.append("│  (Nenhum vínculo direto entre as companhias abertas; controle via holding privada)")
        lines.append("│")

    # 2. Acionistas Controladores / Veículos de Investimento
    lines.append("┌── [2] ACIONISTAS CONTROLADORES E VEÍCULOS DE TOPO ────────────────────────────")
    for t in profile["tickers"]:
        lines.append(f"│  📦 Empresa: [{t}]")
        accs = profile["principais_acionistas"].get(t, [])
        accs_valid = [a for a in accs if a.get("pct_propiedad", 0) > 0.05]
        if accs_valid:
            for a in accs_valid[:4]:
                pct_str = f"{a['pct_propiedad']:>6.2f}%"
                lines.append(f"│     • {pct_str}  {a['nombre_accionista']}")
        else:
            lines.append("│     • Sem dados de acionistas disponíveis")
        lines.append("│")

    # 3. Interlocking Directorates (Governança & Conselheiros Cruzados)
    lines.append("┌── [3] GOVERNANÇA CRUZADA & INTERLOCKING DIRECTORATES ─────────────────────────")
    directors = profile["interlocking_directors"]
    if directors:
        lines.append(f"│  Total de conselheiros que atuam em múltiplos boards do grupo: {len(directors)}")
        for d in directors:
            boards_str = ", ".join(f"[{tk}]" for tk in d["tickers"])
            lines.append(f"│  👤 {d['nome']:<36} ({d['rut']}) ➔ {d['n_boards']} boards: {boards_str}")
        lines.append("│")
    else:
        lines.append("│  (Nenhum conselheiro com presença cruzada detectado)")
        lines.append("│")

    # 4. Alertas do Artigo 12 (Aquisições/Vendas Significativas de Ações)
    lines.append("┌── [4] MOVIMENTAÇÕES SOCIETÁRIAS RELEVANTES (ARTIGO 12) ───────────────────────")
    events = profile["art12_eventos"]
    if events:
        for ev in events:
            sinal = "+" if ev["delta_pct"] > 0 else ""
            delta_str = f"{sinal}{ev['delta_pct']:.2f}%"
            lines.append(
                f"│  ⚡ [{ev['ticker']}] {ev['periodo_atual']} | {ev['tipo_evento']:<15} | "
                f"{ev['nombre_accionista'][:30]:<30} | {delta_str} (Atual: {ev['pct_atual']:.2f}%)"
            )
        lines.append("│")
    else:
        lines.append("│  (Nenhum evento do Artigo 12 registrado para estas empresas)")
        lines.append("│")

    return "\n".join(lines)


def list_conglomerates() -> str:
    """Lista todos os conglomerados canônicos mapeados."""
    lines = [
        "╔════════════════════════════════════════════════════════════════════════════════╗",
        "║ CONGLOMERADOS ECONÔMICOS CHILENOS PRÉ-MAPEADOS NA BASE CMF                     ║",
        "╚════════════════════════════════════════════════════════════════════════════════╝\n",
    ]
    for key, data in sorted(CANONICAL_GROUPS.items()):
        lines.append(f"• ID: {key:<10} | {data['nome']}")
        lines.append(f"  Controlador : {data['controlador']}")
        lines.append(f"  Empresas    : {', '.join(data['tickers'])}")
        lines.append(f"  Descrição   : {data['descricao']}\n")
    return "\n".join(lines)


def detect_all_clusters(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Varre todas as empresas da base para identificar agrupamentos e redes societárias."""
    cur = conn.execute("SELECT ticker FROM companies_cl ORDER BY ticker")
    all_tickers = [r[0] for r in cur.fetchall()]

    visited: Set[str] = set()
    clusters = []

    for t in all_tickers:
        if t in visited:
            continue
        _, group_tickers = detect_group_for_ticker(t, conn)
        if len(group_tickers) > 1:
            clusters.append(sorted(list(group_tickers)))
            visited.update(group_tickers)

    return clusters


def main():
    parser = argparse.ArgumentParser(
        description="Mapeamento de Grupos Econômicos, Controle Societário e Interlocking Directorates na CMF Chile."
    )
    group_opt = parser.add_mutually_exclusive_group(required=False)
    group_opt.add_argument(
        "--grupo",
        help="Nome ou chave do conglomerado (ex: luksic, matte, angelini, pampa, paulmann, cap, claro, enel)",
    )
    group_opt.add_argument(
        "--ticker",
        help="Ticker da empresa para mapear seu grupo e controle societário (ex: SQM-B, VAPORES, COPEC, CMPC)",
    )
    group_opt.add_argument(
        "--list",
        action="store_true",
        help="Lista todos os conglomerados canônicos mapeados",
    )
    group_opt.add_argument(
        "--detect-all",
        action="store_true",
        help="Descobre e exibe todos os clusters societários conectados da base",
    )

    parser.add_argument("--json", action="store_true", help="Retorna saída estruturada em JSON")
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Caminho para o SQLite (default: {DEFAULT_DB_PATH})",
    )
    args = parser.parse_args()

    if args.list:
        print(list_conglomerates())
        return

    conn = get_db_connection(args.db)

    if args.detect_all:
        clusters = detect_all_clusters(conn)
        if args.json:
            print(json.dumps(clusters, indent=2, ensure_ascii=False))
        else:
            print("════════════════════════════════════════════════════════════════════════════════")
            print(f"CLUSTERS SOCIETÁRIOS IDENTIFICADOS ({len(clusters)} grupos conectados):")
            print("════════════════════════════════════════════════════════════════════════════════")
            for idx, c in enumerate(clusters, 1):
                print(f"{idx:>2}. {', '.join(c)}")
        return

    query_target = args.grupo or args.ticker
    if not query_target:
        # Se nada for passado, exibe lista de grupos
        print(list_conglomerates())
        return

    profile = build_conglomerate_profile(query_target, conn)

    if args.json:
        print(json.dumps(profile, indent=2, ensure_ascii=False))
    else:
        print(render_ascii_tree(profile))


if __name__ == "__main__":
    main()
