# Aplicación web — IEI Cuna Jardín "Carlos Showing Ferrari"

> Este documento describe **qué contiene y qué hace realmente la aplicación web** en producción, a partir de una revisión directa de las pantallas (capturas tomadas en producción, octubre 2026) y del código/documentación técnica ya existente del proyecto (repo `colegio-csf-tesis`).
>
> Objetivo: que los objetivos generales y específicos de la tesis describan el sistema **tal como funciona hoy**, no una versión idealizada o desactualizada. No se incluye aquí nada que no se haya verificado en pantalla o en el código.
>
> Producción: https://colegio-csf-tesis.onrender.com/ (Render, plan gratuito — el primer request tras inactividad puede tardar 50+ segundos).

> **Actualización (26 de octubre de 2026):** las descripciones de pantallas de este documento vienen de capturas del 3 de octubre. Desde entonces cambió lo siguiente, y es lo que vale hoy: (1) el menú del personal ahora es **Inicio, Alumnos** (con las secciones Justificaciones, Tareas, Matrículas, Asuntos, Registro de asistencia, Historial de R.A., Convivencia escolar, Historial de C.E. y Clasificación ML), **Timbre** y **Dashboard**; (2) cada docente ve solo los alumnos, el riesgo, las justificaciones, la convivencia y el dashboard de su salón, y la dirección ve todos los salones por separado y el total; (3) el Registro de asistencia (Registro ML) lo marca el docente de cada aula y la directora solo consulta el Historial de R.A.; (4) la Convivencia escolar es independiente por salón y la usa todo el personal; (5) el chatbot funciona con Gemini en producción. Los datos de prueba y las cifras de las capturas (19 alumnos, 10 en riesgo) corresponden a esa fecha.

> **Actualización (30 de octubre de 2026) — rediseño visual del panel:** se rediseñó la apariencia de todo el panel web (solo diseño: no cambió ninguna función ni dato). Lo vigente hoy: (1) **Personal y dirección**: las pantallas comparten un mismo estilo (banda superior azul marino con el título y un resumen, tarjetas blancas, botones dorados para la acción principal, estados en verde/ámbar/rojo); (2) **Familia**: diseño propio, más sobrio, con una tarjeta principal del hijo/a; (3) la sección **Matrículas se llama ahora Inscripciones** en toda la interfaz (la dirección en el navegador sigue siendo `/panel/matriculas/`), porque el sistema no reemplaza la matrícula oficial del SIAGIE; (4) el **Registro ML** se muestra como **Registro de asistencia** y la pantalla de riesgo se llama **Riesgo de inasistencia** (`/panel/riesgo-inasistencia/`, en el menú aparece como **Clasificación ML**); (5) **cada cuenta de familia ve un solo hijo/a** (cuando los padres están separados, cada uno tiene su cuenta y ve a su hijo/a); el formulario "Solicitar matrícula de otro hijo/a" ya no existe en el panel; (6) en el **celular** el menú lateral ya no cubre toda la pantalla: se cierra deslizando a la izquierda o tocando fuera, y se abre deslizando desde el borde izquierdo; (7) el primer pintado del **Dashboard** ya trae los datos reales (ver §4.2.7). Las descripciones de las secciones de abajo conservan la lógica y los campos originales; lo visual se describe aquí.

---

## 1. Qué es

Un sistema web (Django + MongoDB) para la IEI Cuna Jardín N.° 001 "Carlos Showing Ferrari" (Huánuco) que cumple dos funciones a la vez:

1. **Sitio institucional público**, de cara a cualquier visitante.
2. **Panel de gestión interno**, con una vista distinta según el usuario sea **personal de la institución** (incluida dirección) o **padre/madre de familia**.

El mismo backend sirve además como **API para la app móvil Android** (repo hermano `ColegioCSF_APP`): ambas comparten la misma base de datos MongoDB Atlas en tiempo real, sin datos duplicados ni lógica "simplificada" para el móvil.

---

## 2. Sitio público

Accesible sin iniciar sesión. Secciones confirmadas en el menú superior: **Inicio, Nosotros, Programas, Galería, Contacto**.

