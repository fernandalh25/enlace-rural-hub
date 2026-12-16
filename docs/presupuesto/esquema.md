# Presupuesto: esquema de la base

Reutiliza `periodos`, `comunidades`, `microproyectos`, `integrantes`, `usuarios`,
`auditoria` e `importaciones`. El dinero es `NUMERIC(14,2)`, nunca float. Ninguna tabla da
permiso de DELETE al usuario de la API: las correcciones son ediciones auditadas o
reversos.

## Migración 0006: catálogo y configuración

```
comunidades ─┬─ comunidad_microproyectos ─┬─ microproyectos
             │                              │ (FK compuesta)
             └──────────── fondos ──────────┘   general: microproyecto_id NULL
                             ├── fondo_responsables ── integrantes   (historial)
                             └── fondos_periodo ───┐
periodos 1──0..1 presupuestos_semestrales ─────────┼─ vencimientos_cuota
                     │                             ├─ tarifas_transporte (versiones)
                     └── importaciones (tipo)      ├─ plan_transporte
                                                   ├─ rifas
                                                   ├─ gastos_operativos_config
                                                   └─ aperturas_caja (0..1)
```

| Tabla | Clave natural | Notas |
|---|---|---|
| `comunidad_microproyectos` | comunidad, MP | 10 combinaciones iniciales; `activo` |
| `fondos` | comunidad, MP (o general) | FK compuesta a la combinación; un general por comunidad |
| `fondo_responsables` | — | EXCLUDE: la misma persona no se repite en el mismo fondo y tiempo |
| `presupuestos_semestrales` | periodo | BORRADOR → APROBADO → CERRADO; las fechas siguen en `periodos` |
| `aperturas_caja` | periodo | Solo existe si Mesa la confirma; el desglose central/custodia va completo y cuadra |
| `vencimientos_cuota` | periodo, número | Fechas únicas; suma = cuota (lo valida el ETL y lo validará la API) |
| `tarifas_transporte` | periodo, comunidad, tipo, plazas, versión | Una sola vigente (`reemplazada_en` NULL); al cambiar se crea otra versión |
| `plan_transporte` | periodo, comunidad, tipo, plazas | Cantidades, no salidas con fecha |
| `rifas` | periodo, código | Fechas opcionales en orden |
| `fondos_periodo` | fondo, periodo | `arrastre_confirmado` NULL = por conciliar, no cero |
| `gastos_operativos_config` | periodo, código | `cantidad_semestre`: 6 meses o 0.5 de un pago anual |
| `importaciones.tipo` | — | `PUNTOS` (una completada por periodo) o `PRESUPUESTO` (se recarga en borrador) |

Las tablas que se editan llevan `version`, `creado_por`, `creado_en`, `actualizado_por` y
`actualizado_en`. Si `*_por` es NULL, el cambio lo hizo un proceso del sistema, como el ETL.

## Migración 0007: movimientos financieros

Todo efecto en el efectivo queda en **un solo libro** (`movimientos_caja`). Los demás
registros explican el porqué y el libro apunta a ellos, así un ingreso nunca se cuenta dos
veces. Los saldos se **calculan** con vistas; no hay columnas de saldo que puedan
desincronizarse.

```
cuotas_asignadas 1──* obligaciones *──* pagos   (por aplicaciones_pago)
        │               │   └─ ajustes_financieros ─┘
        │               └ periodo de ORIGEN         └ periodo de RECEPCIÓN
reportes_pago ──0..1 pagos ──0..1 movimientos_caja (solo origen CAJA)
ingresos ──1 movimientos_caja        gastos ──1 movimientos_caja
gastos 1──* asignaciones_gasto ─→ fondos_periodo | salidas_brigada | actividades | gastos_operativos
reembolsos ──0..1 gastos             asignaciones_fondo ─→ fondos_periodo (+ ingreso donativo)
actividades 1──* salidas_brigada     actividades ←── lotes_movimientos (Voluntariado)
rifas 1──* rifa_participaciones ←── ingresos (RIFA)
saldos_historicos ──0..1 pagos (al ligarse)
```

