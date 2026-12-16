#!/usr/bin/env bash
# Revisión de privacidad antes de cualquier push (el repositorio es público).
#
#   scripts/verificar_privacidad.sh [--sin-base]
#
# Revisa el árbol de trabajo (archivos rastreados y nuevos no ignorados) y TODO el
# historial de Git:
#   1. archivos prohibidos: .env (salvo .env.example), Excel, CSV, PDF, respaldos, llaves y
#      carpetas de datos, comprobantes o respaldos;
#   2. nombres de integrantes y correos de cuentas reales, y las cifras financieras reales
#      (totales de cuotas, pagos y adeudos; cuota, tarifas, gastos y fondos con sus sumas;
#      conciliaciones de las importaciones y proyección de la demo), leídos de la base local;
#   3. valores secretos de .env y .env.demo (contraseñas, JWT, tokens);
#   4. llaves privadas y tokens con formato conocido.
# Nunca imprime lo que encuentra: solo commit, archivo y línea. Sale con 1 si hay algo.
# Con --sin-base omite el punto 2 (por ejemplo, si la base local no está encendida).
set -euo pipefail
umask 077

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$raiz"

privado="$(mktemp -d)"
trap 'rm -rf "$privado"' EXIT
patrones="$privado/patrones.txt"
: > "$patrones"
hallazgos=0

aviso() { echo "  $*"; hallazgos=$((hallazgos + 1)); }

# Archivos que nunca deben estar en Git. Única excepción: fixtures sintéticos de prueba.
PROHIBIDOS='(^|/)\.env($|\.)|\.(xlsx?|xlsm|ods|csv|tsv|pdf|dump|sql|sql\.gz|backup|bak|pem|key|p12|pfx|heic)$|(^|/)(data|datos|backups|respaldos|uploads|comprobantes|capturas)/'
PERMITIDOS='(^|/)\.env\.example$|^backend/tests/fixtures/[^/]*_sintetico\.xlsx$'

filtrar_prohibidos() { grep -E "$PROHIBIDOS" | grep -Ev "$PERMITIDOS" || true; }

echo "1. Archivos prohibidos"
while IFS= read -r archivo; do
  [ -n "$archivo" ] && aviso "árbol: $archivo"
done < <({ git ls-files; git ls-files --others --exclude-standard; } | sort -u | filtrar_prohibidos)
while IFS= read -r archivo; do
  [ -n "$archivo" ] && aviso "historial: $archivo"
done < <(git log --all --name-only --format= | sort -u | filtrar_prohibidos)

echo "2. Nombres y correos reales"
if [ "${1:-}" = "--sin-base" ]; then
  echo "  (omitido: --sin-base)"
elif ! docker compose exec -T postgres true 2> /dev/null; then
  echo "Error: la base local no está encendida (docker compose up -d) o usa --sin-base." >&2
  exit 2
else
  # Nombres completos (como se guardan y normalizados) y correos que no son de prueba.
  docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At' \
    > "$privado/base.txt" <<'SQL'
SELECT nombre FROM integrantes WHERE length(btrim(nombre)) >= 8
UNION SELECT nombre_normalizado FROM integrantes WHERE length(btrim(nombre_normalizado)) >= 8
UNION SELECT email FROM usuarios
    WHERE email NOT LIKE '%@demo.invalid' AND email NOT LIKE '%@example.com';
SQL
  echo "  $(wc -l < "$privado/base.txt" | tr -d ' ') nombres y correos para buscar (no se muestran)"
  cat "$privado/base.txt" >> "$patrones"
  # Cifras financieras reales, aunque no lleven nombres: totales por semestre (cuotas, pagos,
  # adeudos), la configuración (cuota, tarifas, gastos operativos, fondos) y sus sumas, las
  # conciliaciones guardadas en las importaciones y la proyección de la demo. Solo las de
  # $1,000 o más; las redondas (múltiplos de 100) solo si son sumas, porque como importe
  # suelto no identifican nada y abundan en el código (puertos, tiempos, ejemplos).
  recursos_demo="$(sed -nE 's/^DEMO_RECURSOS_COMPLEMENTARIOS=//p' .env.demo 2> /dev/null || true)"
  docker compose exec -T postgres sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -v recursos="$1"' _ "${recursos_demo:-150000}" \
    > "$privado/cifras.txt" <<'SQL'
