#!/usr/bin/env bash
# Actualiza el servidor con el último commit. Se ejecuta desde la computadora,
# en la raíz del repositorio:  scripts/servidor/actualizar.sh
#
# 1. Copia el código del último commit y deja la carpeta del servidor idéntica a él
#    (borra lo que ya no existe). Conserva solo el .env del servidor.
# 2. Compila las imágenes nuevas.
# 3. Hace un respaldo de la base y aplica las migraciones pendientes.
# 4. Reinicia los servicios y comprueba que respondan.
set -euo pipefail
SERVIDOR="${SERVIDOR:-enlace-rural-hub}"
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

if [ -n "$(git status --porcelain)" ]; then
  echo "Hay cambios sin commit. Solo se sube el último commit; haz commit primero." >&2
  git status --short >&2
  exit 1
fi
commit="$(git rev-parse --short HEAD)"

temporal="$(mktemp -d)"
trap 'rm -rf "$temporal"' EXIT
git archive --format=tar HEAD | tar -x -C "$temporal"
rm -f "$temporal/docker-compose.override.yml"   # solo para desarrollo
echo "$commit" > "$temporal/VERSION"

echo "→ Copiando el commit $commit al servidor…"
rsync -az --delete --exclude=/.env "$temporal/" "$SERVIDOR:enlace-rural-hub/"

ssh "$SERVIDOR" bash -s <<'REMOTO'
set -euo pipefail
cd ~/enlace-rural-hub
echo "→ Compilando…"
docker compose build -q
echo "→ Respaldando la base…"
BACKUP_DIR="$HOME/respaldos" scripts/backup.sh
echo "→ Aplicando migraciones pendientes…"
# -T y </dev/null: sin esto, "run" lee el resto de este script como su entrada.
docker compose run -T --rm herramientas alembic upgrade head </dev/null
echo "→ Reiniciando servicios…"
docker compose up -d --wait --remove-orphans
dominio="$(grep '^DOMINIO=' .env | cut -d= -f2)"
curl -fsS "https://$dominio/api/salud" > /dev/null
echo "✓ Listo: https://$dominio (versión $(cat VERSION))"
REMOTO
