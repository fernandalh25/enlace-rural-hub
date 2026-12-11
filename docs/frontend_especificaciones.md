# Especificaciones del frontend (etapa 1: sistema de puntos)

Este documento dice **qué** debe hacer el frontend, no **cómo** construirlo. Sirve como
base común para preparar varias propuestas y compararlas con los mismos criterios (ver
la sección 9).

La API ya existe y no cambia para el frontend. Los detalles de cada endpoint están en
[api.md](api.md); los permisos, en [permisos.md](permisos.md), y las reglas de puntos, en
[reglas_puntuacion.md](reglas_puntuacion.md).

## 1. Objetivo

Que Mesa registre y corrija los puntos del voluntariado sin usar el archivo de Excel, y
que cada persona consulte sus puntos y su avance hacia la liberación. Lo que cada quien
ve depende de su rol.

## 2. Restricciones técnicas (obligatorias)

- **Se levanta con Docker Compose**, como un servicio más junto a `postgres` y `api`
  (`docker compose up -d`). No debe pedir que se instale nada en la computadora, aparte
  de Docker.
- **No se montan archivos del host en los contenedores** (problemas de macOS con
  iCloud). Todo se copia en la imagen.
- **Se conecta solo con la API** (`/api/...`). Nunca se conecta directo a PostgreSQL.
- **Todas las reglas las aplica la API.** El frontend puede ocultar botones según el rol,
  pero no se encarga de la seguridad.
- **Repositorio público.** No se suben datos reales, correos, contraseñas ni archivos de
  puntos, tampoco en ejemplos, capturas o pruebas. Para probar se usan los datos de
  `app.demo`, con una base separada.
- Hoy la API acepta solicitudes de otro origen solo desde `http://localhost:5173`
  (`cors_origins`). La propuesta debe decir si usa ese origen, si cambia la
  configuración o si sirve el frontend y la API en el mismo origen (proxy).
- Todo en **español**. Los números con 2 decimales; las fechas en formato `dd/mm/aaaa`.

## 3. Usuarios

| Rol | Qué hace en el frontend | Entrada |
|---|---|---|
| Administración | Lo mismo que Mesa; no tiene puntos propios | Menú |
| `MESA` | Ve a todos, registra actividades, corrige, da de alta, gestiona roles y cuentas | Menú |
| `COORDINADOR_COMUNIDAD` | Consulta a todos en su comunidad, excepto Mesa | Menú |
| `COORDINADOR` / `COORDINADOR_FAP` | Consulta a los voluntarios de su comunidad y microproyecto | Menú |
| `VOLUNTARIADO` | Consulta solo sus puntos | Directo a "Mi progreso" |

Hay 58 personas cargadas en O26, en 3 comunidades. El volumen es pequeño.

## 4. Pantallas

Prioridad: **P1** es indispensable para la primera versión; **P2** puede esperar.

### 4.1 Inicio de sesión (P1)

- Correo y contraseña → `POST /api/auth/login`.
- Mensajes: credenciales incorrectas y correo bloqueado por 15 minutos tras 5 intentos.
  No debe revelar si el correo existe.
- Si `debe_cambiar_password` es verdadero, pasa directo a 4.2.

### 4.2 Cambio de contraseña (P1)

- Contraseña actual, nueva y confirmación → `POST /api/auth/cambiar-password`.
- Se usa en el primer ingreso (obligatorio) y desde el menú de la cuenta (opcional).
- Después de cambiarla, usa el token nuevo que devuelve la API.

### 4.3 Menú de módulos (P1)

- Sale de `GET /api/auth/me` → `modulos`.
- Hay tres estados: disponible (Voluntariado), "Próximamente" (Brigadas, Presupuestos,
  FAP) y sin acceso.
- Si `modulo_inicial` tiene valor, se omite el menú.
- Muestra el nombre, el rol y la comunidad de quien inició sesión. La cuenta de
  administración aparece como "Administración del sistema".
