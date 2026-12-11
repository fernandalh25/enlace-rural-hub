# Enlace Rural Hub

Plataforma web modular para la gestión de Enlace Rural. La primera etapa es el
sistema de puntos de voluntariado.

**Estado:** están listos la base de datos, la API y los respaldos. Faltan el
importador y el frontend.

> Este repositorio es público. No subas datos personales, archivos de puntos,
> respaldos ni contraseñas.

## Requisitos

Docker con Docker Compose. Los scripts de respaldo requieren Bash y `shasum`.

## Primer arranque

```bash
cp .env.example .env        # agrega una contraseña distinta en cada variable
chmod 600 .env
docker volume create enlace_rural_hub_pgdata
docker compose up -d --wait postgres
docker compose run --build --rm herramientas alembic upgrade head
```

El volumen se crea **una sola vez**. Después basta con `docker compose up -d`, que
levanta PostgreSQL y la API. Antes de aplicar nuevas migraciones, ejecuta
`scripts/backup.sh`.

| Servicio | Dirección (solo desde esta computadora) |
|---|---|
| API y documentación | <http://127.0.0.1:8000/docs> |
| PostgreSQL | `127.0.0.1:5433`, base `enlace_rural` |

Para probar el frontend sin datos reales, consulta "Datos de prueba" en
[docs/api.md](docs/api.md).

> **macOS e iCloud:** si el Escritorio o Documentos se sincronizan con iCloud, macOS
> puede dejar archivos del proyecto solo en la nube. Docker no puede leerlos. Conviene
> guardar el proyecto en una carpeta que no se sincronice, por ejemplo `~/proyectos`.

## Pruebas

Usan bases temporales y datos ficticios, separados de la base real.

```bash
# Base de datos, API y permisos por rol
docker compose -f docker-compose.test.yml run --build --rm tests
docker compose -f docker-compose.test.yml down

# Persistencia, respaldo, restauración y limpieza de datos de prueba
scripts/test_persistencia.sh
```

## Estructura

```
backend/app/api/         endpoints (FastAPI)
backend/app/auth/        sesiones, contraseñas y permisos por rol
backend/app/models/      tablas (SQLAlchemy)
backend/app/schemas/     datos de entrada y salida de la API
backend/app/services/    reglas de puntos, cuentas, lotes y consultas
backend/migrations/      esquema y datos iniciales (Alembic)
backend/tests/           pruebas con datos ficticios
scripts/                 respaldo, restauración y limpieza de datos de prueba
docs/                    documentación
```

## Documentación

- [API](docs/api.md)
- [Esquema de la base](docs/esquema.md)
- [Reglas de puntuación](docs/reglas_puntuacion.md)
- [Permisos](docs/permisos.md)
- [Persistencia y respaldos](docs/respaldos.md)
- [Formato de carga de un semestre](docs/formato_carga.md)

## Licencia

[MIT](LICENSE)
