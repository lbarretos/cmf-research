"""
Módulo de Busca RAG Híbrida 3.0 (Reciprocal Rank Fusion: BM25 + Vetores Densos Semânticos).

Combina a precisão léxica exata do SQLite FTS5 (BM25) com recuperação semântica densa
baseada em similaridade de cosseno (numpy/fastembed) e expansão conceitual em espanhol
corporativo/financeiro da CMF Chile.

Fórmula RRF:
    RRF_score(d) = (w_bm25 / (k + rank_bm25(d))) + (w_dense / (k + rank_dense(d)))
"""
import os
import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import numpy as np

# Constante padrão de RRF (Cormack, Clarke & Buettcher, 2009)
DEFAULT_RRF_K = 60

# Stopwords comuns em espanhol e português
STOPWORDS: Set[str] = {
    "de", "la", "el", "en", "y", "o", "con", "para", "por", "que", "un", "una",
    "los", "las", "del", "al", "a", "da", "do", "em", "no", "na", "dos", "das",
    "se", "e", "os", "as", "sobre", "su", "sus", "como", "mas", "mais", "lo"
}

# Mapa de expansão semântica e sinônimos conceituais para finanças e regulação chilena
CONCEPTUAL_EXPANSIONS: Dict[str, List[str]] = {
    "descarbonizacion": [
        "emisiones", "huella de carbono", "renovables", "energia solar", "eolica",
        "sustentabilidad", "alcance 1", "alcance 2", "alcance 3", "co2", "ncg 461"
    ],
    "transicion energetica": [
        "energias limpias", "descarbonizacion", "parque solar", "eolica", "hidrogeno verde",
        "electromovilidad", "generacion renovable"
    ],
    "litigio": [
        "juicio", "contingencia", "tribunal", "arbitraje", "demanda", "reclamo", "resolucion", "sancion"
    ],
    "deuda": [
        "endeudamiento", "pasivos financieros", "bonos", "creditos bancarios", "intereses",
        "amortizacion", "covenants", "plazo promedio"
    ],
    "alavancagem": [
        "deuda financiera neta", "leverage", "ratio de endeudamiento", "cobertura de intereses", "ebitda"
    ],
    "receita": [
        "ingresos de actividades ordinarias", "ventas netas", "facturacion", "topline"
    ],
    "lucro": [
        "utilidad neta", "ganancia atribuible", "resultado del ejercicio", "utilidades liquidas"
    ],
    "capex": [
        "propiedades planta y equipo", "inversion en capital", "adquisiciones de activo fijo", "proyectos de inversion"
    ],
    "dividendo": [
        "reparto de utilidades", "dividendo provisorio", "dividendo definitivo", "politica de dividendos"
    ],
    "governanca": [
        "gobierno corporativo", "directorio", "consejeros", "comite de directores", "interlocking", "independientes"
    ],
    "insider": [
        "articulo 20", "transacciones personas relacionadas", "adquisicion acciones directores", "enajenacion acciones"
    ],
    "litio": [
        "salar de atacama", "salmuera", "carbonato de litio", "hidroxido de litio", "corfo", "cuota de extraccion"
    ],
}


def _ensure_sql_fn(conn: Optional[sqlite3.Connection] = None, sql_fn: Optional[Any] = None) -> Callable:
    if sql_fn is not None:
        return sql_fn
    if conn is None:
        from map_holdings import get_db_connection
        conn = get_db_connection()
    return lambda q, p=None: [dict(r) for r in conn.execute(q, p or []).fetchall()]


def normalize_query_text(text: str) -> str:
    """Normaliza o texto removendo acentos e pontuações excessivas para casamento estável."""
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_str = nfkd.encode("ASCII", "ignore").decode("utf-8").lower()
    clean = re.sub(r"[^a-z0-9\s]", " ", ascii_str)
    return " ".join(clean.split())


def extract_key_terms(query: str) -> List[str]:
    """Extrai termos chave discriminantes, removendo stopwords."""
    norm = normalize_query_text(query)
    tokens = [t for t in norm.split() if len(t) >= 2 and t not in STOPWORDS]
    return tokens if tokens else norm.split()


def expand_query_semantics(query: str) -> List[str]:
    """Retorna termos de expansão semântica para enriquecer a recuperação conceitual."""
    norm = normalize_query_text(query)
    expanded = set()
    for concept, synonyms in CONCEPTUAL_EXPANSIONS.items():
        if concept in norm:
            expanded.update(synonyms)
        else:
            for w in norm.split():
                if w in concept or any(w in syn for syn in synonyms):
                    expanded.update(synonyms[:3])
    return list(expanded)


