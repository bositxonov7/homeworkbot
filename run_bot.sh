#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BOT_DIR="${BOT_DIR:-$SCRIPT_DIR}"
LOCK_FILE="$BOT_DIR/bot.lock"
LOG_FILE="$BOT_DIR/bot_service.log"
PYTHON_BIN="$BOT_DIR/venv/bin/python"

[ -x "$PYTHON_BIN" ] || PYTHON_BIN="python3"

cd "$BOT_DIR" || exit 1

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "Bot allaqachon ishlab turibdi."
  exit 0
fi

{
  echo "========================================"
  echo "Bot xizmati boshlandi: $(date)"
  echo "========================================"
} >> "$LOG_FILE"

while true; do
  "$PYTHON_BIN" "$BOT_DIR/bot.py" >> "$LOG_FILE" 2>&1
  EXIT_CODE=$?
  echo "Bot to'xtadi (kod: $EXIT_CODE). 5 soniyadan so'ng qayta ishga tushadi: $(date)" >> "$LOG_FILE" 2>&1
  sleep 5
done
