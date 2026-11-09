"""
Ingestão de Atas de Juntas de Acionistas (Ordinárias e Extraordinárias) — pestania=78 e 79.

Captura o histórico completo de atas arquivadas na CMF, baixa os PDFs oficiais,
extrai o texto e indexa em `cmf_docs` (categoria='junta') e `cmf_doc_chunks`.

Uso:
  python scripts/ingest/ingest_actas.py                     # todas as empresas (metadados + links)
  python scripts/ingest/ingest_actas.py --rut 93.007.000-9  # apenas SQM
  python scripts/ingest/ingest_actas.py --download-chunks   # baixa PDFs e gera chunks
  python scripts/ingest/ingest_actas.py --dry-run
"""
import argparse
from datetime import date, timedelta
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
from chunking import extract_pdf_pages_streaming, chunk_pages

CMF_HOST = "https://www.cmfchile.cl"
REQUEST_DELAY_S = 0.8
_VENTANA_PATTERN = re.compile(r"ventana\('(.*?)'\)", re.IGNORECASE)


def fetch_actas_tipo(
    rut: str,
    params: dict,
    ticker: str = "",
    tipo_junta: str = "O",  # 'O' = Ordinaria, 'E' = Extraordinaria
    fecha_desde: str = "01/01/2020",
    fecha_hasta: str = "31/12/2026",
) -> List[Dict]:
    """Consulta atas ordinárias ou extraordinárias via POST."""
    pestania = "78" if tipo_junta == "O" else "79"
    url = ENTITY_URL + "?" + urlencode({**params, "pestania": pestania, "tipo_junta": tipo_junta, "tipo_documento": "A"})

    clean_rut = rut.replace(".", "").split("-")[0]
    payload = {
        "fecha_desde": fecha_desde,
        "fecha_hasta": fecha_hasta,
        "entidad": ticker,
        "rut": clean_rut,
        "tipo_documento": "A",
        "tipo_junta": tipo_junta,
    }

    try:
        r = requests.post(url, data=payload, headers=HEADERS, timeout=25)
    except Exception as e:
        print(f"    [ERRO] Falha de conexão ao buscar atas tipo {tipo_junta} ({rut}): {e}")
        return []

    if r.status_code != 200:
        return []

    soup = BeautifulSoup(r.text, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    tipo_nome = "Acta Junta Ordinaria" if tipo_junta == "O" else "Acta Junta Extraordinaria"
    tipo_abrev = "ordinaria" if tipo_junta == "O" else "extraordinaria"
    actas = []

    for row in table.find_all("tr")[1:]:
        tds = row.find_all("td")
        if len(tds) < 2:
            continue

        fecha_raw = tds[0].get_text(strip=True)
        a_tag = tds[1].find("a")
        if not a_tag:
            continue

        onclick = a_tag.get("onclick", "")
        m = _VENTANA_PATTERN.search(onclick)
        if not m:
            continue

        link_rel = m.group(1).strip()
        link_download = urljoin(CMF_HOST, link_rel)

        # Formata data DD/MM/YYYY -> YYYY-MM-DD
        fecha_iso = fecha_raw
        if "/" in fecha_raw:
            parts = fecha_raw.split("/")
            if len(parts) == 3:
                fecha_iso = f"{parts[2]}-{parts[1]}-{parts[0]}"

        doc_id = make_id(rut, "acta", tipo_abrev, fecha_iso)
        descripcion = f"{tipo_nome} - {fecha_iso}"

        actas.append({
            "id": doc_id,
            "rut_empresa": rut,
            "ticker": ticker,
            "fecha": fecha_iso,
            "tipo": tipo_nome,
            "descripcion": descripcion,
            "link_download": link_download,
            "texto_extraido": None,
            "categoria": "junta",
            "_tipo_abrev": tipo_abrev,
        })

    return actas


def process_acta_pdf(doc: dict) -> List[dict]:
    """Baixa o PDF da ata, extrai texto por streaming e gera chunks."""
    link = doc.get("link_download")
    if not link:
        return []

    try:
        r = http_get(link, headers=HEADERS, timeout=30)
        if r.status_code != 200 or len(r.content) < 500:
            return []
        pdf_bytes = r.content
    except Exception as e:
        print(f"      [ERRO] Falha ao baixar PDF {link}: {e}")
        return []

    pages, metodo = extract_pdf_pages_streaming(pdf_bytes, max_pages=80, ocr_fallback=False)
    if not pages:
        return []

    full_text = "\n\n".join(p[1] for p in pages)
    doc["texto_extraido"] = full_text[:200000]

    raw_chunks = chunk_pages(pages, target_tokens=600, overlap_tokens=100)
    year = doc["fecha"][:4] if doc["fecha"] else "2024"

    chunks_data = []
    for idx, c in enumerate(raw_chunks):
        chunk_id = make_id(doc["id"], str(idx))
        chunks_data.append({
            "id": chunk_id,
            "doc_id": doc["id"],
            "rut_empresa": doc["rut_empresa"],
            "ticker": doc.get("ticker", ""),
            "tipo_doc": "acta_junta",
            "periodo": year,
            "chunk_index": idx,
            "pagina_inicio": c["pagina_inicio"],
            "pagina_fim": c["pagina_fim"],
            "secao": doc["tipo"],
            "texto": c["texto"],
            "token_count": c["token_count"],
        })

    return chunks_data


def ingest_actas(
    rut_filter: Optional[str] = None,
    download_chunks: bool = False,
    dry_run: bool = False,
    fecha_desde: str = "01/01/2020",
    dias: Optional[int] = None,
    force: bool = False,
):
    if dias is not None and dias > 0:
        desde_dt = date.today() - timedelta(days=dias)
        fecha_desde = desde_dt.strftime("%d/%m/%Y")

    watchlist = load_watchlist()
    if rut_filter:
        if rut_filter not in watchlist:
            print(f"[ERRO] RUT {rut_filter} não encontrado na watchlist.")
            sys.exit(1)
        target_ruts = [rut_filter]
    else:
        target_ruts = list(watchlist.keys())

    print(f"Iniciando ingestão de Atas de Juntas para {len(target_ruts)} empresas (Desde {fecha_desde})...")
    conn = get_db()
    total_docs = 0
    total_chunks = 0

    for i, rut in enumerate(target_ruts, 1):
        info = watchlist[rut]
        ticker = info.get("ticker", "")
        params = get_entity_params(rut)

        if not params:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — parâmetros de entidade não encontrados")
            continue

        # 1. Juntas Ordinarias (pestania=78)
        actas_o = fetch_actas_tipo(rut, params, ticker=ticker, tipo_junta="O", fecha_desde=fecha_desde)
        time.sleep(REQUEST_DELAY_S)

        # 2. Juntas Extraordinarias (pestania=79)
        actas_e = fetch_actas_tipo(rut, params, ticker=ticker, tipo_junta="E", fecha_desde=fecha_desde)
        time.sleep(REQUEST_DELAY_S)

        all_actas = actas_o + actas_e
        if not all_actas:
            print(f"[{i}/{len(target_ruts)}] {ticker or rut} — nenhuma ata encontrada no período")
            continue

        print(f"[{i}/{len(target_ruts)}] {ticker or rut} — {len(actas_o)} ordinárias + {len(actas_e)} extraordinárias")

        if dry_run:
            for a in all_actas[:3]:
                print(f"      - {a['tipo']} ({a['fecha']}) -> {a['link_download'][:60]}...")
            continue

        # Salva registros em cmf_docs
        clean_docs = [{k: v for k, v in a.items() if not k.startswith("_")} for a in all_actas]
        upsert(conn, "cmf_docs", clean_docs, conflict_col="id")
        conn.commit()
        total_docs += len(clean_docs)

        # Se solicitado, processa download e chunking dos 2 mais recentes
        if download_chunks:
            for doc in all_actas[:2]:
                if not force:
                    cur = conn.cursor()
                    cur.execute("SELECT 1 FROM cmf_doc_chunks WHERE doc_id = ? LIMIT 1", (doc["id"],))
                    already_chunked = cur.fetchone() is not None
                    cur.close()
                    if already_chunked:
                        continue

                chunks = process_acta_pdf(doc)
                if chunks:
                    upsert(conn, "cmf_doc_chunks", chunks, conflict_col="id")
                    if doc.get("texto_extraido"):
                        conn.execute("UPDATE cmf_docs SET texto_extraido = ? WHERE id = ?", [doc["texto_extraido"], doc["id"]])
                    conn.commit()
                    total_chunks += len(chunks)
                    print(f"      [CHUNK] {doc['tipo']} ({doc['fecha']}): {len(chunks)} chunks gerados.")

    conn.close()
    print(f"\nIngestão concluída. Total de atas registradas: {total_docs}. Chunks indexados: {total_chunks}.")


def main():
    parser = argparse.ArgumentParser(description="Ingestão de Atas de Juntas de Acionistas da CMF")
    parser.add_argument("--rut", help="Filtrar por RUT específico (ex: 93.007.000-9)")
    parser.add_argument("--download-chunks", action="store_true", help="Baixa PDFs e gera chunks de texto")
    parser.add_argument("--fecha-desde", default="01/01/2020", help="Data de início da consulta (DD/MM/YYYY)")
    parser.add_argument("--dias", type=int, default=None, help="Número de dias para trás a consultar (ex: 120)")
    parser.add_argument("--force", action="store_true", help="Força re-download e re-chunking de atas mesmo se já existirem no banco")
    parser.add_argument("--dry-run", action="store_true", help="Apenas exibe os dados sem salvar")
    args = parser.parse_args()

    ingest_actas(
        rut_filter=args.rut,
        download_chunks=args.download_chunks,
        dry_run=args.dry_run,
        fecha_desde=args.fecha_desde,
        dias=args.dias,
        force=args.force,
    )


if __name__ == "__main__":
    main()
