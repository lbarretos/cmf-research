-- Categoria temática para transações Art. 20 (insider trading).
-- run_migrations.py já trata "duplicate column" como idempotente.

ALTER TABLE cmf_art20 ADD COLUMN categoria TEXT;

CREATE INDEX IF NOT EXISTS idx_cmf_art20_categoria
    ON cmf_art20 (rut_empresa, categoria);
