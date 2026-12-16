#!/usr/bin/env bash
# Demo con DATOS REALES: una copia de la base original en otro proyecto de Compose, con
# volúmenes propios de PostgreSQL y de comprobantes. Usa el mismo docker-compose.yml y las
# mismas imágenes. De la base original solo lee un respaldo (scripts/backup.sh); nunca
# escribe en ella. Procedimiento: docs/presupuesto/demo.md.
#
#   scripts/demo.sh configurar                 crea .env.demo (fuera de Git) para llenar DEMO_*
#   scripts/demo.sh preparar [RESPALDO.dump]   crea la demo (sin respaldo, copia la original)
#   scripts/demo.sh restablecer --confirmar [--copia-nueva]
#                                              guarda la demo actual, la borra y la recrea
#   scripts/demo.sh actualizar                 respalda la demo, aplica migraciones y la prepara
#   scripts/demo.sh subir | bajar | estado | respaldar
#   scripts/demo.sh compose ARGUMENTOS...      cualquier comando de Compose sobre la demo
set -euo pipefail
umask 077

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$raiz"

PROYECTO=enlace-rural-hub-demo
VOL_DATOS=enlace_rural_hub_demo_pgdata
VOL_ARCHIVOS=enlace_rural_hub_demo_comprobantes
ENV_DEMO="$raiz/.env.demo"
CARPETA="${BACKUP_DIR:-$HOME/respaldos-enlace-rural-hub}/demo"
BASE="$CARPETA/base_actual.txt"   # ruta del respaldo del que se restaura la demo

error() { echo "Error: $*" >&2; exit 1; }

# Todo comando de Compose de la demo pasa por aquí: otro proyecto, otro archivo de
# variables y, siempre, los volúmenes de la demo (las variables del shell tienen prioridad
# sobre las del archivo, así nunca se monta el volumen original).
dc() {
  if grep -Eq '^(PGDATA_VOLUME|COMPROBANTES_VOLUME)=enlace_rural_hub_(pgdata|comprobantes)$' \
      "$ENV_DEMO" 2>/dev/null; then
    error "$ENV_DEMO apunta a un volumen de la base original"
  fi
  PGDATA_VOLUME="$VOL_DATOS" COMPROBANTES_VOLUME="$VOL_ARCHIVOS" \
    docker compose -p "$PROYECTO" --env-file "$ENV_DEMO" "$@"
}

existe_volumen() { docker volume inspect "$1" > /dev/null 2>&1; }

es_volumen_demo() {
  [ "$(docker volume inspect -f '{{ index .Labels "enlace.demo" }}' "$1" 2>/dev/null)" = "true" ]
}

crear_env() {
  [ -f "$ENV_DEMO" ] && return
  echo "Creando $ENV_DEMO (fuera de Git) con contraseñas nuevas..."
  cat > "$ENV_DEMO" <<VARS
# Demo con datos reales (scripts/demo.sh). No se sube a Git.
POSTGRES_DB=enlace_rural_demo
POSTGRES_USER=enlace_owner
POSTGRES_PASSWORD=$(openssl rand -hex 24)
APP_DB_PASSWORD=$(openssl rand -hex 24)
JWT_SECRET=$(openssl rand -hex 32)
FRONTEND_PORT=5174
POSTGRES_PORT=5434
API_PORT=8001
# Nunca los volúmenes de la base original.
PGDATA_VOLUME=$VOL_DATOS
COMPROBANTES_VOLUME=$VOL_ARCHIVOS
# Personas reales ligadas a las cuentas de prueba (id de integrantes). Deben tener ya ese rol.
DEMO_MESA=
DEMO_COORDINADOR=
DEMO_COORDINADOR_FAP=
DEMO_COORDINADOR_COMUNIDAD=
DEMO_VOLUNTARIADO=
# Periodo que se reabre en la copia y supuesto simulado de la proyección (solo demo).
DEMO_PERIODO=O26
DEMO_RECURSOS_COMPLEMENTARIOS=150000
VARS
}

