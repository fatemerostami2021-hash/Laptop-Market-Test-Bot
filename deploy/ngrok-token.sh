#!/usr/bin/env bash
set -euo pipefail
read -rsp "Paste ngrok authtoken, then Enter: " INPUT; echo
TOKEN=$(printf '%s' "$INPUT" | tr -d '\r' | awk '{print $NF}' | tr -cd 'A-Za-z0-9_')
echo "Token length: ${#TOKEN}"
[ ${#TOKEN} -ge 40 ] || { echo "Too short: not pasted correctly."; exit 1; }
printf 'NGROK_AUTHTOKEN=%s\n' "$TOKEN" |
  ssh myserver 'cd ~/laptop-bot && cat > .env.new && { grep -v "^NGROK_AUTHTOKEN=" .env; cat .env.new; } > .env.tmp && mv .env.tmp .env && chmod 600 .env && rm .env.new && docker compose --profile public up -d ngrok && sleep 8 && docker compose --profile public logs --since 8s ngrok | tail -5 && docker compose --profile public ps ngrok --format "{{.Status}}"'
