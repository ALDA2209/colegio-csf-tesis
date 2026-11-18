# Colegio CSF - Sistema web (IEI Cuna Jardín "Carlos Showing Ferrari")

> **Estado verificado contra el código el 16 de noviembre de 2026** (último
> commit: `45252a6`). Este archivo describe cómo funciona el sistema **hoy**.
> Lo que ya no existe o cambió está resumido al final, en "Historial de
> cambios". Para el detalle de las pantallas por rol, ver
> `README_APLICACION_WEB.md`; para la app Android, el repo
> `ALDA2209/colegiocsf_app`.

Backend, sitio público y panel de gestión para un jardín/cuna, hecho con
Django y MongoDB. También sirve de API para la app Android.

**Producción:** https://colegio-csf-tesis.onrender.com/ (Render, plan
gratuito: el servicio "duerme" tras un rato sin visitas y la primera petición
puede tardar más de 50 segundos). `GET /health/` responde `{"status": "ok"}` y
sirve para un monitor externo de disponibilidad.

Este README existe para que cualquier sesión nueva (de Claude o de otra IA)
pueda retomar el proyecto sin depender de una conversación anterior.

## Qué hace el sistema

- **Sitio público:** inicio, nosotros, programas (cuna, 3, 4 y 5 años),
  galería, **registro** de cuentas y un **chatbot** institucional.
- **Panel de gestión** (`/panel/`), con dos roles:
  - **Familia:** ve a su hijo/a, justifica faltas, escribe asuntos al colegio,
    responde las actividades para casa de su salón, entrega tareas cuando el
    colegio lo autoriza por inasistencia y consulta el timbre.
  - **Personal:** docentes (cada uno con su salón) y dirección (marca
    `es_director`). Gestionan alumnos, justificaciones, tareas, inscripciones,
    asuntos, asistencia, convivencia escolar, riesgo de inasistencia, timbre y
    dashboard.
- **App Android** (repo hermano): mismas funciones del panel, más el marcado de
  entrada y salida de cada alumno, que **solo existe en la app**.
- **Dos usos de IA/ML:** Gemini (chatbot y Convivencia escolar) y un modelo
  RandomForest propio (Clasificación ML).

## Stack y decisiones de arquitectura

- **Django 6 sin ORM:** todo el acceso a datos es con **pymongo** contra
  **MongoDB Atlas**. No hay modelos de Django ni migraciones para los datos de
  negocio.
- **Sin DRF:** todos los endpoints (timbre y app móvil) son vistas planas que
  devuelven `JsonResponse`.
- **Despliegue:** `gunicorn` (1 worker, 4 hilos, timeout 90 s; ver `Procfile`)
  y **WhiteNoise** para los archivos estáticos.
- **Dos sistemas de autenticación:**
  - Panel web (`/panel/...`): sesión de Django (cookie firmada),
    usuario/contraseña. El login puede pedir reCAPTCHA v2 si las claves
    `RECAPTCHA_SITE_KEY` y `RECAPTCHA_SECRET_KEY` están en el servidor.
  - App móvil (`/api/movil/...`): **token**. `POST /api/movil/login/` genera un
    token aleatorio guardado en `tokens_movil`; la app lo manda en cada
    petición como `Authorization: Bearer <token>`.
- **Correo** por la API HTTP de Brevo (no SMTP). Ver "Correo".
- **Notificaciones push** con Firebase Cloud Messaging (`firebase-admin`).
- **IA:** Gemini por HTTP directo (`urllib`), sin la librería de Google, para
  el chatbot y la Convivencia escolar.
- **ML:** scikit-learn (RandomForest), entrenado al vuelo en cada consulta.
- **Archivos de Tareas:** GridFS dentro de MongoDB.
- **Reportes:** PDF de asistencia mensual (`reportlab`) y Excel (`openpyxl`).

## Estructura del código (carpeta `web/`)

