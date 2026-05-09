-- Watchlist de empresas chilenas cobertas
CREATE TABLE IF NOT EXISTS companies_cl (
    rut         TEXT PRIMARY KEY,   -- ex: '93.007.000-9'
    ticker      TEXT,
    nome_cmf    TEXT,
    setor       TEXT,
    status      TEXT DEFAULT 'ativo',
    created_at  TIMESTAMPTZ DEFAULT now()
);
