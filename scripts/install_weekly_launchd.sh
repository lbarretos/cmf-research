#!/bin/bash
# Instala (ou remove) o agendamento semanal da base CMF Research no launchd do macOS.
# O job chama scripts/update_weekly.sh --se-vencido em três gatilhos: toda sexta-feira
# às 17:00, no login (RunAtLoad) e a cada 4 h (StartInterval).
# O --se-vencido faz os disparos extras saírem em segundos quando a semana já foi sincronizada.
# Um segundo job avisa no Telegram toda sexta às 14:00 para ligar a VPN do Chile.
#
# Uso:
#   bash scripts/install_weekly_launchd.sh              # instala/atualiza
#   bash scripts/install_weekly_launchd.sh --run-now    # instala e força execução imediata
#   bash scripts/install_weekly_launchd.sh --status     # estado do job, último sucesso e último log
#   bash scripts/install_weekly_launchd.sh --uninstall  # remove o agendamento

set -eu

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="com.cmf-research.weekly-update"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
REMINDER_LABEL="com.cmf-research.vpn-reminder"
REMINDER_PLIST="$HOME/Library/LaunchAgents/$REMINDER_LABEL.plist"
DOMAIN="gui/$(id -u)"
WEEKDAY="${WEEKDAY:-5}"   # 0=domingo, 1=segunda ... 5=sexta, 6=sábado
HOUR="${HOUR:-17}"
MINUTE="${MINUTE:-0}"
REMINDER_HOUR="${REMINDER_HOUR:-14}"
REMINDER_MINUTE="${REMINDER_MINUTE:-0}"
INTERVALO_SEG="${INTERVALO_SEG:-14400}"   # re-checagem a cada 4 h
STAMP_FILE="$PROJECT_DIR/logs/.ultimo_sucesso"

LEGACY_JOBS=(
  "com.cmf-research.ingest-hechos"
  "com.cmf-research.ingest-art20"
  "com.cmf-research.ingest-sanciones"
  "com.cmf-research.ingest-actas"
  "com.cmf-research.ingest-financials"
)

remover_legados() {
  for job in "${LEGACY_JOBS[@]}"; do
    local p="$HOME/Library/LaunchAgents/$job.plist"
    if [ -f "$p" ]; then
      launchctl bootout "$DOMAIN" "$p" 2>/dev/null || launchctl unload "$p" 2>/dev/null || true
      rm -f "$p"
      echo "  Job legado desativado e removido: $job"
    fi
  done
}

case "${1:-}" in
  --uninstall)
    launchctl bootout "$DOMAIN" "$PLIST" 2>/dev/null || launchctl unload "$PLIST" 2>/dev/null || true
    launchctl bootout "$DOMAIN" "$REMINDER_PLIST" 2>/dev/null || launchctl unload "$REMINDER_PLIST" 2>/dev/null || true
    rm -f "$PLIST" "$REMINDER_PLIST"
    remover_legados
    echo "Agendamento removido ($LABEL, $REMINDER_LABEL)."
    exit 0
    ;;
  --status)
    echo "=== Status Launchd CMF Research ==="
    launchctl print "$DOMAIN/$LABEL" 2>/dev/null | grep -E "state =|program =|last exit code|run interval|runs =" || echo "Job de atualização não carregado via domain target."
    launchctl print "$DOMAIN/$REMINDER_LABEL" 2>/dev/null | grep -E "state =|program =|last exit code|runs =" || echo "Job de lembrete da VPN não carregado via domain target."
    launchctl list | grep "cmf-research" || true
    echo ""
    if [ -s "$STAMP_FILE" ]; then
      echo "Último sucesso: $(head -1 "$STAMP_FILE" | cut -d' ' -f2-)"
    else
      echo "Último sucesso: nenhum registrado ($STAMP_FILE)"
    fi
    echo "Situação: $(bash "$PROJECT_DIR/scripts/update_weekly.sh" --verificar)"
    ls -1t "$PROJECT_DIR/logs"/update_*.log 2>/dev/null | head -1 | xargs -I{} sh -c 'echo "Último log: {}"; tail -3 "{}"'
    exit 0
    ;;
esac

if [ ! -f "$PROJECT_DIR/data/cmf_research.db" ] && [ ! -f "$PROJECT_DIR/watchlist_cl.csv" ]; then
  echo "ERRO: $PROJECT_DIR não parece ser a raiz do repositório cmf-research." >&2
  exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents" "$PROJECT_DIR/logs"

# Desativa jobs legados para evitar conflito concorrente de escrita no SQLite
remover_legados

cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$PROJECT_DIR/scripts/update_weekly.sh</string>
    <string>--se-vencido</string>
  </array>
  <key>WorkingDirectory</key>
  <string>$PROJECT_DIR</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>$PROJECT_DIR/.venv/bin:/opt/homebrew/bin:/Library/Frameworks/Python.framework/Versions/3.14/bin:/usr/local/bin:/usr/bin:/bin</string>
    <key>HOME</key>
    <string>$HOME</string>
    <key>CMF_DIA_SEMANA</key>
    <string>$WEEKDAY</string>
    <key>CMF_HORA</key>
    <string>$HOUR</string>
  </dict>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Weekday</key>
    <integer>$WEEKDAY</integer>
    <key>Hour</key>
    <integer>$HOUR</integer>
    <key>Minute</key>
    <integer>$MINUTE</integer>
  </dict>
  <key>StartInterval</key>
  <integer>$INTERVALO_SEG</integer>
  <key>RunAtLoad</key>
  <true/>
  <key>StandardOutPath</key>
  <string>$PROJECT_DIR/logs/launchd.out.log</string>
  <key>StandardErrorPath</key>
  <string>$PROJECT_DIR/logs/launchd.err.log</string>
</dict>
</plist>
PLIST

cat > "$REMINDER_PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$REMINDER_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PROJECT_DIR/.venv/bin/python3</string>
    <string>$PROJECT_DIR/scripts/notify_telegram.py</string>
    <string>--projeto</string>
    <string>CMF</string>
    <string>--status</string>
    <string>lembrete</string>
    <string>--detalhes</string>
    <string>A atualização da base começa hoje às ${HOUR}:00. Liga a VPN do Chile antes disso.</string>
  </array>
  <key>WorkingDirectory</key>
  <string>$PROJECT_DIR</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key>
    <string>$HOME</string>
  </dict>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Weekday</key>
    <integer>$WEEKDAY</integer>
    <key>Hour</key>
    <integer>$REMINDER_HOUR</integer>
    <key>Minute</key>
    <integer>$REMINDER_MINUTE</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>$PROJECT_DIR/logs/vpn_reminder.out.log</string>
  <key>StandardErrorPath</key>
  <string>$PROJECT_DIR/logs/vpn_reminder.err.log</string>
</dict>
</plist>
PLIST

carregar_job() {
  local label="$1"
  local plist="$2"
  launchctl bootout "$DOMAIN" "$plist" 2>/dev/null || launchctl unload "$plist" 2>/dev/null || true
  if launchctl bootstrap "$DOMAIN" "$plist" 2>/dev/null; then
    echo "Agendamento instalado ($label)."
  else
    launchctl load "$plist"
    echo "Agendamento carregado via launchctl load ($label)."
  fi
}

carregar_job "$LABEL" "$PLIST"
carregar_job "$REMINDER_LABEL" "$REMINDER_PLIST"

if [ "${1:-}" = "--run-now" ]; then
  echo "Disparando execução imediata..."
  launchctl kickstart -k "$DOMAIN/$LABEL" 2>/dev/null || bash "$PROJECT_DIR/scripts/update_weekly.sh"
fi
