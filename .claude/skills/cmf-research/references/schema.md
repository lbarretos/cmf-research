# Schema da base CMF (verificado via PRAGMA em 2026-11)

Chave de empresa: `rut` (formato `93.007.000-9`) em `companies_cl`; demais tabelas usam `rut_empresa` (exceto `cmf_filiales_eeff.rut_matriz`) e carregam `ticker` desnormalizado. Datas são TEXT `YYYY-MM-DD`; períodos financeiros `YYYY-QN`; acionistas `YYYY-MM`.

| Tabela | Linhas | Colunas principais |
|---|---|---|
| `companies_cl` | 91 | rut, ticker, nome_cmf, setor, status (todas `ATIVO`), country |
| `company_aliases` | 27 | rut_holding, alias, tipo (`subsidiaria`/`marca`) — usado por `_resolve_rut` e `buscar_sancoes` |
| `cmf_docs` | 12.051 | id (hash 16), rut_empresa, ticker, fecha, tipo, descripcion, link_download, texto_extraido, extracao_falhou, categoria |
| `cmf_docs_fts` | FTS5 | índice de `texto_extraido` (~4,8 mil docs com texto) |
| `cmf_doc_chunks` | 137.986 | id, doc_id, rut_empresa, ticker, tipo_doc, periodo, chunk_index, pagina_inicio, pagina_fim, secao, texto, token_count |
| `cmf_doc_chunks_fts` | FTS5 | índice BM25 de `texto` |
| `cmf_financials` | 3.002 | rut_empresa, ticker, periodo, tipo, moeda, receita, ebitda, lucro_liq, total_ativo, divida_liq, caixa, capex |
| `cmf_demonstrativos` | 670.408 | rut_empresa, ticker, periodo, tipo, moeda, conta (tag XBRL), valor |
| `cmf_accionistas` | 1.127 | rut_empresa, periodo, ranking, nombre_accionista, rut_accionista, num_acciones_suscritas, num_acciones_pagadas, pct_propiedad, serie |
| `cmf_directores_ejecutivos` | 1.420 | rut_empresa, tipo_persona (`DIRECTOR`/`EJECUTIVO`), rut_persona, nombre, cargo, cargo_ejecutivo_principal, fecha_nombramiento |
| `cmf_constitucion_legal` | 91 | rut_empresa, razon_social, notaria, ciudad_notaria, fecha_escritura, registro_comercio_ciudad, fojas, numero, fecha_registro, publicacion_diario_oficial, domicilio_estatutos, organismo_autorizo, nro_decreto_resolucion |
| `cmf_filiales_eeff` | 447 | rut_matriz, ticker, periodo, nombre_filial, fecha_presentacion, link_download, texto_extraido |
| `cmf_art20` | 7.626 | rut_empresa, fecha_transacao, fecha_comunicacao, tipo_transacao, nome_sujeto, relacion, nemotecnico, serie, num_acciones, precio_unitario, monto_transacao, en_bolsa, observaciones, categoria |
| `cmf_art12_eventos` | 276 | rut_empresa, nombre_accionista, periodo_anterior/atual, pct_anterior/atual, delta_pct, tipo_evento, descricao_evento, doc_fonte_id |
| `cmf_sanciones` | 1.459 | entidade_sancionada, rut_sancionado, rut_empresa_watchlist, es_watchlist, fecha_sancion, tipo_sancion, monto_uf, monto_clp (ambos vazios), descripcion, link_download |
| `cmf_ingest_state` | 91 | rut_empresa, ultima_data, ultima_data_art20 |
| `vw_dre_cl`, `vw_balanco_cl`, `vw_dfc_cl` | views | quase todas NULL — **não usar** |

## Domínios de valores

- `cmf_docs.tipo`: Hecho Esencial 8.855 · Análisis Razonado 1.658 · Memoria Anual 703 · Acta Junta Ordinaria 627 · Acta Junta Extraordinaria 208
- `cmf_docs.categoria`: junta 3.071 · outro 2.554 · dividendo 1.952 · directorio 773 · m_a 652 · capital 399 · credito 168 · accionario 121 · analisis_razonado 1.658 · memoria_anual 703 (nota: aqui é `memoria_anual`, em `cmf_doc_chunks.tipo_doc` é `memoria`)
- `cmf_doc_chunks.tipo_doc`: memoria 106.757 · analisis_razonado 29.558 · acta_junta 1.671
- `cmf_financials.tipo/moeda`: consolidado CLP 1.807 · consolidado USD 1.183 · individual (12 linhas)
- `cmf_art20.categoria`: outro 6.016 · compra_diretoria 629 · compra_majoritario 530 · venda_majoritario 292 · venda_diretoria 159
- `cmf_art20.relacion`: `D` Director, `G` Gerente, `AM` Accionista Mayoritario, `C` Cónyuge, `EDI` Entidad de Interés
- `cmf_art12_eventos.tipo_evento`: CRUZO_10_PCT 153 · HECHO_ESENCIAL_ART12 123
- `cmf_sanciones.tipo_sancion`: Multa 709 · Sanción 227 · Censura 222 · Resolución de Reposición 199 · Otro 102

## Contas XBRL frequentes em `cmf_demonstrativos`

`revenue`, `costofsales`, `grossprofit`, `profitloss`, `profitlossbeforetax`, `profitlossattributabletoownersofparent`, `profitlossfromoperatingactivities`, `financecosts`, `depreciationandamortisationexpense`, `assets`, `currentassets`, `liabilities`, `currentliabilities`, `equity`, `cashandcashequivalents`, `propertyplantandequipment`, `cashflowsfromusedinoperatingactivities`, `purchaseofpropertyplantandequipmentclassifiedasinvestingactivities`. Nem toda empresa reporta todas (`revenue` em 2.775 de 2.951 períodos). Busque com `conta LIKE '%termo%'`.
