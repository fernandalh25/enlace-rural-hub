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

Cada respaldo son dos archivos en el **disco del propio servidor** (`~/respaldos`): la base
(`pg_dump`) y los comprobantes (`.comprobantes.tar`), cada uno con su `.sha256`. No es un
servicio aparte de AWS, así que no tiene costo extra.

- Diario a las 03:15 (hora de México) y antes de cada actualización; se conservan 14 días.
- **Si el servidor se pierde, se pierden con él.** Descárgalos a otra computadora con
  regularidad (no se activaron los snapshots automáticos de Lightsail):

```bash
mkdir -p ~/respaldos-enlace-rural-hub/servidor
scp 'enlace-rural-hub:respaldos/*.dump*' ~/respaldos-enlace-rural-hub/servidor/   # base y comprobantes
```

Para restaurar, ver [respaldos.md](respaldos.md).

## Presupuesto en el servidor (16/12/2026)

Aplicado con la versión `cb9b7f5`. El procedimiento, que sirve para cambios parecidos:

1. **Privacidad y pruebas.** `scripts/verificar_privacidad.sh` sin hallazgos; suite del
   backend con `alembic check`, `scripts/test_persistencia.sh`, `npm test` y Playwright en
   verde.
2. **Repositorio.** Rama integrada en `main` con un Pull Request.
3. **Respaldo.** `scripts/backup.sh` en el servidor y copia descargada a la computadora.
4. **Ensayo.** El respaldo del servidor restaurado en un proyecto de Compose temporal, con
   volúmenes propios. Ahí: comparar el padrón con la base local verificada, migrar, cargar y
   comparar cada tabla. Comprobar permisos con cuentas temporales **solo en la copia**.
5. **Servidor.** `scripts/servidor/actualizar.sh` desde un clon limpio de `main`.
   `aplicar.sh` crea el volumen de comprobantes si falta, respalda, migra y reinicia.
6. **Cargas**, con respaldo previo y en este orden, cada una primero sin `--aplicar`. El
   archivo privado viaja por la entrada estándar de SSH y no se guarda en el servidor:

   ```bash
   ssh enlace-rural-hub 'cd ~/enlace-rural-hub && docker compose --profile herramientas \
     run --rm -T herramientas python -m app.etl_presupuesto --archivo - --aplicar' \
     < presupuesto.xlsx
   # configurar-cuota con los montos y fechas vigentes (app.admin configurar-cuota … --aplicar)
   ssh enlace-rural-hub 'cd ~/enlace-rural-hub && docker compose --profile herramientas \
     run --rm -T herramientas python -m app.etl_cuotas --archivo - --rifas-cumplidas --aplicar' \
     < pagos.xlsx
   ```

7. **Verificación.** Totales de control, tablas iguales a las de la base local, HTTPS, 401 sin
   sesión en todas las operaciones, y ninguna cuenta de prueba, supuesto ni registro simulado.

Las cuentas de prueba, la reapertura de O26 y el supuesto de recursos complementarios
existen solo en la demo; `app.preparar_demo` se niega fuera de ella. La primera cuenta de
Mesa se crea con `python -m app.admin crear-mesa`; las demás, desde la administración de
personas del frontend.

**Volver atrás.** Restaurar el respaldo previo en una base nueva (`scripts/restore.sh`),
cambiar `POSTGRES_DB` en el `.env` del servidor y publicar el commit anterior con
`actualizar.sh`.

**Pendiente en el servidor:** decidir el cierre de O26 en Voluntariado
(`python -m app.admin cerrar-periodo --periodo O26`; no tiene un comando para reabrir) y
crear las cuentas de coordinación y voluntariado.

## Pendientes

- [ ] Dominio propio (cambiar `DOMINIO` en el `.env` del servidor y reiniciar Caddy).
- [ ] Copia automática de los respaldos fuera del servidor (o snapshots de Lightsail).
- [ ] Revisar el diseño en celular: el voluntariado entrará desde su teléfono.
- [ ] Aviso de privacidad para integrantes.