| Tabla | Para qué | Reglas en la base |
|---|---|---|
| `presupuestos_semestrales` (cambia) | `estado` BORRADOR/APROBADO (planeación) y `estado_financiero` ABIERTO/CERRADO, cada uno con quién y cuándo | Fecha obligatoria en cada transición |
| `actividades` | Brigadas y eventos de recaudación; la usan Voluntariado (`lotes_movimientos.actividad_id`) y Presupuesto | Fechas en orden; cancelar exige motivo |
| `salidas_brigada` | Una por comunidad y actividad: tipo, plazas, fechas, participantes, estado, tarifa y costo previsto (copia) y real | Doble ⇔ regreso posterior a la salida; costo real solo si se realizó |
| `cuotas_asignadas` | Cuota de cada persona por semestre: ORDINARIA, ULTIMA_BRIGADA, ESPECIAL o CUOTA_CERO | Una por persona y semestre; CUOTA_CERO ⇔ $0 |
| `obligaciones` | Lo que se debe, con el **periodo de origen**. Una por parcialidad en la ordinaria | Inmutable (sin UPDATE); FK compuesta a la cuota de la misma persona y semestre |
| `pagos` | Dinero recibido, con el **periodo de recepción** (puede faltar). HISTORICO: de una carga, sin fecha ni caja. CAJA: con fecha y un movimiento | `ck_pagos_origen`; un pago de caja sin movimiento o un histórico con movimiento fallan al confirmar |
| `aplicaciones_pago` | Qué parte de un pago cubre qué obligación, de cualquier semestre | Misma persona; ninguna obligación pagada de más ni pago aplicado de más |
| `ajustes_financieros` | REDONDEO, CANCELACION, CORRECCION (sobre una obligación) o SALDO_A_FAVOR (sobre un pago). Cambio con signo, motivo, quién y saldo anterior y posterior | El saldo anterior debe ser el real (fila bloqueada); `posterior = anterior + monto`; ningún saldo negativo; CANCELACION deja 0 |
| `reportes_pago` | Comprobante que sube el voluntario: PENDIENTE → VALIDADO / RECHAZADO | VALIDADO ⇔ un pago (único); RECHAZADO ⇔ motivo |
| `comprobantes` | Metadatos del archivo (hash, MIME, tamaño, ruta en el volumen privado) | Hash único: el mismo archivo no se registra dos veces; PDF/JPEG/PNG/WebP hasta 10 MB |
| `saldos_historicos` | Antecedentes de personas fuera del padrón; no suman a ningún total | Al ligarse, un saldo a favor se vuelve pago histórico |
| `rifa_participaciones` | Boletos asignados y vendidos, y estado (PENDIENTE, PARCIAL, CUMPLIDO) | No genera obligaciones. `cumplimiento_historico` ⇒ CUMPLIDO sin boletos vendidos |
| `rifas` (cambia) | `meta_recaudacion` opcional | — |
| `ingresos` | Rifa, donativo, venta de evento u otro | RIFA ⇔ rifa; VENTA_EVENTO ⇔ actividad; un movimiento vigente |
| `gastos` / `asignaciones_gasto` | Egresos y a qué se cargan | Las asignaciones suman el importe; un movimiento vigente |
| `reembolsos` | PENDIENTE → APROBADO (comprometido) → PAGADO (crea gasto) / RECHAZADO | PAGADO ⇔ gasto |
| `asignaciones_fondo` | Asignación adicional a un fondo: DONATIVO, REASIGNACION o CORRECCION | Un donativo no se asigna por más de lo recibido |
| `movimientos_caja` | Libro único: INGRESO, EGRESO, ENTREGA o DEVOLUCION, en CENTRAL o en la CUSTODIA de un responsable | Origen coherente con el tipo; un reverso copia el original |
| `claves_idempotencia` | Respuesta guardada por usuario y clave | — |
| `importaciones.tipo` (cambia) | Agrega `CUOTAS`: una carga completada por periodo | Índice único parcial |

