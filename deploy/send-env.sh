#!/usr/bin/env bash
# Builds the server's .env from your local one and copies it over. Nothing is printed.
set -euo pipefail
SERVER=${SERVER:-myserver}
if ssh "$SERVER" 'test -f ~/laptop-bot/.env'; then
  echo "The server already has a .env; it was left unchanged."; exit 0
fi
{
  grep -E '^(BOT_TOKEN|PANEL_USERNAME|PANEL_PASSWORD_HASH|PANEL_SESSION_SECRET|PANEL_ADMIN_TELEGRAM_ID)=' .env | tr -d '\r'
  echo "DB_PASSWORD=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
} | ssh "$SERVER" 'umask 077; mkdir -p ~/laptop-bot; cat > ~/laptop-bot/.env'
echo "Server .env created."
