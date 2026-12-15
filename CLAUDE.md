# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# CMF Research Database

Base de dados de documentos e eventos de empresas abertas chilenas (CMF/Bolsa de Santiago).
Projeto irmão do cvm-research (Brasil). Backend: **SQLite local** (`./data/cmf_research.db`), sem limite de storage.

## Quickstart (setup em máquina nova — ~10 min)

```bash
# Setup completo (instala deps, cria banco, seeds, launchd, MCP config)
./setup.sh
```

Ou passo a passo:
```bash
# 1. Instalar dependências
pip install -r requirements.txt

# 2. Criar tabelas no banco SQLite
python scripts/run_migrations.py

# 3. Popular watchlist no banco
python scripts/seed_companies.py

# 4. (Opcional) Migrar dados existentes do Neon
#    Requer NEON_DATABASE_URL no .env
python scripts/migrate_neon_to_sqlite.py

# 5. Ingest inicial (~2-3h, rode em background)
python scripts/ingest/ingest_hechos.py &       # 15 anos de Hechos
python scripts/ingest/ingest_art20.py &        # Art. 20 Insider Trading
python scripts/ingest/ingest_sanciones.py &    # Sanções CMF
python scripts/ingest/ingest_actas.py          # Actas de Juntas
python scripts/ingest/ingest_financials.py     # Dados financeiros IFRS
```

Após o setup, a sincronização roda automaticamente via **launchd** (macOS) com orquestrador unificado:
- Job: `com.cmf-research.weekly-update` (sexta-feira às 17:00 e a cada 4 h com `--se-vencido`)
- Lembrete: `com.cmf-research.vpn-reminder` (sexta-feira às 14:00, Telegram para ligar a VPN do Chile)
- Roda ordenadamente as 9 seções regulatórias, detecção do Art. 12, extração e checkpoint WAL

## Comandos comuns

```bash
# Verificar acessibilidade do portal CMF antes de rodar ingests
python scripts/preflight/check_cmf_portal.py

# Orquestrador semanal unificado (todas as 9 seções + Art. 12 + extração)
bash scripts/update_weekly.sh
bash scripts/update_weekly.sh --verificar   # apenas verifica se está em dia

# Carga pesada histórica (10 anos XBRL consolidado + Memorias + MD&A + Docs + RAG)
bash scripts/run_heavy_extraction.sh &         # roda em background com caffeinate
bash scripts/run_heavy_extraction.sh --status  # monitora progresso e contagens
bash scripts/run_heavy_extraction.sh --stop    # encerra execução

# Gerenciar agendamento semanal launchd (macOS)
bash scripts/install_weekly_launchd.sh              # instala/atualiza
bash scripts/install_weekly_launchd.sh --status     # estado atual e último log
bash scripts/install_weekly_launchd.sh --run-now    # dispara execução imediata
bash scripts/install_weekly_launchd.sh --uninstall  # remove

# Rodar ingests específicos manualmente
python scripts/ingest/ingest_hechos.py
python scripts/ingest/ingest_sanciones.py
python scripts/ingest/ingest_actas.py
python scripts/ingest/ingest_art20.py
python scripts/ingest/ingest_financials.py --ano 2024 --apenas-consolidado
python scripts/ingest/ingest_constitucion.py
python scripts/ingest/ingest_directores.py
python scripts/ingest/ingest_filiales.py
python scripts/ingest/ingest_accionistas.py
python scripts/analysis/detect_art12.py
python scripts/ingest/ingest_bonos.py
python scripts/ingest/ingest_ratings.py

# Extrair texto de PDFs pendentes para uma empresa
python scripts/ingest/extract_docs.py --rut 89.862.200-2
python scripts/ingest/extract_docs.py --rut 89.862.200-2 --desde 2026-01-01 --limit 20
python scripts/ingest/extract_docs.py --rut 89.862.200-2 --dry-run   # prévia sem salvar
python scripts/ingest/extract_docs.py --retry-failed                  # re-tenta extrações que falharam
python scripts/ingest/extract_docs.py --refresh-links                 # re-consulta links s567 frescos on-the-fly
python scripts/ingest/recover_failed_ocr.py --limit 50               # recupera PDFs escaneados via OCR (spa)
python scripts/ingest/recover_failed_ocr.py --all --workers 4            # processa todo o acervo histórico pendente via OCR

# Extrair valores de multa em UF dos PDFs de sanções
python scripts/ingest/extract_sanciones_monto.py                         # processa todas sem monto_uf
python scripts/ingest/extract_sanciones_monto.py --limit 50 --workers 4  # processa até 50 em paralelo
python scripts/ingest/extract_sanciones_monto.py --dry-run               # mostra sem salvar

# Resetar extrações para re-tentar
python scripts/reset_failed_extractions.py    # marca extracao_falhou como 0
python scripts/reset_empty_extractions.py     # limpa texto_extraido vazio para re-tentar

# Classificação temática de hechos
python scripts/classify_hechos.py             # classifica todos os docs sem categoria
python scripts/classify_hechos.py --dry-run   # prévia da distribuição sem salvar

# Migrar Neon → SQLite (preserva texto_extraido)
python scripts/migrate_neon_to_sqlite.py --dry-run  # prévia
python scripts/migrate_neon_to_sqlite.py            # executa
```

