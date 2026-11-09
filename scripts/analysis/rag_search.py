"""
Busca RAG Analítica via Terminal (FTS5 BM25 Híbrido com Fallback Relaxado).

Permite pesquisar no acervo de 138k+ chunks da CMF diretamente pela linha de comando
ou exportar os resultados em JSON para agentes e scripts externos.

Uso:
  python scripts/analysis/rag_search.py "ventas de litio" --ticker SQM-B
  python scripts/analysis/rag_search.py "descarbonizacion y energias renovables" --limit 5
  python scripts/analysis/rag_search.py "dividendos" --ticker CCU --ano 2025 --json
"""
import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parents[2].resolve()
sys.path.insert(0, str(REPO_ROOT / "scripts" / "mcp"))

from cmf_mcp import buscar_trecho_analitico, _resolve_rut


def main():
    parser = argparse.ArgumentParser(
        description="Busca RAG nos relatórios da CMF (Memorias, MD&A, Atas) com citação de página."
    )
    parser.add_argument("query", help="Termo ou frase de busca (ex: 'produccion de litio', 'capex 2025')")
    parser.add_argument("--ticker", "--rut", dest="rut", help="Filtrar por Ticker (ex: SQM-B, FALABELLA) ou RUT")
    parser.add_argument(
        "--tipo",
        dest="tipo_doc",
        choices=["memoria", "analisis_razonado", "acta_junta"],
        help="Filtrar por tipo de documento",
    )
    parser.add_argument("--ano", "--periodo", dest="periodo", help="Filtrar por ano/período (ex: 2024, 2025-Q3)")
    parser.add_argument("--limit", type=int, default=5, help="Quantidade máxima de trechos (default: 5, máx: 15)")
    parser.add_argument(
        "--budget",
        dest="max_tokens_budget",
        type=int,
        default=2500,
        help="Orçamento máximo de tokens (default: 2500)",
    )
    parser.add_argument("--json", action="store_true", help="Retorna saída estruturada em JSON")
    args = parser.parse_args()

    res = buscar_trecho_analitico(
        query=args.query,
        rut=args.rut,
        tipo_doc=args.tipo_doc,
        periodo=args.periodo,
        limit=args.limit,
        max_tokens_budget=args.max_tokens_budget,
    )

    if args.json:
        # Se solicitou JSON, empacota com metadados da busca
        output = {
            "query": args.query,
            "ticker_filtro": args.rut,
            "tipo_doc_filtro": args.tipo_doc,
            "periodo_filtro": args.periodo,
            "limit": args.limit,
            "resultado_texto": res,
        }
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        print(res)


if __name__ == "__main__":
    main()
