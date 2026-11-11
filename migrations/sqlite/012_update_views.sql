-- Reconstrói vw_dre_cl adicionando D&A e EBITDA derivado (EBIT + D&A).
-- Cria vw_dfc_cl para análise de fluxo de caixa (FCF operacional, capex, D&A).
-- Ambos os views lêem cmf_demonstrativos, que agora armazena todas as tabelas
-- da página CMF (DRE + Balanço + DFC) desde o ingest atualizado.

DROP VIEW IF EXISTS vw_dre_cl;
CREATE VIEW IF NOT EXISTS vw_dre_cl AS
SELECT
    rut_empresa, ticker, periodo, tipo, moeda,
    receita, costo_ventas, lucro_bruto,
    ebit, da,
    (COALESCE(ebit, 0) + COALESCE(da, 0)) AS ebitda,
    receitas_financeiras, despesas_financeiras, lair, lucro_liq, lucro_liq_total
FROM (
    SELECT
        rut_empresa,
        ticker,
        periodo,
        tipo,
        moeda,
        COALESCE(
            MAX(CASE WHEN conta = 'ingresos de actividades ordinarias'          THEN valor END),
            MAX(CASE WHEN conta = 'ingresos por ventas'                         THEN valor END)
        ) AS receita,
        MAX(CASE WHEN conta = 'costo de ventas'                                 THEN valor END) AS costo_ventas,
        MAX(CASE WHEN conta = 'ganancia bruta'                                  THEN valor END) AS lucro_bruto,
        COALESCE(
            MAX(CASE WHEN conta = 'ganancias (pérdidas) de actividades operacionales' THEN valor END),
            MAX(CASE WHEN conta = 'ganancia (pérdida) de actividades operacionales'   THEN valor END),
            MAX(CASE WHEN conta = 'resultado operacional'                             THEN valor END)
        ) AS ebit,
        COALESCE(
            MAX(CASE WHEN conta = 'depreciación y amortización'                       THEN valor END),
            MAX(CASE WHEN conta = 'gastos por depreciaciones y amortizaciones'        THEN valor END),
            MAX(CASE WHEN conta = 'depreciación, amortización y agotamiento'          THEN valor END),
            MAX(CASE WHEN conta = 'gasto por depreciación y amortización'             THEN valor END)
        ) AS da,
        COALESCE(
            MAX(CASE WHEN conta = 'ingresos financieros'                        THEN valor END),
            MAX(CASE WHEN conta = 'ingresos por intereses'                      THEN valor END)
        ) AS receitas_financeiras,
        COALESCE(
            MAX(CASE WHEN conta = 'costos financieros'                          THEN valor END),
            MAX(CASE WHEN conta = 'gastos financieros'                          THEN valor END)
        ) AS despesas_financeiras,
        COALESCE(
            MAX(CASE WHEN conta = 'ganancia (pérdida), antes de impuestos'      THEN valor END),
            MAX(CASE WHEN conta = 'ganancia (pérdida) antes de impuestos'       THEN valor END)
        ) AS lair,
        COALESCE(
            MAX(CASE WHEN conta = 'ganancia (pérdida) atribuible a los propietarios de la controladora'  THEN valor END),
            MAX(CASE WHEN conta = 'ganancia (pérdida), atribuible a los propietarios de la controladora' THEN valor END),
            MAX(CASE WHEN conta = 'ganancia (pérdida) atribuible a propietarios de la controladora'      THEN valor END),
            MAX(CASE WHEN conta = 'ganancia (pérdida)'                          THEN valor END)
        ) AS lucro_liq,
        COALESCE(
            MAX(CASE WHEN conta = 'ganancia (pérdida)'                          THEN valor END),
            MAX(CASE WHEN conta = 'ganancia (pérdida) del periodo'              THEN valor END),
            MAX(CASE WHEN conta = 'utilidad (pérdida) neta'                     THEN valor END)
        ) AS lucro_liq_total
    FROM cmf_demonstrativos
    GROUP BY rut_empresa, ticker, periodo, tipo, moeda
);

