# Demo con datos reales

La demo es una **copia** de la base original. Se puede modificar durante la presentación y
restablecer cuando haga falta. La base original nunca cambia: el script solo lee un
respaldo suyo.

| Entorno | Datos | Proyecto de Compose | Volúmenes | Frontend | API | PostgreSQL |
|---|---|---|---|---|---|---|
| Original (local) | Reales | `enlace-rural-hub` | `enlace_rural_hub_pgdata`, `enlace_rural_hub_comprobantes` | 5173 | 8000 | 5433 |
| **Demo** | Copia de los reales | `enlace-rural-hub-demo` | `enlace_rural_hub_demo_pgdata`, `enlace_rural_hub_demo_comprobantes` | **5174** | 8001 | 5434 |
| Sintético (Playwright) | Ficticios (`app.demo`, con un presupuesto inventado) | `enlace-rural-hub-e2e` | ninguno | 5175 | — | — |
| Pruebas (pytest) | Ficticios, en memoria | `enlace-rural-hub-test` | ninguno | — | — | — |

La demo usa el mismo `docker-compose.yml` y las mismas imágenes que el entorno original;
solo cambian el proyecto, los volúmenes, los puertos y las contraseñas (`.env.demo`).

## Preparar

```bash
scripts/demo.sh configurar   # crea .env.demo (fuera de Git) con contraseñas nuevas
# Llenar DEMO_MESA, DEMO_COORDINADOR, DEMO_COORDINADOR_FAP, DEMO_COORDINADOR_COMUNIDAD y
# DEMO_VOLUNTARIADO con el id de cada persona (ya deben tener ese rol).
scripts/demo.sh preparar     # → http://127.0.0.1:5174
```

`preparar` hace, en orden:

1. Un respaldo de la base original con `scripts/backup.sh`, en
   `~/respaldos-enlace-rural-hub/`. También se puede pasar un respaldo existente:
   `scripts/demo.sh preparar RUTA.dump`.
2. Crea los dos volúmenes de la demo, con la etiqueta `enlace.demo=true`. Se niega si ya
   existen.
3. Restaura el respaldo en la base `enlace_rural_demo` y la marca con
   `enlace.entorno = 'demo'`. Solo una base con esa marca acepta registros simulados y
   cuentas de prueba.
   Si junto al respaldo hay un `.comprobantes.tar`, lo copia al volumen de comprobantes de
   la demo.
4. Aplica las migraciones pendientes (`alembic upgrade head`) **solo en la copia**. Así se
   ensaya una migración antes de aplicarla a la original.
