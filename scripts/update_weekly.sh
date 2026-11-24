#!/bin/bash
# Atualização semanal da base CMF Research (SQLite local).
# Roda todos os ingestores das 9 seções regulatórias da CMF + detecção do Art. 12 +
# extração de PDFs pendentes. Pensado para o launchd, mas pode ser executado
# manualmente a qualquer momento (sem flag, roda sempre):
#   bash scripts/update_weekly.sh
#
# Flags:
#   --se-vencido   só roda se ainda não houve execução bem-sucedida desde a última
#                  segunda-feira 09h; senão sai em segundos.
#                  É o modo do launchd, que dispara no login, toda segunda 9h e a
#                  cada 4 h — assim uma segunda perdida (Mac dormindo/desligado) é
#                  recuperada no mesmo dia, sem rodar a carga mais de uma vez.
#   --verificar    só diz se a execução está vencida (exit 0) ou em dia (exit 1).
#
# Variáveis opcionais:
#   EXTRACT_LIMIT=50     máximo de PDFs por empresa a extrair por execução (default 50)
#   RETRY_FAILED=0       re-tenta PDFs marcados como falha (default 0)
#   CMF_DIA_SEMANA=1     dia da publicação semanal (0/7=domingo, 1=segunda …)
#   CMF_HORA=9           hora a partir da qual a publicação da semana está disponível
#   MAX_TENTATIVAS=3     no modo --se-vencido, tentativas com falha por semana
#   ESPERA_REDE_SEG=300  quanto esperar a rede/DNS subir antes de desistir
#   UPDATE_LOG_DIR       pasta de logs e marcadores (default: logs/)
#   NOW_EPOCH            "agora" em segundos Unix (para testes)

