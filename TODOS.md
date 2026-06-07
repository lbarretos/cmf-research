# TODOS — CMF Research Backlog

Itens abertos com contexto. Para tasks imediatas use GitHub Issues ou o plano de sprint.

---

## Alta prioridade

### EBITDA via demonstração de fluxo de caixa
- **Por quê:** `cmf_financials.ebitda` é sempre NULL. O portal CMF expõe a DFC (pestania=3,
  tipo_norma=IFRS, forma=F com mm=12) que contém depreciação e amortização. EBITDA = EBIT + D&A.
- **Complexidade:** média — requer novo POST para `pestania=3` com dados de fluxo, parse de
  "depreciación y amortización" e cálculo EBIT a partir de `cmf_demonstrativos`.
- **Impacto:** desbloqueia comparação de margens EBITDA entre empresas.

### Capex via DFC
- **Por quê:** `cmf_financials.capex` é sempre NULL. A DFC contém
  "Compras de propiedades, plantas y equipos" (CapEx saída) e "Ventas de propiedades..." (CapEx entrada).
- **Complexidade:** baixa — mesma chamada da DFC acima; adicionar label ao `_LABEL_MAP`.
- **Impacto:** análise de ciclo de capital e free cash flow.

### Demonstrativos individuais (tipo=I)
- **Por quê:** `ingest_financials.py` só busca `tipo=C` (consolidado). Empresas com subsidiárias
  relevantes têm demonstrativos individuais diferentes — útil para holding analysis.
- **Complexidade:** baixa — adicionar loop `for tipo in ["C", "I"]` e salvar com `tipo='individual'`.

---

## Média prioridade

### Busca cross-empresa (buscar_texto sem RUT)
- **Por quê:** hoje `buscar_texto` exige RUT. Busca por tema (ex: "litio") em todas as empresas
  seria útil para pesquisa de setor.
- **Implementação:** aceitar `rut=""` e omitir o filtro `c.rut_empresa = ?` na query FTS5.
  Retornar os top-N com empresa identificada.

### Série histórica de financeiros via `vw_dre_cl`
- **Por quê:** análise de crescimento de receita precisa de séries de 8-10 trimestres por empresa.
- **Implementação:** expor ferramenta MCP `buscar_serie_financeira(rut, conta, desde, ate)` que
  retorna os valores de `cmf_demonstrativos` ordenados por período.

### Webhook / alerta de novos Hechos
- **Por quê:** o ingest roda via launchd às 09:00, mas não notifica sobre novos documentos relevantes.
- **Implementação:** após ingest, comparar com última execução e enviar push notification via
  macOS `osascript` ou webhook para Slack se novos documentos forem inseridos para empresas
  marcadas como "MONITORADA" na watchlist.

### Categorias automáticas para Art. 20
- **Por quê:** `cmf_docs` tem `categoria` mas `cmf_art20` não tem tipagem além de `tipo_transacao`.
  Classificar como "compra relevante" (>5% PL), "venda de diretor", etc. facilitaria alertas.

---

## Baixa prioridade / nice-to-have

### Integração com preços históricos
- **Por quê:** Art. 20 tem preço por ação declarado, mas frequentemente é `1` (sentinel).
  Cruzar com preço de mercado via Yahoo Finance / Santiago Exchange API daria contexto real.

### Export para Excel/CSV via MCP
- **Por quê:** analistas querem exportar séries financeiras para modelos.
- **Implementação:** ferramenta `exportar_financeiros(rut, formato='csv')` que retorna CSV inline
  ou salva em `~/Downloads/`.

### Suporte a XBRL inline (iXBRL)
- **Por quê:** CMF planeja adotar iXBRL para submissions IFRS. Quando disponível, parse estruturado
  substituirá o scraping de HTML (mais robusto e com dados mais ricos).

### Dashboard web local
- **Por quê:** visualização de série temporal de financeiros e timeline de eventos por empresa.
- **Implementação:** Datasette sobre o SQLite local (`datasette data/cmf_research.db`) com queries
  salvas seria suficiente para um MVP — sem código novo.

---

## Débito técnico

| Item | Arquivo | Nota |
|------|---------|------|
| `buscar_sancoes` usa try/except amplo p/ `company_aliases` | `cmf_mcp.py:194` | Refatorar para checar existência da tabela antes do UNION |
| `_LABEL_MAP` em `ingest_financials.py` cobre ~12 rótulos | `ingest_financials.py:41` | Expandir com variantes observadas em empresas de energia/mineração |
| Sem rate limiting global no ingest | todos os ingest scripts | Adicionar back-pressure quando CMF retorna 429 |
| `watchlist_cl.csv` sem coluna `country` | `watchlist_cl.csv` | Preparação para eventual expansão para Argentina/Colombia |
