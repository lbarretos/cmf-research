"""
Ingest de Emissões de Títulos de Dívida e Bonos Corporativos da CMF Chile.

Endpoints da CMF (entidad.php):
  - pestania=42: Prospectos de Bonos Corporativos (detalha emissões, prospectos, séries e linhas autorizadas)
  - pestania=100: Registro de Inscrição de Títulos de Dívida (linhas registradas, escrituras públicas e aditamentos)

Tabela de destino:
  `cmf_bonos_emisiones`

Uso:
  python scripts/ingest/ingest_bonos.py                      # todas as empresas da watchlist
  python scripts/ingest/ingest_bonos.py --rut 90.749.000-9  # apenas Falabella
  python scripts/ingest/ingest_bonos.py --dry-run
"""
import argparse
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import urlencode, urljoin

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, upsert, make_id, http_get
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL

CMF_BASE = "https://www.cmfchile.cl"
REQUEST_DELAY_S = 0.8

_RE_SERIE = re.compile(
    r"\bSERIES?\s+([A-Z0-9,\sYy]+?)(?:\s+CON|\s+EMITID|\s+POR|\s*\.|\s*$|\s+A\s+LA|\s+CONFORME)",
    re.IGNORECASE,
)
_RE_LINEA = re.compile(
    r"L[ÍI]NEA[S]?\s*(?:N[°º\.]*)?\s*(\d+(?:\s*(?:Y|,)\s*\d+)?)",
    re.IGNORECASE,
)
_RE_MONEDA = re.compile(r"\b(UF|CLP|USD|EUR)\b", re.IGNORECASE)
_RE_MONTO = re.compile(r"(?:UF|CLP|\$|USD)\s*([\d\.,]+(?:\s*(?:MILLONES|MILLON))?)", re.IGNORECASE)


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


def fetch_bonos_prospectos(rut: str, params: dict, ticker: str = "") -> List[Dict]:
    """Extrai prospectos e emissões corporativas de pestania=42."""
    url = ENTITY_URL + "?" + urlencode({**params, "pestania": "42"})
    r = http_get(url, headers=HEADERS, timeout=20)
    if r.status_code != 200:
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    bonos = []
    rows = table.find_all("tr")
    for row in rows[1:]:
        cols = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]
        if len(cols) < 5:
            continue

        fecha_raw = cols[0]
        numero_cmf = cols[1]
        sociedad = cols[2]
        entidad_inf = cols[3]
        descripcion = cols[4]

        if not descripcion or not fecha_raw:
            continue

        fecha_emision = _parse_fecha(fecha_raw)

        # Regex extractions
        m_serie = _RE_SERIE.search(descripcion)
        serie = m_serie.group(1).strip() if m_serie else None

        m_linea = _RE_LINEA.search(descripcion)
        linea_bonos = m_linea.group(1).strip() if m_linea else None

        # Link download
        a_tag = row.find("a")
        link_documento = None
        if a_tag and a_tag.get("href"):
            link_documento = urljoin(CMF_BASE, a_tag["href"].strip())

        # Infer nemotécnico if single series
        nemotecnico = None
        if ticker and serie and len(serie.split(",")) == 1 and " Y " not in serie.upper():
            ticker_base = ticker.split("-")[0].strip()
            nemotecnico = f"B{ticker_base[:4]}-{serie.strip()}"

        tipo_bono = "CORPORATIVO"
        desc_lower = descripcion.lower()
        if "subordinad" in desc_lower:
            tipo_bono = "SUBORDINADO"
        elif "verde" in desc_lower or "sostenib" in desc_lower:
            tipo_bono = "VERDE"

        rec_id = make_id(rut, "42", numero_cmf or fecha_raw, descripcion[:60])
        bonos.append({
            "id": rec_id,
            "rut_empresa": rut,
            "ticker": ticker,
            "nro_inscripcion": linea_bonos,
            "numero_cmf": numero_cmf,
            "nemotecnico": nemotecnico,
            "serie": serie,
            "linea_bonos": linea_bonos,
            "tipo_bono": tipo_bono,
            "moneda": "UF",
            "monto_colocado": None,
            "tasa_caratula": None,
            "plazo": None,
            "fecha_emision": fecha_emision,
            "fecha_vencimiento": None,
            "tipo_documento": "PROSPECTO",
            "descripcion": descripcion,
            "link_documento": link_documento,
        })

    return bonos


