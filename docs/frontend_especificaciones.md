# Especificaciones del frontend (etapa 1: sistema de puntos)

Este documento consolida los requisitos funcionales y la propuesta visual B, Portal de comunidades. Es la especificación de implementación para la primera etapa. Las reglas y contratos de la API existente prevalecen sobre los ejemplos visuales.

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
  (`cors_origins`). Se servirá el frontend y la API en un mismo origen mediante proxy; no se requiere ampliar CORS.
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
- Hay tres estados: disponible (Voluntariado y Presupuestos), "Próximamente" (Brigadas y
  FAP) y sin acceso.
- Si `modulo_inicial` tiene valor, se omite el menú.
- Muestra el nombre, el rol y la comunidad de quien inició sesión. La cuenta de
  administración aparece como "Administración del sistema".
- Agregar un módulo después no debe obligar a rehacer la navegación.

### 4.4 Lista de personas (P1, todos excepto Voluntariado)

- `GET /api/integrantes`. Columnas: nombre, comunidad, microproyecto, rol, puntos al
  inicio, acumulados y pendientes.
- Búsqueda por nombre; filtros de comunidad, microproyecto, rol, activo y periodo.
- Resumen arriba: total de integrantes y cantidad de integrantes con puntos pendientes. No calcular ni mostrar promedios de puntos pendientes ni rankings.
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

## 8. Entregables de implementación

1. La tecnología (framework, lenguaje y biblioteca de componentes, si usa una) y por qué.
2. Cómo se integra a Docker Compose: servicio, puerto y relación con la API (CORS o
   proxy).
3. El mapa de pantallas y la navegación de cada rol.
4. Un boceto (dibujo, ASCII o maqueta) de 4.4, 4.5 y 4.6.
5. Dónde guarda el token y cómo maneja su vencimiento.
6. Estructura de carpetas y cómo se agregaría un módulo nuevo.
7. Plan de pruebas.
8. Orden de construcción y lo que se puede mostrar al final de cada paso.

## 9. Criterios de aceptación

| Criterio | Pregunta | Peso sugerido |
|---|---|---|
| Cobertura | ¿Cubre todo lo P1 de la sección 4? | Alto |
| Registro en lote | ¿Qué tan rápido y seguro es capturar una brigada de 20 personas? | Alto |
| Respeto a las reglas | ¿Maneja fecha de corte, todo o nada, `lote_id`, 404/403 y sesión? | Alto |
| Simplicidad | ¿El código tiene pocas dependencias y es comprensible para un nuevo integrante? | Medio |
| Crecimiento | ¿Es fácil agregar Brigadas, Presupuestos y FAP? | Medio |
| Seguridad | ¿Cómo guarda el token? ¿Hay riesgo de subir datos al repo? | Medio |
| Tiempo | ¿Puede estar lista la parte P1 para el martes 15/12/2026? | Alto |

## 10. Decisiones tomadas

- **Entrega: martes 15/12/2026.** Se construye primero todo lo P1; lo P2 entra solo si
  sobra tiempo.
- Solo computadora; colores verdes; una actividad por registro.

---

# 11. Diseño elegido: Portal de comunidades

## 11.1 Concepto

Una plataforma modular, cálida, minimalista e institucional, identificable como un espacio de Enlace Rural. La experiencia no debe parecer un ERP genérico. El portal prioriza la identidad comunitaria, mientras que las pantallas de captura privilegian la productividad de Mesa.

- Interfaz de escritorio, con adaptación básica a ventanas angostas.
- Fondos crema, tarjetas claras, espacios en blanco, ilustraciones rurales discretas e iconografía lineal.
- Bordes moderadamente redondeados, sombras suaves, contraste accesible.
- Sin rankings, comparaciones competitivas ni promedio de puntos pendientes.
- No inventar métricas, reglas, estados o módulos funcionales.

## 11.2 Sistema visual

| Token | Color | Uso |
|---|---|---|
| Primario | `#234D36` | Encabezado, botones principales, títulos |
| Secundario | `#658357` | Acentos, iconos, progreso semestral |
| Salvia | `#C3D1B5` | Ilustraciones, fondos suaves |
| Crema | `#F6F3EA` | Fondo de página |
| Texto | `#303D32` | Texto principal |
| Superficie | `#FFFFFF` | Formularios, tablas y tarjetas |
| Fondo destacado | `#E1E8D7` | Bienvenida y encabezado de expediente |