-- ── DFC — Demonstração de Fluxo de Caixa ──────────────────────────────────

DROP VIEW IF EXISTS vw_dfc_cl;
CREATE VIEW IF NOT EXISTS vw_dfc_cl AS
SELECT
    rut_empresa, ticker, periodo, tipo, moeda,
    fcf_operacional, capex, da,
    fcf_investimento, fcf_financiamento,
    dividendos_pagos,
    -- FCF livre = operacional - capex (capex já positivo)
    CASE WHEN fcf_operacional IS NOT NULL AND capex IS NOT NULL
         THEN fcf_operacional - capex END AS fcf_livre
FROM (
    SELECT
        rut_empresa, ticker, periodo, tipo, moeda,
        COALESCE(
            MAX(CASE WHEN conta = 'flujos de efectivo procedentes de actividades de operación' THEN valor END),
            MAX(CASE WHEN conta = 'flujos de efectivo netos procedentes de (utilizados en) actividades de operación' THEN valor END),
            MAX(CASE WHEN conta = 'flujos de efectivo netos procedentes de actividades de operación' THEN valor END)
        ) AS fcf_operacional,
        COALESCE(
            MAX(CASE WHEN conta = 'compras de propiedades, planta y equipo'             THEN ABS(valor) END),
            MAX(CASE WHEN conta = 'compras de propiedades, plantas y equipos'           THEN ABS(valor) END),
            MAX(CASE WHEN conta = 'adquisiciones de propiedades, planta y equipo'       THEN ABS(valor) END),
            MAX(CASE WHEN conta = 'adquisiciones de propiedades, plantas y equipos'     THEN ABS(valor) END),
            MAX(CASE WHEN conta = 'pagos por compra de propiedades, plantas y equipos'  THEN ABS(valor) END),
            MAX(CASE WHEN conta = 'adquisicion de propiedades, plantas y equipos'       THEN ABS(valor) END)
        ) AS capex,
        COALESCE(
            MAX(CASE WHEN conta = 'depreciación y amortización'                         THEN valor END),
            MAX(CASE WHEN conta = 'gastos por depreciaciones y amortizaciones'          THEN valor END),
            MAX(CASE WHEN conta = 'depreciación, amortización y agotamiento'            THEN valor END),
            MAX(CASE WHEN conta = 'gasto por depreciación y amortización'               THEN valor END)
        ) AS da,
        COALESCE(
            MAX(CASE WHEN conta = 'flujos de efectivo procedentes de actividades de inversión' THEN valor END),
            MAX(CASE WHEN conta = 'flujos de efectivo netos procedentes de (utilizados en) actividades de inversión' THEN valor END),
            MAX(CASE WHEN conta = 'flujos de efectivo netos procedentes de actividades de inversión' THEN valor END)
        ) AS fcf_investimento,
        COALESCE(
            MAX(CASE WHEN conta = 'flujos de efectivo procedentes de actividades de financiación' THEN valor END),
            MAX(CASE WHEN conta = 'flujos de efectivo netos procedentes de (utilizados en) actividades de financiación' THEN valor END),
            MAX(CASE WHEN conta = 'flujos de efectivo netos procedentes de actividades de financiación' THEN valor END)
        ) AS fcf_financiamento,
        COALESCE(
            MAX(CASE WHEN conta = 'dividendos pagados' THEN ABS(valor) END),
            MAX(CASE WHEN conta = 'dividendspaidclassifiedasfinancingactivities' THEN ABS(valor) END),
            MAX(CASE WHEN conta = 'dividendspaidclassifiedasoperatingactivities' THEN ABS(valor) END)
        ) AS dividendos_pagos
    FROM cmf_demonstrativos
    GROUP BY rut_empresa, ticker, periodo, tipo, moeda
);