**Vistas.** `saldos_obligaciones` (monto, ajustes, pagado y pendiente de cada obligación) y
`saldos_pagos` (aplicado y disponible, es decir, saldo a favor, de cada pago). El estado de
cuenta de la API se arma con ellas:

- *Adeudos anteriores*: pendiente de obligaciones de otros semestres.
- *Cuota actual*: pendiente de obligaciones del semestre en curso.
- *Pagos realizados*: los pagos, con su periodo de recepción.
- *Saldo a favor*: suma de `disponible`.
- *Saldo pendiente total*: adeudos menos saldo a favor.

**Entregas a responsables.** Son movimientos ENTREGA y DEVOLUCION ligados a un fondo. No
cambian el disponible del fondo: el gasto se cuenta una sola vez, al registrarse.

**Reglas diferidas.** Las que dependen de varias filas (movimiento obligatorio, suma de
asignaciones, saldos no negativos) corren al confirmar la transacción. Así, un servicio
puede crear el gasto, su movimiento y sus asignaciones en cualquier orden.

**Datos simulados.** `actividades`, `salidas_brigada`, `comprobantes`, `pagos`,
`reportes_pago`, `ingresos`, `gastos`, `reembolsos`, `asignaciones_fondo` y
`movimientos_caja` tienen `simulado`. Un trigger solo acepta `true` si la base está marcada
como demo (`ALTER DATABASE … SET enlace.entorno = 'demo'`, lo hace `scripts/demo.sh`). Un
pago histórico nunca es simulado.

**Permisos.** Sin DELETE en ninguna tabla. Obligaciones, ajustes, asignaciones y el libro
de caja solo aceptan INSERT. En pagos, aplicaciones e ingresos solo se actualiza la
anulación; en reportes y reembolsos, el estado y la revisión. Las funciones que bloquean
filas corren como el propietario (`SECURITY DEFINER`), así la API no necesita UPDATE.

**Resultado de un evento.** Es una consulta: ingresos menos egresos ligados a la
actividad. No se guarda.

## Migración 0008: planeación, revisiones y supuestos

Solo agrega columnas, tablas y reglas; los datos existentes no cambian.

| Tabla | Cambio | Reglas en la base |
|---|---|---|
| `vencimientos_cuota` | `reemplazado_en`: una parcialidad que cambia se reemplaza por otra versión, igual que las tarifas. Así cambia también el número de parcialidades sin borrar filas, y las obligaciones siguen ligadas a la versión con la que se crearon | Una sola vigente por número y por fecha (índices únicos parciales) |
| `revisiones_presupuesto` | Aprobación, revisión extraordinaria o cierre: número, tipo, motivo, **línea base** (JSON con las cifras de la proyección, el dinero como texto) y cambios | Número único por semestre; motivo obligatorio salvo en la aprobación; solo INSERT |
| `salidas_brigada` | `precio_confirmado_en/por` (precio acordado con el proveedor: una tarifa nueva ya no lo cambia) y `excepcion_cupo_motivo/por` (realizada con menos del cupo mínimo, autorizada por Mesa) | Cada par completo o vacío; la excepción solo en una salida realizada |
| `asignaciones_gasto` | Índice por salida | **Un solo pago de transporte vigente por salida** (regla diferida que bloquea la salida) |
| `supuestos_proyeccion` | Supuestos de la proyección, como «Recursos complementarios estimados». No son dinero: no crean movimientos, ingresos ni pagos | Siempre `simulado`; el trigger de entorno impide que existan fuera de la base de demo. Sin DELETE: se desactivan con `activo` |
