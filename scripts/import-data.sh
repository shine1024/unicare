#!/bin/sh
# Restore a file made by export-data.sh into this PC's POC database.
# Usage: scripts/import-data.sh <file>
# Refuses to overwrite data that is already there. Stop scripts/run-poc.sh first.
set -eu
cd "$(dirname "$0")/.."
FILE="${1:?가져올 파일을 지정하세요: scripts/import-data.sh unicare-data-YYYYMMDD.enc}"
DB="${UNICARE_POC_DB:-unicare_poc}"
test -f .env || cp .env.example .env
psql() { docker compose --env-file .env exec -T db psql -U unicare -d "$1" -qAtc "$2"; }
docker compose --env-file .env up -d --wait db
if [ "$(psql unicare "SELECT 1 FROM pg_database WHERE datname = '$DB'")" = 1 ]; then
    rows="$(psql "$DB" "SELECT CASE WHEN to_regclass('customers') IS NULL THEN 0 ELSE (SELECT count(*) FROM customers) END")"
    [ "$rows" = 0 ] || { echo "${DB}에 이미 데이터가 있어 가져오지 않습니다. 덮어쓰려면 먼저 백업 후 DB를 지우세요." >&2; exit 1; }
fi
if [ -z "${UNICARE_BACKUP_PASSWORD:-}" ]; then
    [ -t 0 ] || { echo "암호를 입력받을 수 없습니다. 일반 터미널에서 실행하거나 UNICARE_BACKUP_PASSWORD를 지정하세요." >&2; exit 1; }
    stty -echo; printf '암호: '; read -r UNICARE_BACKUP_PASSWORD; stty echo; echo
fi
export UNICARE_BACKUP_PASSWORD
TMP="$(mktemp)"; trap 'rm -f "$TMP"' EXIT
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass env:UNICARE_BACKUP_PASSWORD -in "$FILE" -out "$TMP" 2>/dev/null \
    || { echo "암호가 틀렸거나 파일이 손상되었습니다." >&2; exit 1; }
psql unicare "DROP DATABASE IF EXISTS $DB WITH (FORCE)"
psql unicare "CREATE DATABASE $DB"
docker compose --env-file .env exec -T db pg_restore -U unicare -d "$DB" --no-owner --exit-on-error < "$TMP"
echo "가져왔습니다. 고객 $(psql "$DB" "SELECT count(*) FROM customers"), 환경 $(psql "$DB" "SELECT count(*) FROM assets"), 조치 $(psql "$DB" "SELECT count(*) FROM actions"), 취약점 $(psql "$DB" "SELECT count(*) FROM advisories")"
echo "scripts/run-poc.sh로 서비스를 시작하세요."
