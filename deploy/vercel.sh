#!/usr/bin/env bash
# Points the Vercel site at the server's ngrok address, then publishes it.
set -euo pipefail
SERVER=${SERVER:-myserver}
DOMAIN=$(ssh "$SERVER" "grep '^NGROK_DOMAIN=' ~/laptop-bot/.env | cut -d= -f2" | tr -d '\r')
[ -n "$DOMAIN" ] || { echo "Run deploy/go-public.sh first."; exit 1; }
cd web
node -e '
const fs = require("fs"), c = JSON.parse(fs.readFileSync("vercel.json"));
c.rewrites = [{ source: "/api/:path*", destination: `https://${process.argv[1]}/api/:path*` }];
fs.writeFileSync("vercel.json", JSON.stringify(c, null, 2) + "\n");
' "$DOMAIN"
npx vercel --prod