WITH
  sueltos(v) AS (
    SELECT cuota_total FROM presupuestos_semestrales
    UNION SELECT monto FROM cuotas_asignadas
    UNION SELECT monto FROM pagos
    UNION SELECT monto FROM tarifas_transporte
    UNION SELECT costo_unitario FROM gastos_operativos_config
    UNION SELECT round(costo_unitario * cantidad_semestre, 2) FROM gastos_operativos_config
    UNION SELECT asignacion_nueva FROM fondos_periodo
  ),
  transporte AS (
    SELECT p.periodo_id, p.tipo_brigada, sum(t.monto * p.cantidad) AS v
    FROM plan_transporte p JOIN tarifas_transporte t USING (periodo_id, comunidad_id, tipo_brigada, plazas)
    WHERE t.reemplazada_en IS NULL GROUP BY 1, 2
  ),
  planeado AS (
    SELECT periodo_id, sum(v) AS v FROM (
      SELECT periodo_id, v FROM transporte
      UNION ALL SELECT periodo_id, round(costo_unitario * cantidad_semestre, 2) FROM gastos_operativos_config
      UNION ALL SELECT periodo_id, asignacion_nueva FROM fondos_periodo) x GROUP BY 1
  ),
  cuotas AS (SELECT periodo_id, sum(monto) AS v FROM cuotas_asignadas GROUP BY 1),
  sumas(v) AS (
    SELECT v FROM cuotas
    UNION SELECT sum(monto) FROM pagos WHERE anulado_en IS NULL GROUP BY periodo_recepcion_id
    UNION SELECT sum(pendiente) FROM saldos_obligaciones GROUP BY periodo_id
    UNION SELECT v FROM transporte
    UNION SELECT sum(v) FROM transporte GROUP BY periodo_id
    UNION SELECT sum(round(costo_unitario * cantidad_semestre, 2)) FROM gastos_operativos_config GROUP BY periodo_id
    UNION SELECT sum(fp.asignacion_nueva) FROM fondos_periodo fp GROUP BY fp.periodo_id
    UNION SELECT sum(fp.asignacion_nueva) FROM fondos_periodo fp JOIN fondos f ON f.id = fp.fondo_id
          GROUP BY fp.periodo_id, f.tipo
    UNION SELECT v FROM planeado
    UNION SELECT c.v + :recursos FROM cuotas c
    UNION SELECT c.v + :recursos - p.v FROM cuotas c JOIN planeado p USING (periodo_id)
    UNION SELECT e.value::numeric FROM importaciones i,
          LATERAL jsonb_each_text(coalesce(i.reporte -> 'reconciliacion', '{}') || coalesce(i.reporte -> 'totales', '{}')) e
          WHERE e.value ~ '^-?[0-9]+(\.[0-9]+)?$'
  )
SELECT round(abs(v), 2) FROM sueltos WHERE abs(v) >= 1000 AND abs(v) % 100 <> 0
UNION SELECT round(abs(v), 2) FROM sumas WHERE abs(v) >= 1000;
SQL
  # Cada cifra se busca como palabra, con y sin centavos y con y sin separador de miles.
  awk '{ entero = $1; sub(/\..*/, "", entero); centavos = $1; sub(/^[^.]*\.?/, "", centavos)
         if (centavos == "") centavos = "00"
         miles = entero; while (miles ~ /[0-9]{4}(,|$)/) sub(/[0-9]{3}(,|$)/, ",&", miles)
         sub(/,$/, "", miles); gsub(/,,/, ",", miles)
         print entero "." centavos; print miles "." centavos
         if (centavos == "00") { print entero; print miles } else { print entero "." substr(centavos, 1, 1) } }' \
    "$privado/cifras.txt" | sort -u > "$privado/numeros.txt"
  echo "  $(wc -l < "$privado/cifras.txt" | tr -d ' ') cifras financieras para buscar (no se muestran)"
