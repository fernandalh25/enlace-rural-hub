# Presupuesto: formato de carga (ETL)

Carga la **configuración** de un semestre desde un `.xlsx`. No crea cuotas, pagos, gastos
ni salidas con fecha. Después de la carga, todo cambio se hace por la API; el Excel ya no
se sincroniza.

## Hojas

Encabezado en la fila 1, columnas en snake_case, sin celdas combinadas ni fórmulas. Se
rechazan hojas y columnas inesperadas. Las hojas que empiezan con `ref_` (por ejemplo, el
calendario de Primavera 2026) se reconocen y **nunca se cargan**.

| Hoja | Clave | Columnas |
|---|---|---|
| `semestres` | periodo (1 renglón) | periodo, nombre, moneda, cuota_total, num_parcialidades, saldo_inicial_mxn, cupo_minimo_demo, capacidad_habitual, fase_habilitada, naturaleza, fuente |
| `tarifas_transporte` | comunidad, tipo, plazas | …, tipo_brigada, plazas, costo_unitario_mxn, incluye_iva, fuente |
| `plan_transporte` | comunidad, tipo, plazas | …, cantidad_planeada, fuente |
| `vencimientos_cuotas` | número | numero_parcialidad, fecha_limite, monto_mxn, fuente |
| `rifas` | código | codigo_rifa, nombre, boletos_por_integrante, precio_boleto_mxn, fecha_anuncio, fecha_limite, fecha_rifa, fuente |
| `fondos` | comunidad, tipo, MP | tipo_fondo (general/microproyecto), microproyecto, asignacion_nueva_mxn, saldo_arrastre_mxn, fuente |
| `gastos_operativos` | código | codigo_concepto, concepto, periodicidad (mensual/anual/unica), costo_unitario_mxn, cantidad_semestre, fuente |

- `periodo`: `2026-O` o `O26`. Debe existir en la base.
- `fuente` es procedencia. Se guarda por hoja y renglón en `importaciones.reporte`.
- Una celda vacía es un valor **desconocido**, nunca cero.

## Uso

```bash
# Revisión (no escribe nada): conteos, errores, advertencias y conciliación
scripts/importar_presupuesto.sh ~/enlace-rural-hub-docs/modulo-presupuestos/presupuesto_enlace_rural.xlsx

# Carga, con respaldo previo
scripts/importar_presupuesto.sh RUTA.xlsx --aplicar

# Cambiar un presupuesto que sigue en borrador (muestra cada cambio)
scripts/importar_presupuesto.sh RUTA.xlsx --aplicar --actualizar
```

El archivo entra por stdin al contenedor `herramientas` (`python -m app.etl_presupuesto`).
El reporte se guarda junto al archivo, fuera del repositorio. El script rechaza archivos
que estén dentro del repositorio.

## Qué revisa

1. **Extracción** (Polars, motor calamine). Todo se lee como texto, con esquema explícito.
2. **Limpieza**: espacios y mayúsculas; alias de comunidades («Huehuetilla» →
   Huehuetlilla); `2026-O` → O26.
3. **Validación** (Pydantic v2):
   - Importes con 2 decimales y sin negativos; plazas 13 o 16; tipos simple o doble.
   - Fechas sin hora, en `AAAA-MM-DD` o como fecha de Excel.
   - Sin claves repetidas.
   - Vencimientos 1..n en orden, que suman exactamente la cuota.
   - Toda línea del plan tiene tarifa.
   - Cada fondo de MP usa una combinación activa.
   - Todos los renglones son del mismo periodo.
4. **Conciliación**: transporte, operación, fondos, total planeado e ingreso objetivo por
   integrante (cuota + rifas). Las cifras se muestran en la revisión y quedan en el reporte
   de la importación, no en el repositorio.
5. **Contra la base**: si ya hay un presupuesto, se compara campo por campo.
   - Si no hay cambios, el resultado es SIN_CAMBIOS.
   - Si hay cambios, se necesita `--actualizar`.
   - Si el presupuesto ya está APROBADO, se rechaza.
   - El ETL no quita filas: eso se hace desde la API.
6. **Responsables iniciales**: se proponen por cargo, solo para fondos sin historial.

Si hay un error, no se escribe nada y se deja constancia de la carga FALLIDA.

## Qué guarda

- Una fila en `importaciones` con `tipo = PRESUPUESTO`, el checksum y el reporte (sin nombres
  de personas). Repetir el mismo archivo no duplica datos y queda registrado como
  SIN_CAMBIOS.
- La configuración, en borrador.
- Una tarifa que cambia se **reemplaza** con una versión nueva; la anterior se conserva.
- Cada cambio queda en `auditoria`.
- **No se cargan** el saldo inicial ni los arrastres: aparecen como advertencias, porque
  alguien de Mesa debe confirmarlos.

**Después de la carga inicial, PostgreSQL es la fuente de verdad.** La cuota de O26 se
cambió con `app.admin configurar-cuota`, no en el Excel. Volver a correr este ETL
con el archivo anterior marcaría diferencias: no lo uses con `--actualizar` para O26.

## Cambiar la cuota de un semestre

```bash
docker compose --profile herramientas run --rm herramientas python -m app.admin \
    configurar-cuota --periodo O26 --cuota 2401 --parcialidades 600,600,600,601   # revisión (cifras de ejemplo)
# … y lo mismo con --aplicar para guardarlo (con versión y auditoría)
```

- Muestra la proyección antes y después: integrantes activos, ingreso esperado por cuotas
  e ingreso objetivo por integrante (cuota + rifas).
