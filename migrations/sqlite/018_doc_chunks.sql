-- Tabela de chunks estruturados para documentos textuais longos (Análisis Razonado, Memoria Anual, Atas).
-- Permite recuperação pontual (RAG) preservando referência exata da página, seção e período.

CREATE TABLE IF NOT EXISTS cmf_doc_chunks (
    id                      TEXT PRIMARY KEY, -- MD5(doc_id || chunk_index)
    doc_id                  TEXT NOT NULL,
    rut_empresa             TEXT NOT NULL,
    ticker                  TEXT,
    tipo_doc                TEXT NOT NULL,    -- 'analisis_razonado' | 'memoria' | 'hecho' | 'acta'
    periodo                 TEXT,             -- '2024-Q3' ou '2024'
    chunk_index             INTEGER NOT NULL,
    pagina_inicio           INTEGER,
    pagina_fim              INTEGER,
    secao                   TEXT,
    texto                   TEXT NOT NULL,
    token_count             INTEGER,
    data_criacao            TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (doc_id) REFERENCES cmf_docs(id) ON DELETE CASCADE,
    FOREIGN KEY (rut_empresa) REFERENCES companies_cl(rut)
);

CREATE INDEX IF NOT EXISTS idx_chunks_doc ON cmf_doc_chunks(doc_id);
CREATE INDEX IF NOT EXISTS idx_chunks_lookup ON cmf_doc_chunks(rut_empresa, tipo_doc, periodo);
CREATE INDEX IF NOT EXISTS idx_chunks_ticker ON cmf_doc_chunks(ticker, tipo_doc);
