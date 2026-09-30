"""
Ingest de Análisis Razonado da CMF Chile — pestania=3.

Endpoint: POST entidad.php?...&pestania=3 (com forma=F, mm, aa, tipo=C, tipo_norma=IFRS)
Baixa o PDF do Análisis Razonado de cada trimestre, extrai o texto e gera chunks
estruturados com pagina_inicio e pagina_fim em cmf_doc_chunks para RAG.

Uso:
  python scripts/ingest/ingest_analisis_razonado.py              # todas as empresas (último ano)
  python scripts/ingest/ingest_analisis_razonado.py --rut 93.007.000-9 --ano 2024
  python scripts/ingest/ingest_analisis_razonado.py --ano 2024 --trimestre 4
  python scripts/ingest/ingest_analisis_razonado.py --dry-run
"""
import argparse
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlencode, urljoin

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, make_id, upsert, http_get, http_post
from ingest_hechos import get_entity_params, HEADERS, ENTITY_URL
from chunking import extract_pdf_pages_streaming, chunk_pages

REQUEST_DELAY_S = 1.0

_TRIMESTRE_TO_MM = {
    1: "03",
    2: "06",
    3: "09",
    4: "12",
}
_MM_TO_Q = {
    "03": "Q1",
    "06": "Q2",
    "09": "Q3",
    "12": "Q4",
}


def find_analisis_razonado_link(rut: str, params: dict, ano: str, mm: str) -> Optional[str]:
    """Faz POST na pestania=3 e localiza o link do PDF do Análisis Razonado."""
    url = ENTITY_URL + "?" + urlencode({**params, "pestania": "3"})
    post_data = {
        "forma": "F",
        "mm": mm,
        "aa": ano,
        "tipo": "C",
        "tipo_norma": "IFRS",
    }
    r = http_post(url, data=post_data, headers=HEADERS, timeout=25)
    if r.status_code != 200:
        return None

    soup = BeautifulSoup(r.text, "html.parser")
    for a in soup.find_all("a", href=True):
        t = a.get_text(strip=True).lower()
        h = a["href"].lower()
        if "razonado" in t or "razonado" in h:
            return urljoin(url, a["href"])

    return None


def process_analisis_razonado(
    conn,
    rut: str,
    ticker: str,
    ano: str,
    mm: str,
    pdf_url: str,
    dry_run: bool = False,
) -> Tuple[int, int]:
    """
    Baixa PDF, extrai páginas em streaming, persiste em cmf_docs e gera chunks.
    Retorna (num_paginas, num_chunks).
    """
    q_str = _MM_TO_Q.get(mm, "Q?")
    periodo_label = f"{ano}-{q_str}"
    doc_id = make_id(rut, "analisis_razonado", f"{ano}-{mm}")

    # Baixa PDF
    r_pdf = http_get(pdf_url, headers=HEADERS, timeout=35)
    if r_pdf.status_code != 200:
        raise ValueError(f"HTTP {r_pdf.status_code} ao baixar PDF de Análisis Razonado")

    # Extrai páginas
    pages, metodo = extract_pdf_pages_streaming(r_pdf.content)
    if not pages:
        return 0, 0

    full_text = "\n\n".join(p[1] for p in pages if p[1].strip())
    chunks_data = chunk_pages(pages, target_tokens=600, overlap_tokens=100)

    if dry_run:
        return len(pages), len(chunks_data)

    # 1. Salva documento em cmf_docs
    doc_row = [{
        "id": doc_id,
        "rut_empresa": rut,
        "ticker": ticker,
        "fecha": f"{ano}-{mm}-01",
        "tipo": "Análisis Razonado",
        "descripcion": f"Análisis Razonado EEFF Consolidado {periodo_label}",
        "link_download": pdf_url,
        "texto_extraido": full_text,
        "categoria": "analisis_razonado",
        "extracao_falhou": 0 if full_text else 1,
    }]
    upsert(conn, "cmf_docs", doc_row, conflict_col="id")

    # 2. Salva chunks estruturados em cmf_doc_chunks
    chunk_rows = []
    for c in chunks_data:
        chunk_id = make_id(doc_id, str(c["chunk_index"]))
        chunk_rows.append({
            "id": chunk_id,
            "doc_id": doc_id,
            "rut_empresa": rut,
            "ticker": ticker,
            "tipo_doc": "analisis_razonado",
            "periodo": periodo_label,
            "chunk_index": c["chunk_index"],
            "pagina_inicio": c["pagina_inicio"],
            "pagina_fim": c["pagina_fim"],
            "secao": c["secao"],
            "texto": c["texto"],
            "token_count": c["token_count"],
        })

    if chunk_rows:
        upsert(conn, "cmf_doc_chunks", chunk_rows, conflict_col="id")

    conn.commit()
    return len(pages), len(chunk_rows)


