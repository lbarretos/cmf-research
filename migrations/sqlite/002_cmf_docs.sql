CREATE TABLE IF NOT EXISTS cmf_docs (
    id              TEXT PRIMARY KEY,
    rut_empresa     TEXT NOT NULL,
    ticker          TEXT,
    fecha           TEXT,
    tipo            TEXT,
    descripcion     TEXT,
    link_download   TEXT,
    texto_extraido  TEXT,
    extracao_falhou INTEGER DEFAULT 0,
    metodo_extracao TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (rut_empresa) REFERENCES companies_cl(rut)
);

CREATE INDEX IF NOT EXISTS idx_cmf_docs_rut   ON cmf_docs(rut_empresa);
CREATE INDEX IF NOT EXISTS idx_cmf_docs_fecha ON cmf_docs(fecha DESC);
