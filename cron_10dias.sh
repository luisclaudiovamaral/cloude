#!/usr/bin/env bash
# Configura execução automática do monitor de processos a cada 10 dias.
# Uso: bash cron_10dias.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$(command -v python3)"
SCRIPT="$SCRIPT_DIR/processo_monitor.py"
LOG="$SCRIPT_DIR/relatorios/cron.log"

# Cron: às 08h00 dos dias 1, 11 e 21 de cada mês  (≈ cada 10 dias)
CRON_EXPR="0 8 1,11,21 * *"
CRON_CMD="$PYTHON $SCRIPT >> $LOG 2>&1"
CRON_LINE="$CRON_EXPR $CRON_CMD"

mkdir -p "$SCRIPT_DIR/relatorios"

# Adiciona ao crontab apenas se ainda não existir
if crontab -l 2>/dev/null | grep -qF "$SCRIPT"; then
    echo "Agendamento já existe no crontab. Nenhuma alteração feita."
else
    (crontab -l 2>/dev/null; echo "$CRON_LINE") | crontab -
    echo "Agendamento adicionado com sucesso:"
    echo "  $CRON_LINE"
fi

echo ""
echo "Para verificar: crontab -l"
echo "Para remover:   crontab -e  (apague a linha com processo_monitor.py)"
echo ""
echo "Execução manual:"
echo "  python3 $SCRIPT"
echo "  python3 $SCRIPT --tribunais TJMA"
echo "  python3 $SCRIPT --tribunais TRF1"
echo "  python3 $SCRIPT --sem-arquivo"
