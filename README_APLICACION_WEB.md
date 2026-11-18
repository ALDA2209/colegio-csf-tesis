# Aplicación web — IEI Cuna Jardín "Carlos Showing Ferrari"

> **Estado verificado contra el código el 16 de noviembre de 2026** (commit
> `45252a6`). Este documento describe **qué contiene y qué hace la aplicación
> web hoy**, para que los objetivos de la tesis hablen del sistema tal como
> funciona y no de una versión anterior. Solo se afirma lo que se comprobó en
> el código (plantillas, vistas y rutas). Los detalles técnicos están en
> `README.md`.
>
> Producción: https://colegio-csf-tesis.onrender.com/ (Render, plan gratuito:
> la primera petición tras un rato de inactividad puede tardar más de 50
> segundos).

---

## 1. Qué es

Un sistema web (Django + MongoDB) para la IEI Cuna Jardín "Carlos Showing
Ferrari" (Huánuco) que cumple dos funciones:

1. **Sitio institucional público**, de cara a cualquier visitante.
2. **Panel de gestión interno**, con una vista distinta según la cuenta sea de
   **familia** o de **personal** (docentes y dirección).

El mismo backend es la **API de la app Android** (repo `colegiocsf_app`): ambas
usan la misma base de datos MongoDB Atlas en tiempo real.

---

## 2. Sitio público

Sin iniciar sesión. Menú superior: **Inicio, Nosotros, Programas (Cuna 0-2
años, Jardín 3, 4 y 5 años), Galería** e **Iniciar sesión**.

- **Inicio** (`/`): presentación de la institución y accesos a conocer más,
  registrarse e iniciar sesión.
- **Nosotros** (`/nosotros/`), **Programas** (`/programas/` y una página por
  edad) y **Galería** (`/galeria/`).
- **Registro** (`/registro/`): formulario "Crear cuenta" con la pregunta
  **¿Quién eres?** (familia o personal de la institución). Datos comunes:
  nombre, apellidos, DNI, correo, usuario y contraseña. Si es familia, pide
  además los **datos del hijo/a** (nombre, apellidos y edad). Toda cuenta nueva
  queda **pendiente de aprobación** de la dirección; nunca se activa sola.
- **Asistente CSF:** burbuja de chat flotante en todas las páginas, con
  preguntas generales del colegio (usa Gemini; ver `README.md`).
- El pie de página muestra dirección, horario y Facebook.

> Ya **no existe la página de Contacto ni su formulario público**. Los
> mensajes al colegio los escribe la familia desde su cuenta, en **Asuntos**.

---

## 3. Autenticación

- El panel (`/panel/login/`) usa sesión de Django con usuario y contraseña, y
  puede pedir la casilla "No soy un robot" (reCAPTCHA) si está configurada.
- Es un **único login para todos los roles**; lo que cambia es el contenido del
  panel. Es independiente del login de la app (token Bearer).

---

## 4. Panel de gestión (`/panel/`)

El menú lateral depende del rol de la cuenta.

### 4.1 Vista de familia

Menú lateral: **Inicio; Justificaciones (con su Historial); Asuntos (con su
Historial); Tareas (con su Historial); Consulta del timbre**, y una lista
corta **Mi hijo/a** (o **Mis hijos**) con el estado de cada uno. Ya **no existe
"Información familiar"** ni la ruta `/panel/mis-hijos/`.

- **Inicio:** saludo ("Hola, <nombre>") y la **tarjeta del hijo/a** con su
  nombre, edad, salón y estado de inscripción (Activo o Pendiente de
  aprobación), el **último registro de hoy** (entrada o salida con su hora, o
  "Sin registros") y el botón **Justificar una falta**. Debajo, accesos a
  Justificaciones, Asuntos, Enviar tareas y Horario del timbre.
- **Justificaciones:** la familia elige la fecha de la falta y escribe el
  motivo. El colegio la aprueba o la rechaza (con motivo); el **Historial**
  muestra el estado de cada solicitud.
- **Asuntos:** la familia escribe un mensaje al colegio (consulta sobre
  programas, solicitar visita u otro). El **Historial** muestra cada asunto y la
  respuesta del colegio. Al responderse, la familia recibe correo y, si usa la
  app, una notificación.
- **Tareas** (dos pestañas):
  - **Actividades para casa:** la familia ve las actividades que la docente
    publicó para el salón de su hijo/a (con su competencia del Currículo
    Nacional, materiales y qué enviar) y responde con fotos, videos o PDF; ve si
    ya fue revisada y el comentario de la docente. Recibe un aviso al publicarse
    una actividad nueva.
  - **Entrega por inasistencia:** solo cuando el colegio **autoriza** a un alumno
    (porque no puede asistir), la familia sube evidencias (foto, PDF o video
    corto); el personal las revisa y comenta. Sin autorización vigente se
    muestra el aviso.
  Tareas tiene su Historial.
- **Consulta del timbre:** solo lectura. Muestra el horario general de entrada,
  recreo y salida y los toques del día (vacía si todavía no sonó).

