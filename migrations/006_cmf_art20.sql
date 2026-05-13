CREATE TABLE IF NOT EXISTS cmf_art20 (
  id                  TEXT PRIMARY KEY,
  rut_empresa         TEXT NOT NULL,
  ticker              TEXT,
  tipo_persona        TEXT,
  es_extranjero       BOOLEAN,
  rut_sujeto          TEXT,
  nome_sujeto         TEXT,
  relacion            TEXT,
  relacion_outro      TEXT,
  fecha_transacao     DATE,
  fecha_comunicacao   DATE,
  tipo_transacao      TEXT,           -- 'E' = Enajenación (venda), 'A' = Adquisición (compra)
  tipo_transacao_outro TEXT,
  tipo_valor          TEXT,           -- 'ACC' = Acción, etc.
  nemotecnico         TEXT,
  serie               TEXT,
  num_acciones        BIGINT,
  precio_unitario     NUMERIC(18, 4),
  monto_transacao     BIGINT,
  en_bolsa            BOOLEAN,
  observaciones       TEXT,
  modifica_info       BOOLEAN,
  created_at          TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS cmf_art20_rut_empresa_fecha
  ON cmf_art20 (rut_empresa, fecha_transacao DESC);