## MCP Server (consulta conversacional via Claude Code)

```bash
pip install -r scripts/mcp/requirements.txt
```

O `setup.sh` configura automaticamente o MCP no `~/.claude.json`.
Para configurar manualmente, adicione ao `~/.claude.json`:
```json
{
  "mcpServers": {
    "cmf-research": {
      "command": "/Users/lucasbarreto/Documents/cmf-research/.venv/bin/python3",
      "args": ["/Users/lucasbarreto/Documents/cmf-research/scripts/mcp/cmf_mcp.py"],
      "env": {
        "SQLITE_PATH": "/Users/lucasbarreto/Documents/cmf-research/data/cmf_research.db"
      }
    }
  }
}
```

Ferramentas disponíveis (21 ferramentas):
- **RAG & Docs:** `buscar_trecho_analitico` (BM25 FTS5 com citação de página), `buscar_documentos`, `ler_documento`, `buscar_texto`.
- **Governança & Cadastro:** `mapear_grupo_economico` (controle societário, pirâmide acionária e conselheiros cruzados), `buscar_constitucion`, `buscar_directores`, `buscar_accionistas`, `buscar_filiais`, `buscar_actas`.
- **Dívida & Crédito:** `buscar_titulos_divida` (emissões de bonos, séries, prazos, prospectos), `buscar_rating_credito` (classificações de risco das agências Fitch, Feller, ICR, Humphreys).
- **Finanças & Eventos:** `buscar_financeiros`, `buscar_serie_financeira`, `buscar_transacoes` (Art. 20), `buscar_movimentacoes_acionarias`, `buscar_transacoes_art12`, `buscar_sancoes`.
- **Inspeção:** `listar_empresas`, `list_tables`, `describe_table`, `query`.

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
- Ingesta Hechos Esenciales dos últimos 15 anos
- Ingesta Acta Ordinária + Extraordinária (pestania=78/79)
- (com `--extract-ata`) Baixa o PDF e salva texto em `texto_extraido`

### 4. O agendamento semanal inclui a empresa automaticamente no próximo ciclo.

---

## Arquitetura

```
CMF Portal (Chile)
  ├── 1. Hechos Esenciales (15 anos) ──→ ingest_hechos.py ────────┐
  ├── 2. Constitución Legal ───────────→ ingest_constitucion.py ──┤
  ├── 3. Análisis Razonado (MD&A) ─────→ ingest_analisis_... ─────┤
  ├── 4. Estados Financeiros IFRS ─────→ ingest_financials.py ────┤
  ├── 5. Acionistas (12 maiores / trim)→ ingest_accionistas.py ───┤
  ├── 6. Filiais e EEFF ───────────────→ ingest_filiales.py ──────┤ data/cmf_research.db
  ├── 7. Diretores e Executivos ───────→ ingest_directores.py ────┤ (SQLite WAL mode)
  ├── 8. Memorias Anuais ──────────────→ ingest_memorias.py ──────┤ 137k+ chunks FTS5
  ├── 9. Actas de Juntas ──────────────→ ingest_actas.py ─────────┤
  ├── Art. 20 Insider Trading ─────────→ ingest_art20.py ─────────┤
  ├── Sanciones CMF ───────────────────→ ingest_sanciones.py ─────┤
  ├── Bonos Corporativos & Dívida ─────→ ingest_bonos.py ─────────┤
  ├── Ratings & Classificação de Risco → ingest_ratings.py ───────┤
  └── Art. 12 Limiar 10% / Bloco 5% ───→ detect_art12.py ─────────┘
                                                │
                                                ▼
                                        cmf_mcp.py (stdio)
                                                │
                         ┌──────────────────────┼──────────────────────┐
                         ▼                      ▼                      ▼
                   Claude Code           Claude Desktop         Antigravity IDE
                 (~/.claude.json)     (claude_desktop_config)   (mcp_config.json)

Automação local unificada (macOS launchd):
  Sexta-feira 14:00 → Telegram pedindo a VPN do Chile
  Sexta-feira 17:00 (e a cada 4 h com --se-vencido) → bash scripts/update_weekly.sh
  Status do agendamento: bash scripts/install_weekly_launchd.sh --status
```

