#!/usr/bin/env bash
# Respaldo diario en el servidor; conserva 14 días. Lo ejecuta cron:
#   15 3 * * * /home/ubuntu/enlace-rural-hub/scripts/servidor/respaldo_diario.sh
set -euo pipefail
export BACKUP_DIR="${BACKUP_DIR:-$HOME/respaldos}"
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
scripts/backup.sh >> "$BACKUP_DIR/registro.log" 2>&1
find "$BACKUP_DIR" -name 'enlace_rural_*.dump*' -mtime +14 -delete