valor_env() { sed -n "s/^$1=//p" "$ENV_DEMO" | tail -n 1; }

respaldo_original() {
  # Respaldo de la base original con el script de siempre (solo lectura).
  echo "Respaldando la base original..." >&2
  env -u PGDATA_VOLUME -u COMPROBANTES_VOLUME scripts/backup.sh | tail -n 1
}

restaurar() {
  local respaldo="$1"
  [ -f "$respaldo" ] || error "no existe el respaldo $respaldo"
  if [ -f "$respaldo.sha256" ]; then
    (cd "$(dirname "$respaldo")" && shasum -a 256 -c "$(basename "$respaldo").sha256" >&2)
  fi
  existe_volumen "$VOL_DATOS" && error "la demo ya existe. Usa: $0 restablecer --confirmar"
  existe_volumen "$VOL_ARCHIVOS" && error "el volumen $VOL_ARCHIVOS ya existe; revísalo antes de seguir"
  mkdir -p "$CARPETA"
  printf '%s\n' "$respaldo" > "$BASE"

  docker volume create --label enlace.demo=true "$VOL_DATOS" > /dev/null
  docker volume create --label enlace.demo=true "$VOL_ARCHIVOS" > /dev/null
  dc build -q
  dc up -d --wait postgres
  echo "Restaurando la copia..."
  dc exec -T postgres sh -c \
    'exec pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error --single-transaction' \
    < "$respaldo"
  # La marca que permite registros simulados y cuentas de prueba. La original no la tiene.
  dc exec -T postgres sh -c \
    'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -q -c "ALTER DATABASE \"$POSTGRES_DB\" SET enlace.entorno = '"'demo'"'"'
  # Comprobantes del mismo respaldo, si los tiene.
  if [ -f "$respaldo.comprobantes.tar" ]; then
    if [ -f "$respaldo.comprobantes.tar.sha256" ]; then
      (cd "$(dirname "$respaldo")" && shasum -a 256 -c "$(basename "$respaldo").comprobantes.tar.sha256" >&2)
    fi
    docker run --rm -i -v "$VOL_ARCHIVOS":/datos postgres:17 sh -c 'tar -C /datos -xf - && chown -R 1000:1000 /datos' \
      < "$respaldo.comprobantes.tar"
  fi
  dc --profile herramientas run --rm -T herramientas alembic upgrade head
  preparar_datos
  dc up -d --wait api frontend
  echo
  echo "Demo lista: http://127.0.0.1:$(valor_env FRONTEND_PORT)  (copia de $respaldo)"
}

# Solo en la copia: reabre el periodo, crea las cuentas de prueba y el supuesto simulado
# «Recursos complementarios estimados». La base original no cambia.
preparar_datos() {
  local args=(--periodo "$(valor_env DEMO_PERIODO)") opcion variable id
  [ -n "${args[1]}" ] || args=(--periodo O26)
  for par in mesa:DEMO_MESA coordinador:DEMO_COORDINADOR coordinador-fap:DEMO_COORDINADOR_FAP \
             coordinador-comunidad:DEMO_COORDINADOR_COMUNIDAD voluntariado:DEMO_VOLUNTARIADO; do
    opcion="${par%%:*}"; variable="${par#*:}"
    id="$(valor_env "$variable")"
    [ -n "$id" ] && args+=("--$opcion" "$id")
  done
  id="$(valor_env DEMO_RECURSOS_COMPLEMENTARIOS)"
  [ -n "$id" ] && args+=(--recursos-complementarios "$id")
  dc --profile herramientas run --rm -T herramientas python -m app.preparar_demo "${args[@]}"
}

