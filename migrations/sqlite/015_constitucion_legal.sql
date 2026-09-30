-- Dados de constituição legal de empresas abertas na CMF (pestania=2).
-- Contém dados cadastrais de escritura, notaria, registro de comércio e autorização.

CREATE TABLE IF NOT EXISTS cmf_constitucion_legal (
    rut_empresa                 TEXT PRIMARY KEY,
    ticker                      TEXT,
    razon_social                TEXT,
    notaria                     TEXT,
    ciudad_notaria              TEXT,
    fecha_escritura             TEXT,
    registro_comercio_ciudad    TEXT,
    fojas                       TEXT,
    numero                      TEXT,
    fecha_registro              TEXT,
    publicacion_diario_oficial  TEXT,
    domicilio_estatutos         TEXT,
    organismo_autorizo          TEXT,
    nro_decreto_resolucion      TEXT,
    actualizado_em              TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (rut_empresa) REFERENCES companies_cl(rut)
);

CREATE INDEX IF NOT EXISTS idx_constitucion_ticker ON cmf_constitucion_legal(ticker);