- Agregar un módulo después no debe obligar a rehacer la navegación.

### 4.4 Lista de personas (P1, todos excepto Voluntariado)

- `GET /api/integrantes`. Columnas: nombre, comunidad, microproyecto, rol, puntos al
  inicio, acumulados y pendientes.
- Búsqueda por nombre; filtros de comunidad, microproyecto, rol, activo y periodo.
- Resumen arriba: personas, con puntos pendientes y promedio de pendientes.
- Los puntos negativos se muestran como "a favor" y se distinguen a simple vista.
- Paginación (hoy cabe en una página, pero la API pagina).
- Al elegir a una persona se abre 4.5.

### 4.5 Expediente / Mi progreso (P1)

La misma pantalla sirve para el expediente de cualquier persona y para "Mi progreso".

- `GET /api/integrantes/{id}`:
  - Encabezado: nombre, comunidad, microproyecto, rol y periodo.
  - Saldo: pendientes al inicio, acumulados y pendientes actuales.
  - Dos avances, que se muestran separados:
    - **Avance histórico**: `liberacion_pct`, hacia los 16 puntos de liberación.
    - **Avance del semestre**: `puntos_semestre` de `meta_semestre` (por ejemplo,
      "4.6 de 5 puntos") y `semestre_pct`. Si `meta_semestre_cumplida` es verdadero, se
      muestra "Meta del semestre cumplida".
  - Tabla de actividades por periodo (`resumen.columnas` y `filas`). Una celda vacía se
    ve distinta de un 0. Fase de contacto se cuenta en **días**.
- Historial de movimientos: `GET /api/integrantes/{id}/movimientos`. Muestra fecha,
  tipo, cantidad, peso, puntos, motivo y si fue revertido.
- Si `puede_editar` es verdadero: botones "Registrar movimiento", "Ajuste" y "Revertir"
  en cada movimiento.
- Si llega `administracion` (solo Mesa): cuenta, historial de roles e historial de
  microproyectos.

### 4.6 Registro en lote (P1, solo Mesa)

Es la pantalla más importante para Mesa: reemplaza el llenado del Excel después de cada
brigada.

- **Un registro = una actividad.** Datos generales: descripción, fecha y tipo
  (brigada simple, brigada doble, evento de recaudación o fase de contacto). Para otra
  actividad se hace otro registro.
- Elegir varias personas (con filtros por comunidad y microproyecto) y marcar
  **asistió / faltó** para cada una. Faltar se registra como la ausencia
  correspondiente, con cantidad positiva.
- Fase de contacto: se capturan días (1 a 8) por persona.
- Antes de enviar, muestra cuántos puntos sumará o restará a cada persona, con los pesos
  de `GET /api/catalogos`.
- Rechaza desde el formulario las fechas iguales o anteriores a `fecha_corte` (O26:
  01/12/2026) y explica por qué.
- `POST /api/movimientos`, con un `lote_id` (UUID) generado al abrir el formulario.
  Si falla la red, se reintenta con el **mismo** `lote_id`.
- Si la API responde 422, señala las filas con error (`errores[].indice`) sin perder lo
  capturado. Recordar que no se guarda nada si falla un solo elemento.
- Si la respuesta trae `repetido: true`, avisa que ese lote ya se había guardado.

### 4.7 Ajuste y reverso (P1, solo Mesa)

- Ajuste: lote de clase `AJUSTE`, con cantidad positiva o negativa y motivo obligatorio.
- Reverso: `POST /api/movimientos/{id}/reverso`, con motivo obligatorio y una
  confirmación explícita. Un reverso no se puede revertir.
- Debe quedar claro que nada se borra: todo queda en el historial.

### 4.8 Administración de personas (P2, solo Mesa)

- Alta de voluntario: nombre, comunidad, microproyecto y fecha de ingreso. Empieza con
  16 puntos.
- Editar el nombre; activar o desactivar.
- Cambiar rol y microproyecto (con fecha "desde"). Avisar que el cambio de rol se aplica
  en el siguiente inicio de sesión de esa persona.
