---
name: cmf-research
description: Pesquisa e análise analítica de companhias abertas chilenas (Bolsa de Santiago / CMF) numa base SQLite local acessada pelo MCP cmf-research. Use para QUALQUER pergunta sobre demonstrações IFRS (receita, EBITDA, lucro, margens, capex, FCF, dívida líquida, alavancagem, séries trimestrais, comparação entre empresas), emissões de dívida e bonos corporativos (séries, linhas autorizadas, prazos, moedas UF/USD, prospectos CMF), classificações de risco e ratings de crédito (Fitch Ratings, Feller Rate, ICR Chile, Humphreys), controle societário e conglomerados econômicos (pirâmides acionárias e conselheiros cruzados), informações operacionais históricas (volumes, produção, preços, guidance, riscos, estratégia — via RAG 3.0 híbrido BM25+Vetorial sobre Análisis Razonado e Memorias NCG 461 com citação de página), fatos essenciais (hechos esenciales), atas de assembleias, 12 maiores acionistas, conselho e executivos, filiais, transações de insiders (Art. 20), variações de controle (Art. 12) e sanções CMF. Acione sempre que o usuário citar ticker chileno (SQM-B, FALABELLA, COPEC, ENELAM, CMPC, CENCOSUD, LATAM, ANDINA, CCU, COLBUN, VAPORES, ENTEL, PARAUCO, AGUAS, CAP, BCI...), RUT chileno, "CMF", "Bolsa de Santiago", "bonos", "ratings" ou pedir para analisar/comparar empresas do mercado chileno — mesmo que a pergunta seja só "como foi a margem da X nos últimos anos".
---

# CMF Research

Base SQLite local (`data/cmf_research.db`) com 91 empresas chilenas, via MCP `cmf-research` com **21 ferramentas universais**:
- Demonstrativos estruturados XBRL (2017→hoje, 87 empresas, ~675k registros)
- RAG 3.0 Híbrido com ~138 mil chunks FTS5 e vetoriais com citação de página (memorias 2018–2025, análisis razonado 2018-Q1→2025-Q4 para 54 empresas)
- Títulos de dívida e bonos corporativos com prospectos oficiais (`cmf_bonos_emisiones`)
- Ratings de crédito e relatórios de risco das agências reguladas (`cmf_ratings_credito`)
- Estrutura societária, grupos econômicos e interlocking directorates (`mapear_grupo_economico`)
- Fatos essenciais (15 anos de Hechos), atas de assembleias ordinárias e extraordinárias, transações de insiders (Art. 20), limites societários (Art. 12), filiais e sanções CMF.

## Fluxo de Trabalho

1. Classifique a consulta:
   - *Números contábeis/séries* → views normalizadas ou `scripts/fin_summary.py`
   - *Dívida corporativa e bonos* → `buscar_titulos_divida` ou `cmf_bonos_emisiones`
   - *Ratings e risco de crédito* → `buscar_rating_credito` ou `cmf_ratings_credito`
   - *Controle, grupos econômicos e conselheiros cruzados* → `mapear_grupo_economico`
   - *Opinião da gestão/volumes/preços/riscos* → `buscar_trecho_analitico` (RAG 3.0 Híbrido)
   - *Eventos regulatórios* → `buscar_documentos` / `buscar_transacoes_art12`
   - *Governança e cadastro* → ferramentas dedicadas (`buscar_accionistas`, `buscar_directores`, `buscar_filiais`, `buscar_constitucion`, `buscar_actas`).
2. Se houver dúvida de cobertura para a empresa: execute `python scripts/coverage.py TICKER` (uma chamada exibe todas as fontes).
3. Consulte **uma vez, de forma agregada**: múltiplos períodos ou múltiplas empresas = uma única query SQL ou um único comando `fin_summary.py`.
4. Responda: conclusão direta + tabela estruturada (moeda, unidade e período explícitos) + fontes com citações de páginas + ressalvas de moeda.

## Roteamento de Ferramentas

| Pergunta / Demanda | Ferramenta / Tabela Recomendada |
|---|---|
| KPIs trimestrais (receita, EBITDA, margens, capex, FCF, dívida líquida) | `scripts/fin_summary.py` (trimestre isolado; `--ytd` para acumulado) |
| Ranking setorial, agregação, séries temporais, LTM, YoY | `query` sobre `vw_dre_tri_cl`, `vw_dre_ytd_cl`, `vw_balanco_cl`, `vw_dfc_*` — receitas em `references/sql-recipes.md` |
| Conta contábil fora das views (estoques, PP&E, arrendamentos, impostos) | `cmf_demonstrativos` filtrando `rut_empresa` + `periodo` + `conta` (tags em `references/xbrl-contas.md`) |
| **Títulos de dívida, bonos corporativos, séries, linhas e prospectos** | `buscar_titulos_divida(ticker_ou_rut)` ou `cmf_bonos_emisiones` |
| **Ratings de crédito, notas (AAA..BBB) e agências (Fitch, Feller, ICR, Humphreys)** | `buscar_rating_credito(ticker_ou_rut)` ou `cmf_ratings_credito` |
| **Grupos econômicos, pirâmides acionárias e conselheiros cruzados** | `mapear_grupo_economico(grupo, ticker)` |
| Explicar variação operacional, volumes de litio/celulose/cobre, preços, guidance | `buscar_trecho_analitico` (`analisis_razonado` p/ trimestre, `memoria` p/ anual/estratégia); termos em `references/operacional-rag.md` |
| Dividendos deliberados, M&A, emissão de capital, mudanças estatutárias | `buscar_documentos` com `categoria` (`ler_documento` apenas para ler o texto integral) |
| Acionistas controladores, ranking e distribuição por classes (A/B) | `buscar_accionistas` (use `serie='TOTAL'` para controle efetivo) |
| Conselho de administração e executivos principais | `buscar_directores` (filtrando por conselho ou gerência) |
| Filiais e subsidiárias com balanços próprios | `buscar_filiais` |
| Transações societárias relevantes (Artigo 12) | `buscar_transacoes_art12` (limiares de 10% e compras em blocos de 5%) |
| Transações de insiders (Artigo 20) | `buscar_transacoes` |
| Sanções e multas CMF | `buscar_sancoes` (valores em CLP e UF) |
| Atas de assembleias ordinárias e extraordinárias | `buscar_actas` |
| Notaria, escritura de constituição e registro de comércio | `buscar_constitucion` |

