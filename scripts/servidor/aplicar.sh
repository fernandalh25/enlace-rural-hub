#!/usr/bin/env bash
# Se ejecuta EN EL SERVIDOR (lo llama actualizar.sh después de copiar el código):
# compila, respalda, migra, reinicia y comprueba.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "→ Compilando…"
docker compose build -q
echo "→ Respaldando la base…"
BACKUP_DIR="$HOME/respaldos" scripts/backup.sh
echo "→ Aplicando migraciones pendientes…"
docker compose run -T --rm herramientas alembic upgrade head
echo "→ Reiniciando servicios…"
docker compose up -d --wait --remove-orphans
dominio="$(grep '^DOMINIO=' .env | cut -d= -f2)"
curl -fsS "https://$dominio/api/salud" > /dev/null
echo "✓ Listo: https://$dominio (versión $(cat VERSION))"
