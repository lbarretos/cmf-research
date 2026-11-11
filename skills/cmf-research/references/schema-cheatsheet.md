# Schema Cheatsheet CMF Research (SQLite WAL)

Chave primária de empresa: `rut` (ex: `93.007.000-9`) ou ticker (`SQM-B`). Resolução via `companies_cl(rut, ticker, nome_cmf, setor, status, country)`.
Subsidiárias e apelidos mapeados em `company_aliases(rut_holding, alias, tipo)`.

---

## 1. Módulo Financeiro & Demonstrativos (XBRL)

| Tabela / View | Granularidade | Colunas Principais |
|---|---|---|
| `cmf_demonstrativos` | 1 linha por conta/período (tall) | `rut_empresa, ticker, periodo 'YYYY-QN', tipo ('consolidado'\|'individual'), moeda ('CLP'\|'USD'), conta (tag XBRL), valor` — índice `(rut_empresa, periodo)` |
| `cmf_financials` | 1 linha por empresa/período | `receita, ebitda, lucro_liq, total_ativo, divida_liq, caixa, capex` — YTD reportado, milhares |
| `vw_dre_cl` | **Como reportado** (mistura trim./ano) | `receita, costo_ventas, lucro_bruto, ebit, da, ebitda, receitas_financeiras, despesas_financeiras, lair, lucro_liq, lucro_liq_total` |
| `vw_dre_ytd_cl` | **YTD normalizado uniforme** | Mesmas colunas de `vw_dre_cl` com Q2=6M, Q3=9M e Q4=12M para todas as empresas |
| `vw_dre_tri_cl` | **Trimestre isolado normalizado** | `receita, lucro_bruto, ebit, da, ebitda, lair, lucro_liq` (isolado via subtração YTD segura) |
| `vw_balanco_cl` | Posição patrimonial no fechamento | `caixa, ativo_circ, total_ativo, divida_cp, divida_lp, passivo_circ, passivo_nao_circ, total_passivo, patrimonio, patrimonio_controlador` |
| `vw_dfc_cl` | **Como reportado** | `fcf_operacional, capex, da, fcf_investimento, fcf_financiamento, dividendos_pagos, fcf_livre` |
| `vw_dfc_ytd_cl` | **YTD normalizado uniforme** | Mesmas colunas de fluxo de caixa acumuladas de forma homogênea |
| `vw_dfc_tri_cl` | **Trimestre isolado normalizado** | Mesmas colunas de fluxo de caixa calculadas para o trimestre estrito |

> **Observação:** Todas as views compartilham a chave `(rut_empresa, ticker, periodo, tipo, moeda)` com valores em **milhares**. Para séries temporais trimestrais, utilize **exclusivamente** `vw_dre_tri_cl` e `vw_dfc_tri_cl`.

---

## 2. Módulo de Dívida Corporativa & Ratings de Crédito

| Tabela | Colunas Principais | Descrição |
|---|---|---|
| `cmf_bonos_emisiones` | `id, rut_empresa, ticker, nro_inscripcion, numero_cmf, nemotecnico, serie, linea_bonos, tipo_bono, moneda ('UF'\|'USD'\|'CLP'), monto_colocado, tasa_caratula, plazo, fecha_emision, fecha_vencimiento, tipo_documento ('PROSPECTO'\|'ESCRITURA_PUBLICA'), descripcion, link_documento` | Títulos de dívida pública, prospectos oficiais, linhas de emissão registradas na CMF e escrituras de colocação. |
| `cmf_ratings_credito` | `id, rut_empresa, ticker, agencia ('Fitch Ratings'\|'Feller Rate'\|'ICR Chile'\|'Humphreys'), categoria ('AAA'\|'AA+'\|'AA'\|'AA-'\|'A+'\|'BBB+'), tendencia ('Estable'\|'Positiva'\|'Negativa'\|'En Observacion'), fecha_clasificacion, tipo_instrumento, serie_o_instrumento, nro_inscripcion, fundamento, link_documento` | Histórico oficial de classificações de risco de crédito emitidas para as empresas e suas linhas de bonos. |

---

## 3. Módulo Documental & RAG Textual 3.0

| Tabela | Colunas Principais | Descrição |
|---|---|---|
| `cmf_docs` | `id, rut_empresa, ticker, fecha, tipo, descripcion, link_download, texto_extraido, categoria` | Catálogo de documentos: Hechos Esenciales (15 anos), Análisis Razonado, Memorias Anuais, Atas Ordinárias e Extraordinárias. |
| `cmf_doc_chunks` | `id, doc_id, rut_empresa, ticker, tipo_doc ('memoria'\|'analisis_razonado'\|'acta_junta'), periodo, chunk_index, pagina_inicio, pagina_fim, secao, texto, token_count` | Segmentos textuais de 600 tokens (100 overlap) com metadados estritos de citação de página. |
| `cmf_doc_chunks_fts` | `texto, secao` (FTS5 content table sobre `cmf_doc_chunks`) | Índice léxico BM25 com tokenizador Unicode61 para busca analítica de alta velocidade. |
| `cmf_docs_fts` | `texto_extraido` (FTS5 content table sobre `cmf_docs`) | Índice FTS5 para busca textual direta nos documentos integrais. |

