-- FTS5 full-text search index sobre os chunks textuais de cmf_doc_chunks.
-- Usa content table: o texto não é duplicado no banco; o índice só armazena tokens indexados.
-- Suporta consultas com ranking BM25, snippets destacados e busca contextual para RAGs.

CREATE VIRTUAL TABLE IF NOT EXISTS cmf_doc_chunks_fts USING fts5(
    texto,
    secao,
    content='cmf_doc_chunks',
    content_rowid='rowid',
    tokenize='unicode61'
);

-- Popula ou reconstrói o índice FTS5 com dados existentes
INSERT INTO cmf_doc_chunks_fts(cmf_doc_chunks_fts) VALUES('rebuild');

-- Trigger: INSERT
CREATE TRIGGER IF NOT EXISTS trg_cmf_doc_chunks_fts_ai
    AFTER INSERT ON cmf_doc_chunks
    WHEN NEW.texto IS NOT NULL
BEGIN
    INSERT INTO cmf_doc_chunks_fts(rowid, texto, secao)
    VALUES (NEW.rowid, NEW.texto, NEW.secao);
END;

-- Trigger: UPDATE
CREATE TRIGGER IF NOT EXISTS trg_cmf_doc_chunks_fts_au
    AFTER UPDATE OF texto, secao ON cmf_doc_chunks
    WHEN NEW.texto IS NOT NULL
BEGIN
    INSERT INTO cmf_doc_chunks_fts(cmf_doc_chunks_fts, rowid, texto, secao)
    VALUES ('delete', OLD.rowid, OLD.texto, OLD.secao);
    INSERT INTO cmf_doc_chunks_fts(rowid, texto, secao)
    VALUES (NEW.rowid, NEW.texto, NEW.secao);
END;

-- Trigger: DELETE
CREATE TRIGGER IF NOT EXISTS trg_cmf_doc_chunks_fts_ad
    AFTER DELETE ON cmf_doc_chunks
    WHEN OLD.texto IS NOT NULL
BEGIN
    INSERT INTO cmf_doc_chunks_fts(cmf_doc_chunks_fts, rowid, texto, secao)
    VALUES ('delete', OLD.rowid, OLD.texto, OLD.secao);
END;
