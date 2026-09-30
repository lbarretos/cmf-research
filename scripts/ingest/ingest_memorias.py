"""
Ingest de Memorias Anuais (NCG 461) da CMF Chile — pestania=49.

Endpoint: POST entidad.php?...&pestania=49 (com aa=ano)
Baixa o PDF da Memoria Anual de cada ano, extrai as páginas em streaming
e gera chunks estruturados com pagina_inicio e pagina_fim em cmf_doc_chunks para RAG.

Uso:
  python scripts/ingest/ingest_memorias.py              # todas as empresas (último ano: 2024)
  python scripts/ingest/ingest_memorias.py --rut 93.007.000-9 --ano 2024
  python scripts/ingest/ingest_memorias.py --rut 93.007.000-9 --desde-ano 2022 --ate-ano 2024
  python scripts/ingest/ingest_memorias.py --dry-run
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


def find_memoria_link(rut: str, params: dict, ano: str) -> Optional[str]:
    """Faz POST na pestania=49 e localiza o link do PDF da Memoria Anual."""
    url = ENTITY_URL + "?" + urlencode({**params, "pestania": "49"})
    r = http_post(url, data={"aa": str(ano)}, headers=HEADERS, timeout=25)
    if r.status_code != 200:
        return None

    soup = BeautifulSoup(r.text, "html.parser")
    for a in soup.find_all("a", href=True):
        h = a["href"].lower()
        t = a.get_text(strip=True).lower()
        if "ver_sgd" in h or "descargar" in t or "archivo" in h:
            return urljoin(url, a["href"])

    return None


def process_memoria(
    conn,
    rut: str,
    ticker: str,
    ano: str,
    pdf_url: str,
    dry_run: bool = False,
) -> Tuple[int, int]:
    """
    Baixa PDF da Memoria Anual, extrai páginas em streaming, persiste em cmf_docs e gera chunks.
    Retorna (num_paginas, num_chunks).
    """
    periodo_label = str(ano)
    doc_id = make_id(rut, "memoria_anual", periodo_label)

    # Baixa PDF com timeout estendido para relatórios grandes
    r_pdf = http_get(pdf_url, headers=HEADERS, timeout=60)
    if r_pdf.status_code != 200:
        raise ValueError(f"HTTP {r_pdf.status_code} ao baixar PDF da Memoria")

    pdf_bytes = r_pdf.content
    # Se o retorno for um wrapper HTML do portal SGD (comum em relatórios históricos multi-partes)
    if not pdf_bytes.startswith(b"%PDF"):
        import re
        match = re.search(r"verDocto\('([^']+)'\)", r_pdf.text)
        if match:
            real_pdf_url = match.group(1)
            r_real = http_get(real_pdf_url, headers=HEADERS, timeout=60)
            if r_real.status_code == 200 and r_real.content.startswith(b"%PDF"):
                pdf_bytes = r_real.content

    # Extrai páginas com memória controlada
    pages, metodo = extract_pdf_pages_streaming(pdf_bytes)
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
        "fecha": f"{ano}-12-31",
        "tipo": "Memoria Anual",
        "descripcion": f"Memoria Anual Integrada NCG 461 ({ano})",
        "link_download": pdf_url,
        "texto_extraido": full_text,
        "categoria": "memoria_anual",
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
            "tipo_doc": "memoria",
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
    parser = argparse.ArgumentParser(description="Ingest de Memorias Anuais da CMF (pestania=49)")
    parser.add_argument("--rut", help="Processa apenas este RUT")
    parser.add_argument("--ano", default="2024", help="Ano específico (padrão: 2024)")
    parser.add_argument("--desde-ano", type=int, help="Ano inicial para faixa histórica")
    parser.add_argument("--ate-ano", type=int, help="Ano final para faixa histórica")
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

    print(f"Iniciando ingest de Memorias Anuais para {len(target)} empresas | Anos: {anos}...")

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
            doc_id = make_id(rut, "memoria_anual", ano_str)

            if conn and not args.force:
                exists = conn.execute("SELECT 1 FROM cmf_docs WHERE id = ? AND texto_extraido IS NOT NULL", [doc_id]).fetchone()
                if exists:
                    print(f"  Ano {ano_str}: já extraído (skip)")
                    continue

            print(f"  Ano {ano_str}...", end=" ", flush=True)
            try:
                pdf_link = find_memoria_link(rut, params, ano_str)
                if not pdf_link:
                    print("link não disponível")
                else:
                    pages_cnt, chunks_cnt = process_memoria(
                        conn, rut, ticker, ano_str, pdf_link, dry_run=args.dry_run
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
    print(f"\nFinalizado: {total_docs} Memorias processadas ({total_chunks} chunks).")


if __name__ == "__main__":
    main()