- Las parcialidades deben sumar la cuota. Sin `--fechas` se conservan las fechas vigentes
  (tantos montos como fechas); con `--fechas 2026-09-01,2026-10-01,…` cambian también las
  fechas y el número de parcialidades.
- Una parcialidad que cambia no se edita: se reemplaza por otra versión (migración 0008).
- Las obligaciones ya generadas **no cambian**: el comando dice cuántas hay y cada
  diferencia se corrige con un ajuste. Si ya hay cuotas asignadas, o si el presupuesto está
  aprobado, exige `--motivo`; aprobado, además guarda una revisión extraordinaria con la
  línea base nueva. Es el mismo servicio que `PUT /api/presupuesto/semestres/{periodo}/cuota`.

## Carga histórica de cuotas y pagos (`app.etl_cuotas`)

Para cargar **una sola vez** la historia financiera de un semestre a partir del archivo
conciliado por Mesa (O26: `pagos_otonio_2026_conciliados.xlsx`). El archivo nunca entra al
repositorio.

```bash
scripts/importar_cuotas.sh RUTA.xlsx --rifas-cumplidas                     # revisión
scripts/importar_cuotas.sh RUTA.xlsx --rifas-cumplidas --aplicar           # carga, con respaldo
scripts/importar_cuotas.sh RUTA.xlsx --rifas-cumplidas --demo [--aplicar]  # sobre la demo
```

### Hojas

| Hoja | Columnas | Uso |
|---|---|---|
| `saldos_cuotas` | `periodo`, `fila_padron`, `nombre`, `comunidad`, `microproyecto`, `rol`, `tipo_cuota`, `cuota_asignada`, `pago_1` … `pago_4`, `total_pagado`, `ajuste_liquidacion`, `deuda_pendiente`, `saldo_a_favor`, `estado`, y las columnas de conciliación (`nombre_en_pagos`, `comunidad_en_pagos`, `mp_en_pagos`, `fila_origen_pagos`, `pagado_total_original`, `deuda_original`, `nota_conciliacion`) | Una fila por integrante con cuota. Las de conciliación se leen y no se cargan |
| `saldo_historico` | `periodo`, `nombre`, `comunidad`, `microproyecto`, `cuota_original`, `pagado_original`, `saldo_a_favor`, `fila_origen_pagos`, `situacion`, `nota` | Antecedentes de personas fuera del padrón |
| `excluidos_demo` | `periodo`, `fila_padron`, `nombre`, `comunidad`, `microproyecto`, `motivo`, `accion` | Integrantes del padrón que no entran a la carga financiera |
| `control_importacion` | `Concepto`, `Valor / instrucción` | Totales de control |

`tipo_cuota`: ORDINARIA, ULTIMA_BRIGADA o CUOTA_CERO. `estado`: LIQUIDADO, PARCIAL,
SIN_PAGO o CUOTA_CERO. Una celda de pago vacía es 0 (no hubo pago).

### Qué revisa

1. **Cada fila** (Pydantic): los pagos suman `total_pagado`; cuota − pagado − ajuste =
   deuda − saldo a favor; no hay deuda y saldo a favor a la vez; CUOTA_CERO ⇔ $0; el
   `estado` corresponde a los montos; el ajuste de liquidación no pasa de $1 (uno mayor es
   un ajuste manual de Mesa).
2. **Periodo**: uno solo en todo el archivo; debe existir y tener presupuesto. La cuota
   ordinaria del archivo debe ser la del semestre, y las parcialidades deben sumarla.
3. **Padrón**: `fila_padron` se liga al integrante por la carga de puntos del semestre.
   Nombre, comunidad (con los mismos alias), microproyecto y rol deben coincidir. Cada fila
   del padrón debe estar en `saldos_cuotas` o en `excluidos_demo`, y solo en una.
4. **Saldos**: genera las obligaciones con las parcialidades del semestre, aplica los
   pagos de la más antigua a la más reciente y comprueba que el adeudo y el saldo a favor
   de cada persona sean los del archivo.
5. **Totales de control**: integrantes en el padrón, con cuota y excluidos; cuota
   ordinaria; número de cuotas de última brigada y de $0; cuotas asignadas; total pagado;
   ajustes; adeudo pendiente y saldo fuera del padrón. Cualquier diferencia es un error.
6. **Rifas**: si el semestre tiene rifas, hay que elegir `--rifas-cumplidas` (cumplimiento
   histórico de cada persona cargada, sin ingresos ni adeudos) o `--sin-rifas`.
7. **Una sola vez**: si el periodo ya tiene una carga de cuotas con el mismo archivo, no
   hace nada; con otro archivo, se rechaza.

Los mensajes de error identifican hoja, fila e integrante por número, nunca por nombre.

### Qué guarda

Todo ligado a una fila de `importaciones` con `tipo = CUOTAS`:

| Tabla | Qué contiene |
|---|---|
| `cuotas_asignadas` | Una por integrante de la carga |
| `obligaciones` | Una por parcialidad en las ordinarias y una en las especiales; la de $0 no tiene |
| `pagos` históricos | Uno por columna de pago distinta de cero, sin fecha ni caja |
| `aplicaciones_pago` | De la obligación más antigua a la más reciente |
| `ajustes_financieros` | Redondeos de $1 |
| `saldos_historicos` | Antecedentes pendientes de ligar |
| `rifa_participaciones` | Cumplimiento histórico |
| `movimientos_caja` | Ninguno: la historia no toca la caja |

Más un registro `IMPORTAR_CUOTAS` en `auditoria`. El periodo sigue cerrado en
Voluntariado.
