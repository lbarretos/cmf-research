Configure the CMF Research Database from scratch on this machine. Follow every step below in order and report status after each one.

## Step 1 — Verify prerequisites

Run the following checks and report what you find:

```bash
python3 --version
pip --version
jq --version 2>/dev/null || echo "jq not found — MCP auto-config will be skipped"
```

If Python 3.10+ is not available, stop and ask the user to install it before continuing.

## Step 2 — Install Python dependencies

```bash
pip install -r requirements.txt
```

## Step 3 — Create database, run migrations, seed watchlist

```bash
python scripts/run_migrations.py
python scripts/seed_companies.py
```

Verify the database was created:

```bash
python3 -c "
import sqlite3
con = sqlite3.connect('data/cmf_research.db')
tables = [r[0] for r in con.execute(\"SELECT name FROM sqlite_master WHERE type='table'\").fetchall()]
print('Tables:', tables)
for t in tables:
    n = con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
    print(f'  {t}: {n} rows')
"
```

Expected: `companies_cl` with 91 rows, and all 21 tables present.

## Step 4 — Configure MCP for Claude Code

```bash
./setup.sh
```

If `setup.sh` fails or `jq` is not available, configure the MCP manually:

```bash
REPO="$(pwd)"
DB="$REPO/data/cmf_research.db"
PYTHON="$(command -v python3)"

python3 - <<PYEOF
import json, os, pathlib

claude_json = pathlib.Path.home() / ".claude.json"
config = json.loads(claude_json.read_text()) if claude_json.exists() else {}
config.setdefault("mcpServers", {})["cmf-research"] = {
    "command": os.environ["PYTHON"],
    "args": [os.environ["REPO"] + "/scripts/mcp/cmf_mcp.py"],
    "env": {"SQLITE_PATH": os.environ["DB"]}
}
claude_json.write_text(json.dumps(config, indent=2, ensure_ascii=False))
print("MCP configured at", claude_json)
PYEOF
```

## Step 5 — Verify MCP server starts without errors

```bash
SQLITE_PATH="$(pwd)/data/cmf_research.db" timeout 5 python scripts/mcp/cmf_mcp.py 2>&1 | head -5 || true
```

Expected: no Python import errors or tracebacks.

## Step 6 — Enable launchd auto-sync (macOS only)

```bash
bash scripts/install_weekly_launchd.sh
bash scripts/install_weekly_launchd.sh --status
```

## Step 7 — Report setup status and next steps

Summarize what was configured:
- Database path and row counts
- Whether MCP was added to `~/.claude.json`
- Whether launchd jobs are loaded

Then tell the user:

> **Setup complete.** To populate the database with historical data (~2–3h), run:
>
> ```bash
> python scripts/ingest/ingest_hechos.py &
> python scripts/ingest/ingest_art20.py &
> python scripts/ingest/ingest_sanciones.py &
> python scripts/ingest/ingest_actas.py &
> python scripts/ingest/ingest_financials.py &
> wait && echo "Ingest complete"
> ```
>
> After ingest finishes, **restart Claude Code** to activate the MCP server and start querying the database conversationally.
