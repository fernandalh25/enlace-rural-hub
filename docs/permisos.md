# Permisos

La API aplica estas reglas en cada endpoint. Los accesos a módulos se definen solo en
[`backend/app/auth/permisos.py`](../backend/app/auth/permisos.py).

Cada persona tiene un solo rol a la vez. Solo Mesa asigna roles y modifica puntos,
incluidos los de Mesa y las coordinaciones.

| Rol | Puntos que puede ver | Puede modificar puntos |
|---|---|---|
| `MESA` | Todos | Sí, todos |
| `COORDINADOR` | Los propios y los de voluntarios de su misma comunidad **y** microproyecto | No |
| `COORDINADOR_FAP` | La misma regla que `COORDINADOR` | No |
| `COORDINADOR_COMUNIDAD` | Los propios y los de todos en su comunidad, incluidos coordinadores, excepto Mesa | No |
| `VOLUNTARIADO` | Solo los propios, con el desglose completo | No |

- La cuenta de administración tiene los mismos permisos que `MESA`, pero no es una
  persona del voluntariado (ver [api.md](api.md#cuenta-de-administración)).
- Si una persona tiene dos cargos, se le asigna el rol con más acceso:
  `MESA` > `COORDINADOR_COMUNIDAD` > `COORDINADOR` / `COORDINADOR_FAP` > `VOLUNTARIADO`.
- "Voluntarios" se refiere a personas cuyo rol actual es `VOLUNTARIADO`.
- El rol, la comunidad y el microproyecto **de quien consulta** se fijan al iniciar
  sesión y duran lo que la sesión (4 horas). Un cambio de rol o una cuenta desactivada
  se aplica en el siguiente inicio de sesión.
- El rol y el microproyecto **de las demás personas** se leen de la base en cada
  consulta. Por ejemplo, si Mesa cambia el proyecto de un voluntario, su coordinador
  deja de verlo de inmediato.
- La API filtra los datos. Una persona fuera del alcance responde 404.
- Solo Mesa ve quién registró cada movimiento.
- El historial importado tiene los mismos permisos que los puntos.
- Solo Mesa puede consultar las importaciones y la auditoría.

## Módulos y menú

Si un rol accede a un solo módulo, entra directo; si accede a varios, ve el menú. Hoy,
Voluntariado entra directo y los demás roles ven el menú. Cuando un módulo nuevo dé
acceso a Voluntariado, verá el menú sin cambiar el frontend.

Los módulos futuros todavía no existen. "Sin edición" no incluye permiso de lectura;
eso se definirá con cada módulo. Los casos marcados con \* también están por definir.
Hasta entonces, Voluntariado no tiene acceso a Brigadas.

| Rol | Brigadas | Presupuestos | FAP |
|---|---|---|---|
| `MESA` | Ver y modificar | Ver y modificar | Ver y modificar |
| `COORDINADOR` | Gestionar y modificar | Sin acceso | Sin edición |
| `COORDINADOR_FAP` | Sin edición | Sin acceso | Ver y modificar |
| `COORDINADOR_COMUNIDAD` | Ver lo de su comunidad\* | Sin acceso | Ver lo de su comunidad, si aplica\* |
| `VOLUNTARIADO` | Consulta autorizada (por habilitar) | Sin acceso | Sin acceso |
