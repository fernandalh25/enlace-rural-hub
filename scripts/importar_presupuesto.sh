#!/usr/bin/env bash
# Revisa o carga la configuración del presupuesto de un semestre (.xlsx).
# Uso: scripts/importar_presupuesto.sh RUTA_DEL_ARCHIVO [--aplicar] [--actualizar]
#
# Igual que scripts/importar.sh: el archivo entra por stdin (sin montar carpetas),
# el reporte se guarda junto al archivo, fuera del repositorio, y con --aplicar se
# hace un respaldo antes de escribir. Docs: docs/presupuesto/formato_carga.md.
set -euo pipefail
umask 077

if [ $# -lt 1 ] || [ ! -f "$1" ]; then
  echo "Uso: $0 RUTA_DEL_ARCHIVO [--aplicar] [--actualizar]" >&2
  exit 1
fi
archivo="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
shift
opciones=()
aplicar=""
for opcion in "$@"; do
  case "$opcion" in
    --aplicar) aplicar=1; opciones+=("$opcion") ;;
    --actualizar) opciones+=("$opcion") ;;
    *) echo "Opción desconocida: $opcion" >&2; exit 1 ;;
  esac
done

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
case "$archivo" in
  "$raiz"/*)
    echo "Error: los archivos de datos no deben estar dentro del repositorio." >&2
    exit 1
    ;;
esac
cd "$raiz"

if [ -n "$aplicar" ]; then
  echo "Creando respaldo antes de cargar..."
  scripts/backup.sh
fi

etiqueta="revision"
[ -n "$aplicar" ] && etiqueta="carga"
reporte="${archivo%.*}-${etiqueta}-$(date +%Y%m%d_%H%M%S).txt"

set +e
docker compose --profile herramientas run --rm -T herramientas \
  python -m app.etl_presupuesto --archivo - ${opciones[@]+"${opciones[@]}"} < "$archivo" 2>&1 \
  | tee "$reporte"
estado=${PIPESTATUS[0]}
set -e
echo
echo "Reporte guardado en: $reporte"
exit "$estado"
