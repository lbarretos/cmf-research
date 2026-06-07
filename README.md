# CMF Research Database

Pipeline local para coleta e armazenamento de eventos regulatórios de empresas abertas chilenas (CMF / Bolsa de Santiago). Acompanha **Hechos Esenciales**, **Sanciones**, **Art. 20 insider trading**, **Actas de Juntas** e **dados financeiros IFRS** para uma watchlist de 91 empresas.

Projeto irmão de [cvm-research](https://github.com/lbarretos/cvm-research) (Brasil/CVM).

> **Backend:** SQLite local (`data/cmf_research.db`) — sem cloud, sem custos, sem limite de storage.

## O que coleta

| Fonte | Frequência | O que armazena |
|---|---|---|
| CMF — Hechos Esenciales | Seg–sex 09:00 | Data, tipo, descrição, link PDF (15 anos de histórico) |
| CMF — Art. 20 insider | Seg–sex 09:05 | Comprador/vendedor, relação, ações, valor |
| CMF — Sanciones | Segunda 09:10 | Data, entidade, tipo, valor (CLP + UF) |
| CMF — Actas de Juntas | Dia 1 de cada mês | Ata ordinária e extraordinária mais recentes |
| CMF — Dados financeiros | Trimestral | Balanço IFRS: receita, lucro, ativos, caixa, dívida |
| Extração de PDFs | Sob demanda | Texto completo dos arquivos PDF |

---

## Guia de inicialização (nova máquina)

### Opção A — setup em um comando (~10 min)

```bash
git clone https://github.com/lbarretos/cmf-research.git
cd cmf-research
./setup.sh
```

O `setup.sh` faz tudo: instala deps, cria banco SQLite, executa migrations, popula a watchlist, instala os launchd jobs e configura o MCP no Claude Code.

### Opção B — passo a passo

```bash
# 1. Clonar e entrar no projeto
git clone https://github.com/lbarretos/cmf-research.git
cd cmf-research

# 2. Instalar dependências Python
pip install -r requirements.txt
# Para rodar os testes localmente (fpdf2, pytest):
pip install -r requirements-dev.txt

# 3. Criar o banco SQLite e as tabelas
python scripts/run_migrations.py
# → cria data/cmf_research.db com todas as 7 tabelas

# 4. Popular a watchlist (91 empresas)
python scripts/seed_companies.py

# 5. (Opcional) Configurar caminho do banco no .env
cp .env.example .env
# Por padrão usa ./data/cmf_research.db — edite só se quiser outro caminho
```

---

## Baixar o primeiro conjunto de dados

Rode os ingests em background. O conjunto completo leva ~2–3h.

```bash
# 15 anos de Hechos Esenciales para todas as 91 empresas (~2h)
python scripts/ingest/ingest_hechos.py &

# Art. 20 insider trading (~30 min)
python scripts/ingest/ingest_art20.py &

# Sanciones CMF (~5 min)
python scripts/ingest/ingest_sanciones.py &

# Actas de Juntas (~15 min)
python scripts/ingest/ingest_actas.py &

# Dados financeiros IFRS — últimos 10 anos por empresa (~1h)
python scripts/ingest/ingest_financials.py &

# Aguardar todos terminarem
wait && echo "Ingest completo"
```

Se você já tem dados em outro banco (Neon PostgreSQL), pode migrar preservando os PDFs extraídos:
```bash
# Adicionar NEON_DATABASE_URL ao .env, depois:
python scripts/migrate_neon_to_sqlite.py --dry-run   # prévia
python scripts/migrate_neon_to_sqlite.py              # executa
```

---

## Ativar sincronização automática local

A sincronização usa **launchd** (macOS) — sem GitHub Actions, sem internet além do portal CMF.

```bash
# Instalar todos os jobs (5 jobs)
python scripts/setup_launchd.py

# Verificar estado
python scripts/setup_launchd.py --status

# Remover (se quiser desativar)
python scripts/setup_launchd.py --uninstall
```

**Agendamento configurado:**

| Job | Quando | Script |
|---|---|---|
| ingest-hechos | Seg–sex 09:00 | `ingest_hechos.py` |
| ingest-art20 | Seg–sex 09:05 | `ingest_art20.py` |
| ingest-sanciones | Segunda 09:10 | `ingest_sanciones.py` |
| ingest-actas | Dia 1 de cada mês 09:15 | `ingest_actas.py` |
| ingest-financials | Trimestral 10:00 | `ingest_financials.py` |

Os jobs só rodam se o Mac estiver ligado no horário. Os logs ficam em `logs/`.

---

## MCP para Claude Code

Após o `./setup.sh`, o MCP já está configurado no `~/.claude.json`. Reinicie o Claude Code para ativar.

Em uma máquina nova com Claude Code instalado, você também pode rodar o comando `/install` diretamente no chat — ele guia todo o setup automaticamente.

Para configurar manualmente:
```bash
jq '.mcpServers["cmf-research"] = {
  "command": "/usr/local/bin/python3",
  "args": ["/caminho/cmf-research/scripts/mcp/cmf_mcp.py"],
  "env": {"SQLITE_PATH": "/caminho/cmf-research/data/cmf_research.db"}
}' ~/.claude.json > /tmp/tmp.json && mv /tmp/tmp.json ~/.claude.json
```

**Ferramentas disponíveis no MCP:**

| Ferramenta | O que faz |
|---|---|
| `listar_empresas` | Lista as empresas da watchlist |
| `buscar_documentos` | Busca Hechos Esenciales por RUT, tipo ou categoria temática |
| `ler_documento` | Lê o texto extraído de um PDF pelo ID |
| `buscar_texto` | Busca full-text em PDFs extraídos (FTS5 ou LIKE) |
| `buscar_sancoes` | Sanções regulatórias por empresa ou geral |
| `buscar_transacoes` | Art. 20 insider trading por empresa |
| `buscar_movimentacoes_acionarias` | Combina Art. 20 + Hechos accionários |
| `buscar_financeiros` | Dados IFRS por empresa e período (receita, EBITDA, capex…) |
| `list_tables` | Lista tabelas do banco com contagem de linhas |
| `describe_table` | Descreve colunas e índices de uma tabela |
| `query` | Executa SELECT arbitrário (somente leitura) |

---

## Estrutura do projeto

```
data/                    # Banco SQLite local (no .gitignore — não vai pro GitHub)
  cmf_research.db
logs/                    # Logs dos launchd jobs (no .gitignore)
migrations/
  sqlite/                # 12 migrations SQLite (idempotentes)
scripts/
  ingest/
    ingest_hechos.py          # Hechos Esenciales (15 anos)
    ingest_art20.py           # Art. 20 insider trading
    ingest_sanciones.py       # Sanciones CMF
    ingest_actas.py           # Actas de Juntas
    ingest_financials.py      # Dados financeiros IFRS (DRE+Balanço+DFC)
    extract_docs.py           # Extração de texto de PDFs
    extract_sanciones_monto.py # Valores de multa em UF
    seed_company.py           # Bootstrap de uma nova empresa
    classify_hechos.py        # Classificação temática automática
    utils.py                  # Conexão SQLite, watchlist, upsert
  launchd/               # Templates de plist para macOS
  mcp/
    cmf_mcp.py           # MCP server (11 ferramentas)
  preflight/
    check_cmf_portal.py  # Verifica acesso ao portal CMF
  migrate_neon_to_sqlite.py  # Migração Neon → SQLite
  setup_launchd.py       # Instala/remove launchd jobs
  run_migrations.py
  seed_companies.py
.claude/
  commands/
    install.md           # /install — setup guiado via Claude Code
setup.sh                 # Setup completo em um comando (~10 min)
watchlist_cl.csv         # 88+ empresas (RUT, ticker, setor)
.env.example             # Template de configuração
CLAUDE.md                # Referência técnica (schema, queries, endpoints CMF)
TODOS.md                 # Backlog de melhorias
tests/
  test_mcp_tools.py      # 39 testes das 11 ferramentas MCP
```

## Schema do banco

**Tabelas:**

```
companies_cl        — watchlist (rut PK, ticker, nome_cmf, setor, status)
company_aliases     — nomes alternativos para matching de sanções
cmf_docs            — documentos (id, rut_empresa, fecha, tipo, descripcion,
                                  link_download, texto_extraido, extracao_falhou,
                                  categoria)  ← tema: dividendo|junta|m_a|...
cmf_ingest_state    — data do último ingest por empresa (runs incrementais)
cmf_sanciones       — sanções (entidade, fecha, tipo, monto_clp, monto_uf,
                                rut_empresa_watchlist, es_watchlist)
cmf_art20           — transações insider (comprador/vendedor, relação, ações, valor)
cmf_financials      — dados IFRS agregados (periodo, receita, ebitda, lucro_liq,
                                             total_ativo, divida_liq, caixa, capex)
cmf_demonstrativos  — todos os rótulos IFRS linha a linha (DRE + Balanço + DFC)
```

**Views de pivô (leitura analítica):**

```
vw_dre_cl      — DRE por empresa/período: receita, ebit, da, ebitda, lucro_liq
vw_balanco_cl  — Balanço: caixa, ativo_circ, total_ativo, divida_cp/lp, patrimônio
vw_dfc_cl      — DFC: fcf_operacional, capex, fcf_livre, da
```

## Adicionar uma empresa

```bash
python scripts/ingest/seed_company.py \
  --ticker SAAM \
  --rut 76.196.718-5 \
  --nome "SOCIEDAD MATRIZ SAAM S.A." \
  --setor "Portuario/Logistica"
```

## License

MIT
