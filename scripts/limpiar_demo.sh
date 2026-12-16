#!/usr/bin/env bash
# Borra los datos ficticios de app.demo y deja la base como recién migrada.
# Antes hace un respaldo. No borra nada si encuentra datos reales: cuentas sin
# @demo.invalid, una importación real o personas sin cuentas de prueba.
# Uso: scripts/limpiar_demo.sh --confirmar
set -euo pipefail

if [ "${1:-}" != "--confirmar" ]; then
  echo "Esto borra todas las personas, cuentas y movimientos de la base." >&2
  echo "Si estás de acuerdo, ejecuta: $0 --confirmar" >&2
  exit 1
fi
cd "$(dirname "${BASH_SOURCE[0]}")/.."

echo "Creando respaldo..."
scripts/backup.sh

docker compose exec -T postgres sh -c \
  'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -q' <<'SQL'
BEGIN;
LOCK TABLE usuarios, importaciones, integrantes IN SHARE ROW EXCLUSIVE MODE;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM usuarios WHERE email NOT LIKE '%@demo.invalid') THEN
    RAISE EXCEPTION 'Hay cuentas reales. No se borró nada.';
  END IF;
  IF EXISTS (SELECT 1 FROM importaciones WHERE commit_sha <> 'DEMO') THEN
    RAISE EXCEPTION 'Hay una importación real. No se borró nada.';
  END IF;
  IF EXISTS (SELECT 1 FROM integrantes)
     AND NOT EXISTS (SELECT 1 FROM usuarios WHERE email LIKE '%@demo.invalid') THEN
    RAISE EXCEPTION 'Hay personas sin datos de prueba. No se borró nada.';
  END IF;
END $$;
TRUNCATE auditoria, cortes_importados, importaciones, movimientos_puntos,
         lotes_movimientos, integrante_periodos, integrante_microproyectos,
         integrante_roles, usuarios, integrantes,
         -- Presupuesto ficticio de app.demo: configuración, fondos y movimientos.
         presupuestos_semestrales, vencimientos_cuota, tarifas_transporte, plan_transporte,
         gastos_operativos_config, supuestos_proyeccion, revisiones_presupuesto,
         aperturas_caja, fondos, fondos_periodo, fondo_responsables, actividades,
         salidas_brigada, cuotas_asignadas, obligaciones, comprobantes, pagos,
         aplicaciones_pago, ajustes_financieros, reportes_pago, saldos_historicos, rifas,
         rifa_participaciones, ingresos, gastos, asignaciones_gasto, reembolsos,
         asignaciones_fondo, movimientos_caja, claves_idempotencia
  RESTART IDENTITY;
COMMIT;
SQL
echo "Datos de prueba borrados. Los catálogos, O26 y sus reglas se conservan."
echo "Los archivos del volumen de comprobantes no se tocan; app.demo no crea ninguno."
