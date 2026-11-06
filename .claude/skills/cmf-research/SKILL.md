---
name: cmf-research
description: Pesquisa em documentos, eventos regulatórios, governança e demonstrações financeiras de companhias abertas chilenas (Bolsa de Santiago / CMF) numa base SQLite local acessada pelo MCP cmf-research. Use esta skill para QUALQUER pergunta sobre fatos essenciais (hechos esenciales), atas de juntas de acionistas, 12 maiores acionistas, conselho e executivos, constituição legal, filiais, demonstrações IFRS (receita, EBITDA, lucro, dívida, caixa, capex), transações de insiders (Art. 20 Ley 18.045), cruzamentos de 10% de participação (Art. 12), sanções da CMF, Memorias Anuais (NCG 461) e Análisis Razonado (MD&A). Acione sempre que o usuário citar um ticker chileno (SQM, FALABELLA, COPEC, ENELCHILE, CMPC, CENCOSUD, LATAM, ANDINA, CCU, COLBUN, VAPORES, ENTEL, PARAUCO, AGUAS, CAP, QUINENCO...), um RUT chileno, "CMF", "Bolsa de Santiago" ou pedir análise do mercado chileno.
---

# CMF Research — mercado de capitais chileno

Base SQLite local (`data/cmf_research.db`, WAL) com 91 empresas da watchlist, exposta pelo MCP `cmf-research` (19 ferramentas). Detalhes de schema em `references/schema.md`; receitas SQL prontas em `references/recipes.md`.

## Regras de ouro

1. **Ferramenta dedicada primeiro, `query` (SQL) depois.** As ferramentas já resolvem ticker/RUT/alias; SQL cru não resolve ticker em RUT para você (use `WHERE ticker = '...'` ou `rut_empresa = '...'`).
2. **Texto indexado é em espanhol.** Traduza a busca antes de chamar RAG/FTS: "dividendo" → `dividendos`, "acordo de acionistas" → `pacto de accionistas`, "capex" → `inversiones`, `gastos de capital`, "arrendamento" → `arrendamiento`.
3. **Declare ausência, nunca invente.** Se a ferramenta devolver vazio, diga o que falta e a última data disponível (ver "Cobertura real").
4. **SQLite, não Postgres:** `LIKE` (sem `ILIKE`), `date('now','-1 year')`, `substr()`, FTS5 via `MATCH`. `query` aceita só `SELECT`/`WITH` e limita a 5000 linhas (padrão 500).
5. **Sempre informe moeda e unidade.** Valores financeiros estão em **milhares** da moeda de reporte (USD para SQM/LATAM/mineração; CLP para a maioria das domésticas).
6. **Cite a fonte:** documento, período e página (`Págs. 59–60`) para trechos do RAG; `id` do documento para hechos.

## Que ferramenta usar

| Pergunta | Ferramenta |
|---|---|
| Quais empresas existem / qual o RUT | `listar_empresas()` |
| Eventos materiais, dividendos, M&A, diretoria (lista) | `buscar_documentos(rut, desde, ate, tipo, categoria, limit)` → `ler_documento(doc_id)` |
| Localizar um termo em hechos/memorias/análises de **todas** as empresas | `buscar_texto(termo, rut?, limit)` (FTS5; frase exata com aspas) |
| Pergunta qualitativa com citação de página (estratégia, capex, riscos, litio…) | `buscar_trecho_analitico(query, rut, tipo_doc, periodo, limit, max_tokens_budget)` |
| Atas de assembleias | `buscar_actas(rut, tipo_junta, limit)` (+ RAG com `tipo_doc='acta_junta'`) |
| Receita/EBITDA/lucro/ativos/dívida/caixa/capex por trimestre | `buscar_financeiros(rut, periodo)` |
| Série histórica de uma conta | `buscar_serie_financeira(rut, conta, desde, ate, tipo)` |
| Qualquer linha IFRS (patrimônio, custo de vendas, fluxo de caixa…) | `query` em `cmf_demonstrativos` (ver recipes) |
| Maiores acionistas / controle | `buscar_accionistas(rut, periodo, serie)` |
| Conselho e executivos | `buscar_directores(rut, tipo)` (`DIRECTOR`/`EJECUTIVO`) |
| Compras/vendas de insiders | `buscar_transacoes(rut, desde, ate, tipo, categoria, limit)` |
| Insiders + hechos de movimentação acionária | `buscar_movimentacoes_acionarias(rut, ...)` |
| Cruzou 10% de participação | `buscar_transacoes_art12(rut, tipo_evento, limit)` |
| Sanções CMF | `buscar_sancoes(rut)` |
| Subsidiárias com EEFF arquivadas | `buscar_filiais(rut, periodo)` |
| Escritura/registro de constituição | `buscar_constitucion(rut)` |
| Estrutura do banco | `list_tables()`, `describe_table(t)` |

`rut` aceita RUT (`93.007.000-9`), ticker (`SQM-B`, `SQM` por prefixo), alias de subsidiária/marca (`sodimac`, `jumbo`, `banco de chile`) ou parte do nome oficial.

## Fluxo recomendado

1. **Resolver a empresa:** se houver dúvida, `listar_empresas()` ou `SELECT rut, ticker, nome_cmf FROM companies_cl WHERE ticker LIKE '%X%' OR lower(nome_cmf) LIKE '%x%'`.
2. **Quantitativo** → `buscar_financeiros` / `buscar_serie_financeira`. **Qualitativo** → `buscar_trecho_analitico`. **Evento pontual** → `buscar_documentos` + `ler_documento`. **Governança** → `buscar_accionistas` / `buscar_directores`.
3. **Triangular** quando relevante (ex.: compra de insider Art. 20 ± 7 dias de um Hecho Esencial; ver recipes).
4. Responder com: conclusão + números em tabela + fontes + limitações de dados.

