# CMF Research Database

Base de dados de documentos e eventos de empresas abertas chilenas (CMF/Bolsa de Santiago).
Projeto irmão do cvm-research (Brasil). Backend: Neon PostgreSQL (10 GB free).

## Como identificar uma empresa

Sempre use RUT como chave. Formato: `93.007.000-9` (com pontos e dígito verificador).

```sql
-- Por ticker
SELECT rut, nome_cmf FROM companies_cl WHERE ticker = 'SQM-B';

-- Por nome parcial
SELECT rut, ticker, nome_cmf FROM companies_cl WHERE nome_cmf ILIKE '%falabella%';
```

## Tabelas e campos principais

### `companies_cl` — watchlist de empresas cobertas
`rut (PK), ticker, nome_cmf, setor, status`

### `cmf_docs` — Hechos Esenciales e outros eventos
`id (PK), rut_empresa, ticker, fecha, tipo, descripcion, link_download,`
`texto_extraido (NULL = não extraído), extracao_falhou`

**Tipos relevantes:**
- `'Hecho Esencial'` — eventos materiais (equivalente ao Fato Relevante CVM)
- `'Información de Interés'` — comunicados gerais

### `cmf_ingest_state` — controle de ingest por empresa
`rut_empresa (PK), ultima_data`

### `cmf_sanciones` — sanções regulatórias da CMF
`id (PK), entidade_sancionada, rut_sancionado, rut_empresa_watchlist,`
`es_watchlist, fecha_sancion, tipo_sancion, monto_clp, descripcion`

---

## Queries de pesquisa padrão

### Hechos Esenciales recentes de uma empresa
```sql
SELECT fecha, tipo, descripcion,
       texto_extraido IS NOT NULL AS tem_conteudo,
       link_download
FROM cmf_docs
WHERE rut_empresa = '<RUT>'
  AND fecha >= CURRENT_DATE - INTERVAL '1 year'
ORDER BY fecha DESC;
```

### Todos os documentos recentes
```sql
SELECT fecha, tipo, descripcion,
       texto_extraido IS NOT NULL AS tem_conteudo
FROM cmf_docs
WHERE rut_empresa = '<RUT>'
ORDER BY fecha DESC
LIMIT 30;
```

### Sanções por empresa da watchlist
```sql
SELECT fecha_sancion, tipo_sancion, monto_clp, descripcion
FROM cmf_sanciones
WHERE rut_empresa_watchlist = '<RUT>'
ORDER BY fecha_sancion DESC;
```

### Todas as sanções CMF (incluindo não-watchlist)
```sql
SELECT fecha_sancion, entidade_sancionada, tipo_sancion, monto_clp
FROM cmf_sanciones
ORDER BY fecha_sancion DESC
LIMIT 50;
```

---

## Status do pre-flight

- [ ] Verificar ToS da CMF Chile
- [ ] Verificar datos.cmfchile.cl (bulk download disponível?)
- [ ] Identificar endpoint AJAX de Hechos Esenciales
- [ ] Decidir: httpx ou playwright
- [ ] Implementar download_hechos_por_rut() em ingest_hechos.py
- [ ] Verificar estrutura HTML da tabela de sanções

Rode primeiro: `python scripts/preflight/check_cmf_portal.py`

## Conexão Neon

```
NEON_DATABASE_URL=postgresql://user:pass@ep-xxx.neon.tech/neondb?sslmode=require
```

Configurar em: `.env` (local) e `Settings → Secrets` no GitHub Actions.

## Monitorar uso do banco
```sql
SELECT pg_size_pretty(pg_database_size(current_database())) AS tamanho_db;
```
