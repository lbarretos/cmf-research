"""
Processa e indexa em cmf_doc_chunks todas as atas em cmf_docs que já possuem
texto_extraido mas ainda não foram fragmentadas para o motor RAG.
"""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from chunking import chunk_pages
from utils import get_db, make_id, upsert


def chunk_extracted_actas(dry_run: bool = False) -> int:
    conn = get_db()
    conn.row_factory = sqlite3.Row

    # Seleciona atas com texto extraído que ainda não possuem chunks em cmf_doc_chunks
    query = """
        SELECT d.id, d.rut_empresa, d.ticker, d.fecha, d.tipo, d.descripcion, d.texto_extraido
        FROM cmf_docs d
        LEFT JOIN cmf_doc_chunks c ON c.doc_id = d.id
        WHERE d.tipo LIKE 'Acta%'
          AND d.texto_extraido IS NOT NULL
          AND length(d.texto_extraido) > 100
          AND c.id IS NULL
        GROUP BY d.id
        ORDER BY d.fecha DESC
    """
    docs = conn.execute(query).fetchall()
    print(f"Encontradas {len(docs)} atas com texto extraído pendentes de chunking.")

    if not docs:
        conn.close()
        return 0

    total_chunks = 0
    all_chunk_rows = []

    for idx, doc in enumerate(docs, 1):
        year = doc["fecha"][:4] if doc["fecha"] else "2024"
        text = doc["texto_extraido"]

        raw_chunks = chunk_pages([(1, text)], target_tokens=600, overlap_tokens=100)
        if not raw_chunks:
            continue

        for c_idx, c in enumerate(raw_chunks):
            chunk_id = make_id(doc["id"], str(c_idx))
            all_chunk_rows.append({
                "id": chunk_id,
                "doc_id": doc["id"],
                "rut_empresa": doc["rut_empresa"],
                "ticker": doc["ticker"] or "",
                "tipo_doc": "acta_junta",
                "periodo": year,
                "chunk_index": c_idx,
                "pagina_inicio": c.get("pagina_inicio", 1),
                "pagina_fim": c.get("pagina_fim", 1),
                "secao": doc["tipo"],
                "texto": c["texto"],
                "token_count": c["token_count"],
            })

        total_chunks += len(raw_chunks)
        if idx % 20 == 0 or idx == len(docs):
            print(f"  [{idx}/{len(docs)}] Processadas atas -> {total_chunks} chunks acumulados")

    if dry_run:
        print(f"[DRY-RUN] {total_chunks} chunks seriam inseridos.")
        conn.close()
        return total_chunks

    print(f"\nInserindo {len(all_chunk_rows)} chunks em cmf_doc_chunks...")
    upsert(conn, "cmf_doc_chunks", all_chunk_rows, conflict_col="id")
    conn.commit()
    conn.close()
    print(f"Sucesso! {len(all_chunk_rows)} chunks de atas salvos e indexados em FTS5.")
    return len(all_chunk_rows)


if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv
    chunk_extracted_actas(dry_run=dry_run)