set -u
set -o pipefail
# launchd/cron têm PATH mínimo: garante /sbin (mount) e /usr/sbin
export PATH="$PATH:/sbin:/usr/sbin"
export PYTHONUNBUFFERED=1

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ -z "${SQLITE_PATH:-}" ] && [ -f "$PROJECT_DIR/.env" ]; then
  SQLITE_PATH=$(grep "^SQLITE_PATH=" "$PROJECT_DIR/.env" | cut -d'=' -f2- | tr -d '"'\'' ')
fi
DB="${SQLITE_PATH:-$PROJECT_DIR/data/cmf_research.db}"

# Verificação de segurança para bancos em disco removível (/Volumes/...)
if [[ "$DB" == /Volumes/* ]]; then
  VOL_NAME=$(echo "$DB" | cut -d'/' -f3)
  VOL_DIR="/Volumes/$VOL_NAME"
  if [ ! -d "$VOL_DIR" ] || ! mount | grep -q "on $VOL_DIR "; then
    echo "$(date '+%F %T') AVISO: O disco removível '$VOL_DIR' não está montado. Pulando execução semanal com segurança."
    exit 0
  fi
fi

if [ -z "${PYTHON:-}" ]; then
  if [ -x "$PROJECT_DIR/.venv/bin/python3" ]; then
    PYTHON="$PROJECT_DIR/.venv/bin/python3"
  else
    PYTHON="$(command -v python3 || echo "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3")"
  fi
fi
LOG_DIR="${UPDATE_LOG_DIR:-$PROJECT_DIR/logs}"
LOCK_DIR="$LOG_DIR/.update_weekly.lock"
STAMP_FILE="$LOG_DIR/.ultimo_sucesso"
TENTATIVAS_FILE="$LOG_DIR/.tentativas"
LOG_FILE="$LOG_DIR/update_$(date +%Y%m%d_%H%M%S).log"
EXTRACT_LIMIT="${EXTRACT_LIMIT:-50}"
RETRY_FAILED="${RETRY_FAILED:-0}"
CMF_DIA_SEMANA="${CMF_DIA_SEMANA:-1}"
CMF_HORA="${CMF_HORA:-9}"
MAX_TENTATIVAS="${MAX_TENTATIVAS:-3}"
ESPERA_REDE_SEG="${ESPERA_REDE_SEG:-300}"
URL_REDE="${URL_REDE:-https://www.cmfchile.cl/}"

MODO=sempre
case "${1:-}" in
  --se-vencido) MODO=se_vencido ;;
  --verificar)  MODO=verificar ;;
  "") ;;
  *) echo "Uso: $0 [--se-vencido | --verificar]" >&2; exit 2 ;;
esac

mkdir -p "$LOG_DIR"

say() { echo "$(date '+%F %T') $*"; }
log() { echo "$(date '+%F %T') $*" | tee -a "$LOG_FILE"; }
agora() { echo "${NOW_EPOCH:-$(date +%s)}"; }
data_de() { date -r "$1" "$2" 2>/dev/null || date -d "@$1" "$2"; }

ultimo_marco() {
  local now=$1 dow h m s alvo dias marco
  read -r dow h m s <<<"$(data_de "$now" '+%u %H %M %S')"
  alvo=$CMF_DIA_SEMANA; [ "$alvo" -eq 0 ] && alvo=7
  dias=$(( (dow - alvo + 7) % 7 ))
  marco=$(( now - (10#$h * 3600 + 10#$m * 60 + 10#$s) - dias * 86400 + CMF_HORA * 3600 ))
  [ "$marco" -gt "$now" ] && marco=$(( marco - 7 * 86400 ))
  echo "$marco"
}

ultimo_sucesso() {
  local v
  v=$(head -1 "$STAMP_FILE" 2>/dev/null | cut -d' ' -f1)
  [[ "$v" =~ ^[0-9]+$ ]] && echo "$v" || echo 0
}

verificar_vencido() {
  local now marco ultimo n
  now=$(agora); marco=$(ultimo_marco "$now"); ultimo=$(ultimo_sucesso)
  if [ "$ultimo" -ge "$marco" ]; then
    echo "em dia: último sucesso $(data_de "$ultimo" '+%F %T'); próxima janela $(data_de $(( marco + 7 * 86400 )) '+%F %T')"
    return 1
  fi
  n=$(awk -v m="$marco" '$1 >= m' "$TENTATIVAS_FILE" 2>/dev/null | wc -l | tr -d ' ')
  if [ "$n" -ge "$MAX_TENTATIVAS" ]; then
    echo "vencida, mas já houve $n tentativas com falha desde $(data_de "$marco" '+%F %T'); aguardando a próxima janela ou execução manual"
    return 1
  fi
  if [ "$ultimo" -eq 0 ]; then
    echo "vencida: nenhuma execução bem-sucedida registrada"
  else
    echo "vencida: último sucesso $(data_de "$ultimo" '+%F %T') é anterior à publicação de $(data_de "$marco" '+%F %T')"
  fi
  return 0
}

if [ "$MODO" = verificar ]; then
  verificar_vencido
  exit $?
fi

pegar_lock() {
  if mkdir "$LOCK_DIR" 2>/dev/null; then echo $$ >"$LOCK_DIR/pid"; return 0; fi
  local pid
  pid=$(cat "$LOCK_DIR/pid" 2>/dev/null)
  if [ -n "$pid" ] && ps -p "$pid" -o command= 2>/dev/null | grep -q update_weekly; then
    return 1
  fi
  say "Lock órfão (pid ${pid:-?} não está rodando); removendo."
  rm -rf "$LOCK_DIR"
  mkdir "$LOCK_DIR" 2>/dev/null || return 1
  echo $$ >"$LOCK_DIR/pid"
}

if ! pegar_lock; then
  say "Já existe uma execução em andamento ($LOCK_DIR, pid $(cat "$LOCK_DIR/pid" 2>/dev/null)). Saindo."
  exit 0
fi
trap 'rm -rf "$LOCK_DIR"' EXIT

if [ "$MODO" = se_vencido ]; then
  if ! MOTIVO=$(verificar_vencido); then
    say "Nada a fazer — $MOTIVO"
    exit 0
  fi
  say "Execução $MOTIVO"
fi

esperar_rede() {
  local inicio
  inicio=$(date +%s)
  while :; do
    curl -s -o /dev/null --head --max-time 10 "$URL_REDE" && return 0
    [ $(( $(date +%s) - inicio )) -ge "$ESPERA_REDE_SEG" ] && return 1
    sleep 10
  done
}

if ! esperar_rede; then
  say "ERRO: $URL_REDE inacessível após ${ESPERA_REDE_SEG}s — sem rede. Próximo disparo tentará novamente."
  exit 1
fi

INICIO=$(agora)
echo "$INICIO" >>"$TENTATIVAS_FILE"

START=$(date +%s)
FAILED=()

run_step() {
  local name="$1"; shift
  log "==> $name: $*"
  local ini
  ini=$(wc -l <"$LOG_FILE" 2>/dev/null | tr -d ' ')
  if "$PYTHON" "$@" >>"$LOG_FILE" 2>&1; then
    # Sucesso falso: o script saiu com 0 mas não coletou nada (site mudou / 403 engolido)
    local seg n403 nnaoenc
    seg=$(tail -n +"$((ini + 1))" "$LOG_FILE")
    n403=$(printf '%s\n' "$seg" | grep -c "403 Forbidden")
    nnaoenc=$(printf '%s\n' "$seg" | grep -c "não encontrad")
    if printf '%s\n' "$seg" | grep -Eq "Total: 0 OK, [1-9][0-9]* falhas" || [ "$n403" -ge 5 ] || [ "$nnaoenc" -ge 10 ]; then
      log "    FALHOU $name (saiu com 0 mas sem dados úteis: 403=$n403, entidade-não-encontrada=$nnaoenc) — ver $LOG_FILE"
      FAILED+=("$name")
    else
      log "    OK  $name"
    fi
  else
    log "    FALHOU $name (exit $?) — ver $LOG_FILE"
    FAILED+=("$name")
  fi
}

log "===== Início da sincronização semanal CMF — $PROJECT_DIR ====="

if command -v caffeinate >/dev/null; then caffeinate -i -w $$ & fi

# Pipeline ordenado dos scrapers da CMF Chile
run_step "seed_companies" "$PROJECT_DIR/scripts/seed_companies.py"
run_step "hechos"         "$PROJECT_DIR/scripts/ingest/ingest_hechos.py"
run_step "art20"          "$PROJECT_DIR/scripts/ingest/ingest_art20.py"
run_step "sanciones"      "$PROJECT_DIR/scripts/ingest/ingest_sanciones.py"
run_step "sanciones_monto" "$PROJECT_DIR/scripts/ingest/extract_sanciones_monto.py" --limit "$EXTRACT_LIMIT" --workers 4
run_step "actas"          "$PROJECT_DIR/scripts/ingest/ingest_actas.py" --download-chunks --dias 120
run_step "financials"     "$PROJECT_DIR/scripts/ingest/ingest_financials.py" --ano "$(date +%Y)"
run_step "constitucion"   "$PROJECT_DIR/scripts/ingest/ingest_constitucion.py"
run_step "directores"     "$PROJECT_DIR/scripts/ingest/ingest_directores.py"
run_step "filiales"       "$PROJECT_DIR/scripts/ingest/ingest_filiales.py"
run_step "accionistas"    "$PROJECT_DIR/scripts/ingest/ingest_accionistas.py"
run_step "detect_art12"   "$PROJECT_DIR/scripts/analysis/detect_art12.py"
run_step "bonos"          "$PROJECT_DIR/scripts/ingest/ingest_bonos.py"
run_step "ratings"        "$PROJECT_DIR/scripts/ingest/ingest_ratings.py"

# Extração de texto de documentos pendentes
EXTRACT_ARGS=("$PROJECT_DIR/scripts/ingest/extract_docs.py" "--all" "--limit" "$EXTRACT_LIMIT")
if [ "$RETRY_FAILED" = "1" ]; then
  EXTRACT_ARGS+=("--retry-failed")
fi
run_step "extract_docs" "${EXTRACT_ARGS[@]}"

# Recuperação OCR de documentos escaneados do ano corrente
run_step "recover_ocr" "$PROJECT_DIR/scripts/ingest/recover_failed_ocr.py" --ano "$(date +%Y)" --limit "$EXTRACT_LIMIT" --workers 4

# Esvaziamento seguro do WAL no SQLite
checkpoint_wal() {
  local db_path="$1"
  command -v sqlite3 >/dev/null || return 0
  if [ -f "$db_path" ]; then
    sqlite3 "$db_path" "PRAGMA busy_timeout=60000; PRAGMA wal_checkpoint(TRUNCATE);" >>"$LOG_FILE" 2>&1 || true
    local wal_size
    wal_size=$(stat -f%z "$db_path-wal" 2>/dev/null || stat -c%s "$db_path-wal" 2>/dev/null || echo 0)
    log "Checkpoint WAL concluído: $((wal_size / 1024)) KB restantes."
  fi
}
checkpoint_wal "$DB"

# Snapshot / Acesso compartilhado para o analista (usuário "assistente")
SHARE_DIR="/Users/Shared/cmf-research"
if [ -d "$SHARE_DIR" ]; then
  if [[ "$DB" == /Volumes/* ]]; then
    ln -sf "$DB" "$SHARE_DIR/cmf_research.db"
    log "Symlink compartilhado mantido em $SHARE_DIR/cmf_research.db -> $DB (0 bytes locais)."
  elif command -v sqlite3 >/dev/null && [ -f "$DB" ]; then
    SNAP_TMP="$SHARE_DIR/.cmf_research.db.tmp"
    rm -f "$SNAP_TMP" "$SNAP_TMP-journal"
    if sqlite3 "$DB" ".backup '$SNAP_TMP'" >>"$LOG_FILE" 2>&1 \
       && sqlite3 "$SNAP_TMP" "PRAGMA journal_mode=DELETE;" >/dev/null 2>>"$LOG_FILE" \
       && chmod 644 "$SNAP_TMP" \
       && mv -f "$SNAP_TMP" "$SHARE_DIR/cmf_research.db"; then
      log "Snapshot compartilhado atualizado em $SHARE_DIR."
    else
      rm -f "$SNAP_TMP"
      log "AVISO: falha ao atualizar snapshot compartilhado."
    fi
  fi
fi

# Resumo estatístico
if command -v sqlite3 >/dev/null && [ -f "$DB" ]; then
  RESUMO=$(sqlite3 "$DB" "SELECT 'docs='||count(*)||' com_texto='||sum(texto_extraido IS NOT NULL AND texto_extraido != '')||' chunks='||(SELECT count(*) FROM cmf_doc_chunks) FROM cmf_docs")
  log "Resumo da base: $RESUMO"
fi

# Rotação de logs: mantém os últimos 12
ls -1t "$LOG_DIR"/update_*.log 2>/dev/null | tail -n +13 | xargs -I{} rm -f "{}"

notificar_macos() {
  local titulo="$1"
  local mensagem="$2"
  if command -v osascript >/dev/null 2>&1; then
    osascript -e "display notification \"$mensagem\" with title \"$titulo\" sound name \"default\"" 2>/dev/null || true
  fi
}

ELAPSED=$(( $(date +%s) - START ))
DURACAO="$((ELAPSED / 60)) min"

# Gera sumário executivo em Markdown para acompanhamento analítico
cat <<EOF > "$LOG_DIR/ultimo_resumo_semanal.md"
# Resumo da Atualização Semanal CMF Research

- **Início:** $(data_de "$INICIO" '+%Y-%m-%d %H:%M:%S')
- **Duração:** $DURACAO ($ELAPSED segundos)
- **Status:** $([ ${#FAILED[@]} -eq 0 ] && echo "✓ SUCESSO COMPLETO" || echo "⚠️ FALHAS NAS ETAPAS: ${FAILED[*]}")
- **Banco:** \`$DB\`
- **Métricas:** \`${RESUMO:-Não disponível}\`
- **Arquivo de Log Detalhado:** \`$LOG_FILE\`
EOF

if [ ${#FAILED[@]} -eq 0 ]; then
  echo "$INICIO $(data_de "$INICIO" '+%F %T')" >"$STAMP_FILE"
  rm -f "$TENTATIVAS_FILE"
  log "===== Atualização semanal concluída com sucesso em $DURACAO ====="
  notificar_macos "CMF Research Database" "✓ Sincronização semanal concluída em $DURACAO."
  "$PYTHON" "$PROJECT_DIR/scripts/notify_telegram.py" --projeto "CMF" --status "sucesso" --duracao "$DURACAO" --detalhes "${RESUMO:-}" 2>/dev/null || true
  exit 0
else
  log "===== Atualização concluída com avisos/falhas (${FAILED[*]}) em $DURACAO ====="
  notificar_macos "CMF Research Database" "⚠️ Falha na sincronização semanal: ${FAILED[*]}"
  "$PYTHON" "$PROJECT_DIR/scripts/notify_telegram.py" --projeto "CMF" --status "falha" --duracao "$DURACAO" --erros "${FAILED[*]}" --detalhes "Ver log recente" --log-file "$LOG_FILE" 2>/dev/null || true
  exit 1
fi
