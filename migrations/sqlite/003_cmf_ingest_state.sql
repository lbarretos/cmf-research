CREATE TABLE IF NOT EXISTS cmf_ingest_state (
    rut_empresa      TEXT PRIMARY KEY,
    ultima_data      TEXT,
    ultima_data_art20 TEXT,
    updated_at       TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (rut_empresa) REFERENCES companies_cl(rut)
);