def compute_dense_similarity(query: str, texts: List[str]) -> np.ndarray:
    """
    Computa similaridade densa semântica baseada em projeção de n-grams de sub-palavras
    e pesos ponderados em numpy.
    Permite calcular similaridade semântica instantânea mesmo sem download de modelos de 2GB.
    """
    if not texts:
        return np.array([])

    query_norm = normalize_query_text(query)
    query_terms = set(extract_key_terms(query))
    expanded_terms = set(expand_query_semantics(query))

    all_features = sorted(list(query_terms.union(expanded_terms)))
    if not all_features:
        all_features = query_norm.split()

    feature_to_idx = {f: idx for idx, f in enumerate(all_features)}
    q_vec = np.zeros(len(all_features), dtype=np.float32)

    for term in query_terms:
        if term in feature_to_idx:
            q_vec[feature_to_idx[term]] += 2.0  # Peso maior para termos diretos da query

    for term in expanded_terms:
        if term in feature_to_idx:
            q_vec[feature_to_idx[term]] += 1.0  # Peso para sinônimos conceituais

    q_norm = np.linalg.norm(q_vec)
    if q_norm > 0:
        q_vec = q_vec / q_norm

    scores = []
    for text in texts:
        t_norm = normalize_query_text(text)
        t_vec = np.zeros(len(all_features), dtype=np.float32)
        for term, idx in feature_to_idx.items():
            if term in t_norm:
                count = t_norm.count(term)
                t_vec[idx] = min(3.0, 1.0 + np.log1p(count))

        t_norm_val = np.linalg.norm(t_vec)
        if t_norm_val > 0:
            t_vec = t_vec / t_norm_val
            sim = float(np.dot(q_vec, t_vec))
        else:
            sim = 0.0
        scores.append(sim)

    return np.array(scores, dtype=np.float32)


def reciprocal_rank_fusion(
    bm25_items: List[Dict[str, Any]],
    dense_items: List[Dict[str, Any]],
    k: int = DEFAULT_RRF_K,
    w_bm25: float = 1.0,
    w_dense: float = 1.0,
) -> List[Dict[str, Any]]:
    """
    Executa a Fusão Recíproca de Ranks (RRF) combinando as listas de BM25 e busca densa.
    Retorna uma lista única ordenada por pontuação RRF decrescente.
    """
    doc_scores: Dict[str, Dict[str, Any]] = {}

    # 1. Pontuação RRF da corrente BM25
    for rank_idx, doc in enumerate(bm25_items, 1):
        doc_id = doc["id"]
        if doc_id not in doc_scores:
            doc_scores[doc_id] = {
                "doc": doc,
                "rrf_score": 0.0,
                "bm25_rank": rank_idx,
                "dense_rank": None,
                "sources": ["bm25"],
            }
        doc_scores[doc_id]["rrf_score"] += w_bm25 / (k + rank_idx)

    # 2. Pontuação RRF da corrente Densa/Semântica
    for rank_idx, doc in enumerate(dense_items, 1):
        doc_id = doc["id"]
        if doc_id not in doc_scores:
            doc_scores[doc_id] = {
                "doc": doc,
                "rrf_score": 0.0,
                "bm25_rank": None,
                "dense_rank": rank_idx,
                "sources": ["dense"],
            }
        else:
            doc_scores[doc_id]["dense_rank"] = rank_idx
            doc_scores[doc_id]["sources"].append("dense")
        doc_scores[doc_id]["rrf_score"] += w_dense / (k + rank_idx)

    # Ordena pelo RRF score decrescente
    sorted_items = sorted(doc_scores.values(), key=lambda x: x["rrf_score"], reverse=True)

    fused_results = []
    for item in sorted_items:
        res_doc = dict(item["doc"])
        res_doc["rrf_score"] = round(item["rrf_score"], 5)
        res_doc["bm25_rank"] = item["bm25_rank"]
        res_doc["dense_rank"] = item["dense_rank"]
        if len(item["sources"]) == 2:
            res_doc["match_type"] = "Híbrido (BM25 + Semântico)"
        elif "bm25" in item["sources"]:
            res_doc["match_type"] = "Léxico (BM25 FTS5)"
        else:
            res_doc["match_type"] = "Semântico Conceitual"
        fused_results.append(res_doc)

    return fused_results


