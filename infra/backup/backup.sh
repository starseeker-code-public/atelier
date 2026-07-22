#!/bin/sh
# Nightly pg_dump for Atelier (runs inside atelier-prod-backup).
# Dumps land on the `backups` volume; point restic (or Hearth's backup
# playbook) at that volume for offsite copies. Retention pruned locally.
set -eu

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="/backups/atelier-${STAMP}.dump"

pg_dump --host postgres --username atelier --dbname atelier \
    --format custom --compress 9 --file "${OUT}"

echo "atelier-backup: wrote ${OUT} ($(du -h "${OUT}" | cut -f1))"

# prune local dumps older than the retention window
find /backups -name 'atelier-*.dump' -mtime "+${BACKUP_RETENTION_DAYS:-14}" -delete
