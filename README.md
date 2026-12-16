# Enlace Rural Hub

Plataforma web modular para la gestión de Enlace Rural, con dos módulos:

- **Voluntariado**: el sistema de puntos.
- **Presupuesto**: planeación y simulación del semestre, cuotas y parcialidades, cobranza,
  comprobantes, brigadas y transporte, fondos y responsables, gastos y reembolsos, rifas,
  donativos y eventos, y libro de caja.

**Estado:** los dos módulos tienen listos la base de datos, la API, las cargas, los
respaldos y el frontend. Presupuesto todavía no está en el servidor: ver
[plan](docs/presupuesto/plan.md).

> Este repositorio es público. No subas datos personales, información financiera real,
> archivos Excel, comprobantes, respaldos ni contraseñas. Antes de cualquier push, corre
> `scripts/verificar_privacidad.sh` (revisa el árbol y todo el historial).

## Requisitos

Docker con Docker Compose. Los scripts de respaldo requieren Bash y `shasum`.

## Primer arranque

```bash
cp .env.example .env        # agrega una contraseña distinta en cada variable
chmod 600 .env
docker volume create enlace_rural_hub_pgdata
docker volume create enlace_rural_hub_comprobantes
docker compose up -d --wait postgres
docker compose run --build --rm herramientas alembic upgrade head
```

Los volúmenes se crean **una sola vez**. Después basta con `docker compose up -d`, que
levanta PostgreSQL, la API y el frontend. Antes de aplicar nuevas migraciones, ejecuta
`scripts/backup.sh` (respalda la base y los comprobantes).

| Servicio | Dirección (solo desde esta computadora) |
|---|---|
| **Frontend** | <http://127.0.0.1:5173> |
| API y documentación | <http://127.0.0.1:8000/docs> |
| PostgreSQL | `127.0.0.1:5433`, base `enlace_rural` |

## Demo con datos reales

Una copia de la base original, en otro proyecto de Docker Compose con volúmenes propios
(puerto 5174). Se puede modificar durante la presentación y restablecer sin tocar la base
original. Procedimiento completo: [docs/presupuesto/demo.md](docs/presupuesto/demo.md).

```bash
scripts/demo.sh preparar                # copia la base original y levanta http://127.0.0.1:5174
scripts/demo.sh restablecer --confirmar # vuelve a la copia inicial
scripts/demo.sh actualizar              # respalda la demo, aplica migraciones y la prepara
scripts/demo.sh bajar                   # apaga la demo; sus volúmenes se conservan
```

En la copia, O26 se reabre para la presentación y la proyección incluye un supuesto
simulado de recursos complementarios ($150,000). Nada de eso existe en la base original.
Hay cinco cuentas de prueba, una por vista. Sus correos están en
[demo.md](docs/presupuesto/demo.md#cuentas-de-prueba); solo funcionan en la copia local.

```bash
scripts/verificar_privacidad.sh         # antes de cualquier push: sin hallazgos
```

## Entorno sintético (pruebas de Playwright)

Datos ficticios en memoria (puerto 5175); nunca toca los datos reales. Las cuentas terminan
en `@demo.invalid` y usan la contraseña `demo-enlace-2026`.

```bash
docker compose -f docker-compose.e2e.yml up -d --build --wait   # http://127.0.0.1:5175
docker compose -f docker-compose.e2e.yml down                    # lo borra
```

> **macOS e iCloud:** si el Escritorio o Documentos se sincronizan con iCloud, macOS
> puede dejar archivos del proyecto solo en la nube. Docker no puede leerlos. Conviene
> guardar el proyecto en una carpeta que no se sincronice, por ejemplo `~/proyectos`.

## Pruebas

Usan bases temporales y datos ficticios, separados de la base real.

```bash
# Base de datos, API y permisos por rol
docker compose -f docker-compose.test.yml run --build --rm tests
docker compose -f docker-compose.test.yml down

# Persistencia, respaldo (base y comprobantes), restauración y limpieza de datos de prueba
scripts/test_persistencia.sh

# Frontend: unitarias y de extremo a extremo (con el entorno sintético levantado)
cd frontend && npm ci && npm test
npx playwright install --only-shell chromium   # una vez
npm run e2e
```

## Estructura

```
backend/app/api/         endpoints (FastAPI)
backend/app/auth/        sesiones, contraseñas y permisos por rol
backend/app/models/      tablas (SQLAlchemy)
backend/app/schemas/     datos de entrada y salida de la API
backend/app/services/    reglas de puntos, cuentas, lotes, presupuesto, brigadas, proyección,
                         cobranza, recaudación, fondos, tablero y archivos privados
backend/app/importer/    carga de puntos de un semestre
backend/app/etl_presupuesto/  carga de la configuración del presupuesto
backend/app/etl_cuotas/       carga histórica de cuotas y pagos
backend/migrations/      esquema y datos iniciales (Alembic)
backend/tests/           pruebas con datos ficticios
frontend/                interfaz web (React + Vite, servida por Nginx)
frontend/src/modules/    un módulo por carpeta: voluntariado y presupuesto
scripts/                 respaldo, restauración, demo, cargas y verificación de privacidad
docs/                    documentación
```

## Documentación

- [API](docs/api.md)
- [Esquema de la base](docs/esquema.md)
- [Reglas de puntuación](docs/reglas_puntuacion.md)
- [Permisos](docs/permisos.md)
- [Persistencia y respaldos](docs/respaldos.md)
- [Formato de carga de un semestre](docs/formato_carga.md)
- [Especificaciones del frontend](docs/frontend_especificaciones.md)
- [Despliegue en AWS Lightsail](docs/despliegue.md)
- Presupuesto: [decisiones](docs/presupuesto/decisiones.md), [API](docs/presupuesto/api.md),
  [esquema](docs/presupuesto/esquema.md), [carga (ETL)](docs/presupuesto/formato_carga.md),
  [demo](docs/presupuesto/demo.md) y [plan](docs/presupuesto/plan.md)

## Licencia

[MIT](LICENSE)
