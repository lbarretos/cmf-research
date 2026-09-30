-- Eventos regulatórios de aquisição ou alienação de participação relevante (Art. 12 Ley 18.045).
-- Identifica:
-- 1) Atingimento do limiar de 10% de controle/participação
-- 2) Variações de pelo menos 5% (para cima ou para baixo) por detentores de >= 10%
-- 3) Comunicações formais via Hechos Esenciales

CREATE TABLE IF NOT EXISTS cmf_art12_eventos (
    id                      TEXT PRIMARY KEY,
    rut_empresa             TEXT NOT NULL,
    ticker                  TEXT,
    nombre_accionista       TEXT NOT NULL,
    rut_accionista          TEXT,
    periodo_anterior        TEXT,
    periodo_atual           TEXT NOT NULL,
    pct_anterior            REAL,
    pct_atual               REAL NOT NULL,
    delta_pct               REAL NOT NULL,
    tipo_evento             TEXT NOT NULL, -- 'CRUZO_10_PCT' | 'VARIACAO_5_PCT' | 'HECHO_ESENCIAL_ART12'
    descricao_evento        TEXT,
    doc_fonte_id            TEXT,
    data_detecao            TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (rut_empresa) REFERENCES companies_cl(rut)
);

CREATE INDEX IF NOT EXISTS idx_art12_empresa ON cmf_art12_eventos(rut_empresa, periodo_atual);
CREATE INDEX IF NOT EXISTS idx_art12_ticker ON cmf_art12_eventos(ticker, periodo_atual);
CREATE INDEX IF NOT EXISTS idx_art12_accionista ON cmf_art12_eventos(nombre_accionista);
CREATE INDEX IF NOT EXISTS idx_art12_tipo ON cmf_art12_eventos(tipo_evento);
