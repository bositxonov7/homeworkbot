#!/bin/bash
# Homework Bot 24/7 auto-restart runner
BOT_DIR="/home/kali/.gemini/antigravity/scratch/homework_bot"
LOCK_FILE="$BOT_DIR/bot.lock"
cd "$BOT_DIR" || exit 1

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
    echo "Bot allaqachon ishlab turibdi."
    exit 0
fi

echo "========================================" >> bot_service.log
echo "Bot xizmati boshlandi: $(date)" >> bot_service.log
echo "========================================" >> bot_service.log

while true; do
    "$BOT_DIR/venv/bin/python" "$BOT_DIR/bot.py" >> "$BOT_DIR/bot_service.log" 2>&1
    EXIT_CODE=$?
    echo "Bot to'xtadi (kod: $EXIT_CODE). 5 soniyadan so'ng qayta ishga tushadi: $(date)" >> "$BOT_DIR/bot_service.log"
    sleep 5
done
