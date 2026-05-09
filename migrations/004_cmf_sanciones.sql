-- Sanções aplicadas pela CMF (sem equivalente no projeto CVM Brasil)
CREATE TABLE IF NOT EXISTS cmf_sanciones (
    id                    TEXT PRIMARY KEY,
    entidade_sancionada   TEXT NOT NULL,
    rut_sancionado        TEXT,
    rut_empresa_watchlist TEXT REFERENCES companies_cl(rut),
    es_watchlist          BOOLEAN DEFAULT false,
    fecha_sancion         DATE,
    tipo_sancion          TEXT,     -- 'Multa', 'Suspensión', 'Inhabilitación'
    monto_clp             BIGINT,   -- pesos chilenos; NULL se não monetária
    descripcion           TEXT,
    created_at            TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_cmf_sanciones_watchlist ON cmf_sanciones(rut_empresa_watchlist);