- Títulos: DM Sans. Texto: Inter. Empaquetar las fuentes localmente o usar alternativas del sistema; no depender de internet.
- Iconos: Lucide, coherentes y acompañados de texto cuando sean acciones.
- Usar colores semánticos accesibles para éxito, error, advertencia y neutral; no comunicar estados solo con color.
- Espaciado consistente, foco visible, etiquetas y navegación por teclado.
- Ilustraciones vectoriales originales de paisaje rural, colinas y vegetación en login e inicio; no usar imágenes de personas reales.
- El logotipo tipográfico provisional «enlace rural. / HUB» no sustituye una identidad gráfica oficial si posteriormente se proporciona.

## 11.3 Navegación global

Encabezado verde bosque con marca, periodo, identidad, rol y comunidad (cuando aplique). Menú de cuenta con cambio de contraseña y cierre de sesión. El administrador aparece como «Administración del sistema».

El menú principal es un portal de tarjetas y no un dashboard de estadísticas. Dentro de Voluntariado hay navegación horizontal con Inicio, Integrantes y, exclusivamente para Mesa/Administración con permisos, Registrar actividad. Administración de personas es P2.

| Rol | Entrada tras autenticación | Navegación |
|---|---|---|
| Administración | Portal | Integrantes, registro, ajustes y reversos; sin puntos propios |
| MESA | Portal | Integrantes, registro, ajustes y reversos; administración P2 |
| COORDINADOR_COMUNIDAD | Portal | Integrantes de su comunidad, excepto Mesa, y expediente |
| COORDINADOR / COORDINADOR_FAP | Portal | Integrantes del ámbito autorizado y expediente |
| VOLUNTARIADO | Mi progreso | Expediente propio y menú de cuenta |

Usar `modulo_inicial`, `modulos`, `puede_editar` y los demás permisos de la respuesta de API. No inferir autorización por una ruta, filtro o estado local. La API determina el alcance final.

### Inicio y menú de módulos (P1)

- Tarjeta superior de bienvenida con ilustración rural, periodo y texto breve: «Conectamos personas, comunidades y proyectos».
- Cuadrícula de dos columnas:
  - Voluntariado: tarjeta verde oscuro, acceso activo, sistema de puntos e integrantes.
  - Brigadas: tarjeta clara, «Próximamente».
  - Presupuestos: tarjeta verde oscuro, acceso activo (ver sección 17).
  - FAP: tarjeta clara, «Próximamente».
- No mostrar enlaces operativos a módulos aún no implementados; respetar estados sin acceso devueltos por API.
- Pie discreto: Enlace Rural Hub · Construyendo comunidad.

### Login y cambio de contraseña (P1)

Composición de dos columnas: panel verde con marca, paisaje y frase «Juntes construimos comunidad»; panel claro con formulario. Incluir control para mostrar/ocultar contraseña, estado de carga y errores accesibles. No revelar existencia de correos. La pantalla de cambio obligatorio mantiene la misma estética y no permite navegar a módulos antes de completarlo.

### Lista de integrantes (P1)

- Título «Nuestra comunidad», subtítulo de consulta y botón Registrar actividad si existe permiso y periodo abierto.
- Únicos indicadores generales: total de integrantes del alcance consultado y cantidad con puntos pendientes. Usar datos completos del alcance correspondiente, no confundir el tamaño de una página con el total. Si la API no proporciona agregados, obtener las páginas necesarias de forma eficiente o no mostrar un indicador inexacto.
- Búsqueda por nombre y filtros de comunidad, microproyecto, rol, activo y periodo.
- Tabla con nombre, comunidad, microproyecto, rol, puntos al inicio, acumulados, pendientes y acceso a expediente.
- Saldo positivo: pendiente; cero: sin puntos pendientes; saldo negativo: mostrar magnitud y «a favor». No asumir liberación administrativa por el saldo si la API distingue ese estado.
- Paginación y estados de carga, error y sin resultados.
- Como mejora opcional, tarjetas de Saucillo, Huehuetlilla y Plomosas con cantidad de integrantes dentro del alcance autorizado; pulsar una tarjeta aplica el filtro de comunidad. No reemplaza la tabla ni bloquea el P1. Los conteos vienen de datos autorizados.

### Expediente / Mi progreso (P1)

