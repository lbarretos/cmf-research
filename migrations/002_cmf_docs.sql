-- Documentos corporativos: Hechos Esenciales, Información de Interés, etc.
CREATE TABLE IF NOT EXISTS cmf_docs (
    -- ID: MD5(rut_empresa || fecha || tipo || LEFT(descripcion,200))[:16]
    id              TEXT PRIMARY KEY,
    rut_empresa     TEXT NOT NULL REFERENCES companies_cl(rut),
    ticker          TEXT,
    fecha           DATE,
    tipo            TEXT,        -- 'Hecho Esencial', 'Información de Interés', etc.
    descripcion     TEXT,
    link_download   TEXT,
    texto_extraido  TEXT,        -- NULL = não extraído
    extracao_falhou BOOLEAN DEFAULT false,
    created_at      TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_cmf_docs_rut  ON cmf_docs(rut_empresa);
CREATE INDEX IF NOT EXISTS idx_cmf_docs_fecha ON cmf_docs(fecha DESC);
