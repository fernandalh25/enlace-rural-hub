#!/usr/bin/env bash
# Se ejecuta EN EL SERVIDOR (lo llama actualizar.sh después de copiar el código):
# compila, respalda, migra, reinicia y comprueba.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
# El volumen de comprobantes es externo: se crea una sola vez y nunca se borra.
volumen="$(sed -n 's/^COMPROBANTES_VOLUME=//p' .env | tail -n 1)"
volumen="${volumen:-enlace_rural_hub_comprobantes}"
docker volume inspect "$volumen" > /dev/null 2>&1 || docker volume create "$volumen" > /dev/null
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