- Encabezado salvia con iniciales o icono de persona, nombre, comunidad, microproyecto, rol y periodo.
- Tres tarjetas: pendientes al inicio, acumulados y saldo actual. Destacar el saldo actual con fondo verde bosque.
- Progreso histórico en gráfico circular de avance (valor de `liberacion_pct`); mostrar referencia a 16.00 puntos.
- Progreso semestral en barra horizontal independiente, con `puntos_semestre`, `meta_semestre`, `semestre_pct` y mensaje de cumplimiento de API. No sustituir los puntos semestrales por acumulados históricos ni asumir meta fija de 5.
- Limitar visualmente el relleno de la barra al rango 0–100%; conservar valor textual de la API si corresponde.
- Pestañas: Actividades, Movimientos y Administración (esta última solo si llega el bloque autorizado).
- Actividades: tabla dinámica por periodo, distinguir celda vacía (—) de cero, mostrar fase de contacto en días.
- Movimientos: todos los campos definidos en 4.5; indicar reversos, motivo y estado; botones Registrar movimiento, Ajuste y Revertir si corresponde.
- Voluntariado usa el mismo componente, sin navegación administrativa ni acceso a otros expedientes.
- Coordinadores: consulta sin edición.

### Registro en lote (P1)

Una pantalla eficiente, con dos secciones y confirmación final:

1. **Datos de actividad:** descripción, tipo, fecha.
2. **Participantes:** búsqueda y filtros por comunidad y microproyecto; selección múltiple y estado individual.
3. **Revisión:** actividad, fecha, personas, asistencias/ausencias o días de contacto, impacto por persona y confirmación.

- Diferenciar «Sin registrar», «Asistió» y «Faltó». La ausencia explícita no equivale a dejar a alguien sin seleccionar.
- Acciones rápidas para marcar como asistió o faltó a las personas visibles; confirmar visualmente el alcance de la acción y permitir corregir cada fila.
- Mantener selecciones al cambiar filtros; mostrar el total seleccionado, incluidos los integrantes ocultos por filtros.
- Para fase de contacto, capturar 1–8 días por persona seleccionada; cero o vacío significa no seleccionado, no enviar como movimiento.
- Los pesos se consultan de catálogos; la previsualización es informativa. La API valida y calcula el resultado definitivo.
- Una actividad por lote. No mezclar tipos o fechas en el mismo registro.
- Deshabilitar envío durante la solicitud. Conservar UUID, captura y respuesta de error conforme al apartado 4.6.
- Mostrar éxito solamente tras respuesta exitosa de API; informar lotes repetidos sin duplicar movimientos.
- Tras guardado correcto, invalidar las consultas afectadas y permitir iniciar una nueva actividad con UUID nuevo.
- Los ajustes y reversos usan diálogos claros con motivo obligatorio, impacto y confirmación explícita del reverso.

## 12. Bocetos de distribución

Los siguientes bocetos muestran estructura, no datos reales.

~~~text
LISTA DE INTEGRANTES
┌────────────────────────────────────────────────────────────┐
│ enlace rural. HUB                     Mesa · O26 · Cuenta │
├────────────────────────────────────────────────────────────┤
│ Inicio    Integrantes    Registrar actividad              │
├────────────────────────────────────────────────────────────┤
│ Nuestra comunidad                    + Registrar actividad│
│ [Total integrantes]             [Con puntos pendientes]   │
│ Buscar | Comunidad | Microproyecto | Rol | Activo | Periodo │
│ Nombre | Comunidad | Microproyecto | Rol | Inicio | Acum. │
│ Pendientes | Ver expediente                               │
│ ...                                                       │
│                                          Paginación       │
└────────────────────────────────────────────────────────────┘

EXPEDIENTE / MI PROGRESO
┌────────────────────────────────────────────────────────────┐
│ Persona ficticia · Comunidad · Microproyecto · Rol · O26  │
│ [Pendientes inicio] [Acumulados] [Saldo actual / a favor]  │
│ (Avance circular)  Camino a la liberación · meta 16       │
│ Meta del semestre   [████████░░]   puntos / meta         │
│ Actividades | Movimientos | Administración (autorización) │
│ Actividad                         P26             O26     │
│ Brigadas simples                   —              0      │
│ Fase de contacto (días)            4              6      │
└────────────────────────────────────────────────────────────┘