- Cuentas: crear, activar, desactivar y restablecer contraseña. La contraseña temporal se
  muestra **una sola vez**, con botón de copiar y una advertencia.
- Pendiente real: asignar a los coordinadores de Huehuetlilla y Plomosas.

## 5. Comportamiento común

- **Sesión:** el token dura 4 horas. Al vencer (401), regresa al inicio de sesión con un
  aviso y, si se puede, conserva lo que se estaba capturando.
- **Errores:** la API responde `{"detalle": "..."}`. Un 403 se muestra como "No tienes
  permiso"; un 404, como "No encontrado" (la API lo usa también para personas fuera del
  alcance).
- **Cargando y vacío:** cada lista y formulario indica que está cargando y qué hacer
  cuando no hay datos.
- **Periodo cerrado o sin periodo abierto:** se ocultan las acciones de registro.

## 6. Requisitos no funcionales

- **Solo computadora** en esta etapa. No se exige diseño para celular; basta con que
  no sea imposible de usar en una ventana angosta.
- **Colores:** verdes. Enlace Rural no tiene una paleta definida.
- **Accesibilidad básica:** contraste suficiente, uso con teclado y etiquetas en los
  formularios.
- **Guardado del token:** la propuesta debe decir dónde lo guarda (memoria,
  `sessionStorage`, etc.) y por qué.
- **Rendimiento:** con 58 personas no hace falta optimizar. Cada pantalla debe cargar en
  menos de 1 segundo en la red local.
- **Mantenimiento:** el código lo seguirá manteniendo el equipo. Conviene una
  herramienta conocida, con pocas dependencias y una forma clara de agregar módulos.
- **Pruebas:** al menos el inicio de sesión, la vista por rol y el registro en lote, con
  datos demo.

## 7. Fuera de alcance

- Los módulos Brigadas, Presupuestos y FAP (solo aparecen en el menú).
- Importar archivos de semestre desde la interfaz (se hace en la terminal).
- Abrir o cerrar periodos y cambiar los pesos.
- Publicarlo en internet: por ahora corre en `127.0.0.1`.
- Notificaciones o correos.

## 8. Qué debe entregar cada propuesta

1. La tecnología (framework, lenguaje y biblioteca de componentes, si usa una) y por qué.
2. Cómo se integra a Docker Compose: servicio, puerto y relación con la API (CORS o
   proxy).
3. El mapa de pantallas y la navegación de cada rol.
4. Un boceto (dibujo, ASCII o maqueta) de 4.4, 4.5 y 4.6.
5. Dónde guarda el token y cómo maneja su vencimiento.
6. Estructura de carpetas y cómo se agregaría un módulo nuevo.
7. Plan de pruebas.
8. Orden de construcción y lo que se puede mostrar al final de cada paso.

## 9. Criterios para comparar

| Criterio | Pregunta | Peso sugerido |
|---|---|---|
| Cobertura | ¿Cubre todo lo P1 de la sección 4? | Alto |
| Registro en lote | ¿Qué tan rápido y seguro es capturar una brigada de 20 personas? | Alto |
| Respeto a las reglas | ¿Maneja fecha de corte, todo o nada, `lote_id`, 404/403 y sesión? | Alto |
| Simplicidad | ¿Cuántas piezas y dependencias agrega? ¿Lo entiende alguien nuevo? | Medio |
| Crecimiento | ¿Es fácil agregar Brigadas, Presupuestos y FAP? | Medio |
| Seguridad | ¿Cómo guarda el token? ¿Hay riesgo de subir datos al repo? | Medio |
| Tiempo | ¿Puede estar lista la parte P1 para el martes 15/12/2026? | Alto |

## 10. Decisiones tomadas

- **Entrega: martes 15/12/2026.** Se construye primero todo lo P1; lo P2 entra solo si
  sobra tiempo.
- Solo computadora; colores verdes; una actividad por registro.