Cada cuenta de familia corresponde a un solo hijo/a: si los padres están
separados, cada uno tiene su cuenta. El formulario para inscribir a otro hijo/a
desde la cuenta ya no existe. Una cuenta antigua con varios hijos los sigue
mostrando.

### 4.2 Vista de personal (docentes y dirección)

Menú lateral: **Inicio; Alumnos** (grupo desplegable); **Timbre; Dashboard**.

El grupo **Alumnos** contiene, en este orden:

1. **Justificaciones**
2. **Tareas**
3. **Inscripciones** (solo cuenta con rol `personal`)
4. **Asuntos**
5. **Registro de asistencia** y debajo su **Historial de R.A.** (el Registro
   no aparece en la vista de la dirección; la dirección solo ve el Historial)
6. **Convivencia escolar** (etiqueta IA) y debajo su **Historial de C.E.**
7. **Clasificación ML** (etiqueta ML)

Cada docente (con salón asignado) ve solo los alumnos, el riesgo, las
justificaciones, la convivencia y el dashboard **de su salón**; la dirección ve
todos los salones por separado y el total.

#### 4.2.1 Inicio
Resumen del día con reloj en vivo y la situación de alumnos en riesgo, la tarjeta
**Alumnos en riesgo** con el botón **Revisar alumnos en riesgo** (lleva a
Clasificación ML), tarjetas **Solicitudes totales, Pendientes por atender y
Registros por aprobar**, y la lista de toques del timbre de hoy.

#### 4.2.2 Alumnos (`/panel/alumnos/`)
Lista de alumnos aprobados con sus registros de hoy y la acción de **editar
datos** o **eliminar**, y corrección o borrado de un registro de entrada o
salida. La **dirección** además aprueba o rechaza alumnos pendientes (con correo
al padre o madre) y asigna el **salón**. **Marcar entrada y salida no se hace en
la web: solo desde la app.**

#### 4.2.3 Justificaciones (`/panel/justificaciones/`)
Contadores de solicitudes pendientes y faltas justificadas; tabla de solicitudes
de las familias para **aprobar o rechazar** (con motivo); formulario **"Justificar
una falta directamente"**, para cuando el padre avisó por teléfono, WhatsApp o
en persona; e **historial**. La justificación queda guardada pero **no cambia el
Registro de asistencia**: para que ese día no cuente en el modelo de riesgo, el
docente debe marcarlo como "Justificó" allí.

#### 4.2.4 Tareas (`/panel/actividades/` y `/panel/trabajos/`)
La sección tiene dos pestañas.

- **Actividades para casa** (`/panel/actividades/`). La docente publica una
  actividad para su salón (título, indicaciones, materiales, duración, qué debe
  enviar la familia, fecha límite y un adjunto opcional). Puede ligarla a una
  **competencia del Currículo Nacional** (las 14 del Programa Curricular de
  Educación Inicial, ciclo II), pedir **Ideas de tema** a la IA (con «Otras ideas»
  si quiere más, o escribir el tema a mano) y usar el botón **Redactar con IA**: Gemini propone el
  texto a partir del salón, la competencia y el tema, **sin recibir datos de
  ningún alumno**, y la docente lo revisa y lo publica (la IA solo propone). Cada
  actividad muestra cuántas familias enviaron y quiénes faltan, permite
  **recordar** a las que faltan, **cerrar** la actividad y revisar cada respuesta
  con un comentario. Un docente solo ve y publica en su salón; la dirección, en
  todos.
- **Entrega por inasistencia** (`/panel/trabajos/`). El personal **autoriza** a
  un alumno (motivo, indicaciones y fecha límite opcional), puede **revocar** la
  autorización, revisa las entregas de la familia (foto, PDF o video corto) y
  deja comentarios.

Tiene Historial para la familia.

#### 4.2.5 Inscripciones (`/panel/matriculas/`)
La ruta conserva el nombre `matriculas`, pero en la interfaz se llama
**Inscripciones**, porque el sistema no reemplaza la matrícula oficial del
SIAGIE.

- **Dirección:** "Registros pendientes de aprobación" (cuentas de familia con su
  hijo/a, o de personal), con aprobar o rechazar (con motivo), e "Historial de
  inscripciones".
- **Docente:** solo una lista de lectura de los alumnos **ya aprobados de su
  salón**, sin pendientes, sin DNI ni correo y sin botones.

