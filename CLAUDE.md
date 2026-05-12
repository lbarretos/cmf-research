# CMF Research Database

Base de dados de documentos e eventos de empresas abertas chilenas (CMF/Bolsa de Santiago).
Projeto irmão do cvm-research (Brasil). Backend: Neon PostgreSQL (10 GB free).

## Quickstart (setup em máquina nova)

```bash
# 1. Configurar credenciais
cp .env.example .env
# Edite .env e preencha NEON_DATABASE_URL com a URL do banco Neon

# 2. Instalar dependências
pip install -r requirements.txt

# 3. Criar tabelas no banco
python scripts/run_migrations.py

# 4. Popular watchlist no banco
python scripts/seed_companies.py

# 5. Ingest inicial de Hechos Esenciales (~10 anos por empresa)
python scripts/ingest/ingest_hechos.py

# 6. Ingest de Sanções
python scripts/ingest/ingest_sanciones.py
```

Após o setup, os scripts rodam automaticamente via GitHub Actions
(diário para hechos, semanal para sanciones). Configure o Secret
`NEON_DATABASE_URL` em Settings → Secrets no repositório GitHub.

## Como adicionar uma nova empresa

### 1. Encontrar o RUT no CMF

```
GET https://www.cmfchile.cl/institucional/mercados/consulta_busqueda.php
    ?entidad_web=G&valor=<nome_ou_rut_sem_dv>
```
O resultado traz o link `entidad.php?rut=<RUT_sem_DV>...`. Calcule o dígito verificador
se necessário (ver `seed_company.py`).

### 2. Adicionar ao watchlist_cl.csv

```csv
TICKER,76.196.718-5,NOME OFICIAL CMF S.A.,Setor,ATIVO,
```
Insira em ordem alfabética por ticker.

### 3. Rodar o script de bootstrap

```bash
python scripts/ingest/seed_company.py \
  --ticker SAAM \
  --rut 76.196.718-5 \
  --nome "SOCIEDAD MATRIZ SAAM S.A." \
  --setor "Portuario/Logistica" \
  --extract-ata          # opcional: extrai texto do PDF da ata mais recente
```

O script:
- Upserta em `companies_cl`
- Ingesta Hechos Esenciales dos últimos 10 anos
- Ingesta Acta Ordinária + Extraordinária (pestania=78/79)
- (com `--extract-ata`) Baixa o PDF e salva texto em `texto_extraido`

Funciona tanto localmente via Neon HTTP API (Windows, porta 443)
quanto no GitHub Actions via psycopg2 (porta 5432).

### 4. Commitar e fazer push

Os workflows diário/mensal passam a incluir a empresa automaticamente
a partir do próximo ciclo.

---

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

## Endpoints confirmados

### Hechos Esenciales (pestania=25)

**Step 1 — Lookup da entidade:**
```
GET https://www.cmfchile.cl/institucional/mercados/consulta_busqueda.php
    ?entidad_web=G&valor=<RUT_sem_DV_e_sem_pontos>
```
Retorna link com params: `mercado`, `rut`, `tipoentidad=RVEMI`, `vig=VI`, `row=<ID>`, `control=svs`

**Step 2 — POST para buscar documentos:**
```
POST https://www.cmfchile.cl/institucional/mercados/entidad.php
     ?<params_do_step1>&pestania=25
Body: formulario=hechos_e&dias=365&rut=<RUT-DV>&dd=###&mm=###&aa=###&dd2=###&mm2=###&aa2=###
```
Retorna tabela HTML: `Fecha-Hora | Número Documento | Entidad | Materia`
Cada linha tem link: `/sitio/aplic/serdoc/ver_sgd.php?s567=...&secuencia=-1` → PDF direto

### Actas de Juntas (pestania=78/79)

**Retorna 1 link por empresa: a ata mais recente celebrada.**

```
GET https://www.cmfchile.cl/institucional/mercados/entidad.php
    ?<params_do_step1>&pestania=78&tipo_junta=O&tipo_documento=A
```
- `pestania=78 + tipo_junta=O` → Acta Junta Ordinaria
- `pestania=79 + tipo_junta=E` → Acta Junta Extraordinaria

Retorna link com texto "Acta Junta Ordinaria DD/MM/YYYY (la última celebrada)".
**Cobertura verificada (mai/2026):** todas as 88 empresas da watchlist têm Acta Junta
Ordinaria via pestania=78. Nenhuma inserção manual necessária.
78/88 têm Acta Extraordinaria via pestania=79; as 10 restantes nunca realizaram
junta extraordinária ou usam canal diferente:
ANDINA, ENAEX, CAP, FORUS, BESALCO, SONDA, ELECMETAL, INVERCAP, SOCOVESA, FEPASA.

Script: `scripts/ingest/ingest_actas.py` | Workflow: `ingest-actas.yml` (mensal, dia 1)

### Transacciones Art.20 — insider trading (pestania=50) — SEGUNDO SPRINT

```
GET https://www.cmfchile.cl/institucional/inc/tra/art_20.php
    ?soc=<RUT_sem_DV>&desde=&hasta=&dias=365
```
Retorna tabela com: Tipo Pessoa, RUT Sujeto, Nome/Razão Social, Relacion, Fecha Transação,
Tipo Transação (E=Enajenación/venda, A=Adquisición/compra), Tipo Valor, Nemotécnico (ticker),
N° Ações, Preço, Monto.

### Sanções (HTML estático)

```
GET https://www.cmfchile.cl/institucional/sanciones/sanciones_mercados_entidad.php
```
1459 linhas, colunas: `Nº | FECHA | MATERIA | ARCHIVO`. Sem RUT na tabela.
Match com watchlist via busca de nome no campo MATERIA.

## Conexão Neon

```
NEON_DATABASE_URL=postgresql://user:pass@ep-xxx.neon.tech/neondb?sslmode=require
```

Configurar em: `.env` (local) e `Settings → Secrets` no GitHub Actions.

## Monitorar uso do banco
```sql
SELECT pg_size_pretty(pg_database_size(current_database())) AS tamanho_db;
```
