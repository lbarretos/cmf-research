-- Linha a linha dos demonstrativos IFRS — DRE e Balanço.
-- Cada conta/valor vira uma linha (layout "tall"), sem perder rótulos raros.
-- As views abaixo pivotam os labels mais comuns em colunas para análise direta.

CREATE TABLE IF NOT EXISTS cmf_demonstrativos (
    id          TEXT PRIMARY KEY,   -- MD5(rut||periodo||tipo||conta)[:16]
    rut_empresa TEXT NOT NULL,
    ticker      TEXT,
    periodo     TEXT NOT NULL,      -- 'YYYY-QN'
    tipo        TEXT NOT NULL,      -- 'consolidado' | 'individual'
    moeda       TEXT,
    conta       TEXT NOT NULL,      -- rótulo IFRS normalizado (lower-case)
    valor       REAL,
    created_at  TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_cmf_dem_rut_periodo
    ON cmf_demonstrativos (rut_empresa, periodo);

-- ── DRE (Demonstração de Resultado) ─────────────────────────────────────────

CREATE VIEW IF NOT EXISTS vw_dre_cl AS
SELECT
    rut_empresa,
    ticker,
    periodo,
    tipo,
    moeda,
    -- Receita
    COALESCE(
        MAX(CASE WHEN conta = 'ingresos de actividades ordinarias'          THEN valor END),
        MAX(CASE WHEN conta = 'ingresos por ventas'                         THEN valor END)
    ) AS receita,
    -- Custo de vendas
    MAX(CASE WHEN conta = 'costo de ventas'                                 THEN valor END) AS costo_ventas,
    -- Lucro bruto
    MAX(CASE WHEN conta = 'ganancia bruta'                                  THEN valor END) AS lucro_bruto,
    -- Resultado operacional / EBIT
    COALESCE(
        MAX(CASE WHEN conta = 'ganancias (pérdidas) de actividades operacionales'  THEN valor END),
        MAX(CASE WHEN conta = 'ganancia (pérdida) de actividades operacionales'    THEN valor END),
        MAX(CASE WHEN conta = 'resultado operacional'                              THEN valor END)
    ) AS ebit,
    -- Receitas financeiras
    COALESCE(
        MAX(CASE WHEN conta = 'ingresos financieros'                        THEN valor END),
        MAX(CASE WHEN conta = 'ingresos por intereses'                      THEN valor END)
    ) AS receitas_financeiras,
    -- Despesas financeiras
    COALESCE(
        MAX(CASE WHEN conta = 'costos financieros'                          THEN valor END),
        MAX(CASE WHEN conta = 'gastos financieros'                          THEN valor END)
    ) AS despesas_financeiras,
    -- Lucro antes IR
    COALESCE(
        MAX(CASE WHEN conta = 'ganancia (pérdida), antes de impuestos'      THEN valor END),
        MAX(CASE WHEN conta = 'ganancia (pérdida) antes de impuestos'       THEN valor END)
    ) AS lair,
    -- Lucro líquido atribuível aos controladores
    COALESCE(
        MAX(CASE WHEN conta = 'ganancia (pérdida) atribuible a los propietarios de la controladora' THEN valor END),
        MAX(CASE WHEN conta = 'ganancia (pérdida), atribuible a los propietarios de la controladora' THEN valor END),
        MAX(CASE WHEN conta = 'ganancia (pérdida) atribuible a propietarios de la controladora' THEN valor END),
        MAX(CASE WHEN conta = 'ganancia (pérdida)'                          THEN valor END)
    ) AS lucro_liq
FROM cmf_demonstrativos
GROUP BY rut_empresa, ticker, periodo, tipo, moeda;

-- ── Balanço ──────────────────────────────────────────────────────────────────

CREATE VIEW IF NOT EXISTS vw_balanco_cl AS
SELECT
    rut_empresa,
    ticker,
    periodo,
    tipo,
    moeda,
    -- Caixa
    MAX(CASE WHEN conta = 'efectivo y equivalentes al efectivo'             THEN valor END) AS caixa,
    -- Ativo circulante
    COALESCE(
        MAX(CASE WHEN conta = 'total activos corrientes'                    THEN valor END),
        MAX(CASE WHEN conta = 'activos corrientes, total'                   THEN valor END)
    ) AS ativo_circ,
    -- Total ativo
    COALESCE(
        MAX(CASE WHEN conta = 'total de activos'                            THEN valor END),
        MAX(CASE WHEN conta = 'activos totales'                             THEN valor END),
        MAX(CASE WHEN conta = 'total activos'                               THEN valor END)
    ) AS total_ativo,
    -- Dívida de curto prazo
    COALESCE(
        MAX(CASE WHEN conta = 'otros pasivos financieros corrientes'        THEN valor END),
        MAX(CASE WHEN conta = 'pasivos financieros corrientes'              THEN valor END)
    ) AS divida_cp,
    -- Dívida de longo prazo
    COALESCE(
        MAX(CASE WHEN conta = 'otros pasivos financieros no corrientes'     THEN valor END),
        MAX(CASE WHEN conta = 'pasivos financieros no corrientes'           THEN valor END)
    ) AS divida_lp,
    -- Passivo circulante
    COALESCE(
        MAX(CASE WHEN conta = 'total pasivos corrientes'                    THEN valor END),
        MAX(CASE WHEN conta = 'pasivos corrientes, total'                   THEN valor END)
    ) AS passivo_circ,
    -- Passivo não circulante
    COALESCE(
        MAX(CASE WHEN conta = 'total pasivos no corrientes'                 THEN valor END),
        MAX(CASE WHEN conta = 'pasivos no corrientes, total'                THEN valor END)
    ) AS passivo_nao_circ,
    -- Total passivo
    COALESCE(
        MAX(CASE WHEN conta = 'total pasivos'                               THEN valor END),
        MAX(CASE WHEN conta = 'pasivos, total'                              THEN valor END)
    ) AS total_passivo,
    -- Patrimônio líquido
    COALESCE(
        MAX(CASE WHEN conta = 'patrimonio total'                            THEN valor END),
        MAX(CASE WHEN conta = 'patrimonio y participaciones no controladoras' THEN valor END),
        MAX(CASE WHEN conta = 'patrimonio neto'                             THEN valor END)
    ) AS patrimonio
FROM cmf_demonstrativos
GROUP BY rut_empresa, ticker, periodo, tipo, moeda;
