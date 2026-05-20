-- Valor da multa em UF (Unidad de Fomento) — campo que o portal CMF
-- publica nos PDFs das resoluções, mais preciso que CLP spot.
ALTER TABLE cmf_sanciones
  ADD COLUMN IF NOT EXISTS monto_uf NUMERIC(12, 2);
