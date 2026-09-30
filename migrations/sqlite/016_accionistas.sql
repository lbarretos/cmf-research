-- Estrutura acionária e 12 maiores acionistas na CMF (pestania=5 e pestania=21).
-- Permite análise histórica de controle societário, concentração e variações de participação.

CREATE TABLE IF NOT EXISTS cmf_accionistas (
    id                      TEXT PRIMARY KEY,
    rut_empresa             TEXT NOT NULL,
    ticker                  TEXT,
    periodo                 TEXT NOT NULL, -- YYYY-MM
    ranking                 INTEGER,
    nombre_accionista       TEXT NOT NULL,
    rut_accionista          TEXT,
    num_acciones_suscritas  REAL,
    num_acciones_pagadas    REAL,
    pct_propiedad           REAL,
    serie                   TEXT DEFAULT 'UNICA',
    fonte                   TEXT DEFAULT '12_mayores', -- '12_mayores' | 'lista_completa'
    data_ingest             TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (rut_empresa) REFERENCES companies_cl(rut)
);

CREATE INDEX IF NOT EXISTS idx_accionistas_lookup ON cmf_accionistas(rut_empresa, periodo);
CREATE INDEX IF NOT EXISTS idx_accionistas_ticker_periodo ON cmf_accionistas(ticker, periodo);
CREATE INDEX IF NOT EXISTS idx_accionistas_nome ON cmf_accionistas(nombre_accionista);