5. Prepara la copia para la presentación (`python -m app.preparar_demo`, que se niega en
   una base sin la marca de demo) y levanta la API y el frontend. Ver
   [Qué cambia en la copia](#qué-cambia-en-la-copia).

## Qué cambia en la copia

`app.preparar_demo` hace tres cosas, en una transacción y con auditoría. Repetirlo no
duplica nada.

| Cambio | Para qué | En la original |
|---|---|---|
| Reabre O26 (CERRADO → ABIERTO) | Registrar actividades, puntos, pagos, brigadas y otras operaciones durante la presentación | Sigue CERRADO |
| Cuentas de prueba `@demo.invalid` | Mostrar cada vista | No existen |
| Supuesto «Recursos complementarios estimados», $150,000 | Mostrar la proyección con los recursos que se esperan conseguir. Es **simulado**: no crea movimientos de caja, donativos, pagos ni ingresos, y no cambia el saldo inicial. Mesa lo cambia o lo desactiva desde la planeación (`PATCH /api/presupuesto/semestres/O26/supuestos/RECURSOS_COMPLEMENTARIOS`) | No puede existir: un trigger lo impide fuera de la demo |

El periodo y el monto se pueden cambiar en `.env.demo` (`DEMO_PERIODO`,
`DEMO_RECURSOS_COMPLEMENTARIOS`). Con el supuesto, la proyección de O26 en la demo suma:

- **Recursos proyectados**: cuotas asignadas a integrantes activos + recursos
  complementarios estimados (simulado).
- **Egresos proyectados**: transporte del plan, gastos operativos y fondos.
- **Resultado proyectado**: la diferencia entre ambos.

Las cifras se consultan en la demo (vista de Mesa o `GET /api/presupuesto/semestres/O26/proyeccion`);
no se copian al repositorio. Aparte quedan los ingresos históricos (pagos de la carga, ya
incluidos en las cuotas), el libro de caja (sin movimientos) y el disponible, que sigue **por confirmar**
mientras no exista la apertura de caja.

Como la fecha de corte de O26 es el 1 de diciembre de 2026, los puntos solo se pueden
registrar para actividades posteriores a esa fecha.

## Cuentas de prueba

Todas usan la contraseña `demo-enlace-2026` y no piden cambiarla. La demo solo escucha en
`127.0.0.1`: es local y privada.

| Correo | Vista |
|---|---|
| `mesa@demo.invalid` | Mesa |
| `coordinador@demo.invalid` | Coordinación de microproyecto |
| `coordinador.fap@demo.invalid` | Coordinación FAP |
| `coordinador.comunidad@demo.invalid` | Coordinación de comunidad |
| `voluntariado@demo.invalid` | Voluntariado |

Cada cuenta se liga a una persona real que **ya existe y ya tiene ese rol**. No se crean
integrantes, roles ni obligaciones. Qué persona corresponde a cada cuenta se guarda solo
en `.env.demo`, que no está en el repositorio. Las cuentas de prueba nunca existen en la
base original ni en el servidor.

## Restablecer, apagar y encender

```bash
scripts/demo.sh restablecer --confirmar               # vuelve a la misma copia inicial
scripts/demo.sh restablecer --confirmar --copia-nueva # parte de un respaldo nuevo de la original
scripts/demo.sh actualizar                            # respalda la demo, migra y la prepara
scripts/demo.sh bajar                                 # apaga; los volúmenes se conservan
scripts/demo.sh subir                                 # enciende sin restaurar
scripts/demo.sh estado
```

Cualquier otro comando de Compose sobre la demo pasa por el script, que fija el proyecto,
`.env.demo` y los volúmenes de la demo (y se niega si apuntan a los de la original):

```bash
scripts/demo.sh compose --profile herramientas run --rm herramientas python -m app.admin --help
```

`restablecer` no pierde información:

1. Guarda el estado actual de la demo (base y comprobantes) en
   `~/respaldos-enlace-rural-hub/demo/`.
2. Solo borra volúmenes con la etiqueta `enlace.demo=true`. Si un volumen no la tiene, se
   detiene.
3. Vuelve a ejecutar los pasos de `preparar`.

Los respaldos de la base original y de la demo no se borran nunca de forma automática.

## Cargar las cuotas en la demo

Los scripts de carga aceptan `--demo` para trabajar sobre la copia (ver
[formato de carga](formato_carga.md)):

```bash
scripts/importar_cuotas.sh RUTA/pagos_otonio_2026_conciliados.xlsx --demo            # revisión
scripts/importar_cuotas.sh RUTA/pagos_otonio_2026_conciliados.xlsx --demo --aplicar  # carga
```

## Qué revisar en la demo

| Cuenta | Recorrido |
|---|---|
| Mesa | Presupuesto → Tablero (KPI, cobranza por vencimiento, flujo de caja, fondos). Planeación → Simulación: cambiar la cuota, el supuesto de recursos complementarios o las brigadas y ver la diferencia. Cobranza → registrar un pago. Aprobaciones, Fondos (asignar responsable, entregar efectivo), Gastos, Recaudación (crear una rifa) y Caja (apertura) |
| Coordinación | Presupuesto → Mis fondos: asignado, usado y disponible; registrar un gasto con el efectivo entregado y subir la factura |
| Voluntariado | Presupuesto → Mi cuenta: cuota, parcialidades y adeudos; enviar un comprobante. Reembolsos: pedir uno con factura |

Todo lo que se registre queda solo en la copia; `restablecer --confirmar` lo borra.

## Entorno sintético

Las pruebas de Playwright usan datos ficticios en memoria, en otro proyecto:

```bash
docker compose -f docker-compose.e2e.yml up -d --build --wait   # http://127.0.0.1:5175
(cd frontend && npx playwright test)
docker compose -f docker-compose.e2e.yml down
```