| Archivo | Qué hace |
|---|---|
| `views.py` | Sitio público: inicio, programas, galería, registro, confirmación de correo, `health`, chatbot público. |
| `auth.py` | Login, registro y aprobación de **cuentas** de usuario (`usuarios`). No confundir con la aprobación de alumnos. |
| `captcha.py` | reCAPTCHA v2 del login del panel (opcional). |
| `panel.py` | Panel: inicio, timbre, dashboard, Clasificación ML, Inscripciones (cuentas), Asuntos, aprobación de cuentas. |
| `panel_alumnos.py`, `alumnos.py` | Alumnos: aprobar/rechazar/editar/eliminar, eventos de entrada/salida y su corrección (colecciones `alumnos`, `eventos_alumno`). Lógica de push de entrada/salida. |
| `panel_justificaciones.py` | Justificaciones: aprobar/rechazar solicitudes de la familia, justificar directamente e historial (colección `faltas_justificadas`). |
| `trabajos.py`, `panel_trabajos.py` | **Tareas > Entrega por inasistencia** (antes "Trabajos"): autorización, entregas y revisión. |
| `actividades.py`, `actividades_ia.py`, `panel_actividades.py` | **Tareas > Actividades para casa**: la docente publica una actividad para su salón (con ayuda opcional de Gemini y la lista de competencias del Currículo Nacional), la familia responde y la docente revisa (colección `actividades_casa`). |
| `registro_ml.py`, `panel_ml.py` | **Registro de asistencia** diario (el que alimenta al modelo). |
| `panel_historiales.py` | Historial de R.A. (con PDF mensual) e Historial de C.E. |
| `convivencia.py`, `panel_convivencia.py` | **Convivencia escolar** con Gemini (imagen, video corto y cámara en vivo). |
| `ml_asistencia.py` | Modelo de riesgo de inasistencia (RandomForest). |
| `timbre.py`, `mqtt_bridge.py` | Timbre digital (`horarios`, `eventos_timbre`) y puente MQTT opcional. |
| `solicitudes.py` | Asuntos (colección `solicitudes`). |
| `chatbot.py` | Chatbot institucional con Gemini y respaldo local. |
| `correo.py` | Correos por Brevo. |
| `notificaciones.py` | Push (Firebase). |
| `demo.py` | Modo demostración "Ver como". |
| `reporte_asistencia.py` | Datos y PDF del reporte mensual de asistencia. |
| `movil.py`, `movil_ml.py`, `movil_tareas.py`, `movil_actividades.py` | **API completa para la app Android.** |
| `urls.py` | Todas las rutas. |
| `mongo.py` | Conexión a Atlas (`get_collection(nombre)`). |

Comandos de administración (`python3 manage.py ...`): `crear_usuario`,
`marcar_admin <usuario> [--quitar]`, `asignar_salon <usuario> "<salón>"
[--quitar]` y `cargar_demo [--simular]`.

## Colecciones de MongoDB (15)

`usuarios`, `alumnos`, `eventos_alumno`, `faltas_justificadas`, `horarios`,
`eventos_timbre`, `solicitudes`, `historial_matriculas`, `tokens_movil`,
`registro_asistencia_ml`, `trabajos_autorizaciones`, `trabajos_entregas`,
`actividades_casa`, `convivencia_analisis` y `convivencia_vivo`. Los archivos de
Tareas van en GridFS (`trabajos_archivos`). Las respuestas a una actividad para
casa se guardan en `trabajos_entregas` con `tipo: "actividad"` y el campo
`actividad_id`. Las dos colecciones de convivencia guardan el
campo `salon`. En `convivencia_vivo` los registros sin novedad se borran
solos a los 7 días (índice TTL).

## Roles y permisos (verificado en el código)

Solo existen dos roles de cuenta: `familia` y `personal`. **"Director" no es un
rol:** es la marca `es_director: true` dentro de una cuenta de personal.
Además, `es_admin: true` habilita el modo demostración "Ver como".

