-- Controle de estado do ingest por empresa (evita re-scraping desnecessário)
CREATE TABLE IF NOT EXISTS cmf_ingest_state (
    rut_empresa TEXT PRIMARY KEY REFERENCES companies_cl(rut),
    ultima_data DATE,        -- data do doc mais recente ingerido
    updated_at  TIMESTAMPTZ DEFAULT now()
);