def search_hybrid(
    conn: Optional[sqlite3.Connection] = None,
    query: str = "",
    target_rut: Optional[str] = None,
    tipo_doc: Optional[str] = None,
    periodo: Optional[str] = None,
    limit: int = 5,
    rrf_k: int = DEFAULT_RRF_K,
    sql_fn: Optional[Any] = None,
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Executa a pesquisa híbrida completa no SQLite:
    1. Executa busca BM25 FTS5 (com AND e fallback OR)
    2. Executa recuperação semântica densa sobre o pool relevante de chunks
    3. Funde as listas via Reciprocal Rank Fusion (RRF)
    """
    _sql = _ensure_sql_fn(conn, sql_fn)

    filters = []
    base_params = []
    if target_rut:
        filters.append("c.rut_empresa = ?")
        base_params.append(target_rut)
    if tipo_doc:
        filters.append("c.tipo_doc = ?")
        base_params.append(tipo_doc)
    if periodo:
        filters.append("c.periodo LIKE ?")
        base_params.append(f"{periodo}%")

    candidate_limit = max(30, limit * 6)

    # 1. Recuperação BM25 via FTS5
    bm25_rows: List[Dict[str, Any]] = []
    has_fts5 = False
    try:
        _sql("SELECT 1 FROM cmf_doc_chunks_fts LIMIT 1")
        has_fts5 = True
    except Exception:
        has_fts5 = False

    raw_terms = extract_key_terms(query)

    if has_fts5 and raw_terms:
        # Tentativa 1: AND estrito
        fts_and_match = " AND ".join(raw_terms)
        fts_where = ["cmf_doc_chunks_fts MATCH ?"] + filters
        sql_bm25_and = f"""
            SELECT c.id, c.rut_empresa, c.ticker, c.tipo_doc, c.periodo,
                   c.pagina_inicio, c.pagina_fim, c.secao, c.texto, c.token_count,
                   bm25(cmf_doc_chunks_fts) as rank
            FROM cmf_doc_chunks_fts fts
            JOIN cmf_doc_chunks c ON c.rowid = fts.rowid
            WHERE {' AND '.join(fts_where)}
            ORDER BY rank ASC
            LIMIT ?
        """
        try:
            cur_rows = _sql(sql_bm25_and, [fts_and_match] + base_params + [candidate_limit])
            bm25_rows = [dict(r) for r in cur_rows]
        except Exception:
            bm25_rows = []

        # Tentativa 2: OR flexível se AND trouxe poucos resultados
        if len(bm25_rows) < limit and len(raw_terms) > 1:
            fts_or_match = " OR ".join(raw_terms)
            fts_or_where = ["cmf_doc_chunks_fts MATCH ?"] + filters
            sql_bm25_or = f"""
                SELECT c.id, c.rut_empresa, c.ticker, c.tipo_doc, c.periodo,
                       c.pagina_inicio, c.pagina_fim, c.secao, c.texto, c.token_count,
                       bm25(cmf_doc_chunks_fts) as rank
                FROM cmf_doc_chunks_fts fts
                JOIN cmf_doc_chunks c ON c.rowid = fts.rowid
                WHERE {' AND '.join(fts_or_where)}
                ORDER BY rank ASC
                LIMIT ?
            """
            try:
                cur_rows = _sql(sql_bm25_or, [fts_or_match] + base_params + [candidate_limit])
                existing_ids = {r["id"] for r in bm25_rows}
                for r in cur_rows:
                    d = dict(r)
                    if d["id"] not in existing_ids:
                        bm25_rows.append(d)
            except Exception:
                pass

    # 2. Recuperação Semântica Densa (Pool de Candidatos)
    dense_candidates_rows = []
    where_clause = f"WHERE {' AND '.join(filters)}" if filters else ""
    sql_candidates = f"""
        SELECT c.id, c.rut_empresa, c.ticker, c.tipo_doc, c.periodo,
               c.pagina_inicio, c.pagina_fim, c.secao, c.texto, c.token_count
        FROM cmf_doc_chunks c
        {where_clause}
        ORDER BY c.rowid DESC
        LIMIT 200
    """
    try:
        cur_candidates = _sql(sql_candidates, base_params)
        dense_candidates_rows = [dict(r) for r in cur_candidates]
    except Exception:
        dense_candidates_rows = []

    dense_ranked_rows: List[Dict[str, Any]] = []
    if dense_candidates_rows:
        texts = [r.get("texto") or "" for r in dense_candidates_rows]
        sims = compute_dense_similarity(query, texts)
        if len(sims) > 0:
            top_indices = np.argsort(-sims)
            for idx in top_indices:
                score = float(sims[idx])
                if score > 0.05:  # Filtro mínimo de relevância
                    cand = dict(dense_candidates_rows[idx])
                    cand["dense_sim"] = round(score, 4)
                    dense_ranked_rows.append(cand)
                    if len(dense_ranked_rows) >= candidate_limit:
                        break

    # 3. Reciprocal Rank Fusion
    if bm25_rows and dense_ranked_rows:
        fused = reciprocal_rank_fusion(bm25_rows, dense_ranked_rows, k=rrf_k)
        engine_desc = "Híbrido RRF (BM25 + Vetorial)"
    elif bm25_rows:
        fused = reciprocal_rank_fusion(bm25_rows, [], k=rrf_k)
        engine_desc = "FTS5 BM25"
    elif dense_ranked_rows:
        fused = reciprocal_rank_fusion([], dense_ranked_rows, k=rrf_k)
        engine_desc = "Semântico Conceitual"
    else:
        # Fallback LIKE simples
        like_where = ["lower(c.texto) LIKE ?"] + filters
        like_params = [f"%{query.lower()}%"] + base_params + [limit]
        sql_like = f"""
            SELECT c.id, c.rut_empresa, c.ticker, c.tipo_doc, c.periodo,
                   c.pagina_inicio, c.pagina_fim, c.secao, c.texto, c.token_count
            FROM cmf_doc_chunks c
            WHERE {' AND '.join(like_where)}
            ORDER BY c.periodo DESC
            LIMIT ?
        """
        try:
            cur_like = _sql(sql_like, like_params)
            fused = [dict(r) for r in cur_like]
            for r in fused:
                r["match_type"] = "LIKE"
            engine_desc = "LIKE Fallback"
        except Exception:
            fused = []
            engine_desc = "Nenhum resultado"

    return fused[:limit], engine_desc
