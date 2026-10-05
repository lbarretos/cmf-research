---
name: cmf-research
description: Pesquisa em documentos, eventos regulatórios, governança e demonstrações financeiras de companhias abertas chilenas (Bolsa de Santiago / CMF) numa base SQLite local acessada pelo MCP cmf-research. Use esta skill para QUALQUER pergunta sobre fatos essenciais (hechos esenciales), atas de assembleias ordinárias e extraordinárias (actas de juntas), 12 maiores acionistas e estrutura societária, conselho de administração e gerentes executivos, constituição legal (escritura pública e registro comercial), filiais/subsidiárias de grupos econômicos, demonstrações contábeis IFRS (DRE, balanço, fluxo de caixa, capex, EBITDA), transações de insiders (Art. 20 da Ley 18.045), variações de controle acionário e aquisições relevantes (Art. 12 da Ley 18.045), sanções regulatórias da CMF, relatórios anuais integrados (Memorias NCG 461) e análise e discussão da administração (Análisis Razonado / MD&A). Acione sempre que o usuário citar um ticker chileno (SQM, FALABELLA, COPEC, ENEL, CMPC, CENCOSUD, LATAM, ANDINA, CCU, COLBUN, VAPORES, ENTEL, PARAUCO, AGUAS, CAP, BANCO DE CHILE, BCI...), RUT chileno, "CMF", "Bolsa de Santiago", ações chilenas, ou pedir para analisar o mercado chileno.
---

# CMF Research — Chilean Equity Research & Regulatory Intelligence

Base de dados local e engine RAG cobrindo **as 9 seções regulatórias essenciais da CMF (Comisión para el Mercado Financiero do Chile)** para as 91 empresas da Bolsa de Santiago.

- **Projeto:** `/Users/lucasbarreto/Documents/Coding/cmf-research`
- **Banco de Dados:** SQLite local em WAL mode: `data/cmf_research.db`
- **Servidor MCP:** `cmf-research` (stdio) expondo 18 ferramentas nativas.
- **Acervo Indexado:** Mais de **103.000 chunks documentais** com ranking BM25/FTS5 e citação de páginas de relatórios de 2018 até o presente.

---

## 1. O Banco é SQLite, Não Postgres

As consultas ad-hoc via `query(sql)` utilizam o motor SQLite nativo. Evite dialeto Postgres:

| Não Funciona | Use em SQLite |
|---|---|
| `ILIKE '%x%'` | `LIKE '%x%'` (SQLite já é case-insensitive para ASCII) |
| `CURRENT_DATE - INTERVAL '1 year'` | `date('now', '-1 year')` |
| `col::date`, `TO_CHAR(d, 'YYYY-MM')` | `substr(d, 1, 7)` (datas já são TEXT `YYYY-MM-DD`) |
| `LEFT(txt, 100)` | `substr(txt, 1, 100)` |
| `to_tsquery(...)` | FTS5 nativo: `cmf_doc_chunks_fts MATCH '...'` ou tool `buscar_trecho_analitico` |

---

## 2. Mapa das 18 Ferramentas do MCP `cmf-research`

Consulte a base **prioritariamente através das ferramentas dedicadas** antes de escrever SQL cru:

### A. Governança, Cadastral & Estrutura Societária
1. **`listar_empresas()`**: Retorna a watchlist completa das 91 empresas (ticker, nome oficial CMF, RUT, setor).
2. **`buscar_constitucion(rut)`**: Escritura pública de fundação, data, notaria, registro de comércio de Santiago/região, fojas, decreto autorizador. Aceita ticker (ex: `"SQM-B"`) ou RUT.
3. **`buscar_directores(rut, tipo="")`**: Composição do conselho de administração (`DIRECTOR`) e corpo executivo (`EJECUTIVO`), com cargos (Presidente, Vicepresidente, Gerente General, CFO), datas de nomeação e comitês.
4. **`buscar_accionistas(rut, periodo="", serie="")`**: Posição dos 12 maiores acionistas, ações pagas, percentual de controle e desdobramento por série (ex: SQM Série A / Série B, Andina A/B). O consolidado fica sob a série `'TOTAL'`. Histórico disponível de 2018 a 2026.

### B. Transações, Insiders & Mercado de Capitais
5. **`buscar_transacoes_art12(rut)`**: Movimentações societárias relevantes do **Artigo 12 da Ley 18.045** (aquisições ou vendas que cruzam o limiar de 10% do capital ou blocos subsequentes de 5%).
6. **`buscar_transacoes(rut, desde, ate, tipo, cat)`**: Transações de insiders do **Artigo 20 da Ley 18.045** (compras e vendas de diretores, gerentes, controladores e partes relacionadas).
7. **`buscar_movimentacoes_acionarias(rut)`**: Visão unificada combinando transações de insiders (Art. 20) com Hechos Esenciales classificados de governança acionária.
8. **`buscar_sancoes(rut)`**: Sanções e multas regulatórias aplicadas pela CMF a entidades e administradores (valores em UF e CLP).

