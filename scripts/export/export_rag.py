"""
Exportador de Chunks Documentais para Vetorizadores e Motores RAG.

Exporta a base de `cmf_doc_chunks` em formatos padronizados para:
- JSONL (Universal / LlamaIndex / LangChain)
- ChromaDB (batch add)
- Qdrant (points payload)

Uso:
  python scripts/export/export_rag.py --format jsonl --output data/rag_chunks.jsonl
  python scripts/export/export_rag.py --ticker SQM-B --format chroma
  python scripts/export/export_rag.py --dry-run
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).parents[1] / "ingest"))
from utils import get_db, DATA_DIR


def format_context_header(r: dict) -> str:
    """Gera preâmbulo contextual hierárquico para vetorização ótima em LLMs/RAG."""
    ticker_str = f"[{r['ticker']}] " if r.get("ticker") else ""
    tipo_str = r.get("tipo_doc") or "Documento"
    periodo_str = f" ({r['periodo']})" if r.get("periodo") else ""
    p_inicio = r.get("pagina_inicio") or "?"
    p_fim = r.get("pagina_fim") or "?"
    pag_str = f"Pág. {p_inicio}" if p_inicio == p_fim else f"Págs. {p_inicio}–{p_fim}"
    secao_str = f" | Seção: {r['secao']}" if r.get("secao") else ""
    return f"{ticker_str}{tipo_str}{periodo_str} — {pag_str}{secao_str}"


def export_chunks(
    ticker: Optional[str] = None,
    tipo_doc: Optional[str] = None,
    ano: Optional[str] = None,
    output_format: str = "jsonl",
    output_file: Optional[str] = None,
    limit: Optional[int] = None,
    dry_run: bool = False,
) -> int:
    conn = get_db()

    filters = []
    params = []
    if ticker:
        filters.append("ticker = ?")
        params.append(ticker)
    if tipo_doc:
        filters.append("tipo_doc = ?")
        params.append(tipo_doc)
    if ano:
        filters.append("periodo LIKE ?")
        params.append(f"{ano}%")

    where_sql = f"WHERE {' AND '.join(filters)}" if filters else ""
    limit_sql = f"LIMIT {int(limit)}" if limit else ""

    query = f"""
        SELECT id, doc_id, rut_empresa, ticker, tipo_doc, periodo,
               chunk_index, pagina_inicio, pagina_fim, secao, texto, token_count
        FROM cmf_doc_chunks
        {where_sql}
        ORDER BY ticker, tipo_doc, periodo, chunk_index
        {limit_sql}
    """
    rows = conn.execute(query, params).fetchall()
    conn.close()

    total = len(rows)
    print(f"Exportando {total} chunks documentais (formato: {output_format})...")

    if total == 0:
        print("Nenhum chunk encontrado com os filtros selecionados.")
        return 0

    if dry_run:
        print("Amostra do primeiro chunk:")
        sample = dict(rows[0])
        header = format_context_header(sample)
        print(json.dumps({
            "id": sample["id"],
            "context_header": header,
            "text": sample["texto"][:150] + "...",
            "text_with_context": f"{header}\n\n" + sample["texto"][:150] + "...",
            "metadata": {k: sample[k] for k in sample if k not in ("id", "texto")}
        }, indent=2, ensure_ascii=False))
        return total

    # Define caminho de saída padrão
    if not output_file:
        out_path = DATA_DIR / f"rag_chunks_{output_format}.{'json' if output_format != 'jsonl' else 'jsonl'}"
    else:
        out_path = Path(output_file)

    out_path.parent.mkdir(parents=True, exist_ok=True)

    if output_format == "jsonl":
        with open(out_path, "w", encoding="utf-8") as f:
            for row in rows:
                r = dict(row)
                header = format_context_header(r)
                item = {
                    "id": r["id"],
                    "context_header": header,
                    "text": r["texto"],
                    "text_with_context": f"{header}\n\n{r['texto']}",
                    "metadata": {
                        "doc_id": r["doc_id"],
                        "rut_empresa": r["rut_empresa"],
                        "ticker": r["ticker"],
                        "tipo_doc": r["tipo_doc"],
                        "periodo": r["periodo"],
                        "chunk_index": r["chunk_index"],
                        "pagina_inicio": r["pagina_inicio"],
                        "pagina_fim": r["pagina_fim"],
                        "secao": r["secao"],
                        "token_count": r["token_count"],
                    },
                }
                f.write(json.dumps(item, ensure_ascii=False) + "\n")

    elif output_format == "chroma":
        payload = {
            "ids": [r["id"] for r in rows],
            "documents": [f"{format_context_header(dict(r))}\n\n{r['texto']}" for r in rows],
            "metadatas": [
                {
                    "context_header": format_context_header(dict(r)),
                    "doc_id": r["doc_id"],
                    "rut_empresa": r["rut_empresa"],
                    "ticker": r["ticker"] or "",
                    "tipo_doc": r["tipo_doc"],
                    "periodo": r["periodo"],
                    "chunk_index": r["chunk_index"],
                    "pagina_inicio": r["pagina_inicio"],
                    "pagina_fim": r["pagina_fim"],
                    "secao": r["secao"] or "",
                    "token_count": r["token_count"],
                }
                for r in rows
            ],
        }
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    elif output_format == "qdrant":
        points = [
            {
                "id": r["id"],
                "payload": {
                    "context_header": format_context_header(dict(r)),
                    "text": r["texto"],
                    "text_with_context": f"{format_context_header(dict(r))}\n\n{r['texto']}",
                    "doc_id": r["doc_id"],
                    "rut_empresa": r["rut_empresa"],
                    "ticker": r["ticker"],
                    "tipo_doc": r["tipo_doc"],
                    "periodo": r["periodo"],
                    "chunk_index": r["chunk_index"],
                    "pagina_inicio": r["pagina_inicio"],
                    "pagina_fim": r["pagina_fim"],
                    "secao": r["secao"],
                    "token_count": r["token_count"],
                },
            }
            for r in rows
        ]
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"points": points}, f, ensure_ascii=False, indent=2)

    print(f"Sucesso: {total} chunks salvos em {out_path} ({out_path.stat().st_size / 1024:.1f} KB).")
    return total


def main():
    parser = argparse.ArgumentParser(description="Exportador RAG de Chunks CMF")
    parser.add_argument("--ticker", help="Filtrar por ticker (ex: SQM-B)")
    parser.add_argument("--tipo-doc", help="Filtrar por tipo (analisis_razonado, memoria_anual, acta_junta)")
    parser.add_argument("--ano", help="Filtrar por ano (ex: 2024)")
    parser.add_argument("--format", choices=["jsonl", "chroma", "qdrant"], default="jsonl", help="Formato de exportação")
    parser.add_argument("--output", help="Arquivo de destino")
    parser.add_argument("--limit", type=int, help="Limite de chunks a exportar")
    parser.add_argument("--dry-run", action="store_true", help="Mostra apenas uma amostra sem salvar")
    args = parser.parse_args()

    export_chunks(
        ticker=args.ticker,
        tipo_doc=args.tipo_doc,
        ano=args.ano,
        output_format=args.format,
        output_file=args.output,
        limit=args.limit,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
