#!/usr/bin/env bash
# Stores the second bot's token on the server only, then restarts the bot with it.
set -euo pipefail
SERVER=${SERVER:-myserver}
read -rsp "token of the notification bot (hidden): " TOKEN; echo
[[ $TOKEN =~ ^[0-9]+:[A-Za-z0-9_-]{30,}$ ]] || { echo "That does not look like a bot token."; exit 1; }
printf 'NOTIFY_BOT_TOKEN=%s\n' "$TOKEN" |
  ssh "$SERVER" 'cd ~/laptop-bot && cat > .env.new && { grep -v "^NOTIFY_BOT_TOKEN=" .env; cat .env.new; } > .env.tmp && mv .env.tmp .env && chmod 600 .env && rm .env.new && docker compose up -d bot'
echo "Done. Send /start to the notification bot once, so it may message you."
