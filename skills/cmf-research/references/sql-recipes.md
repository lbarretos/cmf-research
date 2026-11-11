# Receitas SQL Prontas para CMF Research (SQLite WAL)

Valores monetários nas views estão em **milhares da moeda reportada** (`CLP` ou `USD`).
Filtre sempre `tipo='consolidado'`.
Para séries trimestrais homogêneas, utilize **exclusivamente** `vw_dre_tri_cl` e `vw_dfc_tri_cl`.

---

## 1. Série Trimestral Isolada de Resultados
```sql
SELECT periodo, receita, ebitda, lucro_liq,
       round(100.0 * ebitda / NULLIF(receita, 0), 1) AS mg_ebitda,
       round(100.0 * lucro_liq / NULLIF(receita, 0), 1) AS mg_liquida
FROM vw_dre_tri_cl
WHERE ticker = 'SQM-B' AND tipo = 'consolidado' AND periodo >= '2023-Q1'
ORDER BY periodo;
```

---

## 2. Crescimento YoY (Ano contra Ano por Trimestre)
```sql
SELECT a.periodo, a.receita,
       round(100.0 * (a.receita / NULLIF(b.receita, 0) - 1), 1) AS yoy_receita_pct,
       round(100.0 * (a.ebitda / NULLIF(b.ebitda, 0) - 1), 1)   AS yoy_ebitda_pct
FROM vw_dre_tri_cl a
JOIN vw_dre_tri_cl b ON b.rut_empresa = a.rut_empresa AND b.tipo = a.tipo
 AND b.periodo = (CAST(substr(a.periodo, 1, 4) AS INT) - 1) || substr(a.periodo, 5)
WHERE a.ticker = 'COPEC' AND a.tipo = 'consolidado' AND a.receita IS NOT NULL
ORDER BY a.periodo DESC LIMIT 8;
```

---

## 3. LTM (Últimos 12 Meses) em Período Específico
Fórmula YTD: `LTM = YTD(atual) + Q4(ano anterior) - YTD(mesmo tri do ano anterior)`.
```sql
SELECT c.ticker, c.periodo, c.moeda,
       c.ebitda + p4.ebitda - py.ebitda AS ebitda_ltm,
       c.receita + p4.receita - py.receita AS receita_ltm
FROM vw_dre_ytd_cl c
JOIN vw_dre_ytd_cl p4 ON p4.rut_empresa = c.rut_empresa AND p4.tipo = c.tipo
 AND p4.periodo = (CAST(substr(c.periodo, 1, 4) AS INT) - 1) || '-Q4'
JOIN vw_dre_ytd_cl py ON py.rut_empresa = c.rut_empresa AND py.tipo = c.tipo
 AND py.periodo = (CAST(substr(c.periodo, 1, 4) AS INT) - 1) || substr(c.periodo, 5)
WHERE c.ticker = 'CMPC' AND c.tipo = 'consolidado' AND c.periodo = '2025-Q3';
```

---

## 4. Alavancagem Financeira: Dívida Líquida / EBITDA LTM
```sql
WITH ltm AS (
  SELECT c.rut_empresa, c.ticker, c.periodo, c.moeda,
         c.ebitda + p4.ebitda - py.ebitda AS ebitda_ltm
  FROM vw_dre_ytd_cl c
  JOIN vw_dre_ytd_cl p4 ON p4.rut_empresa = c.rut_empresa AND p4.tipo = c.tipo
   AND p4.periodo = (CAST(substr(c.periodo, 1, 4) AS INT) - 1) || '-Q4'
  JOIN vw_dre_ytd_cl py ON py.rut_empresa = c.rut_empresa AND py.tipo = c.tipo
   AND py.periodo = (CAST(substr(c.periodo, 1, 4) AS INT) - 1) || substr(c.periodo, 5)
  WHERE c.tipo = 'consolidado' AND c.periodo = '2025-Q4'
)
SELECT l.ticker, l.moeda,
       round((COALESCE(b.divida_cp, 0) + COALESCE(b.divida_lp, 0) - COALESCE(b.caixa, 0)) / NULLIF(l.ebitda_ltm, 0), 2) AS dl_ebitda,
       b.divida_lp, b.divida_cp, b.caixa
FROM ltm l
JOIN vw_balanco_cl b ON b.rut_empresa = l.rut_empresa AND b.periodo = l.periodo AND b.tipo = 'consolidado'
WHERE l.ebitda_ltm > 0
ORDER BY dl_ebitda DESC;
```

---

## 5. Títulos de Dívida e Emissões de Bonos Corporativos
```sql
SELECT ticker, serie, linea_bonos, nemotecnico, tipo_bono, moneda,
       monto_colocado, tasa_caratula, plazo, fecha_emision, fecha_vencimiento,
       link_documento
FROM cmf_bonos_emisiones
WHERE ticker = 'FALABELLA'
ORDER BY fecha_emision DESC;
```

---

## 6. Histórico de Ratings de Crédito e Classificações de Risco
```sql
SELECT fecha_clasificacion, agencia, categoria, tendencia,
       serie_o_instrumento, fundamento
FROM cmf_ratings_credito
WHERE ticker = 'SQM-B'
ORDER BY fecha_clasificacion DESC;
```

---

## 7. Mapeamento de Controle e Participação Acionária (Holdings)
```sql
SELECT ranking, nombre_accionista, serie, num_acciones_pagadas,
       round(pct_propiedad, 2) AS pct_propriedade
FROM cmf_accionistas
WHERE ticker = 'QUINENCO'
  AND periodo = (SELECT max(periodo) FROM cmf_accionistas WHERE ticker = 'QUINENCO')
ORDER BY ranking LIMIT 10;
```

---

## 8. Transações de Insiders (Art. 20) com Variação de Posição
```sql
SELECT a.fecha_transacao, a.tipo_transacao, a.nome_sujeto, a.relacion,
       a.num_acciones, a.precio_unitario, a.monto_transacao
FROM cmf_art20 a
WHERE a.ticker = 'CENCOSUD'
ORDER BY a.fecha_transacao DESC LIMIT 15;
```

---

## 9. Detecção de Movimentações Regulatórias do Artigo 12
```sql
SELECT periodo_atual, nombre_accionista, pct_anterior, pct_atual,
       delta_pct, tipo_evento, descricao_evento
FROM cmf_art12_eventos
WHERE ticker = 'VAPORES'
ORDER BY periodo_atual DESC;
```
