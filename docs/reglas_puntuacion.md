# Reglas de puntuación

```
puntos pendientes actuales = puntos pendientes al inicio − puntos acumulados
```

| Nombre en el archivo | Nombre en la interfaz |
|---|---|
| Brigadas pendientes (inicio) | Puntos pendientes al inicio |
| Brigadas realizadas | Puntos acumulados en el semestre |
| Debes | Puntos pendientes actuales |

Un saldo negativo significa que la persona tiene puntos a favor. Para las personas
importadas, los puntos acumulados solo incluyen movimientos posteriores a la carga. Lo
anterior se muestra aparte, como historial importado.

## Pesos de O26

| Actividad | Puntos por unidad | Estado |
|---|---:|---|
| Brigada simple / ausencia | +0.70 / −0.70 | **Por confirmar** |
| Brigada doble / ausencia | +1.30 / −1.30 | **Por confirmar** |
| Recaudación / ausencia | +0.20 / −0.20 | **Por confirmar** |
| Fase de contacto, por día (máximo 8) | +0.75 | Coincide en la tabla de liberación y el archivo |
| Ajuste de puntos (solo correcciones) | 1 | Definido por el sistema |

Una ausencia resta lo mismo que habría sumado la asistencia y aumenta los puntos
pendientes. Las ausencias se registran con cantidad **positiva**; el peso es negativo.

### Pendiente antes de registrar actividades reales

La tabla de liberación indica 0.5 / 1.5 / 0.25, no 0.7 / 1.3 / 0.2. El total para dos
semestres, cada uno con 2 simples, 2 dobles y 4 recaudaciones, más 8 días de fase, es:

| Pesos | Total |
|---|---:|
| 0.7 / 1.3 / 0.2 (actuales) | 15.6 |
| 0.5 / 1.5 / 0.25 | 16 |

Mesa debe confirmar los pesos. Si cambian, se actualizarán en una migración. Cada
movimiento conserva el peso con el que se registró, así que **los movimientos ya
guardados no se recalculan**.

## Fase de contacto

Se registran los días asistidos. Por ejemplo, 5 días suman 3.75 puntos y 8 días, 6.
El máximo es de 8 días por persona en el año calendario, incluidos los días importados.
Se supone que los días del archivo corresponden a la fase de 2026.

## Cambio de semestre

- Los nuevos ingresos empiezan con 16 puntos, aunque entren a mitad del semestre.
- Las demás personas continúan con su saldo, aunque sea negativo. No se suman otros 16.
- Quien regresa después de una pausa también conserva su saldo.
- Para abrir un semestre, primero deben existir sus reglas. No se copian automáticamente.

## Carga inicial

El archivo de Otoño 2026 será la referencia y "Debes" será el saldo inicial. El
importador conservará los valores originales y señalará las inconsistencias, pero no las
corregirá. Mesa debe revisar los casos donde "Debes" no coincide con inicio − realizados.