#### 4.2.6 Asuntos (`/panel/asuntos/`)
Bandeja de los asuntos que escriben las familias, con fecha, nombre, asunto,
contacto, mensaje y estado. El personal responde con una **respuesta
predefinida** (por ejemplo "Solicitud aprobada, le esperamos en la fecha
indicada") y una fecha de visita opcional; se envía correo y notificación a la
familia. Tiene Historial.

#### 4.2.7 Registro de asistencia (`/panel/registro-ml/`) e Historial de R.A.
El **docente** llama a lista y marca, alumno por alumno de su salón, uno de
cuatro estados del día: **Asistió, No asistió, Tardanza o Justificó**. El panel
lo aclara: es independiente del marcado de entrada/salida que avisa a los
padres y **alimenta al modelo de riesgo de inasistencia**. La **dirección** no
lo marca: consulta lo marcado por salones en el **Historial de R.A.**, que
permite descargar el **reporte mensual de asistencia** (PDF y Excel).

Esto es relevante para la tesis: hay **dos fuentes de asistencia distintas**:
1. El **marcado de entrada y salida** desde la app (lo que ven las familias, con
   aviso push).
2. El **Registro de asistencia**, cuyo único propósito es alimentar al modelo de
   Machine Learning.

#### 4.2.8 Convivencia escolar (`/panel/convivencia/`) e Historial de C.E.
Análisis con Gemini de una **imagen, un video corto o la cámara en vivo** para
alertar posibles agresiones. **La IA solo alerta; decide una persona. No se
guarda la imagen ni el video, solo el resultado.** Cada salón tiene su propia
Convivencia: el docente ve y revisa la de su aula; la dirección ve todos los
salones y al analizar elige el salón. Cada análisis muestra el modelo usado, la
gravedad (baja, media o alta) y la confianza de la IA, y el personal lo marca
como confirmada o falsa alarma.

#### 4.2.9 Clasificación ML (`/panel/riesgo-inasistencia/`)
Totales de riesgo **alto** y **medio** y lista de alumnos con su asistencia,
racha de faltas y tardanzas, ordenados de mayor a menor riesgo. Calculado con un
Random Forest entrenado con el Registro de asistencia (detalle en `README.md`,
sección del modelo).

#### 4.2.10 Timbre (`/panel/timbre/`)
Botones para **registrar el toque** de entrada, recreo o salida (timbre
digital, sin dispositivo físico), horarios configurados (por defecto 07:45,
10:00 y 12:00) y los toques de hoy.

#### 4.2.11 Dashboard (`/panel/dashboard/`)
Contadores de **alumnos, asistencias de hoy y toques del timbre**; gráficos de
barras de los últimos 7 días; **Actividad en vivo** (eventos recientes de
alumnos y timbre, con botón Limpiar); la dona de **Riesgo de inasistencia** y
la de **Convivencia**; y, para la dirección, una tarjeta por salón. Se
actualiza sola cada pocos segundos y ya trae los datos reales desde el primer
pintado (corregido el 30 de octubre de 2026).

#### 4.2.12 Modo demostración "Ver como"
Para la sustentación: una cuenta **Admin** (`es_admin`) puede ver el panel como
Directora, como uno de tres docentes simulados (Mariano, 4 años; Rosa, 5 años;
Carmen, Cuna) o como la familia de ejemplo, sin cerrar sesión. Es una
simulación de vista (ver `README.md`).

---

## 5. Correo transaccional

- Los correos (bienvenida o rechazo de cuenta, inscripción del alumno,
  respuestas de Asuntos) se envían por la **API HTTP de Brevo**, no por SMTP
  directo ni con un Gmail personal como remitente.
- El remitente real es una cuenta institucional de SENATI, con **Reply-To** al
  correo del responsable del proyecto. Se hace así porque Gmail bloquea los
  correos que dicen venir de `@gmail.com` pero salen de un servidor externo; es un
  bug ya resuelto (`web/correo.py`, constante `REMITENTE`).
- Cada registro nuevo avisa por correo a la dirección configurada en
  `CORREO_ADMIN`.
- La función de envío (`enviar_correo`) es compartida por el panel web y la API
  móvil.

---

## 6. Estado conocido y pendientes

- **Chatbot institucional:** funciona en producción con una implementación
  propia sobre Gemini (`web/chatbot.py`), con cuatro modelos en cascada y
  respuestas locales de respaldo; no usa Flowise. Responde consultas generales
  del colegio, no datos de un alumno.
- **Datos de prueba sin limpiar:** siguen en la base registros de prueba
  ("PRUEBA MANUAL BORRAR", "PRUEBA TERMINAL"). Conviene limpiarlos antes de usar
  capturas como evidencia.
- **Permisos del panel web:** cuatro vistas (`panel_tocar_timbre`,
  `panel_dashboard`, `panel_dashboard_datos` y `panel_marcar_atendida`) solo
  exigen sesión iniciada, no el rol de personal. El menú no las muestra a la
  familia, pero conviene protegerlas en el servidor (detalle en `README.md`).
- **Textos de correo antiguos:** los correos de inscripción aprobada y rechazada
  (`web/panel_alumnos.py`) aún mencionan "Mis hijos" y la "sección de Contacto",
  que ya no existen.
- **Corregido:** el Dashboard ya no nace vacío (30 de octubre de 2026); el
  cálculo de riesgo siempre fue correcto.

---

*Documento actualizado el 16 de noviembre de 2026 a partir de la lectura del
código del repositorio `colegio-csf-tesis`.*