## Armadilhas verificadas (leia antes de responder)

- **Financeiros são acumulados no ano (YTD), não trimestrais discretos.** `2026-Q2` = 6 meses; `2025-Q4` = ano cheio. Para o trimestre isolado: `Q2 − Q1` do mesmo ano (fluxos: receita, lucro, EBITDA, capex). Saldos (ativos, caixa, dívida) são pontuais e não se subtraem.
- **`lucro_liq` em `cmf_financials` ≠ `profitloss` em `cmf_demonstrativos`** (o primeiro é atribuível ao controlador; o segundo inclui minoritários). Diga qual usou.
- **`cmf_demonstrativos.conta` usa tags XBRL em inglês minúsculas** (`revenue`, `profitloss`, `assets`, `equity`, `costofsales`, `grossprofit`, `cashandcashequivalents`, `depreciationandamortisationexpense`, `cashflowsfromusedinoperatingactivities`, `financecosts`), **não** rótulos em espanhol. O exemplo "ingresos de actividades ordinarias" da docstring de `buscar_serie_financeira` não funciona. Descubra contas com `SELECT DISTINCT conta ... LIKE '%x%'`.
- **Views `vw_dre_cl`, `vw_balanco_cl`, `vw_dfc_cl` estão praticamente vazias/NULL** (≈54 linhas úteis de 3.002). Não as use; prefira `cmf_financials` ou `cmf_demonstrativos`.
- **`tipo_doc` do RAG é `memoria`** (não `memoria_anual`); os demais: `analisis_razonado`, `acta_junta`. Períodos: memoria/acta = `YYYY`; análises = `YYYY-QN`.
- **`buscar_trecho_analitico` combina os termos com AND** — use poucos termos específicos; se vier vazio, remova termos. O primeiro trecho pode consumir todo o `max_tokens_budget` (padrão 2000); aumente-o ou reduza `limit` se precisar de variedade.
- **Séries de ações em `cmf_accionistas`:** `TOTAL` (consolidado), `AA`/`BB` (SQM), `11` (outros). Filtre por `serie='TOTAL'` para percentual consolidado quando existir; sem filtro a ferramenta lista todas as séries.
- **Art. 20:** `tipo_transacao` = `A` (compra, 4.828), `E` (venda, 2.160), `SVPE` (491) e raros `O`,`SCM`,`D`,`DP`. `monto_transacao = 1` é sentinela (124 linhas) — leia `observaciones`. `categoria` classifica diretoria/majoritário; 6.016 de 7.626 estão em `outro`.
- **Art. 12:** só existem `CRUZO_10_PCT` e `HECHO_ESENCIAL_ART12`. Não há `VARIACAO_5_PCT` na base apesar da docstring.
- **Sanções:** `monto_uf` e `monto_clp` estão **vazios em todas as 1.459 linhas** (extração de multas nunca rodou/produziu). Não informe valores de multa; reporte data, tipo e descrição, e ofereça `scripts/ingest/extract_sanciones_monto.py`. `es_watchlist=1` só em 59 linhas.
- **Texto de hechos:** `ler_documento` só funciona para ~4.760 dos 12.051 documentos; ~3.980 têm `extracao_falhou=1` (PDF escaneado/link expirado). Se vier "sem texto extraído", entregue o `link_download` e avise. `buscar_texto` só enxerga documentos com texto.
- **Links `s567` da CMF expiram.** Não prometa que um `link_download` antigo abre.
- **Aliases:** `Banco de Chile` e `Banco Bice` etc. não são empresas da watchlist; aparecem só como subsidiárias via `company_aliases` (Quiñenco, Bicecorp…). BCI não está na base.

## Cobertura real (verificada em 2026-11)

| Fonte | Empresas | Intervalo |
|---|---|---|
| Hechos / docs (`cmf_docs`, 12.051) | 91 | 2011-10 → 2026-10 |
| Financeiros (`cmf_financials`, `cmf_demonstrativos`) | 87 (53 CLP + 34 USD, consolidado) | 2017-Q1 → 2026-Q2 |
| Memorias (chunks) | 91 | 2018 → 2026 |
| Análisis Razonado (chunks) | 54 | 2018 → 2025-Q4 |
| Acionistas | 91 | **só 2025-09 → 2026-09** (5 períodos) |
| Filiais | 76 | **só 2023-12 → 2024-12** |
| Art. 20 | 80 | 2016-10 → 2026-10 |
| Art. 12 (276 eventos) | — | 2012-01 → 2026-09 |
| Sanções | 1.459 (59 da watchlist) | 2002-01 → 2026-09 |
| Diretores/executivos | 1.420 (698 dir., 722 exec.) | snapshot atual |

Se o usuário pedir histórico de acionistas anterior a 2025 ou filiais pós-2024, diga que não está na base.

## Pré-requisito operacional

O banco é um symlink para `/Volumes/Barreto/cmf_research.db` (disco externo). Se as ferramentas devolverem "disco removível não conectado" ou `disk I/O error`, peça ao usuário para montar o volume; não tente recriar o banco.

## Formato de resposta

1. **Resumo executivo** (1–3 linhas, números-chave).
2. **Tabela Markdown** com período, moeda/unidade e fonte.
3. **Citações** do RAG no formato `[TICKER] memoria (2024) — Págs. X–Y`.
4. **Limitações** (dados ausentes, YTD vs. trimestre, extração falha).

Não dê recomendação personalizada de investimento; apresente fatos e dados.
