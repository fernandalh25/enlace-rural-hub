#!/usr/bin/env bash
# Crea un respaldo con fecha, fuera del repositorio.
# Uso: scripts/backup.sh
# Carpeta: BACKUP_DIR (por defecto, ~/respaldos-enlace-rural-hub)
#
# El respaldo contiene datos personales y NO está cifrado.
set -euo pipefail
umask 077

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
destino="${BACKUP_DIR:-$HOME/respaldos-enlace-rural-hub}"
mkdir -p "$destino"
destino="$(cd "$destino" && pwd -P)"

case "$destino/" in
  "$raiz"/*)
    echo "Error: los respaldos no pueden guardarse dentro del repositorio público." >&2
    exit 1
    ;;
esac

cd "$raiz"
nombre="enlace_rural_$(date +%Y%m%d_%H%M%S)_$$.dump"
temporal="$destino/.$nombre.parcial"
trap 'rm -f "$temporal"' EXIT

docker compose exec -T postgres sh -c \
  'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$temporal"

# Comprueba que el archivo se pueda leer antes de darlo por válido.
docker compose exec -T postgres pg_restore --list < "$temporal" > /dev/null

mv "$temporal" "$destino/$nombre"
(cd "$destino" && shasum -a 256 "$nombre" > "$nombre.sha256")
echo "$destino/$nombre"
