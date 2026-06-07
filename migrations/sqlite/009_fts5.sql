-- FTS5 full-text search index sobre texto_extraido de cmf_docs.
-- Usa content table: o texto não é duplicado; o índice só armazena os tokens.
-- Os triggers mantêm o índice em sincronia após cada extração (extract_docs.py).

CREATE VIRTUAL TABLE IF NOT EXISTS cmf_docs_fts USING fts5(
    texto_extraido,
    content='cmf_docs',
    content_rowid='rowid',
    tokenize='unicode61'
);

-- Popula (ou recria) o índice a partir dos dados existentes — idempotente.
INSERT INTO cmf_docs_fts(cmf_docs_fts) VALUES('rebuild');

-- Trigger: INSERT com texto_extraido já preenchido (ex: seed_company --extract-ata)
CREATE TRIGGER IF NOT EXISTS trg_cmf_docs_fts_ai
    AFTER INSERT ON cmf_docs
    WHEN NEW.texto_extraido IS NOT NULL
BEGIN
    INSERT INTO cmf_docs_fts(rowid, texto_extraido)
    VALUES (NEW.rowid, NEW.texto_extraido);
END;

-- Trigger: UPDATE de texto_extraido — caminho principal (extract_docs.py)
CREATE TRIGGER IF NOT EXISTS trg_cmf_docs_fts_au
    AFTER UPDATE OF texto_extraido ON cmf_docs
    WHEN NEW.texto_extraido IS NOT NULL
BEGIN
    INSERT INTO cmf_docs_fts(cmf_docs_fts, rowid, texto_extraido)
    VALUES ('delete', OLD.rowid, OLD.texto_extraido);
    INSERT INTO cmf_docs_fts(rowid, texto_extraido)
    VALUES (NEW.rowid, NEW.texto_extraido);
END;

-- Trigger: DELETE — remove do índice FTS5
CREATE TRIGGER IF NOT EXISTS trg_cmf_docs_fts_ad
    AFTER DELETE ON cmf_docs
    WHEN OLD.texto_extraido IS NOT NULL
BEGIN
    INSERT INTO cmf_docs_fts(cmf_docs_fts, rowid, texto_extraido)
    VALUES ('delete', OLD.rowid, OLD.texto_extraido);
END;