respaldar_demo() {
  mkdir -p "$CARPETA"
  local nombre="$CARPETA/demo_$(date +%Y%m%d_%H%M%S)_$$.dump"
  dc exec -T postgres sh -c \
    'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$nombre.parcial"
  mv "$nombre.parcial" "$nombre"
  (cd "$CARPETA" && shasum -a 256 "$(basename "$nombre")" > "$(basename "$nombre").sha256")
  if existe_volumen "$VOL_ARCHIVOS"; then
    docker run --rm -v "$VOL_ARCHIVOS":/datos:ro postgres:17 tar -C /datos -cf - . > "$nombre.comprobantes.tar"
    (cd "$CARPETA" && shasum -a 256 "$(basename "$nombre").comprobantes.tar" > "$(basename "$nombre").comprobantes.tar.sha256")
  fi
  echo "Estado de la demo guardado en $nombre"
}

preparar() {
  crear_env
  local respaldo="${1:-}"
  if [ -z "$respaldo" ]; then
    respaldo="$(respaldo_original)"
  else
    respaldo="$(cd "$(dirname "$respaldo")" && pwd -P)/$(basename "$respaldo")"
  fi
  case "$respaldo" in "$raiz"/*) error "los respaldos no van dentro del repositorio" ;; esac
  restaurar "$respaldo"
}

restablecer() {
  local confirmar="" nueva=""
  for opcion in "$@"; do
    case "$opcion" in
      --confirmar) confirmar=1 ;;
      --copia-nueva) nueva=1 ;;
      *) error "opción desconocida: $opcion" ;;
    esac
  done
  if [ -z "$confirmar" ]; then
    echo "Esto guarda la demo actual en $CARPETA, la borra y la recrea desde la copia." >&2
    echo "La base original no cambia. Para seguir: $0 restablecer --confirmar [--copia-nueva]" >&2
    exit 1
  fi
  [ -f "$ENV_DEMO" ] || error "no hay $ENV_DEMO; usa: $0 preparar"
  for volumen in "$VOL_DATOS" "$VOL_ARCHIVOS"; do
    if existe_volumen "$volumen" && ! es_volumen_demo "$volumen"; then
      error "$volumen no tiene la etiqueta de la demo; no se borra"
    fi
  done
  local respaldo
  if [ -n "$nueva" ]; then
    respaldo="$(respaldo_original)"
  else
    [ -f "$BASE" ] || error "no se sabe de qué respaldo salió la demo; usa --copia-nueva"
    respaldo="$(cat "$BASE")"
  fi
  if existe_volumen "$VOL_DATOS"; then
    dc up -d --wait postgres
    respaldar_demo
  fi
  dc down
  for volumen in "$VOL_DATOS" "$VOL_ARCHIVOS"; do
    existe_volumen "$volumen" && docker volume rm "$volumen" > /dev/null
  done
  restaurar "$respaldo"
}

case "${1:-}" in
  configurar)
    crear_env
    echo "Llena DEMO_* en $ENV_DEMO con los id de las personas y después: $0 preparar"
    ;;
  preparar) shift; preparar "$@" ;;
  actualizar)
    existe_volumen "$VOL_DATOS" || error "la demo no existe; usa: $0 preparar"
    dc build -q
    dc up -d --wait postgres
    respaldar_demo
    dc --profile herramientas run --rm -T herramientas alembic upgrade head
    preparar_datos
    dc up -d --wait api frontend
    echo "Demo actualizada: http://127.0.0.1:$(valor_env FRONTEND_PORT)"
    ;;
  restablecer) shift; restablecer "$@" ;;
  subir)
    existe_volumen "$VOL_DATOS" || error "la demo no existe; usa: $0 preparar"
    dc up -d --wait
    echo "http://127.0.0.1:$(valor_env FRONTEND_PORT)"
    ;;
  bajar) dc down ;;
  respaldar)
    existe_volumen "$VOL_DATOS" || error "la demo no existe"
    dc up -d --wait postgres
    respaldar_demo
    ;;
  compose)
    shift
    [ -f "$ENV_DEMO" ] || error "no hay $ENV_DEMO; usa: $0 configurar"
    dc "$@"
    ;;
  estado)
    dc ps
    [ -f "$BASE" ] && echo "Copia de: $(cat "$BASE")"
    ;;
  *)
    sed -n '2,13p' "$0" >&2
    exit 1
    ;;
esac
