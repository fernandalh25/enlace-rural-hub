#!/usr/bin/env bash
# Revisa o carga el archivo de un semestre (.xlsx, .xlsm o .csv).
# Uso: scripts/importar.sh RUTA_DEL_ARCHIVO [--aplicar]
#
# El archivo se envía por stdin al contenedor, sin montar carpetas.
# El reporte se guarda junto al archivo (fuera del repositorio) porque incluye
# nombres. Con --aplicar se hace un respaldo antes de escribir.
set -euo pipefail
umask 077

if [ $# -lt 1 ] || [ ! -f "$1" ]; then
  echo "Uso: $0 RUTA_DEL_ARCHIVO [--aplicar]" >&2
  exit 1
fi
archivo="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
modo="${2:-}"
if [ -n "$modo" ] && [ "$modo" != "--aplicar" ]; then
  echo "Opción desconocida: $modo" >&2
  exit 1
fi

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
case "$archivo" in
  "$raiz"/*)
    echo "Error: el archivo con datos personales no debe estar dentro del repositorio." >&2
    exit 1
    ;;
esac
cd "$raiz"

if [ "$modo" = "--aplicar" ]; then
  echo "Creando respaldo antes de importar..."
  scripts/backup.sh
fi

etiqueta="revision"
[ "$modo" = "--aplicar" ] && etiqueta="carga"
reporte="${archivo%.*}-${etiqueta}-$(date +%Y%m%d_%H%M%S).txt"

set +e
docker compose --profile herramientas run --rm -T herramientas \
  python -m app.importer --archivo - ${modo:+"$modo"} < "$archivo" 2>&1 | tee "$reporte"
estado=${PIPESTATUS[0]}
set -e
echo
echo "Reporte guardado en: $reporte"
exit "$estado"
