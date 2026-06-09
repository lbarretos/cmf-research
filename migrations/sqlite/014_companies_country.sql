-- Adiciona país de origem às empresas da watchlist.
-- Default 'CL' para todo o histórico chileno existente.
-- run_migrations.py trata "duplicate column" como idempotente.

ALTER TABLE companies_cl ADD COLUMN country TEXT NOT NULL DEFAULT 'CL';
