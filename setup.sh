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

if ! command -v tesseract &>/dev/null || ! command -v pdftoppm &>/dev/null; then
    warn "tesseract ou pdftoppm (poppler) não encontrados. OCR de PDFs escaneados ficará desabilitado até instalação."
    warn "  macOS:  brew install poppler tesseract tesseract-lang"
    warn "  Ubuntu: sudo apt install poppler-utils tesseract-ocr tesseract-ocr-spa"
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
    info "Instalando agendamento semanal launchd..."
    bash "$REPO/scripts/install_weekly_launchd.sh"
else
    warn "launchd disponível apenas em macOS. Pule este passo em Linux/Windows."
fi

# ── 8. MCP config (Claude Code & Claude Desktop) ──────────────────────────────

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
    CLAUDE_JSON="$HOME/.claude.json"
    if [ -f "$CLAUDE_JSON" ]; then
        info "Adicionando MCP ao ~/.claude.json (Claude Code)..."
        TMP=$(mktemp)
        jq --argjson new "$MCP_BLOCK" \
           --arg key "$MCP_KEY" \
           '.mcpServers[$key] = $new' \
           "$CLAUDE_JSON" > "$TMP" && mv "$TMP" "$CLAUDE_JSON"
        info "MCP configurado: Claude Code mcpServers[\"$MCP_KEY\"]"
    else
        info "Criando ~/.claude.json com MCP config..."
        echo "{\"mcpServers\":{\"$MCP_KEY\":$MCP_BLOCK}}" | jq . > "$CLAUDE_JSON"
    fi

    CLAUDE_DESKTOP_DIR="$HOME/Library/Application Support/Claude"
    CLAUDE_DESKTOP_JSON="$CLAUDE_DESKTOP_DIR/claude_desktop_config.json"
    if [ -d "$CLAUDE_DESKTOP_DIR" ]; then
        info "Configurando MCP no Claude Desktop..."
        if [ ! -f "$CLAUDE_DESKTOP_JSON" ]; then
            echo "{\"mcpServers\":{}}" > "$CLAUDE_DESKTOP_JSON"
        fi
        TMP_D=$(mktemp)
        jq --argjson new "$MCP_BLOCK" \
           --arg key "$MCP_KEY" \
           '.mcpServers[$key] = $new' \
           "$CLAUDE_DESKTOP_JSON" > "$TMP_D" && mv "$TMP_D" "$CLAUDE_DESKTOP_JSON"
        info "MCP configurado: Claude Desktop mcpServers[\"$MCP_KEY\"]"
    fi
else
    warn "jq não disponível — adicione manualmente ao seu config de MCP:"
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
echo "Próximos passos para ingestão da base de dados:"
echo ""
echo "  # 1. Atualização completa ordenada via orquestrador semanal:"
echo "  bash scripts/update_weekly.sh"
echo ""
echo "  # 2. Ou execute scrapers específicos em background:"
echo "  python scripts/ingest/ingest_hechos.py &"
echo "  python scripts/ingest/ingest_art20.py &"
echo "  python scripts/ingest/ingest_sanciones.py &"
echo "  python scripts/ingest/ingest_actas.py &"
echo "  python scripts/ingest/ingest_financials.py &"
echo "  python scripts/ingest/ingest_constitucion.py &"
echo "  python scripts/ingest/ingest_directores.py &"
echo "  python scripts/ingest/ingest_filiales.py &"
echo "  python scripts/ingest/ingest_accionistas.py &"
echo "  python scripts/analysis/detect_art12.py &"
echo ""
echo "Logs do launchd: $REPO/logs/"
echo "────────────────────────────────────────────────────────────"
