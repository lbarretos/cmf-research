-- Estados financeiros estruturados da CMF (IFRS, via pestania=3)
-- periodo: 'YYYY-QN' ex: '2024-Q4', '2024-Q2'
-- tipo: 'consolidado' | 'individual'
CREATE TABLE IF NOT EXISTS cmf_financials (
    id              TEXT PRIMARY KEY,
    rut_empresa     TEXT NOT NULL,
    ticker          TEXT,
    periodo         TEXT NOT NULL,
    tipo            TEXT NOT NULL DEFAULT 'consolidado',
    moeda           TEXT,
    receita         REAL,
    ebitda          REAL,
    lucro_liq       REAL,
    total_ativo     REAL,
    divida_liq      REAL,
    caixa           REAL,
    capex           REAL,
    created_at      TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (rut_empresa) REFERENCES companies_cl(rut)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_cmf_financials_empresa_periodo
    ON cmf_financials (rut_empresa, periodo, tipo);
