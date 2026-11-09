#!/bin/bash
# run_heavy_extraction.sh — Orquestrador de carga pesada de 10 anos:
#   1. Demonstrativos XBRL (consolidado, 10 anos, trimestral — 2017 a 2026)
#   2. Memorias Anuais NCG 461 (2018 a 2025)
#   3. Análisis Razonado MD&A (2018 a 2025, trimestral)
#   4. Extração de texto de Hechos Esenciales e Atas em cmf_docs
#   5. Indexação e chunking RAG de atas extraídas
#   6. Checkpoint e compactação do banco SQLite WAL
#
# Uso:
#   bash scripts/run_heavy_extraction.sh &          # roda em background
#   bash scripts/run_heavy_extraction.sh --status   # verifica estado e estatísticas
#   bash scripts/run_heavy_extraction.sh --stop     # encerra o processo em execução

set -u
set -o pipefail
export PYTHONUNBUFFERED=1

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ -f "$PROJECT_DIR/.env" ]; then
  SQLITE_PATH=$(grep "^SQLITE_PATH=" "$PROJECT_DIR/.env" | cut -d'=' -f2- | tr -d '"'\'' ')
fi
DB="${SQLITE_PATH:-$PROJECT_DIR/data/cmf_research.db}"

# Verificação de segurança para bancos em disco removível (/Volumes/...)
if [[ "$DB" == /Volumes/* ]]; then
  VOL_NAME=$(echo "$DB" | cut -d'/' -f3)
  VOL_DIR="/Volumes/$VOL_NAME"
  if [ ! -d "$VOL_DIR" ] || ! mount | grep -q "on $VOL_DIR "; then
    echo "$(date '+%F %T') ERRO: O disco removível '$VOL_DIR' não está montado. Operação abortada." >&2
    exit 1
  fi
fi

if [ -x "$PROJECT_DIR/.venv/bin/python3" ]; then
  PYTHON="$PROJECT_DIR/.venv/bin/python3"
else
  PYTHON="$(command -v python3 || echo "/opt/homebrew/bin/python3")"
fi

LOG_DIR="$PROJECT_DIR/logs"
LOCK_FILE="$LOG_DIR/.heavy_extraction.pid"
LOG_FILE="$LOG_DIR/heavy_extraction.log"

mkdir -p "$LOG_DIR"

log() {
  local msg="$(date '+%F %T') $*"
  echo "$msg"
  echo "$msg" >> "$LOG_FILE"
}

status() {
  echo "=== Status da Extração Pesada CMF ==="
  if [ -f "$LOCK_FILE" ]; then
    local pid=$(cat "$LOCK_FILE" 2>/dev/null)
    if [ -n "$pid" ] && ps -p "$pid" -o pid= 2>/dev/null | grep -q "$pid"; then
      echo "Estado: EM EXECUÇÃO (PID: $pid)"
    else
      echo "Estado: INATIVO (lock órfão detectado)"
    fi
  else
    echo "Estado: PARADO"
  fi

  echo ""
  echo "--- Estatísticas do Banco SQLite ($DB) ---"
  if [ -f "$DB" ] && [ -x "$PYTHON" ]; then
    "$PYTHON" - <<PYEOF
import sqlite3
con = sqlite3.connect("$DB")
tables = [
    ("cmf_financials", "períodos consolidados"),
    ("cmf_demonstrativos", "linhas contábeis XBRL"),
    ("cmf_docs", "total documentos"),
    ("cmf_doc_chunks", "chunks RAG indexados"),
]
for tbl, desc in tables:
    try:
        cnt = con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        extra = ""
        if tbl == "cmf_docs":
            com_txt = con.execute("SELECT COUNT(*) FROM cmf_docs WHERE texto_extraido IS NOT NULL").fetchone()[0]
            extra = f" (com texto extraído: {com_txt:,})"
        print(f"  {tbl:<22}: {cnt:>8,} {desc}{extra}")
    except Exception as e:
        print(f"  {tbl:<22}: erro ({e})")
con.close()
PYEOF
  else
    echo "  Banco ou interpretador Python não disponível para consulta."
  fi

  echo ""
  echo "--- Últimas 15 linhas do Log ($LOG_FILE) ---"
  if [ -f "$LOG_FILE" ]; then
    tail -n 15 "$LOG_FILE"
  else
    echo "  Nenhum log gerado ainda."
  fi
}

stop() {
  if [ -f "$LOCK_FILE" ]; then
    local pid=$(cat "$LOCK_FILE" 2>/dev/null)
    if [ -n "$pid" ] && ps -p "$pid" -o pid= 2>/dev/null | grep -q "$pid"; then
      log "Encerrando processo de extração (PID: $pid)..."
      kill -TERM "$pid" 2>/dev/null || true
      sleep 2
      if ps -p "$pid" -o pid= 2>/dev/null | grep -q "$pid"; then
        kill -9 "$pid" 2>/dev/null || true
      fi
      rm -f "$LOCK_FILE"
      log "Processo $pid finalizado."
      exit 0
    fi
    rm -f "$LOCK_FILE"
  fi
  echo "Nenhum processo em execução encontrado."
  exit 0
}

case "${1:-}" in
  --status)
    status
    exit 0
    ;;
  --stop)
    stop
    ;;
  "")
    ;;
  *)
    echo "Uso: $0 [--status | --stop]" >&2
    exit 2
    ;;
esac

# Controle de lock
if [ -f "$LOCK_FILE" ]; then
  OLD_PID=$(cat "$LOCK_FILE" 2>/dev/null)
  if [ -n "$OLD_PID" ] && ps -p "$OLD_PID" -o pid= 2>/dev/null | grep -q "$OLD_PID"; then
    echo "ERRO: Já existe uma extração pesada em andamento (PID $OLD_PID)." >&2
    echo "Use '$0 --status' para monitorar ou '$0 --stop' para interromper." >&2
    exit 1
  fi
fi

echo $$ > "$LOCK_FILE"
trap 'rm -f "$LOCK_FILE"' EXIT INT TERM

# Evita que o macOS suspenda durante a madrugada
if command -v caffeinate >/dev/null; then
  caffeinate -i -w $$ &
fi

START_TOTAL=$(date +%s)
log "===================================================================="
log "INÍCIO DA EXTRAÇÃO PESADA CMF (10 ANOS XBRL + DOCUMENTOS + RAG)"
log "Diretório: $PROJECT_DIR"
log "Python:    $PYTHON"
log "Banco:     $DB"
log "===================================================================="

run_phase() {
  local nome="$1"
  shift
  log ""
  log "────────────────────────────────────────────────────────────────────"
  log "FASE: $nome"
  log "Comando: $*"
  log "────────────────────────────────────────────────────────────────────"
  local t0=$(date +%s)
  if "$PYTHON" "$@" >> "$LOG_FILE" 2>&1; then
    local t1=$(date +%s)
    log "✓ CONCLUÍDO: $nome em $(( (t1 - t0) / 60 )) min"
  else
    local t1=$(date +%s)
    log "✗ AVISO/FALHA: $nome (exit $?) em $(( (t1 - t0) / 60 )) min"
  fi
}

# 1. Backfill XBRL dos 10 anos completos (apenas consolidado)
run_phase "1. Demonstrativos XBRL (10 anos / trimestrais)" \
  "$PROJECT_DIR/scripts/ingest/ingest_financials.py" --apenas-consolidado

# 2. Memorias Anuais Integrais (2018 a 2025)
run_phase "2. Memorias Anuais (2018-2025)" \
  "$PROJECT_DIR/scripts/ingest/ingest_memorias.py" --desde-ano 2018 --ate-ano 2025

# 3. Análisis Razonado / MD&A (2018 a 2025)
run_phase "3. Análisis Razonado MD&A (2018-2025)" \
  "$PROJECT_DIR/scripts/ingest/ingest_analisis_razonado.py" --desde-ano 2018 --ate-ano 2025

# 4. Extração de texto de Hechos Esenciales e Atas em cmf_docs
run_phase "4. Extração de Texto de PDFs cmf_docs" \
  "$PROJECT_DIR/scripts/ingest/extract_docs.py" --all --limit 100

# 5. Recuperação OCR de PDFs Escaneados com Falha
run_phase "5. Recuperação OCR de PDFs Escaneados" \
  "$PROJECT_DIR/scripts/ingest/recover_failed_ocr.py" --all --workers 4

# 6. Chunking de Atas com texto extraído para o motor RAG
run_phase "6. Indexação RAG de Atas" \
  "$PROJECT_DIR/scripts/ingest/chunk_extracted_actas.py"

# 7. Esvaziamento e compactação do WAL
log ""
log "Realizando checkpoint TRUNCATE do WAL no SQLite..."
"$PYTHON" - <<PYEOF >> "$LOG_FILE" 2>&1
import sqlite3
con = sqlite3.connect("$DB")
con.execute("PRAGMA busy_timeout=60000")
con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
con.close()
PYEOF

END_TOTAL=$(date +%s)
TOTAL_MIN=$(( (END_TOTAL - START_TOTAL) / 60 ))
log "===================================================================="
log "EXTRAÇÃO PESADA CONCLUÍDA com sucesso em ${TOTAL_MIN} minutos."
log "===================================================================="

