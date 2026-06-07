-- Índice composto para o padrão de query mais comum:
-- WHERE rut_empresa = ? [AND fecha BETWEEN ? AND ?] ORDER BY fecha DESC
-- SQLite não consegue usar dois índices separados para este padrão;
-- o composto cobre ambos os predicados numa única varredura.
CREATE INDEX IF NOT EXISTS idx_cmf_docs_rut_fecha
    ON cmf_docs (rut_empresa, fecha DESC);
