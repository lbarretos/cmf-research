CREATE TABLE IF NOT EXISTS cmf_art20 (
    id                   TEXT PRIMARY KEY,
    rut_empresa          TEXT NOT NULL,
    ticker               TEXT,
    tipo_persona         TEXT,
    es_extranjero        INTEGER,
    rut_sujeto           TEXT,
    nome_sujeto          TEXT,
    relacion             TEXT,
    relacion_outro       TEXT,
    fecha_transacao      TEXT,
    fecha_comunicacao    TEXT,
    tipo_transacao       TEXT,
    tipo_transacao_outro TEXT,
    tipo_valor           TEXT,
    nemotecnico          TEXT,
    serie                TEXT,
    num_acciones         INTEGER,
    precio_unitario      REAL,
    monto_transacao      INTEGER,
    en_bolsa             INTEGER,
    observaciones        TEXT,
    modifica_info        INTEGER,
    created_at           TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS cmf_art20_rut_empresa_fecha
    ON cmf_art20 (rut_empresa, fecha_transacao DESC);
