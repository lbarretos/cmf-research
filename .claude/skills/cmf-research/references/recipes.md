# Receitas SQL (SQLite) para `query`

Substitua `'SQM-B'` pelo ticker desejado. Todas foram escritas contra o schema real.

## Resolver empresa
```sql
SELECT rut, ticker, nome_cmf, setor FROM companies_cl
WHERE ticker LIKE '%FALA%' OR lower(nome_cmf) LIKE '%falabella%';
```

## Trimestre isolado a partir de valores YTD
```sql
SELECT a.periodo, a.moeda,
       a.receita - COALESCE(b.receita, 0) AS receita_trim,
       a.ebitda  - COALESCE(b.ebitda, 0)  AS ebitda_trim,
       a.lucro_liq - COALESCE(b.lucro_liq, 0) AS lucro_trim
FROM cmf_financials a
LEFT JOIN cmf_financials b
  ON b.rut_empresa = a.rut_empresa AND b.tipo = a.tipo
 AND substr(b.periodo,1,4) = substr(a.periodo,1,4)
 AND CAST(substr(b.periodo,7,1) AS INT) = CAST(substr(a.periodo,7,1) AS INT) - 1
WHERE a.ticker = 'SQM-B' AND a.tipo = 'consolidado'
ORDER BY a.periodo DESC LIMIT 8;
```
(Q1 não tem anterior, então fica igual ao YTD.)

## Qualquer linha IFRS
```sql
SELECT periodo, conta, valor, moeda FROM cmf_demonstrativos
WHERE ticker = 'SQM-B' AND tipo = 'consolidado' AND conta IN ('revenue','equity','profitloss')
ORDER BY conta, periodo DESC LIMIT 30;
-- descobrir nomes de conta:
SELECT DISTINCT conta FROM cmf_demonstrativos WHERE conta LIKE '%debt%' OR conta LIKE '%borrowings%' LIMIT 30;
```

## Comparar empresas (último período, mesma moeda)
```sql
SELECT ticker, periodo, moeda, receita, ebitda, ROUND(100.0*ebitda/receita,1) AS margem_ebitda_pct, divida_liq
FROM cmf_financials
WHERE tipo='consolidado' AND periodo='2025-Q4' AND moeda='CLP' AND receita > 0
ORDER BY ebitda DESC LIMIT 20;
```
Nunca compare USD com CLP sem converter.

## Hechos recentes com texto
```sql
SELECT fecha, categoria, descripcion, texto_extraido IS NOT NULL AS tem_texto, id
FROM cmf_docs WHERE ticker='SQM-B' AND tipo='Hecho Esencial' AND fecha >= date('now','-1 year')
ORDER BY fecha DESC;
```

## Dividendos
```sql
SELECT fecha, descripcion, id FROM cmf_docs
WHERE ticker='COPEC' AND categoria='dividendo' ORDER BY fecha DESC LIMIT 10;
```

## FTS direto em chunks (use a ferramenta RAG quando possível)
```sql
SELECT c.ticker, c.tipo_doc, c.periodo, c.pagina_inicio, c.pagina_fim,
       snippet(cmf_doc_chunks_fts, 0, '[', ']', '…', 30) AS trecho
FROM cmf_doc_chunks_fts f JOIN cmf_doc_chunks c ON c.rowid = f.rowid
WHERE cmf_doc_chunks_fts MATCH 'pacto AND accionistas' AND c.ticker = 'CCU'
ORDER BY bm25(cmf_doc_chunks_fts) LIMIT 5;
```

## Insiders: compras líquidas dos últimos 12 meses
```sql
SELECT relacion,
       SUM(CASE WHEN tipo_transacao='A' THEN num_acciones ELSE 0 END) AS comprou,
       SUM(CASE WHEN tipo_transacao='E' THEN num_acciones ELSE 0 END) AS vendeu
FROM cmf_art20
WHERE ticker='CENCOSUD' AND fecha_transacao >= date('now','-1 year')
GROUP BY relacion;
```

## Triangulação Art. 20 × Hechos (±7 dias)
```sql
SELECT a.fecha_transacao, a.tipo_transacao, a.nome_sujeto, a.num_acciones,
       h.fecha AS fecha_hecho, h.descripcion
FROM cmf_art20 a
JOIN cmf_docs h ON h.rut_empresa = a.rut_empresa AND h.tipo='Hecho Esencial'
 AND julianday(h.fecha) BETWEEN julianday(a.fecha_transacao)-7 AND julianday(a.fecha_transacao)+7
WHERE a.ticker='SQM-B' ORDER BY a.fecha_transacao DESC LIMIT 30;
```
(Não use aritmética direta `fecha - 7` em strings de data.)

## Controle acionário
```sql
SELECT periodo, serie, ranking, nombre_accionista, pct_propiedad
FROM cmf_accionistas
WHERE ticker='SQM-B' AND periodo=(SELECT MAX(periodo) FROM cmf_accionistas WHERE ticker='SQM-B')
ORDER BY serie, ranking;
```

## Sanções (sem valores)
```sql
SELECT fecha_sancion, tipo_sancion, entidade_sancionada, descripcion
FROM cmf_sanciones WHERE rut_empresa_watchlist = '93.007.000-9' ORDER BY fecha_sancion DESC;
```

## Cobertura de uma empresa (use antes de afirmar ausência)
```sql
SELECT 'docs', MIN(fecha), MAX(fecha), COUNT(*) FROM cmf_docs WHERE ticker='X'
UNION ALL SELECT 'financials', MIN(periodo), MAX(periodo), COUNT(*) FROM cmf_financials WHERE ticker='X'
UNION ALL SELECT 'chunks', MIN(periodo), MAX(periodo), COUNT(*) FROM cmf_doc_chunks WHERE ticker='X'
UNION ALL SELECT 'art20', MIN(fecha_transacao), MAX(fecha_transacao), COUNT(*) FROM cmf_art20 WHERE ticker='X';
```