- **Inicio** (`/`): hero con nombre de la institución, bajada "Formamos niños felices, seguros y con valores desde sus primeros años de vida. Cuna · Jardín 3 · Jardín 4 · Jardín 5", lista de puntos (enfoque en valores, docentes tituladas, ambiente seguro, atención personalizada por edad), botones **Conoce más**, **Regístrate**, **Iniciar sesión**.
- **Nosotros** (`/nosotros/`): sección "Quiénes somos" con historia de la institución y misión ("Formar niños integrales con valores, identidad y pensamiento crítico desde sus primeros años").
- **Programas**: menú desplegable (no se revisó el contenido interno de cada programa en esta ronda de capturas).
- **Galería**: enlace presente en el menú (no revisado en esta ronda de capturas).
- **Contacto** (`/contacto/`):
  - Datos de contacto: dirección (Jirón Huallayco 518, Huánuco), teléfonos, dos correos (`info@cunajardincsf.edu.pe`, `matriculas@cunajardincsf.edu.pe`), horario de atención (Lun-Vie 7:30 a.m.–5:00 p.m., Sábados 8:00 a.m.–12:00 p.m., Dom y feriados cerrado).
  - Formulario "Envíanos un Mensaje" (promete respuesta en menos de 24h): Nombre, Apellidos, Correo, Teléfono, Nombre del niño, Edad del niño, Asunto (desplegable), Mensaje, checkbox de política de privacidad. Este formulario es el que alimenta la sección **Asuntos** del panel (ver §4.2.4).
  - Mapa embebido (Google Maps) con la ubicación exacta.
  - Redes sociales: en la sección "Síguenos en redes" de esta página aparecen **Facebook, WhatsApp e Instagram**, pero el pie de página (footer) del sitio solo muestra **Facebook y WhatsApp** — es una inconsistencia menor de contenido, no funcional.
- **Registro** (`/registro/`): formulario único "Crear cuenta" con un selector **¿Quién eres?** (Padre/madre de familia o usuario / Personal de la institución). Campos comunes: Nombre, Apellidos, DNI, Correo electrónico, Usuario, Contraseña. Si se elige "Padre/madre de familia", aparece además un bloque **"Datos de tu hijo/a"** (Nombre, Apellidos, Edad de 0 a 5), con el aviso explícito: *"El colegio revisará estos datos junto con tu cuenta antes de aprobar el registro. Vas a poder ver sus entradas/salidas desde el panel y la app apenas quede aprobado."* — es decir, toda cuenta nueva de familia queda **pendiente de aprobación** del colegio, nunca se activa automáticamente.

---

## 3. Autenticación

Confirmado en pantalla y coincide con lo documentado en el repo:

- El panel (`/panel/login/`) usa sesiones de Django (usuario/contraseña), **independiente** del login de la app móvil (que usa token Bearer contra `/api/movil/login/`).
- La pantalla de login dice explícitamente: *"Acceso para dirección, docentes, personal administrativo y padres de familia."* — un único formulario de entrada para todos los roles; lo que cambia es el contenido del panel una vez dentro.

---

## 4. Panel de gestión (`/panel/`)

El menú lateral que se muestra **depende del rol de la cuenta**. Se confirmaron dos vistas distintas.

### 4.1 Vista de familia (cuenta con un hijo/a inscrito)

Menú lateral: **Inicio, Información familiar, Tareas, Timbre**.

- **Inicio**: saludo personalizado ("Hola, [NOMBRE]"), reloj en vivo y una **tarjeta principal del hijo/a** con su nombre, edad, salón, estado de la inscripción (Activo / Pendiente de aprobación / No aprobado), el **último registro del día** en grande (hora y si fue entrada o salida; "Sin registros" si aún no marcó) y el botón **Justificar una falta**. Debajo: accesos rápidos (Mis solicitudes, Enviar tareas, Horario del timbre), la lista **Hoy en el colegio** (entradas y salidas del día), el **Horario del colegio** y un bloque de ayuda (chatbot y Contacto).
- **Información familiar** (`/panel/mis-hijos/`): tarjeta del hijo/a con nombre, edad, salón, estado de la inscripción y los registros de asistencia del día ("Todavía no hay registros de hoy" si no marcó entrada); el listado **Mis solicitudes de justificación** con su estado (Pendiente, Aprobado o Rechazado, y el motivo del colegio si fue rechazada); y el formulario desplegable:
  - **"Solicitar justificación de falta"**: selecciona hijo/a, fecha de la falta y motivo; al enviar, aclara *"El colegio revisará tu solicitud y te avisaremos cuando sea aprobada o rechazada."*

    > Cada cuenta de familia corresponde a un solo hijo/a. El formulario "Solicitar matrícula de otro hijo/a" que existía en versiones anteriores se retiró del panel. Una cuenta antigua que ya tuviera varios hijos sigue mostrando los demás debajo del principal.
- **Tareas** (`/panel/trabajos/`): permite enviar tareas, fotos o videos de trabajo cuando el colegio autoriza el envío; sin autorización se muestra el aviso correspondiente.
- **Timbre** (`/panel/timbre/`): muestra el horario general de entrada (07:45), recreo (10:00) y salida (12:00 en la captura del 30 de octubre; el horario se configura en la institución), aclarando que *"todavía no [está] personalizado por aula ni por niño"*, y la lista de toques del timbre del día (vacía si aún no sonó).

### 4.2 Vista de personal / dirección

