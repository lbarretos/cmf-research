# TODOS — CMF Research Backlog

Itens abertos com contexto. Para tasks imediatas use GitHub Issues ou o plano de sprint.

---

## Alta prioridade

~~### EBITDA via demonstração de fluxo de caixa~~  
~~### Capex via DFC~~  
~~### Demonstrativos individuais (tipo=I)~~  
**✅ Concluído** (commit `20c60a2`): `ingest_financials.py` agora coleta DRE+Balanço+DFC em passe
único (`tables[1:]`), deriva EBITDA = EBIT + D&A, capex = abs(PP&E), e itera tipo C+I.
Migration `012_update_views.sql` cria `vw_dfc_cl` e reconstrói `vw_dre_cl` com `da`/`ebitda`.

---

## Média prioridade

~~### Busca cross-empresa (buscar_texto sem RUT)~~
~~### Série histórica de financeiros via `vw_dre_cl`~~
~~### Categorias automáticas para Art. 20~~
**✅ Concluído** (commit `4132c5f`): `buscar_texto` aceita `rut=""` (cross-empresa com ticker nos resultados);
`buscar_serie_financeira` exposta como ferramenta MCP (campos cmf_financials + rótulos IFRS de cmf_demonstrativos);
`classify_art20.py` + migration 013 + auto-classificação no ingest; `buscar_transacoes` com filtro `categoria`.

### Webhook / alerta de novos Hechos
- **Por quê:** o ingest roda via launchd às 09:00, mas não notifica sobre novos documentos relevantes.
- **Implementação:** após ingest, comparar com última execução e enviar push notification via
  macOS `osascript` ou webhook para Slack se novos documentos forem inseridos para empresas
  marcadas como "MONITORADA" na watchlist.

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

~~| `buscar_sancoes` usa try/except amplo p/ `company_aliases` | `cmf_mcp.py:194` | Refatorar para checar existência da tabela antes do UNION |~~  
~~| `_LABEL_MAP` em `ingest_financials.py` cobre ~12 rótulos | `ingest_financials.py:41` | Expandir com variantes observadas em empresas de energia/mineração |~~  
~~| Sem rate limiting global no ingest | todos os ingest scripts | Adicionar back-pressure quando CMF retorna 429 |~~  
~~| `watchlist_cl.csv` sem coluna `country` | `watchlist_cl.csv` | Preparação para eventual expansão para Argentina/Colombia |~~  
**✅ Todos os débitos técnicos resolvidos** (commit pendente): DT1 — `_table_exists()` em `cmf_mcp.py`;
DT2 — `_LABEL_MAP` expandido de ~12 para ~40 entradas (energia/mineração/IFRS 16);
DT3 — `http_get`/`http_post` com retry exponencial em `utils.py`, aplicados nos 5 ingest scripts;
DT4 — coluna `country` em `companies_cl` (migration 014), `watchlist_cl.csv`, `load_watchlist()`, `seed_companies.py` e `seed_company.py`.
