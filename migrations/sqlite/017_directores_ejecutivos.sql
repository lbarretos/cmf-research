-- Registro de Directores, Administradores, Liquidadores e Gerentes / Executivos Principais (pestania=46 e 47).
-- Permite rastreamento de governança, membros de conselho e transições de liderança executiva.

CREATE TABLE IF NOT EXISTS cmf_directores_ejecutivos (
    id                          TEXT PRIMARY KEY,
    rut_empresa                 TEXT NOT NULL,
    ticker                      TEXT,
    tipo_persona                TEXT NOT NULL, -- 'DIRECTOR' | 'EJECUTIVO' | 'LIQUIDADOR'
    rut_persona                 TEXT NOT NULL,
    nombre                      TEXT NOT NULL,
    cargo                       TEXT NOT NULL,
    cargo_ejecutivo_principal   TEXT,
    es_ejecutivo_principal      INTEGER DEFAULT 0,
    fecha_nombramiento          TEXT,
    data_ingest                 TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (rut_empresa) REFERENCES companies_cl(rut)
);

CREATE INDEX IF NOT EXISTS idx_dir_empresa ON cmf_directores_ejecutivos(rut_empresa, tipo_persona);
CREATE INDEX IF NOT EXISTS idx_dir_ticker ON cmf_directores_ejecutivos(ticker, tipo_persona);
CREATE INDEX IF NOT EXISTS idx_dir_nome ON cmf_directores_ejecutivos(nombre);
CREATE INDEX IF NOT EXISTS idx_dir_rut_persona ON cmf_directores_ejecutivos(rut_persona);