> Categorias temáticas de `cmf_docs`: `junta, dividendo, directorio, m_a, capital, accionario, credito, outro, analisis_razonado, memoria_anual`.

---

## 4. Módulo de Governança, Controle & Eventos Societários

| Tabela | Colunas Principais | Descrição |
|---|---|---|
| `cmf_constitucion_legal` | `rut_empresa, razon_social, notaria, fecha_escritura, registro_comercio_ciudad, fojas, numero, fecha_registro, publicacion_diario_oficial, domicilio_estatutos, organismo_autorizo, nro_decreto_resolucion` | Dados notariais e cadastrais de constituição legal arquivados na CMF (`pestania=2`). |
| `cmf_accionistas` | `rut_empresa, ticker, periodo 'YYYY-MM', ranking, nombre_accionista, rut_accionista, num_acciones_suscritas, num_acciones_pagadas, pct_propiedad, serie ('TOTAL'\|'A'\|'B'\|'UNICA'), fonte` | Estrutura acionária dos 12 maiores acionistas por trimestre/ano (`pestania=5` e `21`). |
| `cmf_directores_ejecutivos` | `rut_empresa, ticker, tipo_persona ('DIRECTOR'\|'EJECUTIVO'\|'ADMINISTRADOR'), rut_persona, nombre, cargo, cargo_ejecutivo_principal, es_ejecutivo_principal, fecha_nombramiento` | Composição do conselho de administração e corpo de gerentes principais (`pestania=46` e `47`). |
| `cmf_filiales_eeff` | `rut_matriz, ticker, periodo 'YYYY-MM', nombre_filial, fecha_presentacion, archivo_nome, link_download` | Mapeamento de empresas subsidiárias/coligadas que depositam balanços individuais (`pestania=33`). |
| `cmf_art20` | `rut_empresa, fecha_transacao, tipo_transacao ('A' compra\|'E' venda), nome_sujeto, rut_sujeto, relacion, num_acciones, precio_unitario, monto_transacao, en_bolsa` | Transações de ações efetuadas por insiders (controladores, diretores e administradores). |
| `cmf_art12_eventos` | `rut_empresa, ticker, nombre_accionista, rut_accionista, periodo_anterior, periodo_atual, pct_anterior, pct_atual, delta_pct, tipo_evento, descricao_evento` | Eventos regulatórios do Artigo 12 detectados algoritmicamente (cruzamento de 10% e compras em blocos de 5%). |
| `cmf_sanciones` | `fecha_sancion, entidade_sancionada, rut_empresa_watchlist, es_watchlist, tipo_sancion, monto_clp, monto_uf, descripcion` | Registro histórico de processos sancionatórios e multas pecuniárias aplicadas pela CMF. |

---

## 5. Joins Mais Frequentes

```sql
-- 1. Séries financeiras completas com dados cadastrais
SELECT c.ticker, c.nome_cmf, d.periodo, d.receita, d.ebitda, d.lucro_liq
FROM companies_cl c
JOIN vw_dre_tri_cl d ON d.rut_empresa = c.rut
WHERE c.ticker = 'SQM-B' AND d.tipo = 'consolidado';

-- 2. Títulos de dívida e ratings de crédito da empresa
SELECT b.nemotecnico, b.serie, b.linea_bonos, b.moneda, b.monto_colocado, b.fecha_emision,
       r.agencia, r.categoria, r.tendencia
FROM cmf_bonos_emisiones b
LEFT JOIN cmf_ratings_credito r ON r.rut_empresa = b.rut_empresa AND r.nro_inscripcion = b.linea_bonos
WHERE b.ticker = 'FALABELLA'
ORDER BY b.fecha_emision DESC;

-- 3. RAG 3.0: Trechos qualificados por relevância BM25 FTS5
SELECT k.id, k.ticker, k.tipo_doc, k.periodo, k.pagina_inicio, k.pagina_fim, k.secao, k.texto
FROM cmf_doc_chunks_fts f
JOIN cmf_doc_chunks k ON k.rowid = f.rowid
WHERE cmf_doc_chunks_fts MATCH 'litio AND salar'
  AND k.ticker = 'SQM-B'
LIMIT 5;
```
