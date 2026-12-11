# Formato de carga de un semestre

La carga da de alta a las personas de un semestre con su rol, microproyecto y
saldo inicial. Acepta `.xlsx`, `.xlsm` (no ejecuta macros) y `.csv` en UTF-8.
Solo se lee la primera hoja y el primer renglón debe tener los encabezados.

Los archivos con datos personales **nunca** se guardan en este repositorio.

## Columnas

| Columna | Obligatoria | Contenido |
|---|---|---|
| `id` | no | Debe ir vacía por ahora: la carga solo crea personas nuevas. |
| `periodo` | no | Código del periodo abierto, por ejemplo `O26`. |
| `fila_origen` | no | Número de la persona en la hoja original (`#`). |
| `nombre` | sí | Nombre completo. |
| `comunidad` | sí | Huehuetlilla, Plomosas o Saucillo (sin importar acentos ni mayúsculas). |
| `microproyecto` | sí | DIA, FAP, PDC o TFE. |
| `rol` | no | MESA, COORDINADOR, COORDINADOR_FAP, COORDINADOR_COMUNIDAD o VOLUNTARIADO (vacío = VOLUNTARIADO). |
| `puntos_pendientes_inicio` | sí | Puntos pendientes al inicio del semestre anterior. |
| `puntos_acumulados` | sí | Puntos realizados en ese semestre. |
| `puntos_pendientes` | sí | Lo que la persona debe ahora. **Es su saldo inicial.** |
| `brigadas_simples`, `brigadas_dobles`, `eventos_recaudacion`, `ausencias_eventos`, `ausencias_simples`, `ausencias_dobles`, `dias_fase_contacto` | no | Conteos enteros. Se guardan como historial y no cambian el saldo. |

Los puntos admiten hasta 2 decimales. Los renglones vacíos se ignoran.

También se acepta la hoja con los encabezados que usa Mesa:

| Encabezado de Mesa | Columna |
|---|---|
| `#` | `fila_origen` |
| `MP` | `microproyecto` |
| `Brigadas pendientes (inicio …)` | `puntos_pendientes_inicio` |
| `Brigadas realizadas` | `puntos_acumulados` |
| `Debes` | `puntos_pendientes` |
| `Brigadas simples`, `Brigadas dobles`, `Eventos de recaudación` | conteos |
| `Ausencias a eventos de recaudación`, `Ausencias a brigadas simples`, `Ausencias a brigadas dobles` | conteos |
| `Fase de contacto` | `dias_fase_contacto` |

## Cómo se usa

```bash
scripts/importar.sh RUTA_DEL_ARCHIVO            # solo revisa; no escribe nada
scripts/importar.sh RUTA_DEL_ARCHIVO --aplicar  # respaldo + carga en una transacción
```

El archivo se manda al contenedor por la entrada estándar (no se monta ninguna
carpeta). El reporte se guarda junto al archivo, fuera del repositorio, porque
lista los nombres de las personas con un rol distinto de VOLUNTARIADO.

## Qué revisa

**Errores** (bloquean la carga): columnas desconocidas o faltantes, números
inválidos, conteos con decimales o negativos, comunidad, microproyecto o rol
desconocidos, periodo distinto del abierto, nombres o `#` repetidos, nombres
que ya existen en la base y una importación completada previa del mismo periodo.

**Advertencias** (no bloquean):

- `puntos_pendientes_inicio − puntos_acumulados ≠ puntos_pendientes`. Se usa
  `puntos_pendientes`.
- Los conteos multiplicados por los pesos del periodo no dan `puntos_acumulados`.
- Más días de fase de contacto que el máximo anual.
- Nombres de una sola palabra.

Los mensajes se refieren a cada persona como `fila N (#M)` y nunca por su nombre.

## Qué guarda

En una sola transacción, por cada renglón: la persona, su rol y microproyecto
vigentes, su inscripción al periodo con `origen = IMPORTACION` y
`puntos_iniciales = puntos_pendientes`, el corte original en `cortes_importados`
y una entrada de auditoría. También guarda la importación con el SHA-256 del
archivo y un reporte sin nombres.

Si algo falla no se guarda ninguna persona y queda una importación `FALLIDA`.
Solo puede haber una importación `COMPLETADA` por periodo.
