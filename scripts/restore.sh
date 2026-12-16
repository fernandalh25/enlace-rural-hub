#!/usr/bin/env bash
# Restaura un respaldo en una base NUEVA. Nunca sobrescribe una base existente.
# Uso: scripts/restore.sh RESPALDO.dump [nombre_base_nueva]
set -euo pipefail

if [ $# -lt 1 ] || [ $# -gt 2 ] || [ ! -f "$1" ]; then
  echo "Uso: $0 RESPALDO.dump [nombre_base_nueva]" >&2
  exit 1
fi

archivo="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
base="${2:-restauracion_$(date +%Y%m%d_%H%M%S)}"
if ! [[ "$base" =~ ^[a-z_][a-z0-9_]{0,62}$ ]]; then
  echo "Error: usa solo minúsculas, números y guiones bajos en el nombre." >&2
  exit 1
fi

if [ -f "$archivo.sha256" ]; then
  (cd "$(dirname "$archivo")" && shasum -a 256 -c "$(basename "$archivo").sha256" >&2)
else
  echo "Aviso: no hay archivo .sha256; no se puede comprobar la integridad." >&2
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."

# createdb falla si la base ya existe, así que no se puede sobrescribir.
docker compose exec -T postgres sh -c \
  'exec createdb -U "$POSTGRES_USER" --template=template0 "$1"' sh "$base"

if ! docker compose exec -T postgres sh -c \
  'exec pg_restore -U "$POSTGRES_USER" -d "$1" --exit-on-error --single-transaction' \
  sh "$base" < "$archivo"; then
  # Solo se borra la base vacía que este script acaba de crear.
  docker compose exec -T postgres sh -c 'exec dropdb -U "$POSTGRES_USER" "$1"' sh "$base"
  echo "Error: no se pudo restaurar. La base actual no cambió." >&2
  exit 1
fi

echo "$base"
