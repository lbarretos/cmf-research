"""
Adiciona uma nova empresa ao CMF Research e popula o banco com dados iniciais.

Uso:
  python seed_company.py --ticker SAAM --rut 76.196.718-5 --nome "SOCIEDAD MATRIZ SAAM S.A." --setor "Portuario/Logistica"
  python seed_company.py --ticker SAAM --rut 76.196.718-5 --nome "SOCIEDAD MATRIZ SAAM S.A." --setor "Portuario/Logistica" --extract-ata

Passos executados:
  1. Upsert em companies_cl
  2. Ingest de Hechos Esenciales (últimos 10 anos)
  3. Ingest de Actas de Juntas (ordinária + extraordinária)
  4. (Opcional) Extração de texto do PDF da Acta Ordinária mais recente

IMPORTANTE: adicione também a linha no watchlist_cl.csv antes de rodar este script,
para que os workflows do GitHub Actions incluam a empresa nos ingests futuros.
"""
import argparse
import hashlib
import io
import os
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
import pdfplumber
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))

# Tenta usar psycopg2 (Actions/Linux). Se falhar, usa Neon HTTP API (Windows local).
_USE_HTTP = False
try:
    from utils import get_db as _get_db, upsert as _upsert, make_id
    import psycopg2
except Exception:
    _USE_HTTP = True

env_path = Path(__file__).parents[2] / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

_DB_URL = os.environ.get("NEON_DATABASE_URL", "")
_HTTP_URL = f"https://{urlparse(_DB_URL).hostname}/sql" if _DB_URL else ""

CMF_BASE   = "https://www.cmfchile.cl"
ENTITY_URL = CMF_BASE + "/institucional/mercados/entidad.php"
SEARCH_URL = CMF_BASE + "/institucional/mercados/consulta_busqueda.php"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}
DATE_PAT = re.compile(r"\d{2}/\d{2}/\d{4}")
DELAY    = 1.2
JUNTAS   = [("78", "O", "Acta Junta Ordinaria"), ("79", "E", "Acta Junta Extraordinaria")]


def make_id(*parts) -> str:
    raw = "||".join(str(p) for p in parts)
    return hashlib.md5(raw.encode()).hexdigest()[:16]


# ── DB helpers ────────────────────────────────────────────────────────────────

