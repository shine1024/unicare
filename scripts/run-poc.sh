#!/bin/sh
# Run the POC API and web server together against the local unicare_poc database. Ctrl+C stops both.
set -eu
cd "$(dirname "$0")/.."
test -f .env || cp .env.example .env
chmod 600 .env
grep -q '^UNICARE_LOCAL_TOKEN_AGENT=' .env || printf '\nUNICARE_LOCAL_TOKEN_AGENT=%s\n' "$(openssl rand -hex 24)" >> .env
value() { sed -n "s/^$1=//p" .env | tail -1; }
UNICARE_DATABASE_URL="$(value UNICARE_DATABASE_URL | sed 's#/[^/]*$##')/${UNICARE_POC_DB:-unicare_poc}"
UNICARE_LOCAL_TOKEN_AGENT="$(value UNICARE_LOCAL_TOKEN_AGENT)"
UNICARE_LOCAL_TOKEN_ADMIN="$(openssl rand -hex 24)"
UNICARE_LOCAL_AUTH=1
export UNICARE_DATABASE_URL UNICARE_LOCAL_TOKEN_AGENT UNICARE_LOCAL_TOKEN_ADMIN UNICARE_LOCAL_AUTH
docker compose --env-file .env up -d --wait db
.venv/bin/python -m alembic upgrade head
trap 'trap - INT TERM; kill 0' INT TERM
.venv/bin/python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000 2>&1 | sed -l 's/^/[API] /' &
npm --prefix apps/web run dev -- --host 127.0.0.1 --port 5173 --strictPort 2>&1 | sed -l 's/^/[WEB] /'
