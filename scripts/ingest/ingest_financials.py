"""
Ingest de dados financeiros (IFRS) da CMF Chile — pestania=3.

**Arquitetura XBRL-first:**
  1. Faz POST na pestania=3 para obter a página da entidade.
  2. Localiza o link oficial "Estados financieros (XBRL)" (safec_ifrs_verarchivo.php).
  3. Baixa o ZIP, extrai o arquivo *_C.xbrl (consolidado) ou *_I.xbrl (individual).
  4. Lê tags IFRS padronizadas (ifrs-full:Revenue, ProfitLoss, etc.) com filtragem
     de contextos consolidados puros (sem dimensões/segmentos).
  5. Fallback para HTML scraping apenas quando o arquivo XBRL não está disponível.

**D&A e EBITDA:**
  D&A vem da tag ifrs-full:DepreciationAndAmortisationExpense (ou fallback
  DepreciationExpense + AmortisationExpense). Esta tag existe no arquivo XBRL
  independentemente de a empresa reportar DFC pelo método direto ou indireto,
  pois a reconciliação do método indireto (IAS 7.20) é sempre incluída no XBRL.
  EBITDA = EBIT + D&A.

**Capex:**
  ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities
  (valor absoluto — DFC registra saídas como negativo).

Armazena:
  cmf_financials     — campos agregados (receita, ebitda, capex, lucro_liq, …)
  cmf_demonstrativos — todos os rótulos IFRS como linhas (habilitam vw_dre_cl / vw_dfc_cl)

Uso:
  python scripts/ingest/ingest_financials.py            # todos os trimestres disponíveis
  python scripts/ingest/ingest_financials.py --rut 90.690.000-9
  python scripts/ingest/ingest_financials.py --ano 2024 --trimestre 4
  python scripts/ingest/ingest_financials.py --apenas-consolidado
"""
import argparse
import io
import re
import sys
import time
import zipfile
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode, urljoin

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, make_id, upsert, http_post, http_get
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL

REQUEST_DELAY_S = 1.5
ANOS_HISTORICO = 10
TRIMESTRES = ["12", "09", "06", "03"]


# ─── Mapeamento XBRL Tag → campo no banco ────────────────────────────────────
# Organizados por demonstração financeira.
# Cada campo lista tags em ordem de prioridade (primeiro match vence).
# Tags de "duration" (DRE/DFC) e "instant" (Balanço) são separadas no parser.

