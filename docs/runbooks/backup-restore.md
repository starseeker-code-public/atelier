# Runbook: Postgres backup & restore drill

## What runs automatically
`atelier-prod-backup` (see `infra/compose/docker-compose.prod.yml`) executes
`infra/backup/backup.sh` daily: a custom-format compressed `pg_dump` of the
`atelier` database onto the `backups` volume, pruned after
`BACKUP_RETENTION_DAYS` (default 14). Offsite: point restic at the volume
(Hearth backup playbook) — local dumps alone are not a backup strategy.

## Verify a backup exists
```bash
docker exec atelier-prod-backup ls -lh /backups | tail -5
```

## Restore drill (run quarterly; required before the first live-mode order)
1. Create a scratch database:
   ```bash
   docker exec atelier-prod-postgres createdb -U atelier atelier_restore_drill
   ```
2. Restore the newest dump into it:
   ```bash
   docker exec atelier-prod-backup sh -c \
     'pg_restore --host postgres --username atelier --dbname atelier_restore_drill \
        --no-owner "$(ls -t /backups/atelier-*.dump | head -1)"'
   ```
3. Sanity-check the restored data:
   ```bash
   docker exec atelier-prod-postgres psql -U atelier -d atelier_restore_drill -c \
     "SELECT (SELECT count(*) FROM tenants) AS tenants,
             (SELECT count(*) FROM orders) AS orders,
             (SELECT count(*) FROM audit_logs) AS audit_rows;"
   ```
   Counts must match production within the backup window.
4. Drop the scratch database:
   ```bash
   docker exec atelier-prod-postgres dropdb -U atelier atelier_restore_drill
   ```
5. Record the drill date + dump filename in the ops log.

## Full disaster recovery (data volume lost)
1. `docker compose -f infra/compose/docker-compose.prod.yml up -d postgres`
2. Recreate roles/db (fresh volume auto-creates `atelier`/`atelier` db from env).
3. `pg_restore` the newest dump into `atelier` (as above, dbname `atelier`).
4. `docker compose ... run --rm migrate` — brings the schema to head if the
   dump predates recent migrations (the app role + RLS live in migrations,
   and `pg_restore` carries policies/grants from the dump).
5. Start the rest: `docker compose ... up -d`.
6. Reconcile with Stripe: compare recent `payments` rows against the Stripe
   dashboard for the outage window; `payment.orphaned_success` audit entries
   list anything needing manual refunds.
