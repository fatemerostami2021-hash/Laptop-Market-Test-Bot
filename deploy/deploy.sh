#!/usr/bin/env bash
# Uploads the code and (re)starts the containers. Touches only ~/laptop-bot.
set -euo pipefail
SERVER=${SERVER:-myserver}
tar czf - --exclude=__pycache__ app alembic alembic.ini requirements.txt Dockerfile docker-compose.yml .dockerignore \
  | ssh "$SERVER" 'mkdir -p ~/laptop-bot && tar xzf - -C ~/laptop-bot'
ssh "$SERVER" 'cd ~/laptop-bot && docker compose up -d --build && sleep 15 && docker compose ps && docker compose logs --tail 20 bot'