_XBRL_DURATION_MAP = {
    # DRE
    "receita": [
        "ifrs-full:Revenue",
    ],
    "_ebit": [
        "ifrs-full:ProfitLossFromOperatingActivities",
    ],
    "lucro_liq": [
        "ifrs-full:ProfitLossAttributableToOwnersOfParent",
        "ifrs-full:ProfitLoss",
    ],
    # D&A — sempre presente na reconciliação do método indireto (IAS 7.20)
    "_da": [
        "ifrs-full:DepreciationAndAmortisationExpense",
    ],
    "_dep": [
        "ifrs-full:DepreciationExpense",
    ],
    "_amo": [
        "ifrs-full:AmortisationExpense",
    ],
    # Capex (DFC investimento)
    "_capex": [
        "ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    ],
}

_XBRL_INSTANT_MAP = {
    "total_ativo": [
        "ifrs-full:Assets",
    ],
    "caixa": [
        "ifrs-full:CashAndCashEquivalents",
    ],
    # Dívida financeira CP — vários nomes possíveis na taxonomia IFRS
    "_divida_cp": [
        "ifrs-full:OtherCurrentFinancialLiabilities",
        "ifrs-full:CurrentFinancialLiabilities",
        "ifrs-full:ShorttermBorrowings",
    ],
    # Dívida financeira LP
    "_divida_lp": [
        "ifrs-full:OtherNoncurrentFinancialLiabilities",
        "ifrs-full:NoncurrentFinancialLiabilities",
        "ifrs-full:LongtermBorrowings",
    ],
    "patrimonio": [
        "ifrs-full:Equity",
    ],
}


# ─── Mapeamento HTML (fallback) ── rótulos em espanhol → campo no banco ──────
# Usado apenas quando o arquivo XBRL não está disponível para o período.
_LABEL_MAP = {
    # ── DRE ──────────────────────────────────────────────────────────────────
    # Receita
    "ingresos de actividades ordinarias":                            "receita",
    "ingresos por actividades ordinarias":                           "receita",
    "ingresos por ventas":                                           "receita",
    "ingresos de la operación":                                      "receita",
    "ingresos operacionales":                                        "receita",
    "ingresos totales":                                              "receita",
    # EBIT (resultado operacional — intermediário para EBITDA)
    "ganancias (pérdidas) de actividades operacionales":             "_ebit",
    "ganancia (pérdida) de actividades operacionales":               "_ebit",
    "resultado operacional":                                         "_ebit",
    "resultado de explotación":                                      "_ebit",
    "utilidad (pérdida) de operación":                               "_ebit",
    "utilidad (pérdida) operacional":                                "_ebit",
    "resultado antes de resultados no operacionales":                "_ebit",
    "ganancia (pérdida) por actividades de operación":               "_ebit",
    "ganancias (pérdidas) por actividades de operación":             "_ebit",
    # Lucro líquido atribuível ao controlador
    "ganancia (pérdida) atribuible a los propietarios de la controladora":  "lucro_liq",
    "ganancia (pérdida), atribuible a los propietarios de la controladora": "lucro_liq",
    "ganancia (pérdida) atribuible a propietarios de la controladora":      "lucro_liq",
    # Lucro total (fallback)
    "ganancia (pérdida)":                                            "lucro_liq",
    # ── Balanço ──────────────────────────────────────────────────────────────
    "total de activos":                                              "total_ativo",
    "activos totales":                                               "total_ativo",
    "total activos":                                                 "total_ativo",
    "efectivo y equivalentes al efectivo":                           "caixa",
    "efectivo y equivalentes de efectivo":                           "caixa",
    "otros pasivos financieros corrientes":                          "_divida_cp",
    "pasivos financieros corrientes":                                "_divida_cp",
    "otros pasivos financieros no corrientes":                       "_divida_lp",
    "pasivos financieros no corrientes":                             "_divida_lp",
    # ── DFC ──────────────────────────────────────────────────────────────────
    "depreciación y amortización":                                   "_da",
    "depreciaciones y amortizaciones":                               "_da",
    "gasto por depreciación y amortización":                         "_da",
    "gastos de depreciación y amortización":                         "_da",
    "gastos por depreciación y amortización":                        "_da",
    "gastos por depreciaciones y amortizaciones":                    "_da",
    "depreciación, amortización y agotamiento":                      "_da",
    "agotamiento, depreciación y amortización":                      "_da",
    "depreciación y amortización de propiedades, plantas y equipos": "_da",
    "cargo por depreciación y amortización":                         "_da",
    "depreciación del período":                                      "_da",
    "depreciación del ejercicio":                                    "_da",
    "amortización del período":                                      "_da",
    "amortización del ejercicio":                                    "_da",
    "depreciación de activos por derecho de uso":                    "_da",
    "depreciación de activos de uso por derecho":                    "_da",
    "depreciación activos por derecho de uso":                       "_da",
    # Capex
    "compras de propiedades, planta y equipo":                       "_capex",
    "compras de propiedades, plantas y equipos":                     "_capex",
    "adquisiciones de propiedades, plantas y equipos":               "_capex",
    "adquisiciones de propiedades, planta y equipo":                 "_capex",
    "adquisición de propiedades, planta y equipo":                   "_capex",
    "pagos por compra de propiedades, planta y equipo":              "_capex",
    "pagos por compra de propiedades, plantas y equipos":            "_capex",
    "pagos por adquisiciones de propiedades, plantas y equipos":     "_capex",
    "pagos para adquirir propiedades, planta y equipo":              "_capex",
    "pagos para adquirir propiedades, plantas y equipos":            "_capex",
    "adquisicion de propiedades, plantas y equipos":                 "_capex",
    "inversiones en propiedades, planta y equipo":                   "_capex",
    "inversiones en propiedades, plantas y equipos":                 "_capex",
    "desembolsos para adquirir propiedades, planta y equipo":        "_capex",
    "adquisición de propiedades de inversión":                       "_capex",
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


# ─── XBRL Parser ─────────────────────────────────────────────────────────────

def _parse_xbrl_contexts(xml_str: str, ano: str, mm: str):
    """
    Parseia os contextos XBRL e retorna dois sets:
    - clean_duration: IDs de contextos consolidados de duração cujo endDate == ano-mm
    - clean_instant: IDs de contextos consolidados instantâneos cujo instant == ano-mm

    Contextos com dimensões (segment/scenario/Member) são filtrados.
    """
    ctx_blocks = re.findall(
        r'<xbrli:context id=["\']([^"\']+)["\']>(.*?)</xbrli:context>',
        xml_str, re.DOTALL,
    )
    target_prefix = f"{ano}-{mm.zfill(2)}"

    clean_duration: set[str] = set()
    clean_instant: set[str] = set()

    for cid, body in ctx_blocks:
        # Ignorar contextos com dimensões analíticas (segmentos, membros)
        has_dims = (
            "<xbrli:segment" in body
            or "<xbrli:scenario" in body
            or "Member" in body
        )
        if has_dims:
            continue

        # Duration context (DRE / DFC)
        end_m = re.search(r"<xbrli:endDate>([^<]+)</xbrli:endDate>", body)
        if end_m and end_m.group(1).startswith(target_prefix):
            clean_duration.add(cid)
            continue

        # Instant context (Balanço)
        inst_m = re.search(r"<xbrli:instant>([^<]+)</xbrli:instant>", body)
        if inst_m and inst_m.group(1).startswith(target_prefix):
            clean_instant.add(cid)

    return clean_duration, clean_instant


def _extract_xbrl_tags(xml_str: str, clean_duration: set, clean_instant: set):
    """
    Extrai todas as tags ifrs-full do XBRL, retornando dois dicts:
    - dur_tags: {tag_name: value_str} para contextos de duração
    - inst_tags: {tag_name: value_str} para contextos instantâneos

    Apenas o primeiro valor encontrado por tag é retido (prioridade ao período atual).
    """
    all_matches = re.findall(
        r'<(ifrs-full:[A-Za-z]+)[^>]*contextRef=["\']([^"\']+)["\'][^>]*>([^<]+)<',
        xml_str,
    )

    dur_tags: dict[str, str] = {}
    inst_tags: dict[str, str] = {}

    for tag, ctx, val in all_matches:
        if ctx in clean_duration and tag not in dur_tags:
            dur_tags[tag] = val
        elif ctx in clean_instant and tag not in inst_tags:
            inst_tags[tag] = val

    return dur_tags, inst_tags


def _detect_currency_xbrl(xml_str: str) -> Optional[str]:
    """Detecta a moeda principal a partir de <xbrli:unit> no XBRL."""
    # Procura unidades monetárias (iso4217:USD, iso4217:CLP)
    units = re.findall(r"<xbrli:measure>iso4217:([A-Z]+)</xbrli:measure>", xml_str)
    if units:
        # A moeda mais frequente é a principal
        from collections import Counter
        return Counter(units).most_common(1)[0][0]
    return None


def _detect_scale_xbrl(xml_str: str) -> float:
    """
    Detecta a escala dos valores XBRL.
    Os demonstrativos da CMF Chile usam "miles" (milhares) no HTML.
    O XBRL armazena valores em unidades inteiras.
    Retorna o divisor para converter de unidades para milhares.
    """
    # Verificar atributo decimals — decimals="-3" significa valores em milhares
    decimals = re.findall(r'decimals="([^"]+)"', xml_str[:5000])
    if decimals:
        # decimals="-3" → unidades, mas expresso em mil (divido por 1000)
        # decimals="0" → unidades inteiras
        # De qualquer forma, a CMF Chile expõe em unidades e a base opera em miles
        pass
    return 1000.0


def _lookup_xbrl(tags: dict, candidates: list[str]) -> Optional[float]:
    """Procura o primeiro match de tags XBRL nos candidatos."""
    for tag in candidates:
        if tag in tags:
            try:
                return float(tags[tag])
            except (ValueError, TypeError):
                continue
    return None


def parse_xbrl_financials(xml_str: str, ano: str, mm: str, tipo: str = "C") -> Optional[dict]:
    """
    Parseia um arquivo XBRL consolidado/individual e retorna dict com campos financeiros.
    Retorna None se não encontrar dados suficientes.
    """
    clean_dur, clean_inst = _parse_xbrl_contexts(xml_str, ano, mm)
    if not clean_dur and not clean_inst:
        return None

    dur_tags, inst_tags = _extract_xbrl_tags(xml_str, clean_dur, clean_inst)
    if not dur_tags and not inst_tags:
        return None

    scale = _detect_scale_xbrl(xml_str)
    moeda = _detect_currency_xbrl(xml_str)

    # ── Campos de duração (DRE / DFC) ────────────────────────────────────────
    receita = _lookup_xbrl(dur_tags, _XBRL_DURATION_MAP["receita"])
    ebit = _lookup_xbrl(dur_tags, _XBRL_DURATION_MAP["_ebit"])
    lucro_liq = _lookup_xbrl(dur_tags, _XBRL_DURATION_MAP["lucro_liq"])
    capex_raw = _lookup_xbrl(dur_tags, _XBRL_DURATION_MAP["_capex"])

    # D&A — tag agregada ou componentes separados (Depreciação + Amortização)
    da = _lookup_xbrl(dur_tags, _XBRL_DURATION_MAP["_da"])
    if da is None:
        dep = _lookup_xbrl(dur_tags, _XBRL_DURATION_MAP["_dep"])
        amo = _lookup_xbrl(dur_tags, _XBRL_DURATION_MAP["_amo"])
        if dep is not None or amo is not None:
            da = abs(dep or 0) + abs(amo or 0)

    # ── Campos instantâneos (Balanço) ────────────────────────────────────────
    total_ativo = _lookup_xbrl(inst_tags, _XBRL_INSTANT_MAP["total_ativo"])
    caixa = _lookup_xbrl(inst_tags, _XBRL_INSTANT_MAP["caixa"])
    divida_cp = _lookup_xbrl(inst_tags, _XBRL_INSTANT_MAP["_divida_cp"])
    divida_lp = _lookup_xbrl(inst_tags, _XBRL_INSTANT_MAP["_divida_lp"])
    patrimonio = _lookup_xbrl(inst_tags, _XBRL_INSTANT_MAP["patrimonio"])

    # Verifica se temos ao menos 1 dado útil
    has_data = any(v is not None for v in [receita, ebit, lucro_liq, total_ativo])
    if not has_data:
        return None

    # ── Converter de unidades para milhares (padrão CMF) ─────────────────────
    def to_miles(v):
        return v / scale if v is not None else None

    receita = to_miles(receita)
    ebit_miles = to_miles(ebit)
    lucro_liq = to_miles(lucro_liq)
    total_ativo = to_miles(total_ativo)
    caixa = to_miles(caixa)
    divida_cp = to_miles(divida_cp)
    divida_lp = to_miles(divida_lp)
    patrimonio_val = to_miles(patrimonio)
    da_miles = abs(to_miles(da)) if da is not None else None
    capex = abs(to_miles(capex_raw)) if capex_raw is not None else None

    # ── Dívida líquida ───────────────────────────────────────────────────────
    divida_total = (divida_cp or 0) + (divida_lp or 0)
    caixa_val = caixa or 0
    divida_liq = (divida_total - caixa_val) if divida_total else None

    # ── EBITDA = EBIT + D&A ──────────────────────────────────────────────────
    da_val = da_miles if da_miles and da_miles > 0 else 0
    if ebit_miles is not None and da_val > 0:
        ebitda = ebit_miles + da_val
    elif ebit_miles is not None:
        ebitda = ebit_miles
    elif da_val > 0:
        ebitda = da_val
    else:
        ebitda = None

    # ── Construir dict de rótulos IFRS para cmf_demonstrativos ───────────────
    all_labels: dict[str, float] = {}
    for tag, val_str in dur_tags.items():
        try:
            label = tag.replace("ifrs-full:", "").lower()
            # CamelCase → separação por espaços
            label = re.sub(r"([a-z])([A-Z])", r"\1 \2", label).lower()
            all_labels[label] = float(val_str) / scale
        except (ValueError, TypeError):
            pass
    for tag, val_str in inst_tags.items():
        try:
            label = tag.replace("ifrs-full:", "").lower()
            label = re.sub(r"([a-z])([A-Z])", r"\1 \2", label).lower()
            if label not in all_labels:
                all_labels[label] = float(val_str) / scale
        except (ValueError, TypeError):
            pass

    return {
        "receita": receita,
        "lucro_liq": lucro_liq,
        "total_ativo": total_ativo,
        "caixa": caixa,
        "divida_liq": divida_liq,
        "ebitda": ebitda,
        "capex": capex,
        "moeda": moeda,
        "_all_labels": all_labels,
        "_source": "xbrl",
    }


# ─── HTML Scraper (fallback) ─────────────────────────────────────────────────

def _fetch_html_financials(soup: BeautifulSoup, label_values: dict) -> Optional[dict]:
    """
    Fallback: extrai dados financeiros das tabelas HTML da CMF.
    Usado somente quando o arquivo XBRL não está disponível.
    """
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

    # Fallback EBIT
    ebit = result.pop("_ebit")
    if ebit is None:
        if "ganancia bruta" in label_values:
            bruta = label_values["ganancia bruta"] or 0
            adm = label_values.get("gastos de administración", 0) or 0
            dist = label_values.get("costos de distribución", 0) or 0
            ebit = bruta - (adm + dist)
        elif "ganancia (pérdida) procedente de operaciones continuadas" in label_values:
            ebit = label_values["ganancia (pérdida) procedente de operaciones continuadas"]
        elif "ganancias (pérdidas) procedentes de operaciones continuadas" in label_values:
            ebit = label_values["ganancias (pérdidas) procedentes de operaciones continuadas"]
        elif "ganancia (pérdida), antes de impuestos" in label_values:
            ebit = label_values["ganancia (pérdida), antes de impuestos"]
        elif "ganancia (pérdida) antes de impuestos" in label_values:
            ebit = label_values["ganancia (pérdida) antes de impuestos"]

    # EBITDA
    da = result.pop("_da") or 0
    if ebit is not None and da > 0:
        result["ebitda"] = ebit + da
    elif ebit is not None:
        result["ebitda"] = ebit
    elif da > 0:
        result["ebitda"] = da
    else:
        result["ebitda"] = None

    # Capex
    capex_raw = result.pop("_capex")
    result["capex"] = abs(capex_raw) if capex_raw else None

    result["_all_labels"] = label_values
    result["_source"] = "html"
    return result


# ─── Função principal de fetch ────────────────────────────────────────────────

def fetch_financials(rut: str, params: dict, ano: str, mm: str, tipo: str = "C") -> Optional[dict]:
    """
    Baixa dados financeiros para um período.
    
    Estratégia XBRL-first:
      1. Faz POST na pestania=3 para obter a página.
      2. Tenta localizar e baixar o arquivo XBRL oficial.
      3. Se XBRL disponível → parseia via parse_xbrl_financials().
      4. Se XBRL indisponível → fallback para HTML scraping.
    
    Retorna dict com campos do banco ou None.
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

    # ── Tentativa 1: XBRL (preferencial) ─────────────────────────────────────
    for a in soup.find_all("a", href=True):
        if "safec_ifrs_verarchivo" in a["href"] and "xbrl" in a.get_text(strip=True).lower():
            try:
                full_xbrl_url = urljoin(ENTITY_URL, a["href"])
                resp = http_get(full_xbrl_url, headers=HEADERS, timeout=25)
                if resp.content.startswith(b"PK"):  # ZIP magic bytes
                    with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
                        # Prioriza arquivo do tipo correspondente (*_C.xbrl ou *_I.xbrl)
                        xbrl_file = next(
                            (n for n in z.namelist() if n.endswith(f"_{tipo}.xbrl")),
                            None,
                        )
                        if not xbrl_file:
                            xbrl_file = next(
                                (n for n in z.namelist() if n.endswith(".xbrl")),
                                None,
                            )
                        if xbrl_file:
                            xml_content = z.read(xbrl_file).decode("utf-8", errors="ignore")
                            result = parse_xbrl_financials(xml_content, ano, mm, tipo)
                            if result is not None:
                                return result
            except Exception:
                pass  # fallthrough to HTML
            break

    # ── Tentativa 2: HTML scraping (fallback) ────────────────────────────────
    tables = soup.find_all("table")
    if len(tables) < 3:
        return None

    # Moeda do header HTML
    moeda = None
    header_text = tables[1].get_text(" ", strip=True)
    if "usd" in header_text.lower():
        moeda = "USD"
    elif "clp" in header_text.lower() or "peso" in header_text.lower():
        moeda = "CLP"

    # Parse todas as tabelas HTML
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

    result = _fetch_html_financials(soup, label_values)
    if result is not None:
        result["moeda"] = moeda
    return result


# ─── Persistência ─────────────────────────────────────────────────────────────

_TIPOS = [("C", "consolidado"), ("I", "individual")]


def _upsert_periodo(conn, rut: str, ticker: str, periodo: str,
                    tipo_code: str, tipo_nome: str, data: dict) -> int:
    """Persiste um período em cmf_financials e cmf_demonstrativos. Retorna 1."""
    all_labels = data.pop("_all_labels", {})
    source = data.pop("_source", "unknown")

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


# ─── CLI ──────────────────────────────────────────────────────────────────────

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

                    skip_keys = {"moeda", "_all_labels", "_source"}
                    if not data or all(v is None for k, v in data.items() if k not in skip_keys):
                        time.sleep(REQUEST_DELAY_S)
                        continue

                    n_contas = len(data.get("_all_labels", {}))
                    source = data.get("_source", "?")
                    receita_str = f"receita={data.get('receita'):,.0f}" if data.get("receita") else "sem receita"
                    ebitda_str  = f"  ebitda={data.get('ebitda'):,.0f}" if data.get("ebitda") else ""
                    total_inserted += _upsert_periodo(
                        conn, rut, ticker, periodo, tipo_code, tipo_nome, data
                    )
                    print(f"  {periodo} [{tipo_nome[:3]}]: {receita_str}{ebitda_str} {data.get('moeda') or ''} ({n_contas} contas) [{source}]")

                    time.sleep(REQUEST_DELAY_S)

    conn.close()
    print(f"\nIngest financials concluído. {total_inserted} períodos inseridos/atualizados.")


if __name__ == "__main__":
    main()
