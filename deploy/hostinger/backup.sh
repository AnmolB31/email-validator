#!/usr/bin/env bash
# Daily database backup (add to cron: 0 3 * * * cd /opt/vali-mail/deploy/hostinger && ./backup.sh)
set -euo pipefail
mkdir -p backups
# Customers' checks are left out: backups would otherwise keep them past ADMIN_DATA_DAYS
docker compose exec -T db pg_dump -U valimail --exclude-table-data=verifications valimail | gzip > "backups/valimail-$(date +%F).sql.gz"
find backups -name '*.sql.gz' -mtime +14 -delete