REGISTRO EN LOTE
┌────────────────────────────────────────────────────────────┐
│ Registrar actividad                                       │
│ 01 Datos: descripción | tipo | fecha                      │
│ 02 Participantes: buscar | comunidad | microproyecto       │
│ [Marcar visibles asistieron] [Marcar visibles faltaron]    │
│ Persona        Comunidad        Estado / días      Puntos│
│ Persona A      Comunidad 1      [Asistió]        [API]    │
│ Persona B      Comunidad 2      [Faltó]          [API]    │
│ Persona C      Comunidad 1      [Sin registrar]     —     │
│ Seleccionados: n                         Revisar registro│
│ 03 Confirmación: resumen, impacto y guardar               │
└────────────────────────────────────────────────────────────┘
~~~

## 13. Arquitectura de implementación

### Stack elegido

- React + TypeScript + Vite.
- Tailwind CSS y shadcn/ui para componentes personalizados.
- React Router para rutas y protección de navegación.
- TanStack Query para consultas, caché e invalidación.
- React Hook Form para formularios.
- Lucide para iconos.
- Vitest y Playwright para pruebas.
- Dependencias con versiones fijadas y lockfile; evitar librerías innecesarias.

### Docker y comunicación

Construir un servicio `frontend` mediante Dockerfile multietapa: Node prepara y compila el proyecto con el lockfile; Nginx sirve archivos estáticos y redirige `/api/` hacia el servicio `api` por la red interna de Compose, preservando el prefijo. Configurar fallback a index.html exclusivamente para rutas del frontend.

- Puerto público local: `127.0.0.1:5173` hacia el puerto HTTP del contenedor.
- El frontend utiliza rutas relativas `/api/...`, sin acceder a PostgreSQL.
- No usar bind mounts ni depender de herramientas instaladas en el host aparte de Docker.
- No modificar los contratos existentes ni ampliar CORS para este esquema.
- Levantar con `docker compose up -d --build`; respetar nombres, puertos y healthchecks reales del Compose existente.
- No incluir secretos, datos reales ni configuraciones privadas en la imagen o el repositorio.

### Organización sugerida

~~~text
frontend/
  src/
    app/                 # App, router, proveedores
    auth/                # sesión, login, guardas
    api/                 # cliente HTTP, errores, contratos comunes
    layouts/             # encabezado, menú, layout de autenticación
    components/          # componentes compartidos
    modules/
      registry.ts        # módulos y rutas habilitables
      voluntariado/
        pages/
        components/
        services/
        types.ts
    styles/              # tokens, fuentes y tema
  tests/
  Dockerfile
  nginx.conf
  package.json
  package-lock.json
~~~

Para agregar Brigadas, Presupuestos o FAP, crear su propio directorio con rutas, páginas, servicios y tipos; registrar el módulo y habilitarlo de acuerdo con los permisos de API. No implementar sus funcionalidades en esta entrega.

### Sesión y estado

- Token en `sessionStorage` para permitir recarga dentro de la pestaña; no usar `localStorage`. Reconocer el riesgo XSS y evitar HTML no confiable.
- Enviar el token siguiendo el contrato de autenticación real.
- Al cambiar contraseña, reemplazar token por el nuevo.
- Al cerrar sesión o vencer el token, limpiar token y cachés de información de usuario; impedir que otra sesión vea datos de la anterior.
- Ante 401, conservar el borrador en memoria cuando sea viable y restaurarlo únicamente tras autenticación de la misma persona; no mantener datos personales en almacenamiento persistente.
- Manejar 403, 404, 422, errores de red y estados vacíos según apartados anteriores.
- No reintentar automáticamente mutaciones con nuevos identificadores; conservar la idempotencia del lote.
- La API es fuente de verdad para datos, permisos, catálogos, periodos y reglas.

## 14. Plan de pruebas y aceptación

Usar exclusivamente app.demo y base separada.

- [ ] Login válido e inválido, bloqueo y cambio obligatorio de contraseña.
- [ ] Cambio de contraseña actualiza el token y permite continuar.
- [ ] Cada rol obtiene navegación y alcance correctos; acceso directo no autorizado es rechazado.
- [ ] Lista: filtros, búsqueda, paginación, estados vacíos y saldos a favor.
- [ ] Expediente: avances diferenciados, meta variable, actividades y movimientos.
- [ ] Mesa: registro de 20 personas en una sola actividad, ausencia explícita, días de contacto.
- [ ] Filtros de participantes conservan selecciones y acciones masivas afectan solo visibles.
- [ ] Fecha igual o anterior al corte se rechaza.
- [ ] Fallo 422 identifica filas y conserva captura; no hay guardado parcial.
- [ ] Fallo de red conserva lote_id; repetición no duplica registros.
- [ ] Ajuste con motivo; reverso confirmado y no reversible.
- [ ] Periodo cerrado o inexistente oculta acciones de registro.
- [ ] 401, 403 y 404 muestran comportamiento y mensajes correctos.
- [ ] Cierre de sesión elimina estado privado.
- [ ] Accesibilidad básica mediante teclado, foco, contraste y etiquetas.
- [ ] Arranque desde Docker Compose sin herramientas adicionales ni archivos montados.
- [ ] Cada pantalla operativa carga en menos de un segundo en red local (objetivo, medir).
- [ ] Repositorio público sin información real ni credenciales.
- [ ] No se calcula ni se presenta promedio de puntos pendientes en ninguna pantalla.