Menú lateral (captura del 3 de octubre: Inicio, Alumnos con sub-ítem Justificaciones, Timbre, Matrículas, Asuntos, Registro ML, Dashboard). **Menú actual:** Inicio; **Alumnos** con las secciones Justificaciones, Tareas, Inscripciones (antes Matrículas), Asuntos, Registro de asistencia (solo en la vista del docente), Historial de R.A., Convivencia escolar, Historial de C.E. y Clasificación ML; Timbre; Dashboard. En la vista de docente simulado no aparece Inscripciones.

#### 4.2.1 Inicio
Banda superior con el resumen del día (reloj en vivo y la situación de alumnos en riesgo), una tarjeta **Alumnos en riesgo** con el botón **Revisar alumnos en riesgo** (lleva a la página **Riesgo de inasistencia**, no al Registro de asistencia), tres tarjetas de resumen (**Solicitudes totales**, **Pendientes por atender**, **Registros por aprobar**) y la lista de toques del timbre del día.

> **Causa confirmada de la contradicción con el Dashboard (ver §4.2.7)**: en la captura revisada, esta tarjeta de Inicio mostraba **"Alumnos en riesgo (ML): 10"**, mientras que en la misma sesión el **Dashboard** mostraba *"Aún no hay suficientes alumnos aprobados para calcular el riesgo (se necesitan al menos 4)"*. Revisando el código (`web/panel.py`) se confirmó que no es un problema del modelo de machine learning: la vista `panel_dashboard` no envía la variable `datos_iniciales` que el template `dashboard.html` necesita para su primer render, así que esa pantalla nace vacía y muestra el mensaje de "aún no hay suficientes alumnos" antes de que el JavaScript vuelva a pedir los datos reales — lo que ocurre automáticamente 5 segundos después, mediante la misma función `resumen_dashboard()` (`web/movil.py`) que usa la app móvil. El cálculo del riesgo en sí es correcto en todo momento; lo que falla es únicamente el primer pintado de esa pantalla del panel web. Esa corrección se aplicó el 30 de octubre de 2026 (la pantalla ahora pide los datos al cargar); el texto de este párrafo describe la situación anterior.

#### 4.2.2 Alumnos (`/panel/alumnos/`)
Tabla "Alumnos matriculados": Alumno, Edad, Registros de hoy, Acciones ("editar datos"). En la captura se listan 19 alumnos.

> Varios nombres son muy similares entre sí (varias "Isabella", varios "Emiliano", etc.), lo que sugiere que buena parte de esta lista es **data de prueba/demo**, no matrícula real. Esto ya estaba anotado como pendiente en el README técnico ("limpiar registros de prueba") y conviene resolverlo antes de usar capturas de esta pantalla como evidencia en la tesis, para no dar la impresión de una base de alumnos inflada artificialmente.

#### 4.2.3 Justificaciones (`/panel/justificaciones/`)
Dos contadores (Solicitudes pendientes, Faltas justificadas). Tabla de solicitudes pendientes (vacía en la captura). Formulario **"Justificar una falta directamente"**, con la aclaración *"Usa esto solo si el padre avisó por otro medio (teléfono, en persona) y no hizo la solicitud desde la app"* — es decir, existe tanto el flujo de autoservicio del padre (vía app/panel) como un registro manual que hace el propio personal cuando el aviso llegó por otro canal. Tabla "Historial de faltas justificadas" con alumno, fecha, motivo, estado y quién lo resolvió.

> Los 3 registros visibles están marcados como "(prueba)" — también es data de prueba.

#### 4.2.4 Inscripciones (`/panel/matriculas/`)
"Registros pendientes de aprobación" (vacío en la captura) y "Historial de inscripciones" (antes "Historial de matrículas"), con Fecha, Nombre, Tipo (Familia/Personal), Decisión (Aprobado/Rechazado), Motivo e Hijo/a. Se confirma que el flujo de **rechazo con motivo** funciona (ej. "No hay cupos disponibles para esta edad por el momento").

> Todos los registros visibles son de prueba ("PRUEBA MANUAL BORRAR").

#### 4.2.5 Asuntos (`/panel/asuntos/`)
Lista las solicitudes enviadas desde el formulario de Contacto del sitio público (ver §2), con Fecha, Nombre, Asunto, Contacto, Mensaje y Estado (ej. "Atendida", con la respuesta dada). Confirma que el formulario público de Contacto y esta sección del panel son, efectivamente, el mismo flujo de datos (coincide con lo documentado: `solicitudes.py` / coleccion `solicitudes`).

> El único registro visible es de prueba ("PRUEBA TERMINAL").

#### 4.2.6 Registro de asistencia / Registro ML (`/panel/registro-ml/`)
Pantalla no descrita antes con este nivel de detalle (hoy se muestra como **Registro de asistencia**): permite al personal marcar manualmente, alumno por alumno, uno de cuatro estados del día — **Asistió / No asistió / Tardanza / Justificó**. El propio panel aclara: *"Este registro es independiente del marcado de entrada/salida que avisa a los padres — solo alimenta al modelo de riesgo de inasistencia."*

