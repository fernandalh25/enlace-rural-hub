# API

Una sola aplicación FastAPI. La documentación interactiva, con ejemplos de cada
endpoint, está en <http://127.0.0.1:8000/docs> cuando la API está corriendo.

## Sesión

1. `POST /api/auth/login` con correo y contraseña. Devuelve un token válido por **4 horas**.
2. Envía el token en cada solicitud: `Authorization: Bearer <token>`.
3. `GET /api/auth/me` devuelve la persona, su rol, a qué puntos tiene acceso y los módulos.

El rol, la comunidad y el microproyecto **se fijan al iniciar sesión**. Si Mesa los
cambia, o desactiva la cuenta, el cambio se aplica cuando la persona vuelve a entrar o
cuando vence su sesión.

Después de 5 intentos fallidos con un mismo correo, ese correo queda bloqueado 15
minutos. El contador se guarda en memoria, así que se reinicia con la API.

### Contraseña temporal

1. Mesa crea la cuenta: `POST /api/integrantes/{id}/cuenta`. La respuesta incluye
   `password_temporal`, que **no se puede volver a consultar**.
2. La persona inicia sesión. Mientras `debe_cambiar_password` sea `true`, solo puede usar
   `/api/auth/me` y `/api/auth/cambiar-password`; las demás rutas responden 403.
3. `POST /api/auth/cambiar-password` devuelve un token nuevo, sin esa restricción.

Si la olvida, Mesa usa `PATCH /api/integrantes/{id}/cuenta` con
`{"restablecer_password": true}`.

## Menú

`/me` devuelve `modulos` con `disponible` y `acceso` (`LECTURA`, `EDICION` o vacío).

- Si `modulo_inicial` tiene valor, la persona solo accede a ese módulo: entra directo.
- Si está vacío, se muestra el menú. Los módulos con `disponible: false` aparecen como
  "Próximamente"; los que no tienen acceso, como restringidos.

Los accesos se definen solo en `backend/app/auth/permisos.py`.

## Endpoints

| Método | Ruta | Pantalla | Quién |
|---|---|---|---|
| POST | `/api/auth/login` | Inicio de sesión | Cualquiera |
| GET | `/api/auth/me` | Menú y datos de la sesión | Con sesión |
| POST | `/api/auth/cambiar-password` | Primer ingreso | Con sesión |
| GET | `/api/catalogos` | Filtros y formularios | Con sesión |
| GET | `/api/integrantes` | Gestión de voluntariado | Según alcance |
| POST | `/api/integrantes` | Registrar voluntario (empieza con 16) | Mesa |
| GET | `/api/integrantes/{id}` | Expediente y Mi progreso | Según alcance |
| PATCH | `/api/integrantes/{id}` | Nombre y activo | Mesa |
| PUT | `/api/integrantes/{id}/rol` | Cambiar rol | Mesa |
| PUT | `/api/integrantes/{id}/microproyecto` | Cambiar microproyecto | Mesa |
| POST | `/api/integrantes/{id}/cuenta` | Crear cuenta | Mesa |
| PATCH | `/api/integrantes/{id}/cuenta` | Activar, desactivar o restablecer | Mesa |
| GET | `/api/integrantes/{id}/movimientos` | Historial | Según alcance |
| POST | `/api/movimientos` | Registrar un lote | Mesa |
| POST | `/api/movimientos/{id}/reverso` | Revertir | Mesa |

Una persona fuera del alcance responde **404**, para no revelar que existe. Una acción
no permitida responde **403**. Los errores tienen la forma `{"detalle": "..."}`.

Los endpoints de Presupuesto (`/api/presupuesto/...`, hoy solo para Mesa) están en
[presupuesto/api.md](presupuesto/api.md). Ninguna ruta es pública, salvo el inicio de sesión
y `/api/salud`.

## Listado

`GET /api/integrantes` acepta `busqueda`, `comunidad_id`, `microproyecto_id`, `rol`,
`activo` (por defecto `true`), `periodo` (por ejemplo `O26`; por defecto, el abierto o, si no hay, el último cerrado),
`pagina` y `por_pagina`. El `resumen` usa los mismos filtros:

- `personas`
- `con_puntos_pendientes`
- `promedio_pendientes`

## Expediente