**Decisões de design importantes:**
- **IDs determinísticos:** `MD5(rut || fecha || tipo || desc[:200])[:16]` — re-runs são idempotentes.
- **Ingest incremental:** `cmf_ingest_state` tem `ultima_data` (hechos) e `ultima_data_art20` por empresa; primeira execução busca 15 anos, execuções seguintes buscam a partir dessa data com overlap de 10 dias.
- **SQLite WAL mode:** `PRAGMA journal_mode=WAL` + `busy_timeout=30000` em cada conexão. Orquestrador semanal unificado com lock atômico por PID e execução sequencial dos scrapers para eliminar concorrência entre escritores.
- **Match de sanções:** A tabela HTML não tem RUT; o match com a watchlist é feito por substring do nome da empresa após remover sufixos corporativos (S.A., LTDA, etc.).
- **Art. 20 — dados já estruturados:** diferente de `cmf_docs` (que tem link para PDF), `cmf_art20` armazena todos os campos diretamente da tabela HTML — sem etapa adicional de extração. O campo `observaciones` pode ser truncado pelo próprio portal CMF (~251 chars).
- **Dados financeiros (cmf_financials):** Arquitetura XBRL-first com cálculo de EBITDA ajustado via D&A (IAS 7.20). Extrai receita, EBITDA, lucro líquido, total ativos, caixa, dívida líquida e capex.
- **Tokens temporários da CMF (`s567`):** Os links gerados pelo SGD da CMF expiram com o tempo. Ingestores como `ingest_memorias.py` e `extract_sanciones_monto.py` buscam links frescos em tempo real antes do download.

---

## Como identificar uma empresa

Sempre use RUT como chave. Formato: `93.007.000-9` (com pontos e dígito verificador).

```sql
-- Por ticker
SELECT rut, nome_cmf FROM companies_cl WHERE ticker = 'SQM-B';

-- Por nome parcial (SQLite: LIKE é case-insensitive para ASCII)
SELECT rut, ticker, nome_cmf FROM companies_cl WHERE lower(nome_cmf) LIKE '%falabella%';
```

## Tabelas e campos principais

### `companies_cl` — watchlist de empresas cobertas
`rut (PK), ticker, nome_cmf, setor, status`

`status = 'PENDENTE'` → empresa não encontrada no portal CMF; ignorada nos ingests.

### `cmf_docs` — Hechos Esenciales e outros eventos
`id (PK), rut_empresa, ticker, fecha, tipo, descripcion, link_download,`
`texto_extraido (NULL = não extraído), extracao_falhou, categoria`

**Tipos relevantes:**
- `'Hecho Esencial'` — eventos materiais (equivalente ao Fato Relevante CVM)
- `'Información de Interés'` — comunicados gerais
- `'Acta Junta Ordinaria'` / `'Acta Junta Extraordinaria'` — atas de assembleia

**Categorias temáticas (`categoria`)** — classificadas automaticamente por `scripts/ingest/classify_hecho.py`:
- `dividendo` — reparto de utilidades, política de dividendos
- `junta` — junta ordinária ou extraordinária de acionistas
- `directorio` — mudanças na administração, representante legal
- `m_a` — fusões, divisões, aquisição/alienação de pacotes acionários
- `capital` — colocação de valores em mercado (emissões)
- `accionario` — mudanças na propriedade, toma de controle, partes relacionadas
- `credito` — suscripção de créditos, renovação de contratos
- `outro` — "Otros" e demais categorias do portal CMF

### `cmf_ingest_state` — controle de ingest por empresa
`rut_empresa (PK), ultima_data`

### `cmf_sanciones` — sanções regulatórias da CMF
`id (PK), entidade_sancionada, rut_sancionado, rut_empresa_watchlist,`
`es_watchlist, fecha_sancion, tipo_sancion, monto_clp, descripcion, link_download`

### `cmf_financials` — dados financeiros IFRS por empresa/período
`id (PK), rut_empresa, ticker, periodo ('YYYY-QN'), tipo ('consolidado'/'individual'),`
`moeda, receita, ebitda, lucro_liq, total_ativo, divida_liq, caixa, capex`

