#!/usr/bin/env bash
# Asks for the ngrok values and a new panel password, stores them on the server only.
set -euo pipefail
SERVER=${SERVER:-myserver}
read -rp "ngrok domain (like name.ngrok-free.app): " DOMAIN
read -rsp "ngrok authtoken (hidden): " TOKEN; echo
read -rsp "new panel password, 12+ characters (hidden): " PASS; echo
[ ${#PASS} -ge 12 ] || { echo "Password too short."; exit 1; }
HASH=$(printf '%s' "$PASS" | ssh "$SERVER" 'cd ~/laptop-bot && docker compose run --rm -T --no-deps panel python -c "import sys; from app.admin_web.passwords import make_password_hash as h; print(h(sys.stdin.read()))"' | tr -d '\r')
[ -n "$HASH" ] || { echo "Could not create the password hash."; exit 1; }
SECRET=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')
DOMAIN=${DOMAIN#https://}; DOMAIN=${DOMAIN%/}
printf "NGROK_DOMAIN=%s\nNGROK_AUTHTOKEN=%s\nPANEL_COOKIE_SECURE=true\nPANEL_PASSWORD_HASH='%s'\nPANEL_SESSION_SECRET=%s\n" "$DOMAIN" "$TOKEN" "$HASH" "$SECRET" |
  ssh "$SERVER" 'cd ~/laptop-bot && cat > .env.new && grep -vE "^(NGROK_DOMAIN|NGROK_AUTHTOKEN|PANEL_COOKIE_SECURE|PANEL_PASSWORD_HASH|PANEL_SESSION_SECRET)=" .env | cat - .env.new > .env.tmp && mv .env.tmp .env && chmod 600 .env && rm .env.new && docker compose --profile public up -d'
echo "Panel: https://$DOMAIN"
