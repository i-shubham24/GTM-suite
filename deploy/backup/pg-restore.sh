#!/usr/bin/env bash
# Restore a GTM Suite backup into the running gtm-db container.
# Usage: sudo deploy/backup/pg-restore.sh /opt/gtm-suite/backups/gtm_suite_2027-01-02_040000.sql.gz.enc
# WARNING: replaces the current database contents. Stop the worker first:
#   docker compose -p gtm-suite stop gtm-worker gtm-api
set -euo pipefail

FILE="${1:?usage: pg-restore.sh <backup.sql.gz.enc>}"
APP_DIR="${GTM_APP_DIR:-/opt/gtm-suite}"
PASSPHRASE_FILE="${GTM_BACKUP_PASSPHRASE_FILE:-/root/.gtm_backup_passphrase}"

[ -s "${FILE}" ] || { echo "ERROR: ${FILE} not found or empty" >&2; exit 1; }
read -r -p "This replaces the gtm_suite database with ${FILE}. Type RESTORE to continue: " ok
[ "${ok}" = "RESTORE" ] || { echo "Cancelled."; exit 1; }

cd "${APP_DIR}/deploy"
openssl enc -d -aes-256-cbc -pbkdf2 -iter 100000 -pass "file:${PASSPHRASE_FILE}" -in "${FILE}" \
  | gunzip \
  | docker compose -p gtm-suite exec -T gtm-db psql -U gtm -d gtm_suite -v ON_ERROR_STOP=1 -q
echo "Restore finished. Start the app again: docker compose -p gtm-suite start gtm-api gtm-worker"
