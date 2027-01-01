#!/usr/bin/env bash
# Nightly encrypted Postgres backup for the GTM Suite stack.
# Install: see docs/DEPLOY.md, section "Backups". Cron (04:00 UTC, after the SEO tool's 03:30 job):
#   0 4 * * * /opt/gtm-suite/deploy/backup/pg-backup.sh >> /var/log/gtm-backup.log 2>&1
set -euo pipefail

APP_DIR="${GTM_APP_DIR:-/opt/gtm-suite}"
BACKUP_DIR="${GTM_BACKUP_DIR:-${APP_DIR}/backups}"
PASSPHRASE_FILE="${GTM_BACKUP_PASSPHRASE_FILE:-/root/.gtm_backup_passphrase}"
KEEP_DAYS="${GTM_BACKUP_KEEP_DAYS:-14}"
R2_DEST="${GTM_BACKUP_R2_DEST:-}"   # e.g. r2:seo-platform-backups/gtm-suite/  (leave empty to keep local only)

TIMESTAMP="$(date -u +%Y-%m-%d_%H%M%S)"
OUT="${BACKUP_DIR}/gtm_suite_${TIMESTAMP}.sql.gz.enc"

[ -s "${PASSPHRASE_FILE}" ] || { echo "ERROR: passphrase file ${PASSPHRASE_FILE} missing" >&2; exit 1; }
mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

cd "${APP_DIR}/deploy"
docker compose -p gtm-suite exec -T gtm-db \
  pg_dump -U gtm -d gtm_suite --no-owner --no-privileges --clean --if-exists \
  | gzip -9 \
  | openssl enc -aes-256-cbc -pbkdf2 -iter 100000 -salt -pass "file:${PASSPHRASE_FILE}" \
  > "${OUT}.part"

if [ ! -s "${OUT}.part" ]; then
  rm -f "${OUT}.part"
  echo "ERROR: backup archive is empty" >&2
  exit 1
fi
mv "${OUT}.part" "${OUT}"
chmod 600 "${OUT}"

if [ -n "${R2_DEST}" ]; then
  rclone copy "${OUT}" "${R2_DEST}" --retries 3
fi

find "${BACKUP_DIR}" -name 'gtm_suite_*.sql.gz.enc' -mtime "+${KEEP_DAYS}" -delete
echo "[$(date -u)] backup ok: $(basename "${OUT}") ($(du -h "${OUT}" | cut -f1))${R2_DEST:+, copied to ${R2_DEST}}"