| Acción | Familia | Docente | Dirección (`es_director`) |
|---|---|---|---|
| Ver a su hijo/a, entrada/salida de hoy | Sí | — | — |
| Solicitar justificación y ver su historial | Sí | — | — |
| Escribir un asunto y ver su historial | Sí | — | — |
| Ver y responder las actividades para casa del salón de su hijo/a | Sí | — | — |
| Entregar tareas por inasistencia (solo con autorización vigente) | Sí | — | — |
| Consulta del timbre (solo lectura) | Sí | — | — |
| Marcar entrada/salida de un alumno (**solo app**) | — | Sí | Sí |
| Registro de asistencia (marcar) | — | **Sí** (su salón) | **No** (solo consulta el Historial de R.A.) |
| Justificaciones: aprobar, rechazar, justificar directo | — | Sí | Sí |
| Actividades para casa: publicar, recordar, revisar | — | Sí (su salón) | Sí (todos los salones) |
| Tareas por inasistencia: autorizar, revisar | — | Sí | Sí |
| Convivencia escolar | — | Sí (su salón) | Sí (todos los salones) |
| Clasificación ML, Dashboard | — | Sí (su salón) | Sí (todos) |
| Timbre: registrar toque | — | Sí | Sí |
| Asuntos: responder | — | Sí | Sí |
| Inscripciones: aprobar/rechazar **cuentas** | — | Solo consulta a los aprobados de su salón | **Sí (solo dirección)** |
| Aprobar/rechazar **alumnos** | — | No | **Sí (solo dirección)** |
| Asignar el salón de un alumno | — | No | Sí |

En la API móvil la restricción de dirección es el decorador
`requiere_director_movil` y solo protege: aprobar/rechazar alumno, y
Inscripciones (`matriculas/admin`, `aprobar`, `rechazar`). El marcado del
Registro de asistencia lo protege `requiere_docente_movil`. El resto de los
endpoints de personal usan `requiere_personal_movil`. En la API móvil la
seguridad se valida siempre en el servidor, no depende de que la app oculte un
botón. **En el panel web hay excepciones:** ver "Pendientes conocidos".

**Salón:** cada alumno aprobado tiene el campo `salon` (`Cuna`, `4 años`,
`5 años`); un docente real tiene su salón en `usuarios.salon`
(`asignar_salon`). Un docente solo ve y marca a los alumnos de su aula; la
dirección, o un docente sin salón asignado, ve todos.

**Cómo se obtiene la marca `es_director`:** con
`python3 manage.py marcar_admin <usuario>` (que además marca `es_admin`) o con
un `update` manual en Mongo. El endpoint
`POST /api/movil/verificar-codigo-director/` (compara contra la variable
`CODIGO_DIRECTOR`) **sigue en el servidor**, pero la app actual ya no tiene el
menú "Restringido" desde el cual se llamaba, así que hoy no se usa desde la
interfaz.

## Variables de entorno (Render; la lista completa está en `.env.example`)

| Variable | Para qué |
|---|---|
| `SECRET_KEY`, `DEBUG` | Configuración de Django. |
| `MONGODB_URI`, `MONGODB_NAME` | Conexión a MongoDB Atlas. |
| `BREVO_API_KEY` | Enviar correos. |
| `SITE_URL` | URL base para los enlaces de los correos (por defecto, la de producción). |
| `GEMINI_API_KEY` | Chatbot y Convivencia escolar. |
| `GEMINI_MODELOS_CONVIVENCIA`, `GEMINI_INCLUIR_PRO` | Opcional: lista de modelos de Convivencia (separados por coma) y si se incluye el modelo "pro". |
| `FIREBASE_CREDENTIALS_JSON` / `FIREBASE_CREDENTIALS_PATH` | Notificaciones push. |
| `RECAPTCHA_SITE_KEY`, `RECAPTCHA_SECRET_KEY` | Casilla "No soy un robot" del login (opcional). |
| `CODIGO_DIRECTOR` | Código del endpoint heredado `verificar-codigo-director` (ver "Roles y permisos"). |
| `TIMBRE_API_KEY` | Clave opcional (`X-API-Key`) para la API de eventos del timbre. |
| `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASSWORD`, `MQTT_TOPIC_PREFIX` | Puente MQTT opcional (ver "Timbre"). Si `MQTT_HOST` está vacío, el puente no se inicia. |

## Correo (importante: bug ya resuelto)

**No usar un remitente `@gmail.com` falso.** Gmail rechaza los correos que dicen
venir de `@gmail.com` pero salen de un servidor externo (Brevo). El remitente
real es una cuenta institucional de SENATI, con `Reply-To` al correo del dueño
del proyecto. Vive en `web/correo.py`, constante `REMITENTE`. Si alguien
"simplifica" esto y vuelve a poner un remitente Gmail falso, los correos se
bloquean otra vez.

