#!/usr/bin/env bash
# setup.sh — Configura CMF Research Database em máquina nova (~10 min)
#
# Uso: ./setup.sh
#
# O que faz:
#   1. Verifica dependências (python3, pip, jq)
#   2. Instala dependências Python
#   3. Cria ./data/ e configura SQLITE_PATH no .env
#   4. Executa migrations SQLite
#   5. Ativa WAL mode no banco
#   6. Popula companies_cl (watchlist)
#   7. Instala launchd jobs (macOS)
#   8. Adiciona bloco MCP ao ~/.claude.json via jq merge
#   9. Imprime próximos passos (ingest inicial)

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_DIR="$REPO/data"
DB_PATH="$DATA_DIR/cmf_research.db"
ENV_FILE="$REPO/.env"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { echo -e "${GREEN}[setup]${NC} $*"; }
warn()  { echo -e "${YELLOW}[aviso]${NC} $*"; }
error() { echo -e "${RED}[erro]${NC}  $*" >&2; }

# ── 1. Dependências ────────────────────────────────────────────────────────────

info "Verificando dependências..."

if ! command -v python3 &>/dev/null; then
    error "python3 não encontrado. Instale Python 3.10+ e tente novamente."
    exit 1
fi

PYTHON=$(command -v python3)
PYTHON_VERSION=$($PYTHON --version 2>&1 | awk '{print $2}')
info "Python: $PYTHON ($PYTHON_VERSION)"

if ! command -v jq &>/dev/null; then
    warn "jq não encontrado — configuração automática do MCP será ignorada."
    warn "Instale com: brew install jq"
    JQ_AVAILABLE=false
else
    JQ_AVAILABLE=true
fi

# ── 2. Dependências Python ─────────────────────────────────────────────────────

info "Instalando dependências Python..."
$PYTHON -m pip install -r "$REPO/requirements.txt" --quiet

# ── 3. Criar ./data/ e .env ───────────────────────────────────────────────────

mkdir -p "$DATA_DIR"
touch "$DATA_DIR/.gitkeep"

if [ ! -f "$ENV_FILE" ]; then
    info "Criando .env com SQLITE_PATH..."
    echo "SQLITE_PATH=$DB_PATH" > "$ENV_FILE"
else
    # Update or add SQLITE_PATH in existing .env
    if grep -q "^SQLITE_PATH=" "$ENV_FILE"; then
        sed -i.bak "s|^SQLITE_PATH=.*|SQLITE_PATH=$DB_PATH|" "$ENV_FILE"
        rm -f "$ENV_FILE.bak"
    else
        echo "SQLITE_PATH=$DB_PATH" >> "$ENV_FILE"
    fi
    info ".env atualizado: SQLITE_PATH=$DB_PATH"
fi

export SQLITE_PATH="$DB_PATH"

# ── 4. Migrations ─────────────────────────────────────────────────────────────

info "Executando migrations SQLite..."
$PYTHON "$REPO/scripts/run_migrations.py"

# ── 5. WAL mode ───────────────────────────────────────────────────────────────

info "Ativando WAL mode e foreign keys..."
$PYTHON - <<'PYEOF'
import sqlite3, os
db = os.environ["SQLITE_PATH"]
conn = sqlite3.connect(db)
conn.execute("PRAGMA journal_mode=WAL")
conn.execute("PRAGMA foreign_keys=ON")
conn.execute("PRAGMA busy_timeout=30000")
conn.commit()
conn.close()
print("  WAL mode OK")
PYEOF

# ── 6. Seed companies ─────────────────────────────────────────────────────────

info "Populando companies_cl (watchlist)..."
$PYTHON "$REPO/scripts/seed_companies.py" 2>/dev/null | tail -1

# ── 7. launchd (macOS only) ───────────────────────────────────────────────────

if [[ "$OSTYPE" == darwin* ]]; then
    info "Instalando launchd jobs..."
    $PYTHON "$REPO/scripts/setup_launchd.py"
else
    warn "launchd disponível apenas em macOS. Pule este passo em Linux/Windows."
fi

# ── 8. MCP config (Claude Code) ───────────────────────────────────────────────

CLAUDE_JSON="$HOME/.claude.json"
MCP_KEY="cmf-research"

MCP_BLOCK=$(cat <<JSONEOF
{
  "command": "$PYTHON",
  "args": ["$REPO/scripts/mcp/cmf_mcp.py"],
  "env": {
    "SQLITE_PATH": "$DB_PATH"
  }
}
JSONEOF
)

if $JQ_AVAILABLE; then
    if [ -f "$CLAUDE_JSON" ]; then
        info "Adicionando MCP ao ~/.claude.json (merge via jq)..."
        TMP=$(mktemp)
        jq --argjson new "$MCP_BLOCK" \
           --arg key "$MCP_KEY" \
           '.mcpServers[$key] = $new' \
           "$CLAUDE_JSON" > "$TMP" && mv "$TMP" "$CLAUDE_JSON"
        info "MCP configurado: mcpServers[\"$MCP_KEY\"]"
    else
        info "Criando ~/.claude.json com MCP config..."
        echo "{\"mcpServers\":{\"$MCP_KEY\":$MCP_BLOCK}}" | jq . > "$CLAUDE_JSON"
    fi
else
    warn "jq não disponível — adicione manualmente ao ~/.claude.json:"
    cat <<MANUAL
{
  "mcpServers": {
    "$MCP_KEY": $MCP_BLOCK
  }
}
MANUAL
fi

# ── 9. Próximos passos ────────────────────────────────────────────────────────

echo ""
echo "────────────────────────────────────────────────────────────"
info "Setup concluído!"
echo ""
echo "  Banco:   $DB_PATH"
echo "  Python:  $PYTHON"
echo ""
echo "Próximos passos (ingest inicial ~2-3h, rode em background):"
echo ""
echo "  # Hechos Esenciales — 15 anos para todas as empresas"
echo "  python scripts/ingest/ingest_hechos.py &"
echo ""
echo "  # Art. 20 Insider Trading"
echo "  python scripts/ingest/ingest_art20.py &"
echo ""
echo "  # Sanções CMF"
echo "  python scripts/ingest/ingest_sanciones.py &"
echo ""
echo "  # Actas de Juntas (mensal)"
echo "  python scripts/ingest/ingest_actas.py &"
echo ""
echo "  # Dados financeiros"
echo "  python scripts/ingest/ingest_financials.py &"
echo ""
echo "Ou migre dados existentes do Neon (se tiver NEON_DATABASE_URL no .env):"
echo ""
echo "  python scripts/migrate_neon_to_sqlite.py"
echo ""
echo "Logs dos launchd jobs: $REPO/logs/"
echo "────────────────────────────────────────────────────────────"