fi

echo "3. Secretos de .env"
for archivo in .env .env.demo backend/.env; do
  [ -f "$archivo" ] || continue
  sed -nE 's/^[A-Z0-9_]*(PASSWORD|SECRET|TOKEN|KEY)[A-Z0-9_]*=//p' "$archivo" \
    | sed -E "s/^['\"]//; s/['\"]$//" | awk 'length($0) >= 8' >> "$patrones"
done
# Los valores de ejemplo no son secretos.
if [ -f .env.example ]; then
  sed -nE 's/^[A-Z0-9_]+=//p' .env.example | sed -E "s/^['\"]//; s/['\"]$//" \
    | awk 'length($0) >= 8' > "$privado/ejemplo.txt"
  grep -vxFf "$privado/ejemplo.txt" "$patrones" > "$privado/limpio.txt" || true
  mv "$privado/limpio.txt" "$patrones"
fi
grep -v '^[[:space:]]*$' "$patrones" | sort -u > "$privado/unicos.txt" || true
mv "$privado/unicos.txt" "$patrones"
echo "  $(wc -l < "$patrones" | tr -d ' ') valores en total para buscar"

# Quita el contenido de cada coincidencia: deja `archivo:línea` o `commit:archivo:línea`.
sin_contenido() { cut -d: -f"$1"; }
commit_corto() { awk -F: '{ print substr($1, 1, 10) ":" $2 ":" $3 }'; }

# Los archivos de bloqueo están llenos de hashes y versiones: solo dan falsos positivos.
SIN_BLOQUEOS=(':(exclude)*.lock' ':(exclude)*package-lock.json')

buscar() {  # $1 = opciones de git grep para los patrones; después, rutas (pathspecs)
  local opciones="$1"
  shift
  while IFS= read -r lugar; do
    [ -n "$lugar" ] && aviso "árbol: $lugar"
  done < <(git grep --untracked -I -n $opciones -- "$@" 2> /dev/null | sin_contenido 1,2 | sort -u || true)
  for commit in $(git rev-list --all); do
    while IFS= read -r lugar; do
      [ -n "$lugar" ] && aviso "historial: $lugar"
    done < <(git grep -I -n $opciones "$commit" -- "$@" 2> /dev/null | commit_corto | sort -u || true)
  done
}

echo "   Buscando nombres, correos y secretos en el árbol y el historial"
if [ -s "$patrones" ]; then
  buscar "-i -F -f $patrones"
fi
if [ -s "$privado/numeros.txt" ]; then
  echo "   Buscando cifras financieras reales (sin archivos de bloqueo de dependencias)"
  buscar "-w -F -f $privado/numeros.txt" "${SIN_BLOQUEOS[@]}"
fi

echo "4. Llaves y tokens con formato conocido"
printf '%s\n' \
  '-----BEGIN [A-Z ]*PRIVATE KEY-----' 'ghp_[A-Za-z0-9]{36}' 'github_pat_[A-Za-z0-9_]{40,}' \
  'AKIA[0-9A-Z]{16}' 'sk-ant-[A-Za-z0-9_-]{20,}' 'xox[baprs]-[A-Za-z0-9-]{10,}' \
  > "$privado/formatos.txt"
buscar "-E -f $privado/formatos.txt"

echo
if [ "$hallazgos" -gt 0 ]; then
  echo "Se encontraron $hallazgos posibles datos sensibles. No hagas push hasta revisarlos."
  exit 1
fi
echo "Sin hallazgos: ni archivos prohibidos, ni nombres, correos o secretos en el árbol o el historial."