Correos que envía el sistema (`enviar_correo`, que convierte el texto plano en
HTML y muestra cada URL como botón):

- **Aviso a la administración** (`CORREO_ADMIN`, constante en `correo.py`) cuando
  alguien se registra en `/registro/` (familia con su hijo/a, o personal).
- **Bienvenida** al aprobar una cuenta, o **aviso de rechazo**.
- **Inscripción aprobada/rechazada** del alumno, al padre o madre.
- **Respuesta a un asunto**, junto con una notificación push si la persona tiene
  la app.

Ya **no hay formulario de contacto público**: los mensajes al colegio ahora los
escribe la familia desde su cuenta, en "Asuntos".

## Flujos principales

**Registro y aprobación.** `/registro/` crea la cuenta **inactiva** (familia con
los datos del hijo/a, o personal). La dirección la revisa en **Inscripciones**;
al aprobarla, la cuenta queda activa y se envía el correo de bienvenida. El
alumno nace en estado `pendiente` y se aprueba por separado (solo dirección),
con correo al padre o madre. Cada hijo/a se inscribe desde la cuenta de su
propio apoderado (`solicitar-matricula-hijo` está desactivado).

**Entrada y salida.** El personal marca "entrada" o "salida" de un alumno desde
la app (`POST /api/movil/alumnos/<id>/marcar/`, con `tardanza` opcional). Se
guarda en `eventos_alumno` y se envía **push al padre o madre** ("<alumno>
ingresó al aula" o "<alumno> salió del aula"). La entrada y la salida son las
marcas del aula, al iniciar y al terminar la clase; no corresponden al paso por
la puerta del colegio. En las pantallas de la familia (web y app) esas marcas
se muestran como "Ingresó al aula" y "Salió del aula"; el personal sigue viendo
"Entrada" y "Salida". La web permite corregir o borrar esos registros
desde Alumnos, pero no crearlos.

**Registro de asistencia (el que alimenta al modelo).** El docente llama a lista
cada día y marca a cada alumno de su salón: `asistió`, `no asistió`,
`tardanza` o `justificó` (`registro_asistencia_ml`). Es **independiente** del
marcado de entrada/salida y de la pantalla Justificaciones: esas dos cosas no
alimentan al modelo.

**Justificaciones.** La familia solicita justificar una falta (fecha y motivo). El
personal aprueba o rechaza (con motivo), o justifica directamente cuando el
padre avisó por otro medio. La justificación queda guardada pero **no cambia el
Registro de asistencia**: para que ese día no cuente en el modelo, el docente
debe marcarlo como "justificó" allí.

**Tareas.** Tiene dos pestañas.

- **Actividades para casa** (`/panel/actividades/`). La docente publica una
  actividad para su salón: título, indicaciones, materiales, qué foto o video
  debe enviar la familia, fecha límite y un adjunto opcional (foto o PDF). Puede
  ligarla a una **competencia del Currículo Nacional** (Programa Curricular de
  Educación Inicial, ciclo II) y pedirle a **Gemini** que redacte una propuesta.
  Gemini **solo propone**: la lista de áreas y competencias (las 14 del Programa
  Curricular, ciclo II) va fija en
  `actividades_ia.py` (el servidor rechaza cualquier otra), no recibe datos de
  ningún alumno y la docente revisa y publica. También puede sugerir **ideas de
  tema** que concuerden con la competencia (botón «Ideas de tema», con «Otras
  ideas» para pedir más); la docente toca una o escribe el tema a mano. Un docente con salón asignado solo
  publica y revisa el suyo; la dirección, todos. Las familias de ese salón
  reciben un push, responden con foto, video o PDF, y la docente ve cuántas
  familias enviaron y quiénes faltan, puede mandar un recordatorio (máximo uno
  cada 6 horas), revisa cada respuesta y comenta (otro push avisa a la familia).
- **Entrega por inasistencia** (`/panel/trabajos/`). El personal autoriza a un
  alumno que no puede asistir (motivo, indicaciones, fecha límite opcional).
  Solo mientras la autorización esté vigente, la familia sube evidencias (foto,
  PDF o video corto, en GridFS); el personal revisa y comenta. La misma URL
  muestra una pantalla u otra según el rol. Esta pestaña no mezcla las
  respuestas a las actividades para casa.

**Asuntos.** La familia escribe un asunto (consulta sobre programas, solicitar
visita u otro) desde su cuenta. El personal responde con una respuesta
predefinida y, opcionalmente, una fecha de visita; se avisa por correo y push.

**Convivencia escolar.** Gemini analiza una imagen, un video corto o la cámara en
vivo y **solo alerta** posibles agresiones; nunca sanciona (decide una persona).
**No se guarda la imagen ni el video, solo el resultado en texto.** Cada salón
tiene la suya: el docente ve y revisa solo su aula; la dirección ve todos
separados por salón y al analizar elige el salón. Cada análisis muestra con qué
modelo se hizo. El porcentaje es la **confianza** de la IA en su decisión; la
gravedad es la etiqueta (baja, media, alta). La cámara en vivo manda un
fotograma cada ~15 s desde la app; los sin novedad se borran a los 7 días.
Prueba en orden los modelos de `MODELOS_CONVIVENCIA` (`gemini-3.7-flash`,
`gemini-3.6-flash`, `gemini-2.5-flash`, `gemini-3.5-flash`, `gemini-3.8-flash`,
`gemini-2.5-flash-lite`), con reintentos si Google responde saturado. Los modelos
"pro" solo se agregan al final con `GEMINI_INCLUIR_PRO=1`, porque no tienen
cuota en el plan gratuito.

**Chatbot.** Mismo backend para la web (`/chatbot/` y `/panel/chatbot/`) y la app
(`POST /api/movil/chatbot/`). Prueba cuatro modelos en cascada
(`gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-3.6-flash`,
`gemini-3.1-flash-lite`), guarda en caché la misma pregunta por una hora y, si
Gemini no responde, usa respuestas locales básicas. Solo responde preguntas
generales del colegio; no usa datos de ningún alumno.

**Notificaciones push.** Hoy se envían en estos casos: **marcado de entrada o
salida** (al padre o madre), **respuesta a un asunto** (a la familia) y, en
**Actividades para casa**, al **publicar** una actividad (a las familias de ese
salón), al **recordar** (solo a las que faltan) y al **revisar** una respuesta (a
esa familia). No hay push por justificaciones, por tareas de inasistencia ni por
riesgo de inasistencia.

## Timbre digital

El personal registra cada toque (entrada, recreo o salida) con botones del
panel web (`/panel/timbre/`) y de la app. Se guarda con su hora exacta en
`eventos_timbre` y se muestra en el panel, en el dashboard y a las familias
("Consulta del timbre", solo lectura). Los horarios por defecto son 07:45,
10:00 y 12:00 (`horarios`).

Heredado y opcional: `timbre.py` conserva la API para un ESP32
(`GET /api/timbre/horarios/`, `GET|POST /api/timbre/eventos/`, con
`X-API-Key` opcional) y `mqtt_bridge.py` un puente MQTT que solo arranca si
`MQTT_HOST` está configurado.

## API para la app móvil

Autenticación: `Authorization: Bearer <token>`. Los endpoints viven en
`web/movil.py`, `web/movil_ml.py` y `web/movil_tareas.py`; el mapa completo está en
`web/urls.py` (prefijo `api/movil/`). Resumen:

- **Sesión:** `login/`, `logout/`, `perfil/`, `fcm-token/`,
  `verificar-codigo-director/` (heredado), `demo/` y `demo/ver-como/`.
- **Familia:** `dashboard/`, `mis-hijos/`, `solicitar-justificacion/`,
  `asuntos/familia/` y `asuntos/familia/enviar/`, `tareas/familia/...`.
- **Alumnos y asistencia (personal):** `alumnos/`, `alumnos/<id>/marcar/`,
  `alumnos/<id>/justificar/`, `alumnos/admin/`, editar/eliminar alumno y
  eventos, `registro-ml/` (+ `marcar/`, `historial/`, `pdf/`).
- **Dirección:** aprobar/rechazar alumno, `matriculas/admin/` y
  aprobar/rechazar cuenta.
- **Timbre:** `timbre/admin/` y `timbre/tocar/` (personal).
- **Asuntos (personal):** `asuntos/admin/` y `asuntos/<id>/atender/`.
- **Justificaciones (personal):** `justificaciones/` y `.../aprobar/`,
  `.../rechazar/`.
- **ML y dashboard:** `riesgo-inasistencia/` y `estadisticas/resumen/` (incluye
  `riesgo_resumen {alto, medio}` con los conteos completos; `riesgo_alumnos`
  viene limitado a 10).
- **Tareas (personal):** `tareas/personal/` (+ `autorizar/`, `revocar/`,
  `<id>/revisar/`, borrar) y `tareas/archivo/<id>/<indice>/`.
- **Actividades para casa:** familia con `actividades/familia/` y
  `actividades/familia/responder/`; personal con `actividades/personal/` (+
  `sugerir/`, `temas/`, `crear/`, `<id>/cerrar/`, `<id>/borrar/`, `<id>/recordar/`,
  `respuestas/<id>/revisar/`, `respuestas/<id>/borrar/`) y
  `actividades/<id>/adjunto/`. Los archivos de las respuestas se bajan con
  `tareas/archivo/<id>/<indice>/`.
- **Convivencia:** `convivencia/`, `convivencia/completo/`,
  `convivencia/analizar/`, `convivencia/limpiar/`, `<id>/revisar/` y
  `<id>/borrar/`.
- **Chatbot:** `chatbot/`.

Todos replican la misma lógica de negocio del panel web: es la misma base de
datos en tiempo real, sin versión "simplificada" para la app.

## Modo demostración "Ver como" (solo panel web y app)

Pensado para la sustentación: con **una sola cuenta** Admin se puede mirar el
sistema como lo vería cada rol, sin cerrar sesión. Es una **simulación de
vista**; por dentro sigue siendo la misma cuenta y no reemplaza a un control de
permisos real por docente.

- **Quién lo ve:** solo cuentas con `es_admin: true`
  (`python3 manage.py marcar_admin <usuario>`, que también marca `es_director`;
  `--quitar` lo desactiva).
- **Vistas:** Directora, Docente Mariano (4 años), Docente Rosa (5 años),
  Docente Carmen (Cuna) y Familia (Aldahir Silva, padre de Alda Silva). Los
  docentes son nombres inventados en `web/demo.py` (`DOCENTES_DEMO`).
- **Salones:** `python3 manage.py cargar_demo` asigna `salon` a los alumnos que no
  lo tienen según la edad (3 o menos = Cuna, 4 = 4 años, 5 o más = 5 años);
  es idempotente y `--simular` muestra el reparto sin guardar.
- **Docente simulado o real con salón:** ve solo a los alumnos de su salón en
  Alumnos, Justificaciones, Clasificación ML y Dashboard. La gráfica de timbre
  del dashboard sigue siendo general y el timbre en "Actividad en vivo" lo ve
  solo la dirección.
- **Dirección:** ve todos los salones separados y el total junto; en el
  Dashboard hay una tarjeta con dona por salón (riesgo y convivencia).
- Al cerrar sesión se limpia el modo demostración.

## Modelo de Machine Learning: predicción de riesgo de inasistencia

Esta sección documenta, con fines de sustentación, el modelo de
`web/ml_asistencia.py`, cuyo objetivo es identificar a tiempo a los alumnos con
riesgo de inasistencia (ausentismo que puede terminar en abandono escolar).

### 1. Naturaleza del problema y enfoque

El sistema no tiene un historial confirmado de "abandono real" (una etiqueta
verdadera que indique si un alumno dejó de asistir de forma definitiva), porque
lleva poco tiempo en producción. Por eso se usa **supervisión débil (weak
supervision)**: se generan etiquetas iniciales de riesgo con reglas simples y
verificables, y sobre esas etiquetas se entrena un clasificador supervisado.

### 2. Fuente de datos y ventana de análisis

La **única fuente** es el **Registro de asistencia** (colección
`registro_asistencia_ml`), donde el docente de cada aula marca día a día, alumno
por alumno, uno de cuatro estados: `asistió`, `no asistió`, `tardanza` o
`justificó` (`registro_ml.py`). El marcado de entrada/salida (que avisa a las
familias) y la pantalla Justificaciones **no alimentan al modelo**.

La ventana son los últimos **30 días corridos** (`VENTANA_DIAS = 30`), de los
cuales solo se toman los días hábiles (lunes a viernes, unos 21 o 22), en hora
de Perú (UTC-5). Los días **sin marcar** y los marcados **"justificó"** se
excluyen por completo: no cuentan ni como asistencia ni como inasistencia.

Nota sobre las pruebas: el Registro permite marcar varias veces al mismo
alumno en un mismo día; cada marca extra se guarda en el día hábil anterior que
esté libre (`marcar_estado_alumno`). Se hizo a propósito para simular varios
días de historial sin esperar días reales. Por eso las pruebas del modelo se
hicieron con días simulados; su validación con días reales queda para cuando el
colegio acumule su propio historial.

### 3. Características (feature engineering)

Por alumno se calculan cuatro características (`_features_alumno()`), sobre los
días evaluables de la ventana (con dato y no justificados):

| Característica | Definición |
|---|---|
| `tasa_asistencia` | (días `asistió` + días `tardanza`) / días evaluables. |
| `racha_faltas` | Días hábiles consecutivos `no asistió`, contados hacia atrás desde el día evaluable más reciente; se corta con cualquier otro estado. |
| `tasa_tardanza` | Días `tardanza` / días asistidos. |
| `tendencia` | Tasa de asistencia de la segunda mitad de los días evaluables menos la de la primera mitad. |

La tardanza **la marca el docente** en el Registro; el modelo no calcula
horas de llegada.

### 4. Etiquetado inicial por reglas (`_etiquetar_riesgo`)

- **Alto:** tasa de asistencia menor a 70 %, o racha de faltas de 3 o más días.
- **Medio:** tasa de asistencia menor a 85 %, o tasa de tardanza mayor a 30 %.
- **Bajo:** cualquier otro caso.

Estas etiquetas no se muestran tal cual al usuario; sirven como conjunto de
entrenamiento del clasificador.

### 5. Modelo

`RandomForestClassifier` de scikit-learn (`n_estimators=100`, `max_depth=4`,
`random_state=42`): 100 árboles de decisión cuya predicción final sale de la
votación. Se eligió por su robustez con pocos datos, su menor sobreajuste que
un árbol único y porque entrega probabilidades de clase (`predict_proba`) para
ordenar a los alumnos por severidad.

No se guarda en disco: se **entrena y predice en cada consulta**
(`riesgo_inasistencia_alumnos()`), con las cuatro características como
entrada. Con decenas de alumnos entrena en milisegundos. El resultado ordena
de mayor a menor riesgo y **solo devuelve alumnos de riesgo Alto o Medio**.

### 6. Condiciones de activación y respaldo

- Se necesitan al menos `MINIMO_ALUMNOS_PARA_MODELO = 4` alumnos **con al menos
  un día marcado**; si no, la lista sale vacía.
- Si todos los alumnos evaluados tienen la misma etiqueta de reglas (no hay
  variedad de clases), el sistema devuelve directamente la etiqueta por reglas
  en lugar de entrenar el Random Forest.
- Los alumnos sin ningún día marcado se excluyen.

### 7. Limitaciones que conviene decir en la sustentación

- Las etiquetas vienen de reglas, no de abandono real: el modelo **reproduce y
  suaviza** esas reglas, no descubre un patrón nuevo.
- Se entrena y predice sobre los mismos alumnos (no hay conjunto de prueba
  separado), así que **no se reporta una métrica de exactitud**. Es una
  herramienta de alerta temprana, no un diagnóstico.
- Las pruebas se hicieron con días simulados (ver nota de la sección 2).

### 8. Consumo del modelo (web y app)

`resumen_dashboard()` (en `web/movil.py`) alimenta tanto
`GET /api/movil/estadisticas/resumen/` (app) como el Dashboard del panel web, y
`riesgo_inasistencia_alumnos(limite=None)` alimenta la página
**Clasificación ML** (`/panel/riesgo-inasistencia/` en la web; pantalla propia en
la app). Así ambos clientes muestran el mismo resultado. En la web, el botón
"Revisar alumnos en riesgo" del Inicio lleva a esa página; el Dashboard conserva
la dona de riesgo (alto y medio). Los textos dicen "ML".

### 9. Estado actual y trabajo futuro

Hoy el resultado se **consulta manualmente** (Clasificación ML, dona del
Dashboard, banner del Inicio); no hay notificación proactiva. Trabajo futuro:

- Guardar el último nivel de riesgo por alumno para detectar transiciones
  (por ejemplo, de Medio a Alto) y avisar a la dirección con el sistema de push
  (`enviar_push_a_usuario`), sin repetir avisos.
- Exigir un mínimo de días de historial por alumno antes de predecir.
- Recalcular solo cuando lleguen marcas nuevas, en vez de reentrenar en cada
  consulta.

## Pendientes conocidos

- **Permisos del panel web (revisado el 16 de nov. 2026):** cuatro vistas de
  `web/panel.py` usan solo `@requiere_login` y no comprueban el rol:
  `panel_tocar_timbre` (POST que registra un toque del timbre),
  `panel_dashboard` y `panel_dashboard_datos` (devuelve actividad y alumnos en
  riesgo) y `panel_marcar_atendida` (POST que responde un asunto y envía correo).
  El menú no las muestra a la familia, pero una cuenta de familia que escriba la
  URL podría usarlas. Corrección sugerida: usar `@requiere_personal`, el mismo
  decorador de `auth.py` que ya protege el Registro de asistencia.
- Hay registros de prueba en Mongo de sesiones anteriores ("PRUEBA MANUAL
  BORRAR", "PRUEBA TERMINAL") que siguen sin limpiarse.
- Algunos textos de correo del código aún mencionan secciones que ya no existen
  ("Mis hijos" del panel y la "sección de Contacto" de la web) en
  `panel_alumnos.py`.
- El campo `fecha_visita` al responder un asunto es opcional: si se deja vacío,
  el correo no incluye fecha (comportamiento esperado).

## Historial de cambios (resumen)

Las fechas salen de los README anteriores y del historial de commits (el clon
solo tiene los últimos commits); donde no hay fecha registrada se dice así.

- **Octubre 2026:** el panel de personal agrupa las secciones dentro de
  **Alumnos**; nacen Justificaciones, Tareas, Registro de asistencia, Convivencia
  escolar y Clasificación ML como páginas propias; la app se alinea con la web.
- **Octubre 2026:** "Matrículas" pasa a llamarse **Inscripciones**; "Registro
  ML" pasa a **Registro de asistencia**; "Trabajos" pasa a **Tareas**.
- **13 de octubre de 2026:** Convivencia escolar independiente **por salón**.
  Después, Registro de asistencia lo marca solo el docente de cada aula y la
  dirección solo consulta el Historial de R.A. (fecha exacta no registrada).
- **30 de octubre de 2026 (según el README del panel):** se corrige el Dashboard
  de la app para igualar el de la web (conteos completos en `riesgo_resumen`).
- **Octubre a noviembre de 2026 (fecha exacta no registrada):** se quita el
  formulario de contacto público (los asuntos los escribe la familia), el menú
  "Información familiar" de la familia y el menú "Restringido" de la app; el
  menú de la familia queda en Inicio, Justificaciones, Asuntos, Tareas y
  Consulta del timbre, con historiales.
- **12 de noviembre de 2026:** Historial de R.A. bajo Registro de asistencia
  (panel docente); calendario nativo en Justificaciones de la familia (app).
- **16 de noviembre de 2026:** etiquetas **IA** en Convivencia escolar; botones
  de cámara en vivo más grandes y con iconos; se quita el escudo del aviso de
  convivencia.
- **18 de noviembre de 2026:** **Actividades para casa** dentro de Tareas: la
  docente publica una actividad por salón (con ayuda opcional de Gemini y la
  lista de competencias del Currículo Nacional), la familia responde y la
  docente revisa. La entrega por inasistencia queda como segunda pestaña. Hay
  push al publicar, recordar y revisar. Competencias: las 14 del ciclo II
  (incluye la de religión, castellano como segunda lengua y las 2 transversales);
  la IA también sugiere ideas de tema. Pruebas en `web/test_actividades.py`
  (usan `mongomock`, que es solo de desarrollo: `pip install mongomock` y
  `python3 manage.py test`).
