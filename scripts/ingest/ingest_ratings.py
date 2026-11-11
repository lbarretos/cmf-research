"""
Ingest de Classificações de Risco e Ratings de Crédito da CMF Chile.

Endpoints da CMF (entidad.php):
  - pestania=100: Registro de Inscrição de Títulos de Dívida e Certificados Oficiais de Clasificación de Riesgo
    (Fitch Ratings, Feller Rate, ICR Chile, Humphreys).

Tabela de destino:
  `cmf_ratings_credito`

Uso:
  python scripts/ingest/ingest_ratings.py                      # todas as empresas da watchlist
  python scripts/ingest/ingest_ratings.py --rut 90.749.000-9  # apenas Falabella
  python scripts/ingest/ingest_ratings.py --dry-run
"""
import argparse
import io
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlencode, urljoin

from bs4 import BeautifulSoup
import pypdf

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, upsert, make_id, http_get
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL

CMF_BASE = "https://www.cmfchile.cl"
REQUEST_DELAY_S = 0.8

_RE_CAT = re.compile(
    r"categor[íi]a\s+[‘'\"“]?([A-Za-z0-9\+\-]+(?:\([a-z]+\))?)[’'\"”]?",
    re.IGNORECASE,
)
_RE_TREND = re.compile(
    r"(?:perspectiva|tendencia)\s+([A-Za-zÁÉÍÓÚáéíóú\s]+?)(?:\.|\n|\r|$)",
    re.IGNORECASE,
)


def _parse_fecha(raw: str) -> Optional[str]:
    """Converte 'DD/MM/YYYY' -> 'YYYY-MM-DD'"""
    if not raw:
        return None
    raw = raw.strip()
    if "/" in raw:
        parts = raw.split("/")
        if len(parts) == 3:
            d, m, y = parts
            if len(y) == 4 and len(m) <= 2 and len(d) <= 2:
                return f"{y}-{m.zfill(2)}-{d.zfill(2)}"
    return raw


def _parse_certificate_text(text: str) -> Tuple[str, str, Optional[str], Optional[str]]:
    """Extrai agência, categoria, tendência e trecho fundamental do texto do certificado."""
    text_lower = text.lower()

    # Identificar agência
    agencia = "Clasificadora Registrada CMF"
    if "fitch" in text_lower:
        agencia = "Fitch Ratings"
    elif "feller" in text_lower:
        agencia = "Feller Rate"
    elif "humphreys" in text_lower:
        agencia = "Humphreys"
    elif "icr" in text_lower:
        agencia = "ICR Chile"

    # Identificar categoria
    m_cat = _RE_CAT.search(text)
    categoria = m_cat.group(1).strip() if m_cat else "Oficial CMF"
    # Normalizar (remover aspas ou caracteres estranhos)
    categoria = categoria.replace("'", "").replace('"', "").replace("‘", "").replace("’", "")

    # Identificar perspectiva / tendência
    m_trend = _RE_TREND.search(text)
    tendencia = None
    if m_trend:
        tr_raw = m_trend.group(1).strip()
        tr_lower = tr_raw.lower()
        if "establ" in tr_lower:
            tendencia = "Estable"
        elif "positiv" in tr_lower or "favorabl" in tr_lower:
            tendencia = "Positiva"
        elif "negativ" in tr_lower or "desfavorabl" in tr_lower:
            tendencia = "Negativa"
        elif "observaci" in tr_lower:
            tendencia = "En Observación"
        else:
            tendencia = tr_raw[:20]

    # Resumo / fundamento (primeiras 300 letras limpas)
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    fundamento = " ".join(lines[:4])[:300] if lines else None

    return agencia, categoria, tendencia, fundamento


def extract_pdf_data(link: str) -> Tuple[str, str, Optional[str], Optional[str]]:
    """Baixa o PDF do certificado e extrai dados analíticos se for digital."""
    try:
        r = http_get(link, headers=HEADERS, timeout=15)
        if r.status_code == 200 and len(r.content) > 1000:
            reader = pypdf.PdfReader(io.BytesIO(r.content))
            full_text = ""
            for page in reader.pages[:3]:
                t = page.extract_text()
                if t:
                    full_text += t + "\n"
            if len(full_text.strip()) > 30:
                return _parse_certificate_text(full_text)
    except Exception:
        pass

    return "Clasificadora Registrada CMF", "Oficial CMF", "Estable", None


