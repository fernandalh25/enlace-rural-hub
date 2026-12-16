#!/usr/bin/env bash
# Crea un respaldo con fecha, fuera del repositorio: la base (.dump) y los comprobantes
# (.dump.comprobantes.tar, el volumen de archivos), cada uno con su .sha256.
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

# Comprobantes de pago y facturas: el volumen completo, de solo lectura.
volumen="${COMPROBANTES_VOLUME:-enlace_rural_hub_comprobantes}"
if docker volume inspect "$volumen" > /dev/null 2>&1; then
  archivos="$nombre.comprobantes.tar"
  docker run --rm -v "$volumen":/datos:ro postgres:17 tar -C /datos -cf - . > "$destino/.$archivos.parcial"
  mv "$destino/.$archivos.parcial" "$destino/$archivos"
  (cd "$destino" && shasum -a 256 "$archivos" > "$archivos.sha256")
else
  echo "Aviso: no existe el volumen $volumen; el respaldo no incluye comprobantes." >&2
fi
echo "$destino/$nombre"
