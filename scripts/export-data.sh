#!/bin/sh
# Export the POC database to a password-protected file for moving to another PC.
# Usage: scripts/export-data.sh [file]   (default: unicare-data-YYYYMMDD.enc)
# The file holds real customer data: move it by USB or messenger, never through Git.
set -eu
cd "$(dirname "$0")/.."
DB="${UNICARE_POC_DB:-unicare_poc}"
OUT="${1:-unicare-data-$(date +%Y%m%d).enc}"
[ ! -e "$OUT" ] || { echo "${OUT} 파일이 이미 있습니다." >&2; exit 1; }
if [ -z "${UNICARE_BACKUP_PASSWORD:-}" ]; then
    [ -t 0 ] || { echo "암호를 입력받을 수 없습니다. 일반 터미널에서 실행하거나 UNICARE_BACKUP_PASSWORD를 지정하세요." >&2; exit 1; }
    stty -echo; printf '암호: '; read -r UNICARE_BACKUP_PASSWORD; printf '\n암호 확인: '; read -r again; stty echo; echo
    [ "$UNICARE_BACKUP_PASSWORD" = "$again" ] || { echo "암호가 서로 다릅니다." >&2; exit 1; }
fi
[ ${#UNICARE_BACKUP_PASSWORD} -ge 8 ] || { echo "암호는 8자 이상이어야 합니다." >&2; exit 1; }
export UNICARE_BACKUP_PASSWORD
umask 077
docker compose --env-file .env exec -T db pg_dump -U unicare -d "$DB" --format=custom --no-owner \
    | openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -pass env:UNICARE_BACKUP_PASSWORD -out "$OUT"
echo "내보냈습니다: $OUT ($(du -h "$OUT" | cut -f1)). 사무실 PC에서 scripts/import-data.sh $OUT"