### C. Demonstrações Contábeis & Grupos Econômicos
9. **`buscar_financeiros(rut, periodo)`**: Balanço IFRS estruturado (Receita, Lucro Líquido, EBITDA, Ativos, Caixa, Dívida Bruta, Dívida Líquida, Capex).
10. **`buscar_serie_financeira(rut, conta, desde, ate)`**: Série temporal histórica trimestral de uma conta (ex: receita líquida de 2018 a 2025).
11. **`buscar_filiais(rut, periodo)`**: Lista de subsidiárias com demonstrações financeiras (EEFF) separadas de holdings complexas (ex: Quiñenco, AntarChile, Enel, Falabella) com links para download dos relatórios das subsidiárias.

### D. RAG Documental com Citação Exata de Página
12. **`buscar_trecho_analitico(termo, tipo_doc, rut, periodo, limit=5, max_tokens_budget=3000)`**:
    - **A ferramenta RAG central.** Faz busca híbrida BM25 na tabela virtual FTS5 sobre os mais de 103.000 chunks de relatórios.
    - Filtra por `tipo_doc` (`'memoria'` para Relatório Anual NCG 461, `'analisis_razonado'` para MD&A trimestral, `'acta_junta'` para assembleias).
    - Devolve o **ID do chunk**, **Ticker**, **Ano/Trimestre**, **Páginas de origem (ex: Págs. 109–110)** e o **Texto exato**, respeitando o teto de tokens do prompt.
13. **`buscar_documentos(rut, desde, ate, tipo, categoria, limit)`**: Catálogo de Hechos Esenciales e Atas de Juntas arquivados.
14. **`ler_documento(doc_id)`**: Retorna o texto extraído completo de um Hecho Esencial específico pelo seu hash ID.
15. **`buscar_texto(termo, rut)`**: Busca full-text cross-empresa no acervo de fatos essenciais.

### E. Inspeção & Text-to-SQL Ad-Hoc
16. **`list_tables()`**: Exibe as tabelas e views do banco com total de linhas atualizado.
17. **`describe_table(table)`**: Exibe colunas, tipos e índices da tabela.
18. **`query(sql, limit=50)`**: Executa comando `SELECT` somente-leitura com limite de segurança.

---

## 3. Particularidades do Mercado Chileno

1. **RUT e Ticker:** Todas as ferramentas do MCP aceitam tanto o ticker (ex: `"FALABELLA"`, `"SQM-B"`, `"CENCOSUD"`) quanto o RUT oficial (ex: `"90.749.000-9"`). O MCP resolve os apelidos automaticamente via `company_aliases` e `companies_cl`.
2. **Moedas:** No Chile, empresas de commodities/mineração reportam em **USD** (ex: SQM), companhias aéreas em USD (LATAM), e empresas domésticas/utilities em **CLP** ou **UF** (ex: Aguas Andinas, Falabella, Enel Chile). Sempre informe a moeda ao analista.
3. **Séries de Ações:** Atenção redobrada para emissores com ações preferenciais ou multi-classe:
   - **SQM:** Série A (direitos políticos de controle) e Série B (preferência econômica/dividendos e liquidez ADR).
   - **Andina / Embonor:** Séries A e B.
   - Sempre consulte a série `'TOTAL'` para percentuais consolidados de controle acionário.
4. **NCG 461 (Norma de Carácter General):** As Memorias Anuais a partir de 2021 seguem padrão integrado ESG/Financeiro com seções padronizadas de governança, estratégia de negócios, riscos climáticos/regulatórios e indicadores operacionais.

---

## 4. Padrão de Resposta para Análise Financeira

Ao responder perguntas do analista ou gestor:
1. **Resumo Executivo Inicial:** Conclusão direta e números-chave em destaque.
2. **Tabelas Estruturadas:** Use formatação Markdown clara.
3. **Rastreabilidade e Citação de Fonte:** Sempre cite o documento, o período e o **número da página** ao extrair insights qualitativos do RAG (ex: *Memoria Anual 2024 SQM-B, Págs. 109–110*).
4. **Ausência de Dados:** Se um período ou documento não existir na base, declare explicitamente como ausente ou aponte a data do último filing registrado, sem alucinar.
