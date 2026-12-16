#!/usr/bin/env bash
# Revisa o carga la historia de cuotas y pagos de un semestre (.xlsx conciliado).
# Uso: scripts/importar_cuotas.sh RUTA [--aplicar] [--rifas-cumplidas | --sin-rifas] [--demo]
#
# Igual que scripts/importar.sh: el archivo entra por stdin (sin montar carpetas), el
# reporte se guarda junto al archivo, fuera del repositorio, y con --aplicar se hace un
# respaldo antes de escribir. Con --demo trabaja sobre la copia de la demo
# (scripts/demo.sh) en lugar de la base original. Docs: docs/presupuesto/formato_carga.md.
set -euo pipefail
umask 077

if [ $# -lt 1 ] || [ ! -f "$1" ]; then
  echo "Uso: $0 RUTA [--aplicar] [--rifas-cumplidas | --sin-rifas] [--demo]" >&2
  exit 1
fi
archivo="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
shift
opciones=()
aplicar=""
demo=""
for opcion in "$@"; do
  case "$opcion" in
    --aplicar) aplicar=1; opciones+=("$opcion") ;;
    --rifas-cumplidas|--sin-rifas) opciones+=("$opcion") ;;
    --demo) demo=1 ;;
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

if [ -n "$demo" ]; then
  compose() { scripts/demo.sh compose "$@"; }
  respaldar() { scripts/demo.sh respaldar; }
  entorno="demo"
else
  compose() { docker compose "$@"; }
  respaldar() { scripts/backup.sh; }
  entorno="original"
fi

if [ -n "$aplicar" ]; then
  echo "Creando respaldo de la base $entorno antes de cargar..."
  respaldar
fi

etiqueta="revision"
[ -n "$aplicar" ] && etiqueta="carga"
reporte="${archivo%.*}-cuotas-${entorno}-${etiqueta}-$(date +%Y%m%d_%H%M%S).txt"

set +e
compose --profile herramientas run --rm -T herramientas \
  python -m app.etl_cuotas --archivo - ${opciones[@]+"${opciones[@]}"} < "$archivo" 2>&1 \
  | tee "$reporte"
estado=${PIPESTATUS[0]}
set -e
echo
echo "Reporte guardado en: $reporte"
exit "$estado"
