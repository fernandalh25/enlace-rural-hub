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
| Brigada simple / ausencia | +0.70 / −0.70 | Decidido |
| Brigada doble / ausencia | +1.30 / −1.30 | Decidido |
| Recaudación / ausencia | +0.20 / −0.20 | Decidido |
| Fase de contacto, por día (máximo 8) | +0.75 | Coincide en la tabla de liberación y el archivo |
| Ajuste de puntos (solo correcciones) | 1 | Definido por el sistema |

Una ausencia resta lo mismo que habría sumado la asistencia y aumenta los puntos
pendientes. Las ausencias se registran con cantidad **positiva**; el peso es negativo.

Los pesos de O26 coinciden con la tabla de liberación vigente: por semestre se piden 2
brigadas simples, 2 dobles y 5 recaudaciones (2 × 0.7 + 2 × 1.3 + 5 × 0.2 = 5 puntos).
Con dos semestres (10) y la fase de contacto (8 días × 0.75 = 6) se llega a los 16. Una
versión anterior de la tabla usaba 0.5 / 1.5 / 0.25 con 4 recaudaciones. Si cambian en otro semestre, se definen en sus reglas. Cada
movimiento conserva el peso con el que se registró, así que **los movimientos ya
guardados no se recalculan**.

## Meta del semestre

Lo que la persona debe es un solo saldo acumulado entre semestres, y la meta no lo
cambia: solo sirve para medir el avance del semestre.

- Cada periodo define su meta (`periodos.meta_semestre`). En O26 son **5 puntos**.
- **Si alguien debe menos que la meta** al empezar el semestre, su meta es lo que
  debe. Si no debe nada, la meta queda cumplida.
- **Qué cuenta:** las actividades marcadas con `cuenta_para_meta` en las reglas del
  periodo. En otoño: brigadas simples y dobles y recaudaciones, menos sus ausencias.
  La **fase de contacto cuenta en primavera**, porque se hace al final de ese semestre.
  Los ajustes nunca cuentan; los reversos restan lo que revierten.
- **Personas importadas:** el inicio del semestre es "Brigadas pendientes (inicio)" del
  archivo (no "Debes", que ya descuenta lo hecho), y sus conteos de actividades por los
  pesos del periodo se suman a lo registrado después.
- Para abrir un semestre debe tener meta. Para primavera se espera 11 (5 de brigadas y
  recaudaciones + 6 de la fase), pero se confirma al abrirlo.

## Fase de contacto

Se registran los días asistidos. Por ejemplo, 5 días suman 3.75 puntos y 8 días, 6.
El máximo es de 8 días por persona en el año calendario, incluidos los días importados.
Se supone que los días del archivo corresponden a la fase de 2026.

## Cambio de semestre

- Los nuevos ingresos empiezan con 16 puntos, aunque entren a mitad del semestre.
- Las demás personas continúan con su saldo, aunque sea negativo. No se suman otros 16.
- Quien regresa después de una pausa también conserva su saldo.
- Para abrir un semestre, primero deben existir sus reglas. No se copian automáticamente.

## Carga inicial y fecha de corte

"Debes" (`puntos_pendientes`) es el saldo inicial de cada persona importada. El
importador conserva los valores originales y señala las inconsistencias, pero no las
corrige. Ver [formato_carga.md](formato_carga.md).

La **fecha de corte** del periodo indica hasta qué día llegan las actividades del
archivo. Desde entonces no se pueden registrar actividades con esa fecha o anteriores;
el servicio y el trigger las rechazan. Los ajustes y reversos siguen permitidos.

```bash
docker compose run --rm herramientas python -m app.admin fijar-corte \
  --periodo O26 --fecha AAAA-MM-DD
```

Un semestre se **cierra sin abrir otro** con el comando siguiente. Los saldos y
movimientos se conservan y ya no se registran actividades en él. Sin un periodo abierto,
las consultas muestran el último cerrado.

```bash
docker compose run --rm herramientas python -m app.admin cerrar-periodo --periodo O26
```
