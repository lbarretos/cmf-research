CREATE TABLE IF NOT EXISTS cmf_sanciones (
    id                    TEXT PRIMARY KEY,
    entidade_sancionada   TEXT NOT NULL,
    rut_sancionado        TEXT,
    rut_empresa_watchlist TEXT,
    es_watchlist          INTEGER DEFAULT 0,
    fecha_sancion         TEXT,
    tipo_sancion          TEXT,
    monto_clp             INTEGER,
    monto_uf              REAL,
    descripcion           TEXT,
    link_download         TEXT,
    created_at            TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (rut_empresa_watchlist) REFERENCES companies_cl(rut)
);

CREATE INDEX IF NOT EXISTS idx_cmf_sanciones_watchlist ON cmf_sanciones(rut_empresa_watchlist);