def _sql_http(query, params=None):
    resp = httpx.post(
        _HTTP_URL,
        json={"query": query, "params": params or []},
        headers={"Neon-Connection-String": _DB_URL, "Content-Type": "application/json"},
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json().get("rows", [])


def sql_exec(query, params=None):
    """Executa SQL — usa psycopg2 se disponível, senão Neon HTTP API."""
    if _USE_HTTP:
        return _sql_http(query, params)
    conn = _get_db()
    with conn.cursor() as cur:
        cur.execute(query.replace("$1", "%s").replace("$2", "%s")
                        .replace("$3", "%s").replace("$4", "%s")
                        .replace("$5", "%s").replace("$6", "%s")
                        .replace("$7", "%s"), params or [])
        try:
            rows = cur.fetchall()
        except Exception:
            rows = []
    conn.commit()
    conn.close()
    return rows


# ── CMF helpers ───────────────────────────────────────────────────────────────

def rut_sin_dv(rut: str) -> str:
    return rut.replace(".", "").replace("-", "")[:-1]


def rut_con_dv(rut: str) -> str:
    limpio = rut.replace(".", "")
    partes = limpio.split("-")
    return f"{partes[0]}-{partes[1]}"


def get_entity_params(rut: str):
    r = httpx.get(SEARCH_URL, params={"entidad_web": "G", "valor": rut_sin_dv(rut)},
                  headers=HEADERS, timeout=20, follow_redirects=True)
    soup = BeautifulSoup(r.text, "html.parser")
    link = soup.find("a", href=lambda h: h and "entidad.php" in h)
    if not link:
        return None
    qs = parse_qs(urlparse(link["href"]).query)
    return {k: v[0] for k, v in qs.items()}


# ── Steps ─────────────────────────────────────────────────────────────────────

def step_upsert_company(rut, ticker, nome, setor):
    sql_exec(
        "INSERT INTO companies_cl (rut, ticker, nome_cmf, setor, status) "
        "VALUES ($1,$2,$3,$4,'ATIVO') "
        "ON CONFLICT (rut) DO UPDATE SET ticker=EXCLUDED.ticker, "
        "nome_cmf=EXCLUDED.nome_cmf, setor=EXCLUDED.setor, status=EXCLUDED.status",
        [rut, ticker, nome, setor],
    )
    print(f"[1/4] companies_cl: {ticker} ({rut}) upsertada")


def step_ingest_hechos(rut, ticker, params):
    url = ENTITY_URL + "?" + urlencode(params) + "&pestania=25"
    post_data = {
        "dd": "###", "mm": "###", "aa": "###",
        "dd2": "###", "mm2": "###", "aa2": "###",
        "dias": "3650", "rut": rut_con_dv(rut),
        "formulario": "hechos_e", "entidad": "",
    }
    r = httpx.post(url, data=post_data, headers=HEADERS, timeout=30, follow_redirects=True)
    soup = BeautifulSoup(r.text, "html.parser")
    table = soup.find("table")
    rows = []
    if table:
        for row in table.find_all("tr")[1:]:
            cells = row.find_all(["th", "td"])
            if len(cells) < 4:
                continue
            fecha_str = cells[0].get_text(strip=True)
            materia   = cells[3].get_text(strip=True)
            try:
                fecha = datetime.strptime(fecha_str.split()[0], "%d/%m/%Y").date()
            except ValueError:
                continue
            a = row.find("a", href=True)
            link_url = None
            if a:
                href = re.sub(r"&t=\d+", "", a["href"])
                link_url = CMF_BASE + href if href.startswith("/") else href
            rows.append({
                "id": make_id(rut, str(fecha), "Hecho Esencial", materia[:200]),
                "rut": rut, "ticker": ticker, "fecha": str(fecha),
                "materia": materia, "link": link_url,
            })

    print(f"[2/4] Hechos Esenciales: {len(rows)} docs (10 anos)")
    for h in rows[:3]:
        print(f"       {h['fecha']}  {h['materia'][:70]}")
    if len(rows) > 3:
        print(f"       ... +{len(rows)-3} mais")

    for h in rows:
        sql_exec(
            "INSERT INTO cmf_docs (id,rut_empresa,ticker,fecha,tipo,descripcion,link_download) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7) "
            "ON CONFLICT (id) DO UPDATE SET descripcion=EXCLUDED.descripcion, "
            "link_download=EXCLUDED.link_download",
            [h["id"], rut, ticker, h["fecha"], "Hecho Esencial", h["materia"], h["link"]],
        )
    sql_exec(
        "INSERT INTO cmf_ingest_state (rut_empresa,ultima_data) VALUES ($1,$2) "
        "ON CONFLICT (rut_empresa) DO UPDATE SET ultima_data=EXCLUDED.ultima_data",
        [rut, str(date.today())],
    )
    return len(rows)


def step_ingest_actas(rut, ticker, params):
    inserted = 0
    ata_ord_link = None
    for pestania, tipo_junta, tipo_label in JUNTAS:
        url = ENTITY_URL + "?" + urlencode(
            {**params, "pestania": pestania, "tipo_junta": tipo_junta, "tipo_documento": "A"}
        )
        r = httpx.get(url, headers=HEADERS, timeout=20, follow_redirects=True)
        soup = BeautifulSoup(r.text, "html.parser")
        ata = soup.find("a", href=lambda h: h and "ver_sgd" in h)
        if not ata:
            print(f"[3/4] {tipo_label}: sem ata arquivada")
            time.sleep(DELAY)
            continue
        text = ata.get_text(strip=True)
        href = ata["href"]
        link_url = re.sub(r"&t=\d+", "", CMF_BASE + href if href.startswith("/") else href)
        m = DATE_PAT.search(text)
        if not m:
            time.sleep(DELAY)
            continue
        fecha  = datetime.strptime(m.group(0), "%d/%m/%Y").date()
        doc_id = make_id(rut, str(fecha), tipo_label, text[:200])
        sql_exec(
            "INSERT INTO cmf_docs (id,rut_empresa,ticker,fecha,tipo,descripcion,link_download) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7) "
            "ON CONFLICT (id) DO UPDATE SET descripcion=EXCLUDED.descripcion, "
            "link_download=EXCLUDED.link_download",
            [doc_id, rut, ticker, str(fecha), tipo_label, text, link_url],
        )
        print(f"[3/4] {tipo_label}: {fecha} (id={doc_id})")
        if tipo_junta == "O":
            ata_ord_link = link_url
        inserted += 1
        time.sleep(DELAY)
    return inserted, ata_ord_link


def step_extract_ata(rut, link_url):
    if not link_url:
        print("[4/4] Sem link de ata ordinaria para extrair")
        return
    print(f"[4/4] Extraindo PDF: {link_url[:80]}...")
    r = httpx.get(link_url, headers=HEADERS, timeout=60, follow_redirects=True)
    r.raise_for_status()
    with pdfplumber.open(io.BytesIO(r.content)) as pdf:
        n = len(pdf.pages)
        parts = [t for p in pdf.pages[:30] if (t := (p.extract_text() or "").strip())]
        texto = "\n\n".join(parts)
    print(f"       {n} paginas, {len(texto):,} chars extraidos")
    rows = sql_exec(
        "SELECT id FROM cmf_docs WHERE rut_empresa=$1 AND tipo='Acta Junta Ordinaria' "
        "ORDER BY fecha DESC LIMIT 1",
        [rut],
    )
    if rows:
        doc_id = rows[0]["id"] if isinstance(rows[0], dict) else rows[0][0]
        sql_exec(
            "UPDATE cmf_docs SET texto_extraido=$1, extracao_falhou=FALSE WHERE id=$2",
            [texto, doc_id],
        )
        print(f"       Texto salvo (id={doc_id})")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ticker",      required=True)
    parser.add_argument("--rut",         required=True, help="Formato: 76.196.718-5")
    parser.add_argument("--nome",        required=True, help="Nome oficial CMF")
    parser.add_argument("--setor",       required=True)
    parser.add_argument("--extract-ata", action="store_true",
                        help="Extrai texto do PDF da Acta Ordinaria mais recente")
    args = parser.parse_args()

    rut    = args.rut
    ticker = args.ticker

    print(f"\nBootstrapping {ticker} ({rut})...")
    print(f"Modo: {'HTTP API' if _USE_HTTP else 'psycopg2'}\n")

    # 1. Company
    step_upsert_company(rut, ticker, args.nome, args.setor)

    # 2. Entity params
    print(f"[--] Buscando entity params no CMF...")
    params = get_entity_params(rut)
    if not params:
        print(f"ERRO: empresa nao encontrada no CMF para RUT {rut}", file=sys.stderr)
        sys.exit(1)
    print(f"     OK (row={params.get('row')})")
    time.sleep(DELAY)

    # 3. Hechos
    step_ingest_hechos(rut, ticker, params)
    time.sleep(DELAY)

    # 4. Actas
    _, ata_link = step_ingest_actas(rut, ticker, params)

    # 5. (Optional) Extract PDF
    if args.extract_ata:
        step_extract_ata(rut, ata_link)

    print(f"\nConcluido. {ticker} pronta para uso.")
    print(f"Lembre-se de adicionar ao watchlist_cl.csv se ainda nao fez.")


if __name__ == "__main__":
    main()