## Armadilhas que Geram Erros (Checklist de Confiabilidade)

1. **Convenção de período mista:** ~Metade das empresas (CMPC, Falabella, Cencosud, Colbún, Entel…) grava Q1–Q3 como trimestre isolado e Q4 como ano; as demais, YTD acumulado. **Nunca subtraia trimestres** das views base `vw_dre_cl`/`vw_dfc_cl`, de `cmf_financials` ou de `buscar_serie_financeira` (todos *como reportado*). **Use sempre** `vw_*_ytd_cl` (acumulado uniforme) e `vw_*_tri_cl` (trimestre isolado). DRE e DFC são normalizados separadamente.
2. **Moeda reportada:** SQM, LATAM, Copec, CMPC, Colbún, etc. reportam em **USD**; empresas de varejo e telecomunicações domésticas em **CLP**. Não há taxa de câmbio embutida no banco: compare margens (%) ou múltiplos, nunca valores nominais absolutos entre empresas de moedas diferentes.
3. **Moeda de Bonos:** A maioria dos títulos corporativos é expressa em **UF** (Unidades de Fomento indexadas à inflação) ou **USD**. Identifique a coluna `moneda` antes de avaliar o saldo nominal da dívida.
4. **`tipo='consolidado'`:** Apenas 6 empresas possuem demonstrativos com `individual`. Sempre restrinja o filtro para consolidado.
5. **Tags XBRL minúsculas:** A coluna `conta` em `cmf_demonstrativos` utiliza tags padronizadas em inglês ou espanhol minúsculo (`revenue`, `inventories`, etc. — ver `references/xbrl-contas.md`).
6. **EBITDA derivado:** Calculado como EBIT + |D&A|. Se a linha de D&A faltar, o EBITDA é NULL. É o EBITDA IFRS estrito, não o "EBITDA ajustado" das apresentações comerciais das empresas.
7. **Séries de Ações:** Companhias como SQM (A e B) e Andina (A e B) possuem classes distintas. Para avaliar o controle acionário consolidado, filtre por `serie='TOTAL'`.
8. **Dialeto SQLite:** O banco é SQLite local (WAL mode). Não use sintaxe Postgres (`ILIKE`, `INTERVAL`, `::date`). Utilize `LIKE`, `date('now', '-1 year')`, `substr()` e operadores FTS5 `MATCH`.
9. **RAG 3.0 em Espanhol:** O vocabulário dos relatórios da CMF é estritamente em **espanhol financeiro chileno**. Ao usar `buscar_trecho_analitico`, traduza os termos de busca para termos técnicos em espanhol (ex: "capex" → `inversiones en propiedades planta y equipo`, "descarbonização" → `descarbonizacion cierre centrales`, "preço de lítio" → `precio carbonato litio`).

## Economia de Tokens e Eficiência

- **Nunca faça `SELECT *`** em `cmf_demonstrativos`, `cmf_doc_chunks` ou `cmf_docs.texto_extraido`. Filtre sempre por `rut_empresa`/`periodo`, selecione colunas explícitas e utilize `LIMIT`.
- Para o RAG (`buscar_trecho_analitico`): use `limit=3..5`, `max_tokens_budget=2000`, e forneça sempre empresa e período quando conhecidos.
- `references/schema-cheatsheet.md` contém todas as colunas das 16 tabelas e 7 views; evite invocar `describe_table` repetidamente.

## Referências Técnicas (Sob Demanda)

- [`references/schema-cheatsheet.md`](references/schema-cheatsheet.md) — Dicionário de tabelas, colunas e relacionamentos.
- [`references/sql-recipes.md`](references/sql-recipes.md) — Receitas prontas de SQL para séries, LTM, alavancagem, bonos e governança.
- [`references/xbrl-contas.md`](references/xbrl-contas.md) — Relação de tags contábeis XBRL para DRE, Balanço e DFC.
- [`references/operacional-rag.md`](references/operacional-rag.md) — Guia de termos e taxonomia em espanhol para busca em relatórios corporativos.
