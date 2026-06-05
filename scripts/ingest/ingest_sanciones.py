"""
Ingest de Sanções CMF Chile.

Fonte: https://www.cmfchile.cl/institucional/sanciones/sanciones_mercados_entidad.php
Tabela HTML estática: 1459 linhas, colunas Nº, FECHA, MATERIA, ARCHIVO.
Não há RUT na tabela — match com watchlist é feito por nome.
"""
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import httpx
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, make_id, upsert

SANCIONES_URL = (
    "https://www.cmfchile.cl/institucional/sanciones/sanciones_mercados_entidad.php"
)
CMF_BASE = "https://www.cmfchile.cl"
REQUEST_DELAY_S = 1.0

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}

_CORPORATE_SUFFIXES = (" sa", " s.a.", " s. a.", " spa", " s.p.a.", " ltda", " s.a.p.", " ag")


def _load_aliases(conn) -> Dict[str, List[str]]:
    """Carrega aliases da tabela company_aliases (rut_holding → [alias, ...])."""
    aliases: Dict[str, List[str]] = {}
    try:
        cur = conn.cursor()
        cur.execute("SELECT rut_holding, alias FROM company_aliases")
        for rut, alias in cur.fetchall():
            aliases.setdefault(rut, []).append(alias.lower())
        cur.close()
    except Exception:
        pass  # tabela pode não existir ainda
    return aliases


def _build_termos(watchlist: Dict, aliases: Dict[str, List[str]] = None) -> Dict:
    """Deriva termos de busca do nome_cmf + aliases de cada empresa da watchlist."""
    termos = {}
    for rut, info in watchlist.items():
        nombre = info["nome_cmf"].lower()
        for suffix in _CORPORATE_SUFFIXES:
            if nombre.endswith(suffix):
                nombre = nombre[: -len(suffix)].strip()
        termos[rut] = [nombre] + (aliases.get(rut, []) if aliases else [])
    return termos


def _match_watchlist(materia: str, termos: Dict) -> Optional[str]:
    """Retorna RUT da watchlist se o texto da sanção mencionar a empresa."""
    mat_lower = materia.lower()
    for rut, busca in termos.items():
        if any(t in mat_lower for t in busca):
            return rut
    return None


def _parse_tipo(materia: str) -> str:
    mat = materia.upper()
    if "MULTA" in mat:
        return "Multa"
    if "AMONESTACIÓN" in mat or "AMONESTACION" in mat:
        return "Amonestación"
    if "CENSURA" in mat:
        return "Censura"
    if "REPOSICIÓN" in mat or "REPOSICION" in mat:
        return "Resolución de Reposición"
    if "SANCIÓN" in mat or "SANCION" in mat:
        return "Sanción"
    return "Otro"


def download_sanciones() -> list[dict]:
    r = httpx.get(SANCIONES_URL, headers=HEADERS, timeout=30, follow_redirects=True)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    table = soup.find("table")
    if not table:
        raise RuntimeError("Tabela de sanções não encontrada")

    results = []
    for row in table.find_all("tr")[1:]:  # pula cabeçalho
        cells = row.find_all(["th", "td"])
        if len(cells) < 4:
            continue

        fecha_str = cells[1].get_text(strip=True)  # "14.04.2026"
        materia = cells[2].get_text(strip=True)

        try:
            fecha = datetime.strptime(fecha_str, "%d.%m.%Y").date()
        except ValueError:
            continue

        link = row.find("a", href=True)
        link_url = None
        if link:
            href = re.sub(r"&t=\d+", "", link["href"])
            link_url = CMF_BASE + href if href.startswith("/") else href

        results.append({
            "fecha": fecha,
            "materia": materia,
            "link_url": link_url,
        })

    return results


def process(raw: list[dict], termos: Dict) -> list[dict]:
    rows = []
    for item in raw:
        materia = item["materia"]
        rut_wl = _match_watchlist(materia, termos)
        rows.append({
            "id": make_id(str(item["fecha"]), materia[:200]),
            "entidade_sancionada": materia,
            "rut_sancionado": None,
            "rut_empresa_watchlist": rut_wl,
            "es_watchlist": 1 if rut_wl is not None else 0,
            "fecha_sancion": item["fecha"].isoformat() if hasattr(item["fecha"], "isoformat") else item["fecha"],
            "tipo_sancion": _parse_tipo(materia),
            "monto_clp": None,
            "descripcion": materia,
            "link_download": item["link_url"],
        })
    return rows


def main():
    conn = get_db()
    aliases = _load_aliases(conn)
    termos = _build_termos(load_watchlist(skip_pending=True), aliases)

    print("→ Baixando tabela de sanções CMF...")
    raw = download_sanciones()
    print(f"  {len(raw)} sanções encontradas")

    rows = process(raw, termos)
    wl_count = sum(1 for r in rows if r["es_watchlist"])
    print(f"  {wl_count} sanções relacionadas à watchlist")

    n = upsert(conn, "cmf_sanciones", rows, conflict_col="id")
    conn.commit()
    print(f"  {n} sanções upserted")

    conn.close()
    print("Ingest concluído.")


if __name__ == "__main__":
    main()