def main():
    parser = argparse.ArgumentParser(description="Ingest de Análisis Razonado (pestania=3)")
    parser.add_argument("--rut", help="Processa apenas este RUT")
    parser.add_argument("--ano", default="2024", help="Ano a processar (padrão: 2024)")
    parser.add_argument("--desde-ano", type=int, help="Ano inicial para faixa histórica (ex: 2018)")
    parser.add_argument("--ate-ano", type=int, help="Ano final para faixa histórica (ex: 2025)")
    parser.add_argument("--trimestre", type=int, choices=[1, 2, 3, 4], help="Trimestre específico (1 a 4)")
    parser.add_argument("--force", action="store_true", help="Re-extrai mesmo se já existir no banco")
    parser.add_argument("--dry-run", action="store_true", help="Mostra extração sem persistir")
    args = parser.parse_args()

    watchlist = load_watchlist()
    if args.rut:
        if args.rut not in watchlist:
            print(f"RUT {args.rut} não está na watchlist.")
            sys.exit(1)
        target = {args.rut: watchlist[args.rut]}
    else:
        target = watchlist

    if args.desde_ano and args.ate_ano:
        anos = [str(a) for a in range(args.ate_ano, args.desde_ano - 1, -1)]
    else:
        anos = [str(args.ano)]

    trimestres = [_TRIMESTRE_TO_MM[args.trimestre]] if args.trimestre else ["12", "09", "06", "03"]
    print(f"Iniciando ingest de Análisis Razonado para {len(target)} empresas | Anos {anos} | Meses: {trimestres}...")

    conn = get_db() if not args.dry_run else None
    total_docs = 0
    total_chunks = 0

    for i, (rut, info) in enumerate(target.items(), 1):
        ticker = info["ticker"]
        print(f"\n[{i}/{len(target)}] {ticker} ({rut}):")

        params = get_entity_params(rut)
        if not params:
            print("  entidade não encontrada no CMF")
            time.sleep(REQUEST_DELAY_S)
            continue

        for ano_str in anos:
            for mm in trimestres:
                q_label = _MM_TO_Q.get(mm)
                doc_id = make_id(rut, "analisis_razonado", f"{ano_str}-{mm}")

                if conn and not args.force:
                    exists = conn.execute("SELECT 1 FROM cmf_docs WHERE id = ? AND texto_extraido IS NOT NULL", [doc_id]).fetchone()
                    if exists:
                        print(f"  {ano_str}-{q_label}: já extraído (skip)")
                        continue

                print(f"  {ano_str}-{q_label}...", end=" ", flush=True)
                try:
                    pdf_link = find_analisis_razonado_link(rut, params, ano_str, mm)
                    if not pdf_link:
                        print("link não disponível")
                    else:
                        pages_cnt, chunks_cnt = process_analisis_razonado(
                            conn, rut, ticker, ano_str, mm, pdf_link, dry_run=args.dry_run
                        )
                        prefix = "[dry-run] " if args.dry_run else ""
                        print(f"{prefix}OK ({pages_cnt} págs, {chunks_cnt} chunks gerados)")
                        total_docs += 1
                        total_chunks += chunks_cnt
                except Exception as e:
                    print(f"ERRO: {e}")

                time.sleep(REQUEST_DELAY_S)

    if conn:
        conn.close()
    print(f"\nFinalizado: {total_docs} relatórios de Análisis Razonado processados ({total_chunks} chunks).")


if __name__ == "__main__":
    main()