def fetch_bonos_inscripciones(rut: str, params: dict, ticker: str = "") -> List[Dict]:
    """Extrai títulos de dívida inscritos e escrituras de emissão de pestania=100."""
    url = ENTITY_URL + "?" + urlencode({**params, "pestania": "100"})
    r = http_get(url, headers=HEADERS, timeout=20)
    if r.status_code != 200:
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    bonos = []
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

            # Filtrar documentos estritamente vinculados à emissão de dívida
            # (certificados de rating são tratados pelo scraper de ratings)
            tipo_lower = tipo_doc.lower()
            if "clasificaci" in tipo_lower:
                continue

            a_tag = row.find("a")
            link_doc = urljoin(CMF_BASE, a_tag["href"].strip()) if a_tag and a_tag.get("href") else None

            tipo_categoria = "ESCRITURA_PUBLICA" if "escritura" in tipo_lower else "INSCRIPCION"
            desc = f"Inscripción N° {current_inscripcion or 'S/N'} - {tipo_doc}"

            rec_id = make_id(rut, "100", current_inscripcion or "sn", fecha_raw, tipo_doc)
            bonos.append({
                "id": rec_id,
                "rut_empresa": rut,
                "ticker": ticker,
                "nro_inscripcion": current_inscripcion,
                "numero_cmf": None,
                "nemotecnico": None,
                "serie": None,
                "linea_bonos": current_inscripcion,
                "tipo_bono": "CORPORATIVO",
                "moneda": "UF",
                "monto_colocado": None,
                "tasa_caratula": None,
                "plazo": None,
                "fecha_emision": fecha_fmt,
                "fecha_vencimiento": None,
                "tipo_documento": tipo_categoria,
                "descripcion": desc,
                "link_documento": link_doc,
            })

    return bonos


def ingest_bonos(rut_filter: Optional[str] = None, dry_run: bool = False, limit: Optional[int] = None):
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

    print(f"Iniciando ingestão de Bonos / Títulos de Dívida para {len(target_ruts)} empresas...")
    conn = None if dry_run else get_db()
    total_saved = 0
    total_bonos = 0

    for i, rut in enumerate(target_ruts, 1):
        info = watchlist[rut]
        ticker = info.get("ticker", "")
        params = get_entity_params(rut)

        if not params:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — parâmetros de entidade não encontrados")
            continue

        prospectos = fetch_bonos_prospectos(rut, params, ticker=ticker)
        time.sleep(REQUEST_DELAY_S)

        inscripciones = fetch_bonos_inscripciones(rut, params, ticker=ticker)
        time.sleep(REQUEST_DELAY_S)

        registros = prospectos + inscripciones
        if not registros:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — nenhum título de dívida ou prospecto arquivado")
            continue

        total_bonos += len(registros)
        if dry_run:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} [DRY-RUN] — {len(registros)} títulos/prospectos detectados:")
            for b in registros[:4]:
                print(f"      - [{b['tipo_documento']}] Serie: {b.get('serie')} | Linha: {b.get('nro_inscripcion')} | Data: {b['fecha_emision']}")
        else:
            upsert(conn, "cmf_bonos_emisiones", registros, conflict_col="id")
            conn.commit()
            total_saved += len(registros)
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — {len(registros)} registros salvos com sucesso.")

    if conn:
        conn.close()
    print(f"\nIngestão de Bonos concluída. Total encontrados: {total_bonos}. Salvos: {total_saved}.")


def main():
    parser = argparse.ArgumentParser(description="Ingestão de Títulos de Dívida e Bonos CMF")
    parser.add_argument("--rut", help="Filtrar por RUT específico (ex: 90.749.000-9)")
    parser.add_argument("--dry-run", action="store_true", help="Apenas exibe os registros sem gravar no banco")
    parser.add_argument("--limit", type=int, help="Limitar a N empresas")
    args = parser.parse_args()

    ingest_bonos(rut_filter=args.rut, dry_run=args.dry_run, limit=args.limit)


if __name__ == "__main__":
    main()
