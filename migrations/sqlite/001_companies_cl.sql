CREATE TABLE IF NOT EXISTS companies_cl (
    rut         TEXT PRIMARY KEY,
    ticker      TEXT,
    nome_cmf    TEXT,
    setor       TEXT,
    status      TEXT DEFAULT 'ativo',
    created_at  TEXT DEFAULT (datetime('now'))
);