## 15. Secuencia de implementación

| Paso | Trabajo | Resultado demostrable |
|---|---|---|
| 1 | Docker, estructura, tema, cliente API | Frontend local conectado |
| 2 | Login, sesión, cambiar contraseña, menú de módulos | Acceso por rol |
| 3 | Lista, filtros, expedientes, Mi progreso, movimientos | Consulta P1 funcional |
| 4 | Registro en lote, validaciones, revisión, UUID | Captura de actividad funcional |
| 5 | Ajustes, reversos, errores y pruebas integrales | P1 completo |
| 6 | Documentación, revisión y entrega del 15/12/2026 | Demostración estable |
| 7 | Administración de personas y mejoras visuales opcionales | P2 solo si hay tiempo |

No sacrificar requisitos P1 para construir pantallas futuras, tarjetas comunitarias opcionales o decoraciones adicionales.

## 16. Fuentes de verdad y decisiones pendientes

Consultar api.md, permisos.md y reglas_puntuacion.md antes de implementar cada integración. Verificar formas de respuesta, nombres de campos y rutas contra los contratos reales; no inventar endpoints. Confirmar comandos y configuración del Compose existente. La asignación pendiente de coordinadores de Huehuetlilla y Plomosas sigue siendo una tarea de datos/administración, no de diseño visual.

## 17. Módulo Presupuesto (etapa 10)

Código en `frontend/src/modules/presupuesto/`. Las páginas se cargan bajo demanda.

### Diseño

- Usa la misma identidad visual que Voluntariado.
- El menú depende del módulo de la ruta (`moduloDeRuta`).
- Las gráficas usan verde `#2e7d4f` (pagado, entradas) y azul `#4f6fb0` (salidas). La paleta
  se validó para daltonismo.
- Cada gráfica tiene tooltip y una vista de tabla.

### Pantallas por rol

| Rol | Pantallas |
|---|---|
| Mesa | Tablero, Planeación (resumen, simulación, cuota, tarifas y plan, aprobación y revisiones), Cobranza (pagos y adeudos, sin cuota, antecedentes), estado de cuenta por integrante, Aprobaciones, Brigadas (programación, pago de transporte, avance), Fondos y su detalle, Gastos, Recaudación (rifas, eventos, ingresos), Caja |
| Responsable de un fondo | Mis fondos: asignado, usado y disponible, efectivo en custodia, gastos con factura e historial |
| Cualquier persona | Mi cuenta (cuota, parcialidades, pagos, adeudos, saldo a favor, comprobantes y rifas; envío de comprobantes) y Reembolsos (solicitud con factura e historial) |

### Comportamiento

- **Inicio del módulo.** Mesa llega al tablero, un responsable de fondo a Mis fondos y
  cualquier otra persona a Mi cuenta.
- **Rutas restringidas.** Una ruta de Mesa abierta por otro rol regresa al portal. El
  backend la niega de todos modos.
- **Acciones sensibles.** Anular, pagar reembolsos, abrir la caja y asignar cuotas en bloque
  piden una confirmación explícita.
- **Escrituras.** Cada escritura que mueve dinero manda un `Idempotency-Key`, para no
  duplicarse aunque se pulse dos veces.
- **Pestañas.** La pestaña activa queda en el `#hash`, así que un enlace del tablero abre la
  pestaña exacta.
- **Simulación.** Recalcula 350 ms después del último cambio y no guarda nada.

### Pruebas

- **Playwright** (`frontend/e2e/presupuesto.spec.ts`):
  - un comprobante enviado y validado;
  - un pago de caja;
  - un gasto de custodia comprobado;
  - la simulación;
  - el alcance por rol.
- **Unitarias** (`frontend/tests/navegacion.test.ts`): el menú de cada rol.
