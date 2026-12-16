#!/usr/bin/env bash
# Comprueba que los datos sobrevivan sin el contenedor y que un respaldo se pueda restaurar.
# Usa un proyecto, un volumen y datos ficticios temporales; no toca la base real.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

prueba="erh-prueba-$$-$(date +%s)"
export COMPOSE_PROJECT_NAME="$prueba" COMPOSE_FILE="docker-compose.yml"
export PGDATA_VOLUME="${prueba}-pgdata" COMPROBANTES_VOLUME="${prueba}-comprobantes"
export POSTGRES_DB="enlace_prueba" POSTGRES_USER="enlace_owner"
export POSTGRES_PASSWORD="solo_pruebas" APP_DB_PASSWORD="solo_pruebas_app"
export JWT_SECRET="solo-pruebas-no-usar-en-produccion-0123456789"
BACKUP_DIR="$(mktemp -d)"
export BACKUP_DIR

limpiar() {
  docker compose --profile herramientas down --remove-orphans > /dev/null 2>&1 || true
  docker volume rm "$PGDATA_VOLUME" "$COMPROBANTES_VOLUME" > /dev/null 2>&1 || true
  rm -rf "$BACKUP_DIR"
}
trap limpiar EXIT

consulta() { # base, SQL
  docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$1" -v ON_ERROR_STOP=1 -qAt -c "$2"
}

comparar() { # descripción, valor esperado, valor obtenido
  if [ "$2" != "$3" ]; then
    echo "FALLÓ: $1 (se esperaba '$2' y se obtuvo '$3')" >&2
    exit 1
  fi
  echo "OK: $1"
}

docker volume create "$PGDATA_VOLUME" > /dev/null
docker volume create "$COMPROBANTES_VOLUME" > /dev/null
docker compose up -d --wait postgres
docker compose run --build --rm herramientas alembic upgrade head

personas="SELECT count(*) FROM integrantes"
docker compose run --rm herramientas python -m app.demo > /dev/null
comparar "se cargan los datos de prueba" "13" "$(consulta "$POSTGRES_DB" "$personas")"
scripts/limpiar_demo.sh --confirmar > /dev/null
comparar "se borran los datos de prueba" "0" "$(consulta "$POSTGRES_DB" "$personas")"
comparar "se conservan O26 y sus reglas" "8" "$(consulta "$POSTGRES_DB" "SELECT count(*) FROM reglas_puntuacion")"

docker compose run --rm herramientas python -m app.demo > /dev/null
consulta "$POSTGRES_DB" "INSERT INTO usuarios (integrante_id, email, password_hash)
  SELECT id, 'real@example.com', 'x' FROM integrantes WHERE nombre = 'Voluntario Demo B'" > /dev/null
if scripts/limpiar_demo.sh --confirmar > /dev/null 2>&1; then
  echo "FALLÓ: se borraron datos aunque había una cuenta real" >&2
  exit 1
fi
comparar "con una cuenta real no se borra nada" "13" "$(consulta "$POSTGRES_DB" "$personas")"
consulta "$POSTGRES_DB" "DELETE FROM usuarios WHERE email = 'real@example.com'" > /dev/null
scripts/limpiar_demo.sh --confirmar > /dev/null

consulta "$POSTGRES_DB" "
  INSERT INTO integrantes (nombre, nombre_normalizado, comunidad_id)
  SELECT 'Persona Ficticia', 'persona ficticia', id FROM comunidades WHERE nombre = 'Saucillo';
  INSERT INTO usuarios (integrante_id, email, password_hash)
  SELECT id, 'ficticia@example.com', 'x' FROM integrantes;
  INSERT INTO integrante_periodos (integrante_id, periodo_id, puntos_iniciales, origen)
  SELECT i.id, p.id, 5, 'NUEVO' FROM integrantes i, periodos p;
  INSERT INTO movimientos_puntos
    (integrante_periodo_id, tipo_id, clase, cantidad, peso_aplicado, fecha_actividad, creado_por)
  SELECT ip.id, t.id, 'REGISTRO', 1, 0.7, '2026-09-12', u.id
  FROM integrante_periodos ip, tipos_movimiento t, usuarios u
  WHERE t.codigo = 'BRIGADA_SIMPLE';"

saldo="SELECT puntos_pendientes FROM saldos_puntos"
comparar "saldo inicial de la prueba" "4.30" "$(consulta "$POSTGRES_DB" "$saldo")"

docker compose rm --stop --force postgres
docker compose up -d --wait postgres
comparar "los datos siguen tras borrar el contenedor" "4.30" "$(consulta "$POSTGRES_DB" "$saldo")"

docker compose down -v
docker compose up -d --wait postgres
comparar "los datos siguen tras 'down -v'" "4.30" "$(consulta "$POSTGRES_DB" "$saldo")"

# Un comprobante ficticio en el volumen temporal, para comprobar que entra al respaldo.
docker run --rm -v "$COMPROBANTES_VOLUME":/datos postgres:17 sh -c 'echo ficticio > /datos/prueba.bin'
respaldo="$(scripts/backup.sh)"
comparar "el respaldo incluye los comprobantes" "./prueba.bin" \
  "$(tar -tf "$respaldo.comprobantes.tar" | grep prueba.bin)"
(cd "$(dirname "$respaldo")" && shasum -a 256 -c "$(basename "$respaldo").comprobantes.tar.sha256" > /dev/null)
echo "OK: el sha256 de los comprobantes coincide"
consulta "$POSTGRES_DB" "UPDATE integrante_periodos SET puntos_iniciales = 99"

# Simula la pérdida total del volumen TEMPORAL y la recuperación en una instalación nueva.
docker compose down
docker volume rm "$PGDATA_VOLUME" > /dev/null
docker volume create "$PGDATA_VOLUME" > /dev/null
docker compose up -d --wait postgres
scripts/restore.sh "$respaldo" recuperada > /dev/null

comparar "el respaldo recupera el saldo" "4.30" "$(consulta recuperada "$saldo")"
comparar "se recuperan los permisos" "t|f" "$(consulta recuperada "
  SELECT has_table_privilege('enlace_app', 'movimientos_puntos', 'INSERT'),
         has_table_privilege('enlace_app', 'movimientos_puntos', 'UPDATE')")"
comparar "se recupera el trigger" "1" "$(consulta recuperada "
  SELECT count(*) FROM pg_trigger WHERE tgname = 'tr_validar_movimiento_puntos'")"

if scripts/restore.sh "$respaldo" recuperada > /dev/null 2>&1; then
  echo "FALLÓ: restore.sh sobrescribió una base existente" >&2
  exit 1
fi
comparar "no se sobrescribe una base existente" "4.30" "$(consulta recuperada "$saldo")"

if BACKUP_DIR="$PWD/respaldos" scripts/backup.sh > /dev/null 2>&1; then
  echo "FALLÓ: se permitió un respaldo dentro del repositorio" >&2
  exit 1
fi
rmdir "$PWD/respaldos" 2> /dev/null || true
echo "OK: no se permiten respaldos dentro del repositorio"
echo "Todas las pruebas de persistencia pasaron."
