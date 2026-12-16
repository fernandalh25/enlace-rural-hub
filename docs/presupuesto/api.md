# Presupuesto: API

Tres partes:

- **Etapa 7**: planeación, brigadas, transporte y proyección. Código en
  `backend/app/api/rutas/presupuesto.py`, con los servicios `presupuesto`, `brigadas`,
  `proyeccion` e `idempotencia`.
- **Etapas 8 y 9 para Mesa** ([abajo](#etapas-8-y-9-cobranza-recaudación-fondos-y-caja)):
  cobranza, recaudación, fondos, gastos, reembolsos y caja. Código en
  `backend/app/api/rutas/finanzas_mesa.py`, con los servicios `cobranza`, `recaudacion`,
  `fondos`, `tablero` y `archivos`.
- **Para cada persona** ([abajo](#para-cada-persona-apifinanzas)): `/api/finanzas`, con el
  código en `backend/app/api/rutas/finanzas.py`.

## Convenciones

Siguen las de la API de Voluntariado ([docs/api.md](../api.md)), con estas adiciones:

| Tema | Regla |
|---|---|
| Prefijo | `/api/presupuesto`, etiqueta «Presupuesto» en `/docs` |
| Periodo | En la ruta, por código: `/semestres/O26`. Patrón `^[OP]\d{2}$` |
| Permisos | Todo `/api/presupuesto` usa la dependencia `finanzas` (`puede_administrar_finanzas`: hoy, solo Mesa). Sin sesión: 401. Con otro rol: 403. Coordinación y voluntariado usan `/api/finanzas`, que solo devuelve lo propio y los fondos a su cargo (404 si el fondo no es suyo, para no revelar que existe) |
| Dinero | En JSON va como **texto decimal** con dos decimales (`"1234.50"`), nunca como número de punto flotante. En la entrada se acepta texto o número, con centavos como máximo. Los puntos de Voluntariado siguen siendo números |
| Ediciones simultáneas | Todo `PATCH`, `PUT` y transición lleva la `version` que se leyó. Si cambió: 409 «Alguien más lo cambió; vuelve a cargar» |
| Sin duplicados | Los `POST` que crean brigadas, salidas o mueven dinero (pagos, entregas de rifa, ingresos, eventos, entregas de efectivo, gastos, reembolsos, comprobantes de pago) exigen el encabezado `Idempotency-Key: <UUID>`. Con la misma clave y el mismo contenido devuelven la respuesta guardada; con otro contenido, 409 |
| Transiciones | Aprobar, revisar, cerrar, confirmar precio, cancelar y realizar son `POST` a un subrecurso. Repetir una transición ya hecha: 409 |
| Revisiones | Con el presupuesto **aprobado**, cambiar la cuota, una tarifa o el plan es una revisión extraordinaria: exige `motivo` y guarda una línea base nueva |
| Auditoría | Cada escritura deja un registro en `auditoria`, en la misma transacción |
| Errores | `{"detalle": "..."}`. Con varias reglas incumplidas: 422 con `{"detalle", "errores": [{"campo", "detalle"}]}` |
| Advertencias | Lo que no bloquea (día de la semana, salidas de más sobre el plan, precio distinto de la tarifa) va en `advertencias: [texto]` de una respuesta 2xx |
| Cálculos | Saldos, avance y proyección se calculan en cada consulta. No hay endpoint «recalcular» |
| Simulados | La API nunca crea registros simulados. Los supuestos de la demo los crea `app.preparar_demo` |

## Endpoints

| Método | Ruta | Para qué |
|---|---|---|
| GET | `/semestres` | Semestres con presupuesto |
| GET | `/semestres/{periodo}` | Configuración completa |
| PATCH | `/semestres/{periodo}` | Cupo mínimo, capacidad habitual y FASE |
| PUT | `/semestres/{periodo}/cuota` | Cuota y parcialidades (montos, fechas y número) |
| POST | `/semestres/{periodo}/aprobacion` | Aprobar la planeación y guardar la línea base |
| GET | `/semestres/{periodo}/revisiones` | Línea base de cada aprobación, revisión y cierre |
| POST | `/semestres/{periodo}/revisiones` | Revisión extraordinaria sin otro cambio |
| POST | `/semestres/{periodo}/cierre-financiero` | Cierre financiero |
| GET | `/semestres/{periodo}/tarifas` | Tarifas vigentes (`?historial=true`: también las reemplazadas) |
| PUT | `/semestres/{periodo}/tarifas/{comunidad_id}/{tipo}/{plazas}` | Crear o reemplazar una tarifa |
| GET | `/semestres/{periodo}/plan` | Plan de transporte y avance |
| PUT | `/semestres/{periodo}/plan/{comunidad_id}/{tipo}/{plazas}` | Cantidad planeada |
| GET | `/semestres/{periodo}/brigadas` | Brigadas con sus salidas |
| POST | `/brigadas` | Programar una brigada y sus salidas |
| GET | `/brigadas/{id}` | Una brigada |
| PATCH | `/brigadas/{id}` | Nombre |
| POST | `/brigadas/{id}/salidas` | Agregar una comunidad |
| PATCH | `/salidas/{id}` | Fechas, tipo, plazas y participantes confirmados |
| POST | `/salidas/{id}/precio` | Confirmar el precio con el proveedor |
| POST | `/salidas/{id}/cancelacion` | Cancelar la salida de una comunidad |
| POST | `/salidas/{id}/realizacion` | Marcar como realizada, con su costo real |
| GET | `/semestres/{periodo}/transporte/por-pagar` | Salidas realizadas sin pagar, por semana |
| POST | `/transporte/pagos` | Pago semanal al proveedor |
| GET | `/semestres/{periodo}/proyeccion` | Proyección recalculada |
| GET | `/semestres/{periodo}/supuestos` | Supuestos simulados (solo existen en la demo) |
| PATCH | `/semestres/{periodo}/supuestos/{codigo}` | Cambiar el monto o desactivar un supuesto (solo en la demo) |

En Voluntariado, `POST /api/movimientos` acepta un `actividad_id` opcional para ligar el
lote de puntos de una brigada o evento con su actividad ([docs/api.md](../api.md)).

## Semestre

`GET /semestres/{periodo}` devuelve la configuración que Mesa revisa: estados (planeación,
cierre financiero y periodo de Voluntariado, independientes), cuota y parcialidades
vigentes, cupo mínimo, capacidad, apertura de caja, gastos operativos y fondos con sus
responsables. `apertura_caja: null` y `arrastre_confirmado: null` significan **por
confirmar**, no cero. `es_demo` es `true` solo en la copia de demo.

`PATCH /semestres/{periodo}`:

```json
{"version": 2, "cupo_minimo": 6, "capacidad_habitual": 13, "fase_habilitada": false}
```

El **cupo mínimo** (6 por omisión) es configurable en cada semestre y no puede pasar de la
capacidad. Nada se cambia después del cierre financiero.

### Cuota: `PUT /semestres/{periodo}/cuota`

```json
{"version": 2, "cuota_total": "2401.00", "motivo": null,
 "parcialidades": [{"fecha_limite": "2026-08-31", "monto": "600.00"},
                   {"fecha_limite": "2026-09-21", "monto": "600.00"},
                   {"fecha_limite": "2026-10-12", "monto": "600.00"},
                   {"fecha_limite": "2026-11-02", "monto": "601.00"}]}
```

- Reemplaza la cuota y sus parcialidades completas: entre 1 y 12, con fechas distintas y en
  orden, que sumen la cuota.
- Una parcialidad que cambia **no se edita**: se marca como reemplazada y se crea otra
  versión. Las que no cambian se conservan.
- Las **obligaciones ya generadas no cambian**. La respuesta dice cuántas hay
  (`obligaciones_existentes`) y advierte que cada diferencia se corrige con un ajuste.
- Exige `motivo` si ya hay cuotas asignadas o si el presupuesto está aprobado. Aprobado,
  además guarda una revisión extraordinaria (`revision`).
- La respuesta incluye la proyección de cuotas antes y después, como el comando
  `configurar-cuota`, que usa el mismo servicio.

### Aprobación: `POST /semestres/{periodo}/aprobacion`

`{"version": 3}`. Pasa la planeación de BORRADOR a APROBADO. Antes comprueba que:

- las parcialidades vigentes sumen la cuota;
- cada línea del plan con cantidad mayor que 0 tenga una tarifa vigente;
- cada comunidad tenga su fondo general del semestre, y cada combinación activa de
  comunidad y microproyecto, el suyo.

Si algo falta, responde 422 con la lista completa en `errores`. Si todo está bien, guarda la
**línea base** (revisión 1, tipo APROBACION).

### Revisiones

- Cada cambio de cuota, tarifa o plan con el presupuesto aprobado crea una revisión
  (tipo REVISION) con su motivo, la línea base nueva y los cambios (`antes`, `despues`).
- `POST /semestres/{periodo}/revisiones` con `{"version", "motivo"}` fija como línea base la
  proyección actual sin otro cambio, por ejemplo después de reprogramar brigadas.
- `GET /semestres/{periodo}/revisiones` las lista en orden. Las anteriores nunca se borran.

La línea base guarda las cifras comparables (ingresos por cuotas, rifas y supuestos;
egresos de transporte, gastos operativos y fondos; totales y resultado), la cuota, las
parcialidades, los supuestos y el transporte por línea.

### Cierre financiero: `POST /semestres/{periodo}/cierre-financiero`

`{"version": 4, "motivo": "Cierre de Otoño 2026"}`.

- Exige la planeación APROBADA y guarda una revisión de tipo CIERRE.
- No deja cerrar si quedan comprobantes de pago sin revisar, reembolsos sin revisar o
  aprobados sin pagar, salidas todavía programadas o salidas realizadas sin pagar (con
  costo mayor que 0). Responde 422 con la cuenta de cada uno.
- Los **adeudos no impiden** el cierre: las obligaciones del semestre siguen cobrándose.
- No cambia el periodo de Voluntariado.

## Tarifas y plan

`PUT /semestres/{periodo}/tarifas/{comunidad_id}/{tipo}/{plazas}`:

```json
{"version": 1, "monto": "5500.00", "incluye_iva": true, "motivo": "Nueva cotización"}
```

- Si la combinación no existe, la crea (versión 1, sin `version`). Si existe, nunca la
  edita: marca la vigente como reemplazada y crea una versión nueva.
- **A qué salidas se aplica**:
  - las PROGRAMADAS sin precio confirmado pasan a la tarifa nueva y a su costo
    (`salidas_actualizadas`);
  - las PROGRAMADAS con precio confirmado conservan su costo (`salidas_con_precio_confirmado`,
    con una advertencia); se cambian una por una con `POST /salidas/{id}/precio`;
  - las REALIZADAS y CANCELADAS nunca cambian;
  - las que falta programar se proyectan con la tarifa vigente.

`GET /semestres/{periodo}/plan` devuelve cada línea con su avance:

```json
{"comunidad_id": 3, "comunidad": "Saucillo", "tipo_brigada": "SIMPLE", "plazas": 13,
 "cantidad": 4, "version": 1, "programadas": 1, "realizadas": 2, "canceladas": 0,
 "por_programar": 1, "tarifa_id": 9, "tarifa_vigente": "5000.00",
 "costo_proyectado": "20000.00"}
```

`PUT /semestres/{periodo}/plan/{comunidad_id}/{tipo}/{plazas}` con
`{"version", "cantidad", "motivo"}`: la cantidad va de 0 a 30. Una línea nueva necesita
tarifa vigente. Si queda por debajo de lo programado o realizado, responde con una
advertencia, no con un error.

## Brigadas y salidas

Una **brigada** es una `actividad` de tipo BRIGADA, compartida con Voluntariado. Tiene una
**salida** por comunidad: si una comunidad no junta el mínimo, solo se cancela la suya.
La brigada solo se programa si el periodo no está cerrado en Voluntariado y el semestre no
tiene cierre financiero. En la base original O26 está cerrado; en la demo se reabre.

### `POST /brigadas` (con `Idempotency-Key`)

```json
{"periodo": "O26", "nombre": "Brigada 12–13 de septiembre",
 "salidas": [
   {"comunidad_id": 1, "tipo_brigada": "SIMPLE", "plazas": 13,
    "fecha_salida": "2026-09-12", "fecha_regreso": "2026-09-12"},
   {"comunidad_id": 3, "tipo_brigada": "SIMPLE", "plazas": 13,
    "fecha_salida": "2026-09-13", "fecha_regreso": "2026-09-13"}]}
```

Respuesta 201: la brigada con sus salidas. Cada salida copia la tarifa vigente
(`tarifa_id`, `costo_previsto`). Las fechas de la brigada son la primera salida y el último
regreso.

- **Error** si no hay salidas, una comunidad aparece dos veces, la simple no es de un solo
  día, la doble no es de dos días seguidos o no hay tarifa vigente para esa comunidad, tipo
  y plazas.
- **Advertencia** si el día no es el habitual (Huehuetlilla y Plomosas, sábado; Saucillo,
  domingo; las dobles, de sábado a domingo), si la comunidad pasa de lo planeado, si la
  fecha queda fuera del semestre o si es anterior al corte de puntos.

`PATCH /brigadas/{id}` cambia el nombre; `POST /brigadas/{id}/salidas` (con
`Idempotency-Key` y la `version` de la brigada) agrega otra comunidad con las mismas reglas.
Solo con la brigada PROGRAMADA.

### Cada salida

Cada respuesta devuelve la brigada completa. Las salidas muestran `pagada`,
`precio_confirmado`, `excepcion_cupo_motivo` y `personas_con_puntos` (personas con
asistencia vigente registrada en Voluntariado para esa actividad y comunidad).

| Endpoint | Cuerpo | Reglas |
|---|---|---|
| `PATCH /salidas/{id}` | `version`, `fecha_salida`, `fecha_regreso`, `tipo_brigada`, `plazas`, `participantes` | Solo PROGRAMADAS. Cambiar tipo o plazas copia la tarifa vigente y quita la confirmación del precio |
| `POST /salidas/{id}/precio` | `version`, `costo` (sin valor: el previsto), `motivo` | Fija el precio acordado; una tarifa nueva ya no lo cambia. Cambiar un precio ya confirmado exige motivo. Se audita |
| `POST /salidas/{id}/cancelacion` | `version`, `motivo` | No toca las otras comunidades. Si todas quedan canceladas, la brigada también. El costo deja de contar en la proyección |
| `POST /salidas/{id}/realizacion` | `version`, `participantes`, `costo_real` (sin valor: el previsto), `excepcion_motivo` | Ver abajo |

**Cupo mínimo.** Si los participantes no llegan al cupo mínimo del semestre, la respuesta es
422 y explica que, para realizarla de todos modos, Mesa debe indicar `excepcion_motivo`; si
no, la cancela. **La salida nunca se cancela sola.** Con el motivo, queda REALIZADA y la
excepción guardada (`excepcion_cupo_motivo`, `excepcion_cupo_por`).

**Puntos.** Realizar una salida **no crea puntos**. Se registran en Voluntariado
(`POST /api/movimientos` con `actividad_id`), una vez por persona y actividad. Si los
participantes de una salida realizada no coinciden con las personas que tienen puntos, el
detalle de la brigada lo advierte.

La brigada pasa a REALIZADA cuando ninguna de sus salidas sigue programada.

## Pago semanal de transporte

`GET /semestres/{periodo}/transporte/por-pagar?hasta=2026-09-20`: salidas REALIZADAS, con
costo mayor que 0 y sin pago vigente, agrupadas por semana (de lunes a domingo):

```json
[{"semana": "2026-09-07", "total": "5000.00",
  "salidas": [{"id": 12, "brigada": "…", "comunidad": "Plomosas", "tipo_brigada": "SIMPLE",
               "fecha_salida": "2026-09-12", "participantes": 9, "costo_real": "5000.00"}]}]
```

`POST /transporte/pagos` (con `Idempotency-Key`):

```json
{"fecha": "2026-09-14", "salida_ids": [12, 13], "proveedor": "…",
 "referencia": "Transferencia 1234", "nota": null}
```

En una transacción, con las salidas bloqueadas, crea:

- un gasto TRANSPORTE por la suma de los costos reales;
- una asignación por salida;
- un movimiento EGRESO de la caja CENTRAL.

Error si una salida no está REALIZADA, cuesta 0, es de otro semestre o ya tiene un pago
vigente; la base también impide dos pagos vigentes de la misma salida. El gasto queda
«por comprobar» (`comprobacion: PENDIENTE`); el comprobante y la anulación de gastos
llegan en la etapa 9.

## Proyección: `GET /semestres/{periodo}/proyeccion`

Siempre separa lo **proyectado**, lo **recibido**, la **caja real**, lo **comprometido** y lo
**disponible**. Ejemplo con **cifras sintéticas** (no son las de la demo):

```json
{
  "periodo": "O26", "estado": "BORRADOR", "estado_financiero": "ABIERTO",
  "ingresos_proyectados": {
    "cuotas": {"proyectado": "48020.00", "fuente": "CUOTAS_ASIGNADAS",
               "integrantes_activos": 20, "cuotas_de_inactivos_excluidas": 0},
    "rifas": {"proyectado": "0.00", "cumplimiento_historico": 20, "rifas": ["…"]},
    "supuestos": [{"codigo": "RECURSOS_COMPLEMENTARIOS",
                   "nombre": "Recursos complementarios estimados",
                   "monto": "150000.00", "simulado": true}],
    "total_supuestos": "150000.00",
    "total": "198020.00"
  },
  "ingresos_recibidos": {"cuotas_historicas": "12000.00", "cuotas_caja": "0.00",
                         "rifas": "0.00", "donativos": "0.00", "ventas_eventos": "0.00",
                         "otros": "0.00", "total": "12000.00"},
  "egresos_proyectados": {
    "transporte": {"proyectado": "137000.00", "programado": "0.00", "realizado": "0.00",
                   "pagado": "0.00", "salidas_canceladas": 0, "por_linea": ["…"]},
    "gastos_operativos": "13587.36", "fondos": "32000.00",
    "asignaciones_adicionales_fondos": "0.00", "total": "182587.36"
  },
  "resultado_proyectado": "15432.64",
  "comprometido": "0.00",
  "caja": {"estado": "POR_CONFIRMAR", "apertura": null, "entradas": "0.00",
           "salidas": "0.00", "movimientos_netos": "0.00", "disponible": null},
  "linea_base": null,
  "advertencias": ["Incluye supuestos simulados de la demo: no son dinero recibido ni comprometido"]
}
```

Reglas del cálculo:

- **Cuotas proyectadas**: las cuotas asignadas a integrantes **activos**. Si todavía no se
  asignan, activos inscritos × cuota ordinaria.
- **Rifas proyectadas**: la `meta_recaudacion` si existe; si no, boletos × precio por cada
  participación **sin** cumplimiento histórico; sin participaciones, por cada integrante
  activo. O26 proyecta 0: sus participaciones son cumplimiento histórico sin dinero.
- **Supuestos**: los activos del semestre. Solo existen en la demo; no son dinero.
- **Ingresos recibidos**: pagos aplicados a obligaciones del semestre, separados en
  históricos (de la carga, sin caja) y de caja, más los ingresos registrados del semestre.
- **Transporte**, por línea del plan: costo real de las realizadas + costo previsto de las
  programadas + las que faltan por programar (planeadas − realizadas − programadas −
  canceladas, sin bajar de 0) × tarifa vigente.
- **Caja**: entradas y salidas del libro de caja del semestre (un reverso resta; las
  entregas a responsables no cambian el total).
- **Comprometido**: reembolsos aprobados sin pagar.
- **Disponible**: apertura confirmada + entradas − salidas − comprometido. Sin apertura es
  `null` con estado POR_CONFIRMAR: nunca se supone cero.
- **Línea base**: la comparación, cifra por cifra (`linea_base`, `vigente`, `diferencia`),
  contra la revisión más reciente.

## Supuestos de la demo

`PATCH /semestres/{periodo}/supuestos/RECURSOS_COMPLEMENTARIOS` con
`{"version": 1, "monto": "120000"}` o `{"version": 1, "activo": false}`. Fuera de la base de
demo responde 422; ahí la lista de supuestos siempre está vacía. El cambio se audita y solo
cambia la proyección.

## Pruebas

`backend/tests/test_api_presupuesto.py` y `backend/tests/test_planeacion_esquema.py`, con
datos ficticios:

- permisos: cada ruta de Presupuesto responde 401 sin sesión y 403 a coordinación y
  voluntariado; ninguna ruta de la API es pública, salvo el inicio de sesión y la salud;
- versión (409), validación (422), idempotencia con la misma clave y con otro contenido;
- cuota con otro número de parcialidades, sin tocar obligaciones; aprobación con línea base
  y revisiones con motivo;
- tarifa nueva que respeta precios confirmados y salidas realizadas; cupo mínimo con
  excepción; cancelación de toda una brigada; plan por debajo de lo programado;
- de punta a punta: programar, cancelar una comunidad, realizar las otras, pagar la semana y
  revisar la proyección y la caja;
- cierre financiero con pendientes; lotes de puntos ligados a la actividad; supuestos solo
  en la demo y sin dinero.

## Etapas 8 y 9: cobranza, recaudación, fondos y caja

Mismo prefijo `/api/presupuesto`, solo para Mesa. «IK» marca los que exigen
`Idempotency-Key`.

### Tablero y simulación

| Método | Ruta | Para qué |
|---|---|---|
| GET | `/semestres/{periodo}/tablero` | KPI, proyección, cobranza por vencimiento, fondos, recaudación y flujo semanal de caja |
| GET | `/semestres/{periodo}/pendientes` | Comprobantes, reembolsos, gastos por comprobar, transporte por pagar y antecedentes sin ligar |
| POST | `/semestres/{periodo}/simulacion` | Proyección con cambios hipotéticos (cuota, plan, tarifas, fondos y supuestos). No guarda nada |

### Cuotas, pagos y ajustes

| Método | Ruta | Para qué |
|---|---|---|
| GET | `/semestres/{periodo}/cuotas` | Cuota de cada persona: pagado, pendiente, vencido, adeudos anteriores, saldo a favor; y quién no tiene cuota |
| POST | `/semestres/{periodo}/cuotas` | Asignar cuotas por persona: `ORDINARIA`, `ESPECIAL`, `ULTIMA_BRIGADA` o `CUOTA_CERO` (las tres últimas, con motivo). Nunca a todo el padrón por omisión |
| GET | `/integrantes/{id}/estado-cuenta` | Estado de cuenta completo de una persona |
| POST | `/pagos` (IK) | Pago de caja: se aplica a la parcialidad más antigua; lo que sobra queda como saldo a favor. Fecha obligatoria, no futura |
| POST | `/pagos/{id}/anulacion` | Anula con motivo: revierte las aplicaciones y el movimiento de caja |
| POST | `/integrantes/{id}/aplicacion-saldo` | Aplica el saldo a favor a lo pendiente |
| POST | `/ajustes` | Cancelación, corrección o redondeo (hasta $1) de una obligación, o corrección del saldo a favor. No mueve la caja |
| GET | `/comprobantes-pago` | Comprobantes que mandaron las personas (`?estado=`) |
| POST | `/comprobantes-pago/{id}/validacion` | Confirma que el dinero llegó: crea **un solo** pago y lo aplica |
| POST | `/comprobantes-pago/{id}/rechazo` | Rechazo con motivo; la persona lo ve |
| GET | `/antecedentes` | Saldos de semestres anteriores fuera del padrón |
| POST | `/antecedentes/{id}/liga` | Ligarlo a una persona (pasa a pago histórico o adeudo) |

### Recaudación

| Método | Ruta | Para qué |
|---|---|---|
| GET, POST | `/semestres/{periodo}/rifas` | Rifas del semestre; crear una (código único en el semestre) |
| GET, PATCH | `/rifas/{id}` | Detalle con participaciones; estado y fechas. El precio se bloquea en cuanto hay dinero |
| POST | `/rifas/{id}/participaciones` | Asignar boletos a personas (sin lista: a todas las activas) |
| PATCH | `/participaciones-rifa/{id}` | Boletos asignados o cumplimiento |
| POST | `/participaciones-rifa/{id}/entregas` (IK) | Dinero de boletos vendidos: ingreso RIFA en la caja central |
| GET | `/semestres/{periodo}/ingresos` | Ingresos con filtros |
| POST | `/semestres/{periodo}/ingresos` (IK) | Donativo (opcionalmente asignado a un fondo), venta de evento u otro |
| POST | `/ingresos/{id}/anulacion` | Anula con motivo y revierte su movimiento de caja |
| GET, POST | `/semestres/{periodo}/eventos` | Eventos de recaudación (crear: IK) |
| GET, PATCH | `/eventos/{id}` | Detalle con su resultado; realizar o cancelar (no se cancela si ya tiene dinero) |

### Fondos, gastos y reembolsos

| Método | Ruta | Para qué |
|---|---|---|
| GET | `/semestres/{periodo}/fondos` | Cada fondo: asignado, gastado, comprometido, disponible, efectivo en custodia y responsables |
| PATCH | `/fondos-semestre/{id}` | Asignación planeada o sobrante confirmado (aprobado: con motivo) |
| POST | `/fondos-semestre/{id}/asignaciones` | Asignación adicional: donativo (hasta lo recibido), reasignación o corrección, con motivo |
| POST | `/fondos/{id}/responsables` | Asignar responsable (persona activa) |
| POST | `/responsables/{id}/retiro` | Retirarlo; se niega mientras tenga efectivo en custodia |
| POST | `/fondos-semestre/{id}/custodia` (IK) | `ENTREGA` de efectivo de la caja central a un responsable o su `DEVOLUCION`. No es gasto |
| POST | `/movimientos-caja/{id}/reverso` | Revierte una entrega o devolución |
| GET, POST | `/semestres/{periodo}/gastos` | Gastos con filtros; registrar uno de la caja central (IK) repartido en asignaciones a fondos, evento o gasto operativo |
| POST | `/gastos/{id}/comprobacion` | Marcar como comprobado (con factura) |
| POST | `/gastos/{id}/anulacion` | Anular con motivo; un gasto de reembolso no se anula |
| GET | `/reembolsos` | Solicitudes (`?estado=`) |
| POST | `/reembolsos/{id}/aprobacion`, `/rechazo` | Aprobar o rechazar con motivo |
| POST | `/reembolsos/{id}/pago` (IK) | Pagar una sola vez: crea el gasto REEMBOLSO y su egreso |

### Caja

| Método | Ruta | Para qué |
|---|---|---|
| GET | `/semestres/{periodo}/caja` | Libro de caja con filtros (`desde`, `hasta`, `tipo`, `cuenta`) y saldos central y en custodia |
| POST | `/semestres/{periodo}/apertura-caja` | Saldo inicial confirmado por Mesa, una sola vez por semestre. Sin él, la caja disponible aparece «por confirmar» |

## Para cada persona: `/api/finanzas`

Cualquier sesión activa. Nunca recibe un `integrante_id`: todo sale de la sesión.

| Método | Ruta | Para qué |
|---|---|---|
| GET | `/yo` | Resumen: estado de cuenta del semestre y fondos a cargo |
| GET | `/yo/estado-cuenta` | Cuota, parcialidades, pagos, adeudos, saldo a favor, comprobantes enviados, rifas y ajustes |
| POST | `/yo/comprobantes-pago` (IK) | Enviar el comprobante de un pago. No paga nada: Mesa lo valida |
| GET, POST | `/yo/reembolsos` | Mis solicitudes; pedir un reembolso con factura (IK) |
| GET | `/yo/fondos-reembolso` | Fondos a los que puede pedir reembolso: los de su comunidad |
| GET | `/fondos`, `/fondos/{id}` | Fondos a su cargo y su detalle (404 si no es responsable) |
| POST | `/fondos/{id}/gastos` (IK) | El responsable registra un gasto con el efectivo que tiene en custodia |
| PUT | `/gastos/{id}/comprobante` | Adjuntar la factura de un gasto del fondo (Mesa o un responsable) |
| POST | `/archivos` | Subir un archivo (ver abajo) |
| GET | `/archivos/{id}` | Descargarlo: solo Mesa, quien lo subió, la persona a la que pertenece o un responsable del fondo del gasto. Si no: 404 |

### Archivos privados

- **Subida.** `POST /api/finanzas/archivos` lleva el archivo como cuerpo binario, con
  `Content-Type` y el encabezado `X-Nombre-Archivo` (codificado como URI).
- **Validación.**
  - Se aceptan PDF, JPEG, PNG y WebP. El tipo se comprueba por su firma; si no coincide con
    el declarado, la respuesta es 422.
  - Un archivo vacío también da 422. Más de 10 MB da 413; Nginx corta en 11 MB.
  - El mismo archivo dos veces da 409 (se compara el SHA-256).
- **Almacenamiento.**
  - Se guarda en `COMPROBANTES_DIR`, el volumen `enlace_rural_hub_comprobantes`, con modo
    0600 y un nombre aleatorio.
  - La base guarda el nombre original, el tipo, el tamaño y el hash.
  - Nunca se sirve como estático: solo por `GET /archivos/{id}` con sesión.
  - `scripts/backup.sh` lo respalda junto con la base.

## Pruebas de las etapas 8 y 9

`backend/tests/test_api_finanzas.py`, con datos ficticios y un directorio temporal para los
archivos:

- **Cuotas:** asignación explícita, `CUOTA_CERO` con motivo.
- **Pagos:**
  - se aplican a la parcialidad más antigua, generan saldo a favor y son idempotentes;
  - rechazan fechas futuras;
  - se anulan con reverso (409 si se repite);
  - aplicación de saldo a favor.
- **Ajustes:** límite de redondeo; antecedentes ligados.
- **Archivos:** tipo, tamaño, duplicados, permisos de lectura, modo 0600 y 401 sin sesión.
- **Comprobantes de pago:** se validan una sola vez; el rechazo pide motivo.
- **Alcance:**
  - voluntariado y coordinación reciben 403 en las rutas de Mesa;
  - solo ven sus fondos y 404 en los demás.
- **Custodia:** entrega, gasto, comprobación, devolución y reverso; no se retira a un
  responsable con efectivo.
- **Gastos:** gasto central repartido y su anulación.
- **Fondos:** límites de la asignación de donativos.
- **Reembolsos:** se pagan una sola vez; rechazo.
- **Recaudación:**
  - rifas con código único y precio bloqueado;
  - eventos que no se cancelan con dinero.
- **Caja y tablero:** apertura única; tablero y pendientes; la simulación no guarda nada.
