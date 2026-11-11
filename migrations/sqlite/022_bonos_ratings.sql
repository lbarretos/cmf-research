-- Emissões de Títulos de Dívida / Bonos Corporativos e Ratings de Crédito CMF (pestania=42 e pestania=100)
-- Permite análise detalhada da estrutura de endividamento de longo prazo, perfil de vencimentos,
-- linhas registradas e notas de risco das agências (Feller Rate, Fitch Ratings, ICR, Humphreys).

CREATE TABLE IF NOT EXISTS cmf_bonos_emisiones (
    id                  TEXT PRIMARY KEY,
    rut_empresa         TEXT NOT NULL,
    ticker              TEXT,
    nro_inscripcion     TEXT,          -- N° inscrição da linha ou título (ex: 857, 1123)
    numero_cmf          TEXT,          -- Identificador SGD/documento CMF
    nemotecnico         TEXT,          -- Código nemotécnico (ex: BFALA-AE, BSQMB-R)
    serie               TEXT,          -- Série do bônus (ex: AE, AC, R, S)
    linea_bonos         TEXT,          -- Linha de bônus registrada associada (ex: Línea N°857)
    tipo_bono           TEXT DEFAULT 'CORPORATIVO', -- CORPORATIVO | SUBORDINADO | BANCARIO | VERDE
    moneda              TEXT DEFAULT 'UF',          -- UF | CLP | USD | EUR
    monto_colocado      REAL,          -- Montante colocado / emitido
    tasa_caratula       TEXT,          -- Taxa cupom / carátula indicada
    plazo               TEXT,          -- Prazo do título (ex: 30 años, 10 años)
    fecha_emision       TEXT,          -- Data de emissão / colocação (YYYY-MM-DD)
    fecha_vencimiento   TEXT,          -- Data de vencimento (YYYY-MM-DD)
    tipo_documento      TEXT,          -- PROSPECTO | ESCRITURA_PUBLICA | AVISO_COLOCACION | CERTIFICADO
    descripcion         TEXT NOT NULL, -- Descrição textual oficial registrada na CMF
    link_documento      TEXT,          -- Link de acesso ou download ao PDF/documento oficial
    data_ingest         TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (rut_empresa) REFERENCES companies_cl(rut)
);

CREATE INDEX IF NOT EXISTS idx_bonos_rut_fecha ON cmf_bonos_emisiones(rut_empresa, fecha_emision);
CREATE INDEX IF NOT EXISTS idx_bonos_ticker ON cmf_bonos_emisiones(ticker);
CREATE INDEX IF NOT EXISTS idx_bonos_inscripcion ON cmf_bonos_emisiones(nro_inscripcion);
CREATE INDEX IF NOT EXISTS idx_bonos_serie ON cmf_bonos_emisiones(serie);

CREATE TABLE IF NOT EXISTS cmf_ratings_credito (
    id                  TEXT PRIMARY KEY,
    rut_empresa         TEXT NOT NULL,
    ticker              TEXT,
    agencia             TEXT NOT NULL, -- Fitch Ratings | Feller Rate | ICR Chile | Humphreys
    categoria           TEXT NOT NULL, -- AAA, AA+, AA, AA-, A+, A, A-, BBB+, 1ra Clase Nivel 1, etc.
    tendencia           TEXT,          -- Estable | Positiva | Negativa | En Observacion
    fecha_clasificacion TEXT NOT NULL, -- YYYY-MM-DD
    tipo_instrumento    TEXT,          -- Bonos Corporativos | Solvencia / Emisor | Lineas de Bonos | Efectos de Comercio
    serie_o_instrumento TEXT,          -- Serie AE | Linea N°857 | Largo Plazo | General
    nro_inscripcion     TEXT,          -- N° inscrição associado se houver
    fundamento          TEXT,          -- Resumo analítico ou fatores de rating
    link_documento      TEXT,          -- Link do certificado/relatório oficial CMF
    data_ingest         TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (rut_empresa) REFERENCES companies_cl(rut)
);

CREATE INDEX IF NOT EXISTS idx_ratings_rut_fecha ON cmf_ratings_credito(rut_empresa, fecha_clasificacion);
CREATE INDEX IF NOT EXISTS idx_ratings_ticker ON cmf_ratings_credito(ticker);
CREATE INDEX IF NOT EXISTS idx_ratings_agencia ON cmf_ratings_credito(agencia);
CREATE INDEX IF NOT EXISTS idx_ratings_categoria ON cmf_ratings_credito(categoria);
