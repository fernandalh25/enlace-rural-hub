# Presupuesto: plan de implementación

Rama `modulo-presupuesto`. Cada etapa termina con la suite completa en verde, incluidas
las pruebas de Voluntariado y `alembic check`. Todo se hace en local; el servidor solo
cambia en la etapa 11.

| Etapa | Trabajo | Estado |
|---|---|---|
| 0 | Rama, línea base, respaldo de la base local | Hecha (15/12) |
| 1 | Migración 0006: combinaciones, fondos, responsables, configuración y `importaciones.tipo`. O26 cerrado en local | Hecha |
| 2 | ETL de configuración (`app.etl_presupuesto`) | Hecha. O26 cargado en borrador |
| 3 | **Entorno de demo con datos reales** (`scripts/demo.sh`): el mismo Compose y las mismas imágenes, con otro proyecto y volúmenes propios, restaurado desde un respaldo de la base original. Cinco cuentas de prueba. El entorno sintético pasa a `docker-compose.e2e.yml` (puerto 5175) | Hecha (15/12) |
| 4 | **Migración 0007**: movimientos financieros (ver [esquema](esquema.md)) | Hecha (15/12) |
| 5 | Cuota de O26 y sus parcialidades, por un comando auditado (no editando el Excel) | Hecha (15/12) |
| 6 | **ETL de cuotas reales** (`pagos_otonio_2026_conciliados.xlsx`): revisión, `--aplicar`, idempotencia, respaldo, auditoría y totales de control. Primero en la copia de demo y después en la base original | Hecha (15/12) |
| 7 | **API de planeación y transporte** ([api](api.md)): semestre, cuota versionada, aprobación con línea base, revisiones extraordinarias, cierre financiero, tarifas, plan, brigadas y salidas (precio confirmado, cancelación, excepción de cupo), pago semanal, proyección y supuestos de la demo. Migración 0008. Lotes de puntos ligados a la actividad. Demo con O26 abierto. Verificación de privacidad | Hecha (16/12) |
| 8 | API de cuotas, estado de cuenta, ajustes, comprobantes de pago, rifas, donativos y eventos ([api](api.md#etapas-8-y-9-cobranza-recaudación-fondos-y-caja)) | Hecha (16/12) |
| 9 | API de fondos, responsables, entregas, gastos, reembolsos, libro de caja y archivos privados. Los respaldos incluyen el volumen de comprobantes | Hecha (16/12) |
| 10 | Frontend: Mesa (tablero, planeación y simulación, cobranza, aprobaciones, brigadas, fondos, gastos, recaudación y caja), coordinación (sus fondos) y cada persona (su cuenta y sus reembolsos). Datos ficticios de presupuesto en `app.demo` y pruebas de Playwright | Hecha (16/12) |
| 11 | Transición al servidor real (ver abajo) | Hecha (16/12) |

## Diseño técnico decidido

- **Pagos históricos**: van en `pagos` con `origen = HISTORICO`, sin fecha y sin movimiento
  de caja; su periodo de recepción es O26. Cada columna `pago_N` del Excel es un pago y se
  aplica de la parcialidad más antigua a la más reciente.
- **Pagos nuevos** (`origen = CAJA`): siempre tienen fecha y un movimiento en el libro de
  caja. El periodo de recepción es el semestre en curso, o ninguno si no hay semestre: nunca
  se asigna a O26 por omisión.
- **Cuotas por persona** (`cuotas_asignadas`). Obligaciones:
  - Ordinaria: una por parcialidad configurada (O26: cuatro).
  - Especial: una sola, con la última fecha de vencimiento.
  - De $0: se registra la cuota y no se generan obligaciones.
- **Saldos**: se calculan (vistas `saldos_obligaciones` y `saldos_pagos`), no se guardan.
  Un pago se puede aplicar a obligaciones de cualquier semestre; lo no aplicado es saldo a
  favor y se arrastra.
- **Ajustes** (`ajustes_financieros`): el $1 de redondeo y los ajustes manuales de Mesa.
  Guardan el importe, el motivo, quién, cuándo y el saldo anterior y posterior. La base
  comprueba que el saldo anterior sea el real y que ningún saldo quede negativo.
- **Estados separados**: participación (`integrantes.activo`), cuenta (`usuarios.activo`)
  y finanzas. Desactivar no toca las finanzas. La proyección de ingresos solo cuenta a los
  integrantes activos.
- **Presupuesto**: `estado` (BORRADOR → APROBADO) para la planeación y `estado_financiero`
  (ABIERTO → CERRADO) para el cierre, independientes del periodo de Voluntariado.
- **Rifas**: participaciones por integrante, sin obligaciones. En O26, «cumplimiento
  histórico» para los integrantes de la carga, sin ingresos.
- **Antecedentes fuera del padrón** (`saldos_historicos`): nombre de origen, monto y periodo.
  Al ligarlo a un integrante se convierte en un pago histórico (saldo a favor).
- **Asignaciones a fondos**: `fondos_periodo.asignacion_nueva` es la base de la planeación.
  Los donativos que se asignan después van en `asignaciones_fondo`.
- **Archivos**: un volumen privado para los comprobantes (`enlace_rural_hub_comprobantes`,
  y uno propio en la demo). `scripts/backup.sh` y `scripts/demo.sh respaldar` guardan el
  volumen junto a cada respaldo de la base (`.comprobantes.tar` con su `.sha256`).
- **Datos simulados**: la columna `simulado` solo acepta `true` en una base marcada como demo
  (`enlace.entorno = 'demo'`); lo impide un trigger.
- **Sin datos inventados**: no se crean rifas, transportes, fechas, comprobantes ni
  movimientos de caja de O26 sin respaldo.
- **Revisiones** (`revisiones_presupuesto`): la aprobación, cada revisión extraordinaria y
  el cierre guardan la línea base (cifras de la proyección en JSON, con el dinero como
  texto). La proyección se calcula en cada consulta y se compara contra la más reciente.
- **Versión e idempotencia**: cada `PATCH`/`PUT` y cada transición lleva la `version`
  leída (409 si cambió). Los `POST` que crean brigadas, salidas o pagos exigen
  `Idempotency-Key` (`claves_idempotencia`).
- **Un pago por salida**: una regla de la base impide dos gastos de transporte vigentes
  para la misma salida; las salidas se bloquean al registrar el pago.
- **Supuestos** (`supuestos_proyeccion`): solo en la demo, siempre simulados; no son
  dinero.

## Transición al entorno real

Ensayada en local el 15/12 (0007 y cargas) y el 16/12 (0008): primero en la demo y
después en la base original, con los mismos totales de control en las dos. **Aplicada al
servidor el 16/12**, con estos pasos ([detalle](../despliegue.md#presupuesto-en-el-servidor-16122026)).
En el servidor O26 sigue abierto en Voluntariado: cerrarlo es una decisión pendiente.

1. Hacer un respaldo del servidor y restaurarlo en una base local nueva para ensayar.
2. Crear el volumen de comprobantes (`docker volume create enlace_rural_hub_comprobantes`)
   y comprobar que `client_max_body_size` (11 MB) llegue a la API detrás del proxy del
   servidor, si hay uno delante del Nginx del frontend.
3. En el ensayo y después en el servidor, cada paso con respaldo previo:
   1. `alembic upgrade head` (0006, 0007 y 0008).
   2. ETL de configuración: `scripts/importar_presupuesto.sh … --aplicar`.
   3. Cuota: `python -m app.admin configurar-cuota --periodo O26 --cuota <cuota>
      --parcialidades <p1,p2,p3,p4> --fechas <f1,f2,f3,f4> --aplicar` (los montos están en
      el archivo privado de Mesa).
   4. Cuotas: `scripts/importar_cuotas.sh … --rifas-cumplidas --aplicar`.
   5. Comparar el reporte con la hoja `control_importacion` del archivo privado
      (integrantes, cuotas, pagado, ajustes, pendiente y conteo por estado), y con la
      copia local ya verificada.
4. En el servidor: actualizar el código (`scripts/servidor/actualizar.sh`) antes del paso 3.
5. Decidir ahí el cierre de O26 en Voluntariado y crear las cuentas reales. Las cuentas de
   prueba, la reapertura de O26 y el supuesto de recursos complementarios son solo de la
   demo (`app.preparar_demo` se niega fuera de ella) y no se llevan al servidor.
6. Antes de cualquier push: `scripts/verificar_privacidad.sh` sin hallazgos.

## Pendientes de operación real

- Confirmar el calendario de Otoño, las fechas de la rifa y de los pagos a proveedores, las
  posibles penalizaciones por cancelación y los nombres reales de los servicios.
- Conciliar el saldo inicial de caja y los sobrantes por fondo (no se asumen en cero).
- Asignar responsables para Huehuetlilla PDC y Huehuetlilla FAP.
