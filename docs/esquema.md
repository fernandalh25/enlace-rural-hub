# Esquema de la base de datos

```
comunidades 1──N integrantes 1──0..1 usuarios
integrantes 1──N integrante_roles N──1 roles
integrantes 1──N integrante_microproyectos N──1 microproyectos
integrantes 1──N integrante_periodos N──1 periodos
                      ├── 1──0..1 cortes_importados N──1 importaciones
                      └── 1──N movimientos_puntos N──1 tipos_movimiento
                                    N──0..1 lotes_movimientos
periodos 1──N reglas_puntuacion N──1 tipos_movimiento
periodos 1──N importaciones
usuarios 1──N auditoria    (sin usuario en procesos del sistema)
```

La definición completa está en
[`backend/migrations/versions/`](../backend/migrations/versions/):

| Migración | Contenido |
|---|---|
| 0001 | Tablas, restricciones, trigger, vista y permisos |
| 0002 | Roles, comunidades, microproyectos, tipos, O26 y sus pesos |
| 0003 | Lotes de movimientos y `usuarios.debe_cambiar_password` |
| 0004 | Cuentas de administración y `periodos.fecha_corte` |
| 0005 | `periodos.meta_semestre` y `reglas_puntuacion.cuenta_para_meta` |
| 0006 | Presupuesto: combinaciones comunidad–MP, fondos, responsables, configuración del semestre e `importaciones.tipo` ([detalle](presupuesto/esquema.md)) |
| 0007 | Presupuesto: cuotas, obligaciones, pagos, ajustes, rifas por integrante, comprobantes, ingresos, gastos, reembolsos, actividades y libro de caja ([detalle](presupuesto/esquema.md)) |
| 0008 | Presupuesto: parcialidades versionadas, revisiones con línea base, precio confirmado y excepción de cupo en las salidas, un pago de transporte por salida y supuestos de la demo ([detalle](presupuesto/esquema.md)) |

Una migración cambia la estructura sin perder datos. Se aplican con
`docker compose run --build --rm herramientas alembic upgrade head`, después de un
respaldo.

## Decisiones principales

- **Todas las personas llevan puntos.** `integrantes` incluye a voluntariado,
  coordinaciones y Mesa. Los puntos no dependen del rol ni de tener una cuenta.
- **Los roles y microproyectos guardan historial.** Un cambio cierra la asignación
  actual y crea otra. `EXCLUDE` impide traslapes, por lo que cada persona tiene un solo
  rol y un solo microproyecto a la vez. Su `id`, comunidad y puntos no cambian.
- **Los semestres se guardan en dos columnas.** `temporada` (`P` u `O`) y `anio`
  generan `codigo` (por ejemplo, `O26`). Para ordenarlos:
  `ORDER BY anio, temporada DESC`. Solo puede haber uno abierto.
- **Los saldos se calculan.** La vista `saldos_puntos` resta los movimientos a
  `puntos_iniciales`; no se guarda un total que pueda quedar desactualizado.
- **Los movimientos no se editan ni se borran.** Los errores se corrigen con un ajuste
  o un reverso. Un reverso no se puede revertir: se registra un movimiento nuevo.
- **Los semestres cerrados no cambian.** Las correcciones posteriores se registran en
  el semestre abierto.
- **Los lotes evitan duplicados.** Cada registro de la API pertenece a un lote cuyo id
  genera el frontend; enviar dos veces el mismo lote no crea movimientos nuevos.
- **Las cuentas de administración no son personas.** `usuarios.integrante_id` es
  `NULL` solo cuando `es_administracion` es verdadero (`ck_usuarios_administracion`).
- **Lo importado no se cuenta dos veces.** `puntos_iniciales` se toma de "Debes" y
  `periodos.fecha_corte` impide registrar otra vez actividades que ya venían en la carga.
  `cortes_importados` guarda el desglose original como historial y no se suma al saldo.
  Sus conteos aceptan `NULL` para distinguir una celda vacía de un 0.

## Dónde se valida cada regla

| Regla | Dónde |
|---|---|
| Cantidades, motivos, fechas y datos únicos | Restricciones de PostgreSQL |
| Un rol y un microproyecto a la vez | `EXCLUDE` en PostgreSQL |
| Periodo abierto, fecha de corte, cantidades enteras y reversos correctos | Trigger |
| Peso vigente, máximo anual y traslado de saldos | Servicios de Python |
| Registro en la auditoría | Servicios, en la misma transacción que el cambio |
| Permisos por rol, comunidad y proyecto | API |

Al escribir directamente en la base se omiten las reglas de los servicios. La
aplicación siempre debe usarlos.

## Usuarios de PostgreSQL

- **Propietario (`POSTGRES_USER`):** administra la base y ejecuta las migraciones. La
  API no debe recibir su contraseña.
- **`enlace_app`:** será el usuario de la API. No puede borrar en ninguna tabla ni
  editar inscripciones, movimientos, reglas, importaciones, cortes o auditoría.

Las migraciones no se pueden revertir con `downgrade`, para evitar borrar datos por
accidente. En su lugar, se restaura un [respaldo](respaldos.md).
