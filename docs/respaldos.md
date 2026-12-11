# Persistencia y respaldos

Los datos se guardan en el volumen externo `enlace_rural_hub_pgdata`, que es
independiente del contenedor.

| Situación | ¿Se conservan los datos? |
|---|---|
| Reiniciar, borrar o reconstruir el contenedor | Sí |
| `docker compose down` o `docker compose down -v` | Sí |
| Borrar el volumen manualmente o restablecer Docker | No: se necesita un respaldo |
| Falla o pérdida de la computadora | No: se necesita un respaldo en otro equipo o servicio |

**El volumen no sustituye a los respaldos.** Un respaldo permite recuperar los datos
hasta el momento en que se hizo.

**No ejecutes** `docker volume rm enlace_rural_hub_pgdata`,
`docker volume prune --all` ni la opción de Docker Desktop para borrar todos los datos.

## Crear un respaldo

```bash
scripts/backup.sh
BACKUP_DIR=/otra/carpeta scripts/backup.sh   # opcional
```

De forma predeterminada, se guarda en `~/respaldos-enlace-rural-hub`. El script no
permite usar una carpeta dentro del repositorio. Crea un respaldo **antes de cada
migración o importación**. El archivo contiene datos personales y **no está cifrado**.

## Restaurar

```bash
scripts/restore.sh RUTA/RESPALDO.dump nombre_base_nueva
```

El script siempre restaura en una base nueva. Si hay un archivo `.sha256`, primero
comprueba la integridad del respaldo. Después de restaurar:

1. Revisa los datos en la base nueva.
2. Cambia `POSTGRES_DB` en `.env` por el nombre de esa base.
3. Ejecuta `docker compose up -d --wait postgres`.
4. Conserva la base anterior hasta confirmar que todo funciona.

En otra computadora, sigue primero los pasos de "Primer arranque" del README **sin
ejecutar las migraciones**. El archivo `.env` no se incluye en el respaldo: guarda las
contraseñas por separado en un lugar seguro o define otras en la instalación nueva.

## Antes de usar datos reales

- [ ] Programar respaldos automáticos y avisos en caso de error.
- [ ] Cifrar los respaldos y limitar quién puede acceder a ellos.
- [ ] Guardar una copia fuera de la computadora.
- [ ] Definir cuánto tiempo se conservarán.
- [ ] Probar la restauración periódicamente.

`scripts/test_persistencia.sh` prueba este proceso con datos ficticios y un volumen
temporal.