Esto es relevante para la tesis: **existen dos fuentes de asistencia distintas**:
1. El **timbre/entradas y salidas** (lo que ven los padres en tiempo real).
2. Este **registro manual "Registro ML"**, cuyo único propósito es alimentar al modelo de Machine Learning de riesgo de inasistencia.

El README técnico describe el modelo (`ml_asistencia.py`) como alimentado por `eventos_alumno` y `faltas_justificadas`, pero no detallaba que el personal cuenta con **esta pantalla manual dedicada** para completar esos datos cuando no provienen del timbre automático. Vale la pena que la tesis lo mencione explícitamente si se va a explicar el pipeline de datos del modelo.

#### 4.2.7 Dashboard (`/panel/dashboard/`)
> **Corregido (30 de octubre de 2026):** el panel ya pide los datos reales apenas carga la pantalla, así que los números, los gráficos y el riesgo de inasistencia aparecen de inmediato. La descripción siguiente corresponde a la captura anterior a esa corrección.

Pestañas **Alumnos matriculados / Asistencias hoy / Toques de timbre hoy**. Dos paneles de gráficos ("Asistencias — últimos 7 días" y "Timbre — últimos 7 días"), que en la captura aparecen **vacíos** (sin alimentación visible en ese momento). Panel "Actividad en vivo" (con botones Ver más / Limpiar, "Sin actividad reciente" en la captura). Panel **"Riesgo de inasistencia — Machine Learning"** — ver la causa confirmada en §4.2.1: los gráficos vacíos y el mensaje de riesgo contradictorio que se ven en esta misma captura comparten un único origen (falta la variable `datos_iniciales` en la vista `panel_dashboard`), no son fallas independientes entre sí.

---

## 5. Correo transaccional

Ya documentado en el README técnico del repo y se repite aquí porque es un punto que no debe perderse al reescribir cualquier sección de la tesis que hable de notificaciones:

- Los correos (aprobación/rechazo de matrícula, respuestas de Asuntos, confirmaciones, etc.) se envían vía la **API HTTP de Brevo (Sendinblue)**, no por SMTP directo ni por un Gmail personal disfrazado de remitente.
- El remitente real es una cuenta institucional de SENATI (`1176049@senati.pe`), con **Reply-To** apuntando al Gmail del responsable del proyecto (`pasivi22@gmail.com`).
- Esto existe porque Gmail bloquea/hace hard-bounce a correos que dicen venir de una cuenta `@gmail.com` pero en realidad salen de un servidor externo (Brevo) — es un bug ya resuelto, documentado en `web/correo.py` (constante `REMITENTE`).
- Esta misma función de envío (`enviar_correo`) es compartida entre el sitio público, el panel web y la API móvil — no hay una versión distinta del correo para cada canal.

---

## 6. Estado conocido / pendientes (para que la tesis no afirme algo que ya cambió o que no está terminado)

- **Chatbot institucional**: funciona en producción con una implementación propia sobre Gemini (`web/chatbot.py`), con modelos alternos si uno falla; no usa Flowise (en el repositorio no hay ninguna referencia a Flowise). Responde solo consultas generales del colegio, no datos de un alumno.
- **Datos de prueba sin limpiar**: varios registros visibles en Alumnos, Justificaciones, Inscripciones y Asuntos son claramente de prueba (nombres como "PRUEBA MANUAL BORRAR", "PRUEBA TERMINAL", motivos marcados "(prueba)"). Esto no afecta el funcionamiento, pero si se van a usar capturas de pantalla como evidencia en la tesis, conviene limpiarlos antes para que las capturas reflejen datos reales de la institución.
- **Inconsistencia en "Alumnos en riesgo (ML)" — causa confirmada y ya corregida; no afectaba la confiabilidad del modelo**: ver §4.2.1. El cálculo de riesgo es correcto en todo momento; lo que falla es solo el primer render de la pantalla Dashboard (falta la variable `datos_iniciales` en la vista `panel_dashboard`, `web/panel.py`), que se autocorrige 5 segundos después. Para la tesis, esto significa que el módulo de ML en sí puede describirse como funcional y confiable; la corrección de código menor (no de modelo) ya se aplicó el 30 de octubre de 2026.
- **Redes sociales en Contacto**: Instagram aparece en la sección "Síguenos en redes" de la página de Contacto pero no en el footer del sitio. Es un detalle visual, no funcional.

---

*Documento generado a partir de capturas de pantalla reales de producción (fecha de la revisión: octubre 2026) y del README técnico existente del repositorio `colegio-csf-tesis`. No incluye nada que no se haya verificado directamente en pantalla o en el código ya revisado.*