Fonte: CMF pestania=3 (POST). Valores em milhares na moeda reportada (USD ou CLP).

### `cmf_art20` — transações Art. 20 (insider trading)
`id (PK), rut_empresa, ticker, tipo_persona, es_extranjero, rut_sujeto, nome_sujeto,`
`relacion, relacion_outro, fecha_transacao, fecha_comunicacao, tipo_transacao,`
`tipo_transacao_outro, tipo_valor, nemotecnico, serie, num_acciones, precio_unitario,`
`monto_transacao, en_bolsa, observaciones, modifica_info`

**Campos chave:**
- `tipo_transacao`: `'E'` = Enajenación (venda), `'A'` = Adquisición (compra); outros códigos existem (ex: `'SVPE'`)
- `relacion`: código da relação do insider — `D`=Director, `G`=Gerente, `AM`=Accionista Mayoritario, `C`=Cónyuge, `EDI`=Entidad de Interés
- `monto_transacao`: pode ser `1` (sentinel) quando o portal não permite informar preço — verificar `observaciones`
- `observaciones`: truncado a ~251 chars pelo portal CMF

---

## Queries de pesquisa padrão

### Hechos Esenciales recentes de uma empresa
```sql
SELECT fecha, tipo, descripcion,
       texto_extraido IS NOT NULL AS tem_conteudo,
       link_download
FROM cmf_docs
WHERE rut_empresa = '<RUT>'
  AND fecha >= date('now', '-1 year')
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

### Transações Art. 20 de uma empresa (insider trading)
```sql
SELECT fecha_transacao, tipo_transacao, nome_sujeto, relacion,
       nemotecnico, num_acciones, monto_transacao, en_bolsa, observaciones
FROM cmf_art20
WHERE rut_empresa = '<RUT>'
ORDER BY fecha_transacao DESC
LIMIT 30;
```

### Cruzar Art. 20 com Hechos Esenciales (triangulação)
```sql
SELECT a.fecha_transacao, a.tipo_transacao, a.nome_sujeto, a.num_acciones,
       h.fecha AS fecha_hecho, h.descripcion AS hecho
FROM cmf_art20 a
JOIN cmf_docs h ON h.rut_empresa = a.rut_empresa
  AND h.fecha BETWEEN a.fecha_transacao - 7 AND a.fecha_transacao + 7
  AND h.tipo = 'Hecho Esencial'
WHERE a.rut_empresa = '<RUT>'
ORDER BY a.fecha_transacao DESC;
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
**Cobertura verificada:** 91/91 empresas têm atas registradas na base.

### Transacciones Art.20 — insider trading

```
GET https://www.cmfchile.cl/institucional/inc/tra/art_20.php
    ?soc=<RUT_sem_DV>&desde=&hasta=&dias=365
```
Retorna tabela HTML com 22 colunas. Primeiras 3 linhas: nome da empresa, RUT, cabeçalhos.
Dados a partir da linha 4. RUT e DV do sujeto vêm em colunas separadas — juntar como `RUT-DV`.
Tipo Transação: `E`=Enajenación (venda), `A`=Adquisición (compra); outros códigos existem.
Script: `scripts/ingest/ingest_art20.py` | Automação: launchd unificado `com.cmf-research.weekly-update`

### Sanções (HTML estático)

```
GET https://www.cmfchile.cl/institucional/sanciones/sanciones_mercados_entidad.php
```
1459 linhas, colunas: `Nº | FECHA | MATERIA | ARQUIVO`. Sem RUT na tabela.
Match com watchlist via busca de nome no campo MATERIA.

## Conexão Neon

```
NEON_DATABASE_URL=postgresql://user:pass@ep-xxx.neon.tech/neondb?sslmode=require
```

Configurar em: `.env` (local) e `Settings → Secrets` no GitHub Actions.

## Notificações via Telegram

Ao finalizar `update_weekly.sh` (sucesso ou falha), o script chama `scripts/notify_telegram.py`.
Configuração via `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` no `.env` ou em `~/.telegram_notifier.env`.
Teste: `python scripts/notify_telegram.py --test`

## Monitorar uso do banco
```bash
# Tamanho do arquivo (mais simples)
du -sh data/cmf_research.db

# Contagem de linhas por tabela (via SQLite)
python3 -c "
import sqlite3
con = sqlite3.connect('data/cmf_research.db')
for (t,) in con.execute(\"SELECT name FROM sqlite_master WHERE type='table'\").fetchall():
    n = con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
    print(f'{t}: {n:,}')
"
```
