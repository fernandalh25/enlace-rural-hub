# Despliegue en AWS Lightsail

| Concepto | Valor |
|---|---|
| Dirección | <https://52-207-50-63.sslip.io> |
| Servidor | Lightsail `enlace-rural-hub-servidor`, Ubuntu 24.04, 2 GB (plan `small_3_0`), us-east-1a |
| IP fija | `enlace-rural-hub-ip` (52.207.50.63) |
| Costo | 12 USD al mes. Alerta de presupuesto: 15 USD |
| Acceso | `ssh enlace-rural-hub` (llave `~/.ssh/enlace_rural_lightsail`, solo en la computadora de quien administra) |

**El servidor es ahora la fuente de verdad.** La base local de la computadora es una
copia antigua: no registres nada ahí.

## Cómo está armado

Solo Caddy recibe tráfico de internet (80 y 443): obtiene y renueva el certificado
HTTPS y envía todo al frontend; Nginx envía `/api/` a la API. PostgreSQL y la API no
tienen puertos publicados. Ver [`docker-compose.prod.yml`](../docker-compose.prod.yml).

El `.env` del servidor (contraseñas y `JWT_SECRET`) se generó en el servidor y solo
existe ahí, con `COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml`.

Protecciones: firewall (Lightsail y `ufw`) solo con 22, 80 y 443; SSH solo con llave;
`fail2ban`; actualizaciones de seguridad automáticas; cabeceras HSTS y CSP; bloqueo de
15 minutos tras 5 intentos fallidos de inicio de sesión.

## Actualizar el código

Desde la computadora, en la raíz del repositorio y con los cambios en un commit:

```bash
scripts/servidor/actualizar.sh
```

El script deja la carpeta del servidor idéntica al último commit (incluso borra los
archivos que ya no existen), conserva el `.env` del servidor, compila, hace un
respaldo, aplica las migraciones pendientes, reinicia y comprueba que responda. Si hay
cambios sin commit, no sube nada. La versión publicada queda en `~/enlace-rural-hub/VERSION`.

## Respaldos

Son archivos de `pg_dump` en el **disco del propio servidor** (`~/respaldos`), no un
servicio aparte de AWS, así que no tienen costo extra: ocupan unos 66 KB cada uno
dentro de los 60 GB del plan.

- Diario a las 03:15 (hora de México) y antes de cada actualización; se conservan 14 días.
- **Si el servidor se pierde, se pierden con él.** Descárgalos a otra computadora con
  regularidad (no se activaron los snapshots automáticos de Lightsail):

```bash
mkdir -p ~/respaldos-enlace-rural-hub/servidor
scp 'enlace-rural-hub:respaldos/*.dump*' ~/respaldos-enlace-rural-hub/servidor/
```

Para restaurar, ver [respaldos.md](respaldos.md).

## Llevar Presupuesto al servidor (pendiente)

Todavía no se hace: primero se revisan el frontend y la demo en local. Cuando se decida:

1. **Privacidad.** `scripts/verificar_privacidad.sh` sin hallazgos. Revisa `git status`:
   no debe haber `.env*`, `*.xlsx`, `*.csv`, `*.dump` ni archivos de `data/`, `backups/` o
   `uploads/` rastreados.
2. **Pruebas.** Todas en verde:
   - la suite del backend con `alembic check`;
   - `scripts/test_persistencia.sh`;
   - `npm test`;
   - Playwright con el entorno sintético.
3. **Repositorio.** Integrar `modulo-presupuesto` en `main` y hacer push (solo después del
   paso 1).
4. **Ensayo.** Descargar un respaldo del servidor y ensayarlo en local. Restaurarlo en una
   base nueva, aplicar 0006–0008 y repetir las cargas de configuración, cuota y cuotas. Ver
   [la transición](presupuesto/plan.md#transición-al-entorno-real).
5. **Servidor.** Ejecutar `scripts/servidor/actualizar.sh`. `aplicar.sh` crea el volumen de
   comprobantes si falta, respalda, migra y reinicia.
6. **Cargas.** En el servidor, repetir las cargas del paso 4 con `--aplicar`, con respaldo
   previo. Comparar los totales de control con los del ensayo.
7. **Lo que no se lleva.** Las cuentas de prueba, la reapertura de O26 y el supuesto
   simulado de $150,000 existen solo en la demo; `app.preparar_demo` se niega fuera de ella.
   La primera cuenta de Mesa se crea con `python -m app.admin crear-mesa`; las demás, desde
   la administración de personas del frontend.
8. **Respaldos.** Desde ese momento, el respaldo diario también guarda los comprobantes
   (`*.dump.comprobantes.tar`). Descárgalos con el resto:
   `scp 'enlace-rural-hub:respaldos/*.dump*' …`.

## Pendientes

- [ ] Dominio propio (cambiar `DOMINIO` en el `.env` del servidor y reiniciar Caddy).
- [ ] Copia automática de los respaldos fuera del servidor (o snapshots de Lightsail).
- [ ] Revisar el diseño en celular: el voluntariado entrará desde su teléfono.
- [ ] Aviso de privacidad para integrantes.
