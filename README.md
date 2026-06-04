# CMF Research Database

Automated pipeline for collecting and storing regulatory filings from Chilean public companies (CMF / Bolsa de Santiago). Tracks **Hechos Esenciales** (material events) and **Sanciones** (regulatory sanctions) for a watchlist of 92 companies.

Sister project of [cvm-research](https://github.com/lbarretos/cvm-research) (Brazil/CVM).

## What it does

| Data source | Frequency | What gets stored |
|---|---|---|
| CMF portal — Hechos Esenciales | Daily (weekdays) | Date, type, description, PDF link |
| CMF portal — Sanciones | Weekly (Mondays) | Date, entity, sanction type, amount (CLP) |
| CMF portal — Art. 20 insider transactions | Daily (weekdays) | Buyer/seller, relation, shares, amount |
| CMF portal — Actas de Juntas | Monthly (1st) | Most recent ordinary and extraordinary meeting minutes |
| PDF text extraction | On-demand / bulk | Full text from PDF filings |

All data lands in a **Neon PostgreSQL** database (free tier, 10 GB).

## Prerequisites

- Python 3.12+
- A [Neon](https://neon.tech) account with a free database
- `pip install -r requirements.txt`

## Setup

```bash
# 1. Clone and configure credentials
git clone https://github.com/lbarretos/cmf-research.git
cd cmf-research
cp .env.example .env
# Edit .env and fill in your NEON_DATABASE_URL

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create tables
python scripts/run_migrations.py

# 4. Seed company watchlist (92 companies)
python scripts/seed_companies.py

# 5. Initial ingest — Hechos Esenciales (up to 10 years of history)
python scripts/ingest/ingest_hechos.py

# 6. Initial ingest — Sanciones
python scripts/ingest/ingest_sanciones.py
```

## Automation (GitHub Actions)

Add your `NEON_DATABASE_URL` as a repository secret (`Settings → Secrets → Actions`) and the scheduled workflows will run automatically:

| Workflow | Schedule | What it runs |
|---|---|---|
| `ingest-daily.yml` | Weekdays 08:30 CLT | `ingest_hechos.py` |
| `ingest-art20.yml` | Weekdays 09:00 CLT | `ingest_art20.py` (Art. 20 insider transactions) |
| `ingest-weekly.yml` | Mondays 09:00 CLT | `ingest_sanciones.py` |
| `ingest-actas.yml` | 1st of each month | `ingest_actas.py` (meeting minutes) |
| `setup.yml` | Manual only | Migrations + seed (run once on setup) |

Two additional workflows can be triggered manually:
- `extract-test.yml` — extract PDF text for a specific company and date range
- `extract-bulk.yml` — bulk PDF extraction across the full watchlist

## Project structure

```
migrations/          # SQL schema (run in order via run_migrations.py)
scripts/
  ingest/
    ingest_hechos.py        # Scraper for Hechos Esenciales
    ingest_sanciones.py     # Scraper for CMF sanctions
    ingest_art20.py         # Scraper for Art. 20 insider transactions
    ingest_actas.py             # Scraper for meeting minutes (Actas de Juntas)
    extract_docs.py             # PDF text extraction (on-demand or --retry-failed)
    extract_sanciones_monto.py  # Extract sanction fine amounts (UF) from PDFs
    seed_company.py             # Bootstrap a single new company (ingest + optional extract)
    utils.py                # DB connection, watchlist loader, upsert helper
  mcp/
    cmf_mcp.py              # MCP server for querying the database via Claude
  preflight/
    check_cmf_portal.py     # Sanity-check CMF portal endpoints
  reset_empty_extractions.py   # Reset docs with empty extracted text so they retry
  reset_failed_extractions.py  # Reset docs where extraction failed so they retry
  run_migrations.py
  seed_companies.py
watchlist_cl.csv     # 92 Chilean companies (RUT, ticker, sector)
.env.example         # Connection string template
CLAUDE.md            # Technical reference (schema, queries, endpoints)
```

## Database schema

```
companies_cl      — watchlist (rut PK, ticker, nome_cmf, setor, status)
company_aliases   — alternate names for sanctions matching (holding + subsidiaries)
cmf_docs          — filings (id, rut_empresa, fecha, tipo, descripcion,
                             link_download, texto_extraido, extracao_falhou)
cmf_ingest_state  — last ingested date per company (for incremental runs)
cmf_sanciones     — sanctions (entidade, fecha, tipo, monto_clp,
                               rut_empresa_watchlist, es_watchlist)
cmf_art20         — Art. 20 insider transactions (buyer/seller, relation, shares,
                                                   amount, security type)
```

## MCP server (optional)

If you use [Claude Code](https://claude.ai/code), you can query the database conversationally via the included MCP server:

```bash
pip install -r scripts/mcp/requirements.txt
# Add to your Claude Code MCP config:
# command: python scripts/mcp/cmf_mcp.py
```

Available tools: `listar_empresas`, `buscar_documentos`, `ler_documento`, `buscar_texto`, `buscar_sancoes`, `buscar_transacoes`, `buscar_movimentacoes_acionarias`.

## Watchlist

The 92 companies span: mining, retail, energy, banking, fisheries, construction, telecoms, real estate, and more. See `watchlist_cl.csv` for the full list. Companies without a CMF portal RUT (e.g. Banco de Chile, Banco Santander) are marked `PENDENTE` and skipped during ingest.

## Extending

To add a company, use `seed_company.py` for a fully-automated bootstrap:

```bash
python scripts/ingest/seed_company.py \
  --ticker SAAM \
  --rut 76.196.718-5 \
  --nome "SOCIEDAD MATRIZ SAAM S.A." \
  --setor "Portuario/Logistica"
```

This upserts the company, ingests 10 years of Hechos Esenciales, and ingests the latest meeting minutes. See `CLAUDE.md` for the full add-company workflow. Alternatively, edit `watchlist_cl.csv` directly and re-run `seed_companies.py`; the next scheduled ingest picks up the new company automatically.

## License

MIT
