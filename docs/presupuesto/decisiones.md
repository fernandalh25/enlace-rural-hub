# Presupuesto: decisiones

Registro de las decisiones del módulo de presupuesto. Las reglas generales vienen del
contexto maestro del módulo (versión 1.0, 15/12/2026), que no está en el repositorio. Aquí
quedan las aclaraciones de Mesa y cómo se resolvió cada conflicto con el sistema actual.

## Entorno y datos

| Tema | Decisión |
|---|---|
| Dónde se trabaja | En local. El servidor no se toca hasta la transición ([plan](plan.md)). |
| Base original | La base local `enlace_rural_hub_pgdata` es la copia de trabajo de los datos reales. Antes de cada cambio se hace un respaldo en `~/respaldos-enlace-rural-hub/`. |
| Demo | **Usa datos reales**, en una copia local restaurada desde un respaldo de la base original. Se puede modificar durante la presentación y se restablece desde el respaldo. No se anonimiza ni se crean integrantes ficticios. |
| Cuentas de prueba | Cinco, solo en la copia de demo, ligadas a integrantes reales que ya tienen esos roles (Mesa, coordinación, coordinación FAP, coordinación de comunidad y voluntariado). Correos `@demo.invalid` y contraseña de demo. No crean integrantes ni obligaciones. |
| Entorno de demo | El mismo Compose y las mismas imágenes, con otro proyecto y volúmenes propios de PostgreSQL y de comprobantes. Se restablece sin tocar la base original ([demo](demo.md)). Puerto 5174. |
| Entorno sintético | Solo para las pruebas automatizadas (Playwright), en el puerto 5175. |
| Datos sintéticos | Se conservan para las pruebas automatizadas (pytest y Playwright). Nunca se mezclan con los reales. |
| Repositorio | Es **público**: nunca contiene archivos reales, nombres, adeudos, comprobantes, credenciales ni respaldos (ver [Privacidad](#privacidad-del-repositorio)). |
| Periodo O26 | Cerrado para Voluntariado en la base original. Los saldos y movimientos de puntos se conservan. La carga histórica de cuotas se hace con un procedimiento controlado (el ETL de cuotas), que no reabre el periodo. **Solo en la copia de demo** se reabre (`app.preparar_demo`, auditado) para registrar actividades, puntos, pagos y brigadas durante la presentación; nada de la demo pasa a la original. |
| Fuente de verdad | Después de las cargas iniciales, PostgreSQL. Los cambios se hacen por la API (o por un comando auditado, como `configurar-cuota`), no editando los Excel. |
| Estado del servidor (16/12) | Migración 0008 y las mismas cargas que la base original, verificadas tabla por tabla. O26 sigue **abierto** en Voluntariado (cerrarlo está pendiente de decisión). Sin cuentas de prueba, supuestos ni movimientos. |
| Estado local (16/12) | Base original en la migración 0008, con la cuota de O26 configurada, la carga histórica de cuotas aplicada (importación 4) y O26 cerrado. La demo es una copia de ese estado, con O26 abierto y el supuesto simulado de recursos complementarios. |

## Catálogos

| Tema | Decisión |
|---|---|
| Nombre de la comunidad | El correcto es **Huehuetlilla**, como en la base. El ETL traduce «Huehuetilla» y «Huehue» y lo reporta. Nunca se renombra el catálogo. |
| Periodo del Excel | `2026-O` se traduce al código de la base, `O26`. El ETL no crea periodos. |
| Comunidad–microproyecto | Nueva tabla `comunidad_microproyectos`, con 10 combinaciones: Saucillo (PDC, DIA, TFE), Plomosas (PDC, DIA, TFE, FAP) y Huehuetlilla (PDC, FAP, TFE). Se desactiva una combinación, nunca se borra. |
| Datos que no cuadran | Los datos ficticios se corrigieron: en la demo y en las pruebas, quien estaba en Saucillo FAP pasó a Huehuetlilla FAP o a Saucillo DIA. Los datos reales se reportan y no se modifican. En la base local, los 58 caben en el catálogo. |
| TFE / TPE | El catálogo usa TFE. No apareció TPE. |

## Fondos y responsables

- Hay un **fondo general por comunidad**, más uno por cada combinación de microproyecto.
  El fondo es una asignación virtual, no una cuenta bancaria.
- **Responsables por fondo** (`fondo_responsables`), independientes del rol de la sesión.
  Una persona puede tener varios fondos y un fondo, varias personas. Se guarda el
  historial: un retiro cierra la asignación con `hasta`, quién lo retiró y el motivo.
- El coordinador de comunidad accede al fondo general de su comunidad. El coordinador de
  microproyecto, solo al de su MP dentro de su comunidad. Por ejemplo, el coordinador FAP
  de Plomosas y el de Huehuetlilla son personas distintas.
- **Asignación inicial**: el ETL propone responsables a partir de los cargos actuales,
  solo para fondos que nunca han tenido responsables. Si Mesa retira a alguien, el ETL no
  lo vuelve a asignar. Mesa agrega, cambia o retira responsables desde la interfaz.
- En la base local quedaron 16 asignaciones. **Huehuetlilla PDC y Huehuetlilla FAP no
  tienen responsable** porque nadie tiene hoy ese cargo; se asignarán después.
- Los permisos se validan en el backend con esta tabla, no con el rol del token.

## Permisos financieros

- En esta versión, **todo Mesa consulta y administra** el presupuesto, cada quien con su
  cuenta. No hay rol de finanzas ni cuenta compartida.
- Coordinadores: consultan los fondos de los que son responsables y presentan comprobantes.
- Voluntarios: solo su información financiera; suben sus comprobantes y solicitudes de
  reembolso.
- Cada movimiento guarda quién lo hizo y cuándo, además de su historial de cambios,
  aprobaciones y anulaciones (`creado_por`, `actualizado_por`, `version` y `auditoria`).
  Cada integrante de Mesa usa su propia cuenta.
- Para agregar tesorería después, los endpoints preguntarán a una sola función
  (`puede_administrar_finanzas`), que hoy equivale a «es Mesa».
- Todos los endpoints de `/api/presupuesto` son solo de Mesa (dependencia `finanzas`).
  Coordinación y voluntariado usan `/api/finanzas` (etapas 8 y 9): lo propio sale siempre
  de la sesión, nunca de un id en la ruta, y un fondo ajeno responde 404. Ser responsable
  de un fondo (`fondo_responsables`) da acceso a ese fondo, cualquiera que sea el rol.
- Los comprobantes y facturas se guardan fuera de la base, en un volumen privado; solo se
  descargan por la API con sesión y permiso sobre el registro al que pertenecen.
- Toda la información financiera y personal se protege en el backend con autenticación y
  autorización. **Ninguna ruta de la API es pública**, salvo el inicio de sesión y
  `/api/salud`; una prueba automática recorre todas las rutas y lo comprueba.

## Cuotas y estado de cuenta

| Regla | Decisión |
|---|---|
| Cuota ordinaria O26 | La fija Mesa con un comando auditado y reemplaza la de la configuración inicial; las proyecciones se recalculan. El monto real vive solo en la base privada. |
| Parcialidades O26 | Cuatro, en las fechas ya cargadas (31/08, 21/09, 12/10 y 02/11); la última absorbe el centavo o peso de diferencia. El número y el monto de las parcialidades se configuran por semestre. |
| Forma de pago | Se permite pagar todo en una exhibición o varias parcialidades juntas. Un pago se aplica de la obligación más antigua a la más reciente. |
| Celda vacía | En el Excel original significa que no se pagó (el archivo conciliado ya trae 0). |
| Un peso de diferencia | Quien pagó la suma de parcialidades iguales y quedó a $1 de la cuota se liquida con un **ajuste de redondeo de $1**; ese peso no es ingreso. |
| Cuotas especiales | Se configuran por persona: cuota de última brigada (menor a la ordinaria) y cuota de $0. |
| Saldos entre semestres | Los adeudos y los saldos a favor **no se cancelan al cambiar de semestre** y conservan el periodo en que se originaron. Un pago nuevo se puede aplicar a obligaciones de semestres anteriores. |
| Dos periodos distintos | Cada obligación guarda el periodo en que se **originó**; cada pago, el periodo en que se **recibió** el dinero. Un pago que llega cuando no hay semestre en curso queda sin periodo de recepción: no se asigna a O26 por omisión. |
| Estado de cuenta | Muestra: adeudos de semestres anteriores, cuota del semestre actual, pagos realizados, saldos a favor y saldo pendiente total. |
| Saldo fuera del padrón | Una persona que no está en el padrón O26 tiene saldo a favor. Se guarda como **antecedente histórico separado**, pendiente de ligar a su identidad. No crea obligación ni ingreso. |
| Sin información de pagos | Tres integrantes del padrón no tienen registro de pagos. No reciben obligaciones en la carga; su historial de voluntariado no se toca. |

**Participación, cuenta y finanzas son tres estados distintos.**

- *Participación* (`integrantes.activo`): quien deja de participar pasa a inactivo. En la
  operación real casi nunca hay una baja formal.
- *Cuenta de acceso* (`usuarios.activo`): se puede desactivar sin tocar lo demás.
- *Situación financiera*: obligaciones, pagos y ajustes.
- Desactivar a una persona o su cuenta **no cancela** sus adeudos ni sus saldos a favor.
  Reactivarla recupera su situación anterior. Nunca se borran registros.
- Los integrantes inactivos **no cuentan como ingreso esperado** en la proyección del
  presupuesto, aunque sus adeudos sigan existiendo.

**Ajustes manuales.** Mesa puede cancelar un adeudo, modificar una obligación o dejar un
saldo en cero. Cada ajuste guarda el importe, el motivo, quién lo hizo, la fecha y el saldo
anterior y posterior. Un ajuste no borra pagos históricos ni crea movimientos de caja.

**Planeación y cierre financiero son independientes.** El presupuesto de un semestre se
*aprueba* (planeación: BORRADOR → APROBADO) y, por separado, se *cierra financieramente*
(ABIERTO → CERRADO). Ninguno de los dos depende del cierre del periodo en Voluntariado, y el
cierre financiero no cancela adeudos: las obligaciones de un semestre cerrado se pueden
seguir cobrando en semestres posteriores.

**Carga de cuotas reales** (`pagos_otonio_2026_conciliados.xlsx`, fuera del repositorio).
La conciliación contra el padrón ya la hizo Mesa. El ETL liga cada registro con su
integrante en PostgreSQL. Revisión local del 15/12/2026: todos coinciden en número de fila,
nombre, comunidad, MP y rol, y cuadran los totales de control de la hoja
`control_importacion` (integrantes, cuotas asignadas, total pagado, ajustes de liquidación,
adeudos pendientes y conteo por estado). Las cifras quedan solo en el reporte privado de la
importación; no se copian al repositorio.

**Historia y caja son cosas distintas.** Los pagos del archivo no traen fechas, comprobantes
ni referencias, y no se inventan. Se guardan como **pagos históricos**: cuentan para el
estado de cuenta de cada persona y como dinero recibido, pero **no** crean movimientos en el
libro de caja. La caja solo registra lo que tiene fecha y respaldo. Mientras no se confirme
la apertura, el saldo de caja es «por confirmar».

## Comprobantes, reembolsos y fondos

- El voluntario consulta sus cuotas, pagos, adeudos, saldos a favor e historial. Puede subir
  el **comprobante de pago**. Mesa lo valida antes de aplicar el pago; subirlo no marca la
  cuota como pagada ni crea un ingreso. Un comprobante validado genera un solo pago.
- Voluntarios y coordinadores suben **facturas reembolsables** indicando el fondo. Mesa
  aprueba, rechaza y registra el reembolso.
- Cada fondo muestra: presupuesto asignado, dinero entregado, gastos realizados, gastos
  comprobados, comprobantes pendientes, saldo disponible y porcentaje usado.
- **Entregar dinero a un responsable no es un gasto.** El gasto se cuenta una sola vez,
  cuando se reporta con su comprobante. La entrega solo cambia dónde está el efectivo
  (caja central o custodia).
- Los sobrantes se quedan en su fondo. No hay transferencias automáticas entre fondos.
- Un fondo sin responsable aparece como «pendiente de asignación».
- Las cantidades se distinguen siempre: **proyectado**, **recibido**, **comprometido**
  (reservas de reembolsos aprobados) y **disponible**.

## Rifas, donativos y eventos

- **Rifas**: se gestionan aparte de las cuotas. Mesa configura por semestre cuántas rifas
  hay y, en cada una, el nombre, la fecha, los boletos por integrante, el precio, la fecha
  límite y la meta de recaudación.
  - Por integrante se registran los boletos asignados, los vendidos, el importe entregado
    y el estado de cumplimiento (pendiente, parcial o cumplido).
  - No vender los boletos **no genera deuda** ni se suma al saldo de la cuota.
  - Presupuesto registra solo los ingresos efectivamente recibidos y compara la recaudación
    esperada con la real.
  - Los puntos se quedan en Voluntariado. Hoy no hay una regla de puntos para la rifa; se
    definirá en las reglas del periodo, sin una cantidad inventada.
  - **O26**: el compromiso de los integrantes de la carga financiera se da por cumplido
    («cumplimiento histórico»). No se crean adeudos ni ingresos para representarlo.
- **Donativos**: entran a la caja general de Enlace Rural. Después se pueden asignar a un
  fondo, con una asignación adicional auditada.
- **Eventos de recaudación** (stands en la universidad):
  - En Voluntariado, cada participante recibe 0.2 puntos (`EVENTO_RECAUDACION`).
  - En Presupuesto se registran egresos por insumos e ingresos por ventas.
  - La ganancia neta es una consulta, no una cifra guardada.
  - Una sola entidad `actividades` liga ambos módulos.
- **Ventas de bordados**: quedan fuera del presupuesto (son de las artesanas).
- **FASE**: será un submódulo posterior dentro de Presupuesto.

## Aprobación, revisiones y proyección

- **Línea base**: al aprobar se guarda la proyección de ese momento
  (`revisiones_presupuesto`, tipo APROBACION). La proyección vigente siempre se compara
  contra la línea base más reciente.
- **Revisiones extraordinarias**: con el presupuesto aprobado, Mesa puede cambiar la cuota,
  las parcialidades, las tarifas y el plan. Cada cambio exige motivo, se audita y guarda una
  línea base nueva (tipo REVISION); las anteriores se conservan. El cierre financiero guarda
  otra (tipo CIERRE).
- **Parcialidades versionadas**: una parcialidad que cambia se marca como reemplazada y se
  crea otra; así puede cambiar también el número de parcialidades. Las obligaciones ya
  generadas **nunca cambian** con un cambio de cuota: siguen ligadas a su versión y cada
  diferencia se corrige con un ajuste controlado. Si ya hay cuotas asignadas, el cambio
  exige motivo aunque el presupuesto siga en borrador.
- **Dinero en la API**: texto decimal con dos decimales (`"1234.50"`), nunca número de
  punto flotante. Los puntos de Voluntariado siguen siendo números.
- **La proyección separa** los ingresos proyectados (cuotas de activos, rifas y supuestos
  de la demo), los ingresos recibidos (pagos históricos aplicados, pagos de caja y otros
  ingresos), el libro de caja real, lo comprometido y el disponible. Sin apertura de caja
  confirmada, el disponible es desconocido (`null`), no cero.
- **Rifas con cumplimiento histórico** (O26) no se proyectan como ingreso: no hubo dinero
  registrado.

## Supuestos de la demo

- «Recursos complementarios estimados», $150,000, **solo en la copia de demo**
  (`supuestos_proyeccion`, siempre simulado; un trigger lo impide en otra base).
- Participa en la proyección y Mesa lo cambia o lo desactiva desde la planeación.
- No crea movimientos de caja, donativos, pagos ni ingresos, y no cambia el saldo inicial.
- Con él, la proyección de O26 en la demo suma las cuotas asignadas más los $150,000 del
  supuesto y los compara con los egresos planeados. Las cifras se consultan en la demo; no
  se copian al repositorio. El saldo real de caja sigue por confirmar.
- Se quita desactivándolo, o borrando la tabla en una migración futura; ningún otro dato
  depende de él.

## Planeación de brigadas

- Se conservan las tarifas del Excel de configuración. Se pueden cambiar cada semestre.
- O26: 4 simples y 5 dobles por comunidad, con 13 plazas. Las cantidades, las fechas y las
  tarifas son editables y el presupuesto se recalcula al cambiarlas o al cancelar.
- **Cupo mínimo**: 6 participantes por comunidad por omisión, configurable en cada
  semestre. Si una comunidad no llega, el sistema advierte y no deja realizarla sin más:
  Mesa la cancela (solo esa salida) o la autoriza como excepción con un motivo, que queda
  guardado. **Nunca se cancela sola.**
- Transporte ordinario de 13 plazas y extraordinario de 16.
- **Tarifas**: una tarifa nueva se aplica a las salidas programadas que no tienen precio
  confirmado con el proveedor y a las que falta programar. Una salida con precio confirmado
  lo conserva, salvo un cambio explícito, con motivo y auditado. Las realizadas conservan su
  tarifa y su costo histórico.
- **Puntos**: las brigadas y eventos son una sola `actividad`, compartida con Voluntariado.
  El lote de puntos se liga con `actividad_id`, sin duplicar actividades ni puntos: cada
  persona se registra una vez por actividad. Marcar una salida como realizada **no crea
  puntos**; el detalle de la brigada compara los participantes con las personas que tienen
  puntos registrados.
- El transporte se paga cada semana por las salidas efectivamente realizadas.
- Primavera 2026 queda solo como referencia histórica: las hojas `ref_` del Excel nunca se
  cargan.
- Las salidas con fecha las crea Mesa desde la interfaz; el ETL no inventa fechas.
- Simples: Huehuetlilla y Plomosas el sábado, Saucillo el domingo. Dobles: las tres, de
  sábado a domingo.

## Privacidad del repositorio

- Nunca se publican: nombres ni datos personales de integrantes; pagos, cuotas, adeudos ni
  información financiera real; archivos Excel reales; facturas ni comprobantes; respaldos de
  la base; archivos `.env`; contraseñas, tokens ni credenciales. Solo `.env.example`, con
  valores de ejemplo.
- `.gitignore` excluye `.env*` (salvo el ejemplo), Excel, CSV, PDF, respaldos, llaves y las
  carpetas de datos, comprobantes y respaldos. Las pruebas usan datos ficticios.
- Antes de cualquier push: `scripts/verificar_privacidad.sh`. Revisa el árbol y todo el
  historial: archivos prohibidos, nombres y correos de la base local, secretos de los `.env`
  y llaves con formato conocido. Solo muestra commit, archivo y línea, nunca el dato.
- La demo con datos reales es local y privada: puertos solo en `127.0.0.1`.

## Diferencias con el contexto maestro

| El contexto dice | Aquí | Motivo |
|---|---|---|
| `--dry-run` / `--commit` | Sin opción = revisión; `--aplicar` = carga | Igual que el importador de puntos |
| Montar `/data` en el contenedor | El archivo entra por stdin | El proyecto no monta carpetas del host (problema con iCloud) |
| `import_batches` | La tabla `importaciones`, con una columna `tipo` | No duplicar entidades |
| `created_at`, `created_by` | `creado_en`, `creado_por` | Convención del repositorio |
| Tabla `brigadas` | `actividades` + `salidas_brigada` (migración 0007) | Así se reutiliza también para los eventos de recaudación |
| El ETL carga el saldo inicial y los arrastres | Se reportan y no se cargan | Requieren que alguien de Mesa los confirme |
| Hoja de control: «cancelar el saldo de quien cause baja» | Desactivar no cancela nada; si corresponde, Mesa hace un ajuste manual | Decisión de Mesa (15/12): en la práctica no hay bajas formales |
| Estados BORRADOR → APROBADO → CERRADO en uno solo | Aprobación de la planeación y cierre financiero por separado | Las obligaciones siguen cobrándose después del cierre |