def fetch_ratings_empresa(
    rut: str,
    params: dict,
    ticker: str = "",
    parse_pdf: bool = True,
) -> List[Dict]:
    """Extrai certificados de risco de pestania=100 para uma empresa."""
    url = ENTITY_URL + "?" + urlencode({**params, "pestania": "100"})
    r = http_get(url, headers=HEADERS, timeout=20)
    if r.status_code != 200:
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    ratings = []
    current_inscripcion = None

    for row in table.find_all("tr"):
        if row.find("th") and not row.find("td"):
            continue

        cells = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]
        if not cells:
            continue

        if cells[0].startswith("-"):
            current_inscripcion = cells[0].replace("-", "").strip()
            continue

        if len(cells) >= 3 and cells[1] and "fecha" not in cells[1].lower():
            fecha_raw = cells[1]
            tipo_doc = cells[2]
            fecha_fmt = _parse_fecha(fecha_raw)

            # Apenas certificados de classificação de risco
            if "clasificaci" not in tipo_doc.lower():
                continue

            a_tag = row.find("a")
            link_doc = urljoin(CMF_BASE, a_tag["href"].strip()) if a_tag and a_tag.get("href") else None

            agencia = "Clasificadora Registrada CMF"
            categoria = "Oficial CMF"
            tendencia = "Estable"
            fundamento = f"Certificado oficial de classificação de risco da linha N° {current_inscripcion or 'S/N'}."

            if parse_pdf and link_doc:
                ag_ext, cat_ext, tr_ext, fund_ext = extract_pdf_data(link_doc)
                if ag_ext != "Clasificadora Registrada CMF":
                    agencia = ag_ext
                if cat_ext != "Oficial CMF":
                    categoria = cat_ext
                if tr_ext:
                    tendencia = tr_ext
                if fund_ext:
                    fundamento = fund_ext

            serie_ou_inst = f"Línea N° {current_inscripcion}" if current_inscripcion else "Bonos Corporativos"
            rec_id = make_id(rut, agencia, fecha_raw, current_inscripcion or "sn", categoria)

            ratings.append({
                "id": rec_id,
                "rut_empresa": rut,
                "ticker": ticker,
                "agencia": agencia,
                "categoria": categoria,
                "tendencia": tendencia,
                "fecha_clasificacion": fecha_fmt,
                "tipo_instrumento": "Líneas de Bonos / Dívida Corporativa",
                "serie_o_instrumento": serie_ou_inst,
                "nro_inscripcion": current_inscripcion,
                "fundamento": fundamento,
                "link_documento": link_doc,
            })

    return ratings


def ingest_ratings(
    rut_filter: Optional[str] = None,
    dry_run: bool = False,
    limit: Optional[int] = None,
    parse_pdf: bool = True,
):
    watchlist = load_watchlist()
    if rut_filter:
        if rut_filter not in watchlist:
            print(f"[ERRO] RUT {rut_filter} não encontrado na watchlist.")
            sys.exit(1)
        target_ruts = [rut_filter]
    else:
        target_ruts = list(watchlist.keys())

    if limit:
        target_ruts = target_ruts[:limit]

    print(f"Iniciando ingestão de Ratings de Crédito CMF para {len(target_ruts)} empresas...")
    conn = None if dry_run else get_db()
    total_saved = 0
    total_ratings = 0

    for i, rut in enumerate(target_ruts, 1):
        info = watchlist[rut]
        ticker = info.get("ticker", "")
        params = get_entity_params(rut)

        if not params:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — parâmetros de entidade não encontrados")
            continue

        ratings = fetch_ratings_empresa(rut, params, ticker=ticker, parse_pdf=parse_pdf)
        time.sleep(REQUEST_DELAY_S)

        if not ratings:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — nenhum certificado de risco arquivado")
            continue

        total_ratings += len(ratings)
        if dry_run:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} [DRY-RUN] — {len(ratings)} ratings detectados:")
            for r in ratings[:4]:
                print(f"      - {r['agencia']}: {r['categoria']} ({r['tendencia'] or 'N/A'}) em {r['fecha_clasificacion']} [{r['serie_o_instrumento']}]")
        else:
            upsert(conn, "cmf_ratings_credito", ratings, conflict_col="id")
            conn.commit()
            total_saved += len(ratings)
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — {len(ratings)} ratings salvos com sucesso.")

    if conn:
        conn.close()
    print(f"\nIngestão de Ratings concluída. Total encontrados: {total_ratings}. Salvos: {total_saved}.")


def main():
    parser = argparse.ArgumentParser(description="Ingestão de Ratings e Certificados de Risco CMF")
    parser.add_argument("--rut", help="Filtrar por RUT específico (ex: 90.749.000-9)")
    parser.add_argument("--dry-run", action="store_true", help="Apenas exibe os registros sem gravar no banco")
    parser.add_argument("--limit", type=int, help="Limitar a N empresas")
    parser.add_argument("--no-pdf", action="store_true", help="Desabilitar extração de texto em PDFs SGD")
    args = parser.parse_args()

    ingest_ratings(
        rut_filter=args.rut,
        dry_run=args.dry_run,
        limit=args.limit,
        parse_pdf=not args.no_pdf,
    )


if __name__ == "__main__":
    main()
