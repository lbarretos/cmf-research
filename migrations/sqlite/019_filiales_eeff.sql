-- Demonstrativos Financeiros de Filiais e Subsidiárias (pestania=33).
-- Mapeia a estrutura societária de holdings e balanços de subsidiárias não listadas.

CREATE TABLE IF NOT EXISTS cmf_filiales_eeff (
    id                  TEXT PRIMARY KEY,
    rut_matriz          TEXT NOT NULL,
    ticker              TEXT,
    periodo             TEXT NOT NULL, -- YYYY-MM
    nombre_filial       TEXT NOT NULL,
    fecha_presentacion  TEXT,          -- YYYY-MM-DD
    archivo_nome        TEXT,
    link_download       TEXT NOT NULL,
    tamanho_bytes       INTEGER,
    texto_extraido      TEXT,
    data_ingest         TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (rut_matriz) REFERENCES companies_cl(rut)
);

CREATE INDEX IF NOT EXISTS idx_filiales_matriz_periodo ON cmf_filiales_eeff(rut_matriz, periodo);
CREATE INDEX IF NOT EXISTS idx_filiales_ticker_periodo ON cmf_filiales_eeff(ticker, periodo);
CREATE INDEX IF NOT EXISTS idx_filiales_nome ON cmf_filiales_eeff(nombre_filial);