- `saldo`: puntos pendientes al inicio, acumulados en el semestre y pendientes actuales.
- `progreso`: dos avances distintos. Ninguno cambia el saldo.
  - **Histórico** — `liberacion_pct`: `(16 − pendientes) ÷ 16`.
  - **Semestre** — `semestre_pct`: `puntos_semestre ÷ meta_semestre`, con un máximo
    de 100%. Ver [reglas_puntuacion.md](reglas_puntuacion.md#meta-del-semestre).
    - `meta_semestre`: la meta del periodo (O26: 5) o, si al empezar el semestre debía
      menos, lo que debía.
    - `puntos_semestre`: las actividades que cuentan para la meta, menos las ausencias.
      Incluye lo importado del archivo del semestre.
    - Queda vacío si la meta es 0 (empezó sin deber nada). Es 100% si ya no debe nada.
  - `meta_semestre_cumplida`: llegó a su meta o ya no debe nada.
- `resumen`: actividades por periodo. `columnas` indica el orden de `valores`; la columna
  **"Periodos anteriores"** muestra los totales del archivo importado, que no indica en
  qué periodo se hizo cada actividad. Un valor vacío corresponde a una celda vacía en el
  archivo. Fase de contacto se cuenta en días.
- `puede_editar`: si se muestra "Registrar movimiento".
- `administracion`: cuenta, historial de roles e historial de microproyectos. Solo Mesa.

## Registro en lote

```json
POST /api/movimientos
{
  "lote_id": "3f1c…",            // UUID generado por el frontend
  "descripcion": "Brigada Saucillo 12 sep",
  "clase": "REGISTRO",           // o "AJUSTE", con "motivo"
  "fecha_actividad": "2026-09-12",
  "elementos": [
    {"integrante_id": 4, "tipo": "BRIGADA_SIMPLE", "cantidad": 1},
    {"integrante_id": 7, "tipo": "AUSENCIA_SIMPLE", "cantidad": 1},
    {"integrante_id": 9, "tipo": "FASE_CONTACTO", "cantidad": 5}
  ]
}
```

- **Todo o nada:** si un elemento falla, no se guarda ninguno. La respuesta 422 indica
  cuáles fallaron en `errores` (`indice`, `integrante_id`, `detalle`).
- **Sin duplicados:** genera un `lote_id` nuevo para cada registro y reutilízalo si
  repites el envío. Un lote repetido responde 200 con `repetido: true` y no se guarda dos
  veces.
- Las ausencias se registran con cantidad positiva; su peso negativo aumenta los
  pendientes.
- Para registrar una sola persona, envía un lote con un elemento.
- **Ligado a una brigada o evento** (opcional): `"actividad_id": 12` liga el lote a la
  actividad de Presupuesto, sin duplicarla. Solo en registros (no en ajustes), con la fecha
  dentro de las de la actividad, en el periodo abierto y con los tipos de esa actividad
  (brigada: `BRIGADA_*` y `AUSENCIA_SIMPLE/DOBLE`; evento: `EVENTO_RECAUDACION` y
  `AUSENCIA_EVENTO`). Cada persona se registra una sola vez por actividad. Marcar una
  salida como realizada en Presupuesto no crea puntos: se registran solo aquí.

## Datos de prueba

```bash
docker compose run --rm herramientas python -m app.demo
```

Crea 13 personas ficticias y cuentas `@demo.invalid` para cada rol, todas con la
contraseña `demo-enlace-2026`. Bórralas antes de la carga real:

```bash
scripts/limpiar_demo.sh --confirmar
```

El script hace un respaldo y no borra nada si encuentra una cuenta o una importación real.

## Cuenta de administración

Es una cuenta con los permisos de Mesa que no corresponde a ninguna persona: no tiene
puntos, comunidad ni microproyecto y no aparece en los listados. En `/api/auth/me`
devuelve `es_administracion: true` e `integrante: null`. Sus movimientos aparecen como
registrados por "Administración del sistema". Solo se crea desde la terminal:

```bash
docker compose run --rm herramientas python -m app.admin crear-administracion \
  --email persona@correo.com
```

## Primera cuenta de Mesa

Para dar el rol de Mesa y una cuenta a una persona ya cargada, con su id:

```bash
docker compose run --rm herramientas python -m app.admin crear-mesa \
  --integrante-id 12 --email persona@correo.com
```

Muestra una contraseña temporal una sola vez.
