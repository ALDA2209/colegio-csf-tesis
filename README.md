# Colegio CSF - Sistema web (IEI Cuna Jardin "Carlos Showing Ferrari")

> **Nota (octubre 2026):** el estado mas reciente del panel y de la API
> movil esta en la seccion "Actualizacion (octubre 2026)" al final de este
> archivo. Alli se listan los modulos y endpoints que se agregaron despues
> de las tablas de arriba.

Backend + sitio publico + panel de gestion para un jardin/cuna, hecho en
Django y MongoDB. Sirve tambien como API para la app movil Android
(`ColegioCSF_APP`, repo hermano).

**Produccion:** https://colegio-csf-tesis.onrender.com/ (hosteado en Render,
plan gratuito -- el servicio "duerme" tras inactividad y la primera
peticion puede tardar hasta 50+ segundos en responder).

Este README existe para que cualquier sesion nueva (de Claude o de
cualquier otra IA) pueda retomar el proyecto sin depender del historial de
una conversacion anterior. Se actualiza cada vez que se agrega una
funcionalidad grande.

## Stack y decisiones de arquitectura

- **Django** para las vistas, pero **sin ORM**: todo el acceso a datos es
  con **pymongo** directo contra **MongoDB Atlas**. No hay modelos de
  Django ni migraciones para los datos de negocio.
- **Sin DRF** (Django REST Framework): los endpoints de API (tanto los del
  timbre como los de la app movil) son vistas planas de Django que
  devuelven `JsonResponse`.
- **Dos sistemas de autenticacion distintos**:
  - Panel web (`/panel/...`): sesiones de Django normales (cookies
    firmadas), usuario/contrasena.
  - App movil (`/api/movil/...`): autenticacion por **token**. La app
    manda usuario/contrasena a `POST /api/movil/login/`, el servidor
    genera un token random y lo guarda en la coleccion `tokens_movil`
    vinculado al usuario. La app manda ese token en cada peticion
    siguiente como header `Authorization: Bearer <token>`.
- **Correcorreos transaccionales** via la API HTTP de Brevo (Sendinblue),
  no SMTP directo. Ver seccion "Correo" abajo -- importante por un bug ya
  resuelto (remitente de Gmail spoofeado causaba hard-bounce).

## Estructura del codigo (carpeta `web/`)

| Archivo | Que hace |
|---|---|
| `views.py` | Sitio publico: home, programas, registro, contacto, confirmacion de correo. |
| `auth.py` | Login/registro/aprobacion de cuentas de usuario (`usuarios`), no confundir con aprobacion de alumnos. |
| `panel.py` | Vistas del panel de gestion (personal/familia): inicio, timbre, dashboard, inscripciones, asuntos. |
| `panel_alumnos.py` | Vistas del panel para gestionar alumnos (aprobar/rechazar/editar/eliminar alumno y sus eventos). |
| `alumnos.py` | Logica de negocio de alumnos y su asistencia (colecciones `alumnos`, `eventos_alumno`, `faltas_justificadas`). |
| `timbre.py` | Timbre digital (colecciones `horarios`, `eventos_timbre`): el personal registra el toque de entrada, recreo o salida con botones del panel web y de la app. |
| `solicitudes.py` | Solicitudes de contacto del formulario publico (coleccion `solicitudes`) -- lo que en el panel se llama "Asuntos". |
| `correo.py` | Envio de correos via Brevo API. Ver seccion "Correo". |
| `notificaciones.py` | Push notifications (Firebase) a usuarios de la app movil. |
| `demo.py` | Modo demostracion "Ver como" del panel web (solo cuenta Admin). Ver seccion "Modo demostracion". |
| `ml_asistencia.py` | Modelo de Machine Learning (RandomForestClassifier de scikit-learn, entrenado al vuelo en cada request) que predice riesgo de inasistencia por alumno. |
| `movil.py` | **API completa para la app Android.** Todos los endpoints `/api/movil/...`. Ver seccion dedicada abajo. |
| `urls.py` | Todas las rutas del proyecto. |
| `mongo.py` | Conexion a MongoDB Atlas (`get_collection(nombre)`). |

Colecciones de Mongo en uso (14): `usuarios`, `alumnos`, `eventos_alumno`,
`faltas_justificadas`, `horarios`, `eventos_timbre`, `solicitudes`,
`historial_matriculas`, `tokens_movil`, `registro_asistencia_ml` (Registro ML),
`trabajos_autorizaciones` y `trabajos_entregas` (Tareas),
`convivencia_analisis` (analisis por imagen o video) y `convivencia_vivo`
(camara en vivo; los registros sin novedad se borran solos a los 7 dias).
Los archivos de Tareas van en GridFS (`trabajos_archivos`). Las dos colecciones
de convivencia guardan el campo `salon`.

## Variables de entorno (configuradas en Render, no en el repo)

| Variable | Para que |
|---|---|
| `BREVO_API_KEY` | Enviar correos transaccionales. |
| `CODIGO_DIRECTOR` | Codigo secreto que desbloquea permanentemente el rol de director/a en la app movil (ver seccion "Codigo de director"). Solo lo conoce el dueno del proyecto. |
| `TIMBRE_API_KEY` | Clave opcional para la API de eventos del timbre (`X-API-Key`). Si no esta configurada, no se exige. |
| Credenciales de Mongo / Firebase | Conexion a Atlas y a Firebase Cloud Messaging (revisar `.env.example` para la lista completa). |

## Correo (importante -- bug ya resuelto)

**No usar un remitente `@gmail.com` falso.** Gmail hace hard-bounce /
bloquea correos que dicen venir de un `@gmail.com` pero en realidad salen
de un servidor externo (Brevo). El remitente real configurado es una
cuenta de SENATI (`1176049@senati.pe`), con `Reply-To` apuntando a
`pasivi22@gmail.com` (el dueno del proyecto). Esto vive en
`web/correo.py`, en la constante `REMITENTE`. **Si en el futuro alguien
"simplifica" esto y vuelve a poner un remitente Gmail falso, los correos
se van a bloquear otra vez.**

**Avisos a la administracion:** cada registro nuevo de `/registro/` (cuenta
de familia con la inscripcion del hijo/a, o cuenta de personal) y cada mensaje
del formulario de contacto mandan un correo de aviso a la direccion fija
`CORREO_ADMIN` (constante en `web/correo.py`, hoy `pasivi22@gmail.com`),
con asunto "Nuevo registro pendiente de aprobacion" o "Nuevo mensaje - ...".
Asi el personal se entera de las solicitudes sin tener que abrir el panel.
Para cambiar el destinatario hay que editar esa constante y volver a
desplegar.

`enviar_correo(destinatario, asunto, cuerpo)` es la funcion compartida que
usan `views.py` (formulario de contacto), `panel.py`/`panel_alumnos.py`
(aprobaciones) y `movil.py` (las mismas acciones pero desde el app). El
cuerpo en texto plano se convierte automaticamente a HTML, mostrando
cualquier URL como un boton "Aceptar" en vez de un link pelado.

## Codigo de director (control de acceso para secciones sensibles)

No existe un rol "director" separado en el sistema de roles original
(solo `personal` y `familia`). En vez de eso se agrego un campo booleano
`es_director` al documento del usuario en Mongo. Se activa asi:

1. La app movil tiene un dialogo de "Codigo de direccion" (solo accesible
   tocando una seccion bloqueada del menu, nunca desde el registro
   publico).
2. El usuario mete un codigo secreto.
3. `POST /api/movil/verificar-codigo-director/` compara ese codigo contra
   la variable de entorno `CODIGO_DIRECTOR` en Render.
4. Si coincide, se marca `es_director: true` de forma **permanente** en
   Mongo -- no es un desbloqueo por sesion, es un ascenso de cuenta. Para
   revocarlo hay que hacer un update manual en Mongo (`es_director: false`).

Todos los endpoints de gestion restringida (`*_admin`, aprobar/rechazar/
editar/eliminar) estan protegidos server-side con el decorador
`requiere_director_movil` en `movil.py` -- no dependen de que el app
oculte el boton, se valida siempre en el backend.

## API para la app movil (`web/movil.py`)

Autenticacion: header `Authorization: Bearer <token>` (obtenido en
`POST /api/movil/login/`). Endpoints principales:

- `POST /api/movil/login/` / `POST /api/movil/logout/`
- `GET /api/movil/perfil/`
- `POST /api/movil/verificar-codigo-director/`
- `GET /api/movil/dashboard/` -- resumen para pantalla principal de familia
- `GET /api/movil/alumnos/` + `POST /api/movil/alumnos/<id>/marcar/` +
  `.../justificar/` -- marcar asistencia (rol `personal`)
- `GET /api/movil/estadisticas/resumen/` -- dashboard completo (series 7
  dias, actividad reciente, riesgo de inasistencia por ML)
- `POST /api/movil/fcm-token/` -- registrar token de notificaciones push
- `POST /api/movil/chatbot/` -- chatbot institucional (via Gemini, 3
  modelos en cascada + respaldo local) -- diagnosticado y corregido,
  funcionando en produccion.

**Registro de asistencia (ML):** lo marca el docente de cada aula
(`requiere_personal_movil`). Cada docente ve y marca solo los alumnos de su
salon (campo `salon` en `usuarios`; se asigna con `python3 manage.py
asignar_salon <usuario> "4 años"`); el servidor responde 403 si intenta
marcar a un alumno de otra aula. Direccion, o un docente sin salon asignado,
ve a todos.

**Secciones restringidas (requieren `es_director: true`):**

- Alumnos: `GET /api/movil/alumnos/admin/`, aprobar/rechazar/editar/
  eliminar alumno, editar/eliminar evento de asistencia.
- Timbre: `GET /api/movil/timbre/admin/`, `POST /api/movil/timbre/tocar/`
  (registra el toque del timbre desde la app: timbre digital).
- Inscripciones: `GET /api/movil/matriculas/admin/`, aprobar/rechazar
  registros de cuenta pendientes (con motivo de rechazo e historial). Solo la
  direccion (`requiere_director_movil`); la ruta conserva el nombre `matriculas`
  por compatibilidad con la app. Los docentes solo consultan, con
  `GET /api/movil/alumnos/admin/`, los alumnos ya aprobados de su salon.
- Asuntos: `GET /api/movil/asuntos/admin/`, `POST
  /api/movil/asuntos/<id>/atender/` (responder solicitudes de contacto de
  la web publica, con respuesta predefinida y fecha de visita opcional).

Todos estos endpoints replican exactamente la misma logica de negocio que
ya usaba el panel web (mismas funciones de `alumnos.py`, `timbre.py`,
`auth.py`, `solicitudes.py`) -- no hay datos duplicados ni una version
"simplificada" para el app: es la misma base de datos, en tiempo real.

## Estado actual / pendientes conocidos

- El **chatbot** (`web/chatbot.py`): diagnosticado -- el problema eran
  errores 503 intermitentes de Gemini y cuota agotada en un modelo.
  Corregido con cascada de 3 modelos (`gemini-3.7-flash`,
  `gemini-3.8-flash`, `gemini-3.1-pro-preview`, en ese orden) y
  respaldo local si los tres fallan. Mismo backend para web y app.
- Hay registros de prueba en Mongo de sesiones de testing anteriores
  (nombres como "PRUEBA MANUAL BORRAR", "PRUEBA TERMINAL") que se
  ofrecieron limpiar pero sigue pendiente.
- El campo `fecha_visita` al aprobar una solicitud de "Asuntos" es
  opcional -- si se deja vacio, el correo de respuesta no incluye fecha,
  eso es comportamiento esperado, no un bug.

## App movil (repo hermano)

El codigo de la app Android esta en un repositorio separado:
`ALDA2209/ColegioCSF_APP`. Tiene su propio README con el detalle de esa
parte. Ambos proyectos comparten la misma base de datos MongoDB Atlas y
se comunican exclusivamente via la API descrita arriba.

## Modelo de Machine Learning: prediccion de riesgo de inasistencia

Esta seccion documenta, con fines de sustentacion de tesis, el funcionamiento
tecnico del modelo de aprendizaje automatico implementado en
`web/ml_asistencia.py`, cuyo objetivo es identificar tempranamente a los
alumnos con riesgo de inasistencia (abandono escolar por ausentismo), a
partir de su propio historial de asistencia registrado en MongoDB Atlas.

### 1. Naturaleza del problema y justificacion del enfoque

El sistema no cuenta con un historial confirmado de "abandono real" (una
etiqueta verdadera que indique si un alumno efectivamente dejo de asistir
de forma definitiva), ya que se trata de un sistema en produccion desde
hace poco tiempo. Por esta razon, se adopta un enfoque de **supervision
debil (weak supervision)**: se generan etiquetas iniciales de riesgo
mediante reglas de negocio simples y verificables, y sobre esas etiquetas
se entrena un clasificador supervisado capaz de generalizar relaciones
entre variables que las reglas por si solas no capturan (por ejemplo,
combinaciones de asistencia moderada con tendencia negativa).

### 2. Fuente de datos y ventana de analisis

El modelo trabaja exclusivamente con datos reales de produccion, sin
datos sinteticos ni de prueba. Su unica fuente es el **Registro de
asistencia (ML)**, coleccion `registro_asistencia_ml`, donde el docente de
cada aula marca dia a dia, alumno por alumno, uno de cuatro estados:
asistio, no asistio, tardanza o justifico (`registro_ml.py`).

Es independiente del marcado de entrada/salida (que avisa a las familias)
y de las justificaciones de la pantalla Justificaciones: **esas dos cosas
no alimentan al modelo**. Un dia solo se trata como justificado si el
docente lo marca como "Justifico" en el Registro de asistencia.

La ventana de analisis considera los ultimos **30 dias corridos**
(`VENTANA_DIAS = 30`), de los cuales solo se toman los dias habiles
(lunes a viernes, aprox. 21 o 22), en huso horario de Peru (UTC-5). Los
dias sin marcar y los dias marcados "Justifico" se excluyen por completo:
no se computan ni como asistencia ni como inasistencia, evitando que
penalicen injustamente al alumno.

**Nota sobre las pruebas:** el Registro de asistencia permite marcar varias
veces al mismo alumno en un mismo dia; cada marca extra se guarda en el dia
habil anterior que este libre (`marcar_estado_alumno` en `registro_ml.py`).
Se hizo asi a proposito, para poder simular varios dias de historial sin
esperar dias reales. Por eso las pruebas del modelo se hicieron con dias
simulados; su validacion con dias reales queda para cuando el colegio
acumule su propio historial.

### 3. Ingenieria de caracteristicas (feature engineering)

Por cada alumno se calculan cuatro caracteristicas numericas, extraidas
en `_features_alumno()`:

| Caracteristica     | Definicion                                                                                   |
|---------------------|-----------------------------------------------------------------------------------------------|
| `tasa_asistencia`   | Proporcion de dias habiles (no justificados) en los que existe un evento de entrada.          |
| `racha_faltas`      | Numero de dias habiles consecutivos, contados hacia atras desde hoy, sin evento de entrada.   |
| `tasa_tardanza`     | Proporcion de los dias asistidos en los que la entrada se registro como tardanza.              |
| `tendencia`         | Diferencia entre la tasa de asistencia de la segunda mitad y la primera mitad de la ventana.  |

La tardanza se determina de dos formas, segun disponibilidad del dato: si
el evento trae explicitamente el campo `tardanza`, se usa ese valor; en
caso contrario, se calcula comparando la hora de entrada contra la hora
esperada (`HORA_ENTRADA_ESPERADA = 07:45`) mas una tolerancia de
`TOLERANCIA_TARDANZA_MIN = 10` minutos.

### 4. Etiquetado inicial por reglas (weak supervision)

La funcion `_etiquetar_riesgo()` asigna una etiqueta preliminar de
riesgo (`bajo`, `medio`, `alto`) segun los siguientes umbrales:

- **Alto**: tasa de asistencia menor a 70%, o racha de faltas consecutivas
  mayor o igual a 3 dias.
- **Medio**: tasa de asistencia menor a 85%, o tasa de tardanza mayor a
  30%.
- **Bajo**: en cualquier otro caso.

Estas etiquetas no se muestran directamente al usuario final; su funcion
es servir como conjunto de entrenamiento para el clasificador.

### 5. Modelo de clasificacion

Se utiliza un **RandomForestClassifier** de scikit-learn
(`n_estimators=100`, `max_depth=4`, `random_state=42`), un metodo de
ensamble que combina 100 arboles de decision entrenados sobre
submuestras distintas de los datos, y cuya prediccion final surge de la
votacion mayoritaria entre ellos. Se eligio Random Forest por su
robustez frente a datasets pequeños y ruidosos, su resistencia al
sobreajuste comparado con un arbol de decision individual, y porque
provee probabilidades de clase interpretables (`predict_proba`), utiles
para ordenar a los alumnos por severidad del riesgo.

El modelo se entrena (`fit`) y se utiliza para inferencia
(`predict_proba`) en la misma llamada a `riesgo_inasistencia_alumnos()`.
No se persiste en disco: se trata de un **reentrenamiento en linea
(online)**, ejecutado en cada consulta, lo que garantiza que las
predicciones siempre reflejen el estado mas reciente de los datos, a
costa de no conservar "memoria" entre ejecuciones. Este diseño es
adecuado dado el tamaño reducido del dataset (decenas de alumnos), que
permite entrenar en milisegundos sin impacto perceptible en el tiempo de
respuesta.

### 6. Condiciones de activacion y casos de respaldo

- El modelo requiere un minimo de `MINIMO_ALUMNOS_PARA_MODELO = 4`
  alumnos aprobados para ejecutarse; de lo contrario, devuelve una lista
  vacia.
- Si todos los alumnos evaluados comparten la misma etiqueta de riesgo
  (no hay variedad de clases), no existe informacion suficiente para que
  el clasificador aprenda una relacion real, y el sistema retorna
  directamente la etiqueta calculada por reglas, en lugar de una
  prediccion del Random Forest.

### 7. Alumnos sin datos

Los alumnos que todavia no tienen ningun dia marcado en el Registro de
asistencia se excluyen del resultado: no hay nada que evaluar, y no se
asume ni asistencia ni falta.

### 8. Consumo del modelo (arquitectura compartida web/movil)

Las predicciones se exponen a traves de la funcion
`resumen_dashboard()` (en `web/movil.py`), consumida por dos rutas
distintas sin duplicar logica:

- `GET /api/movil/estadisticas/resumen/` -- usada por la app Android.
- La vista del Dashboard del panel web (`web/panel.py`, que importa y
  reutiliza directamente `resumen_dashboard()`).

Esto garantiza que el panel web y la aplicacion movil muestren siempre
el mismo resultado, calculado por la misma instancia del modelo, en el
mismo momento.

### 9. Estado actual y trabajo futuro

Actualmente, el resultado del modelo se presenta de forma pasiva
(visual) en una tarjeta del Dashboard ("Riesgo de inasistencia (IA)"),
tanto en la app como en el panel web. No existe todavia un mecanismo de
notificacion proactiva: el riesgo debe ser consultado manualmente por el
personal autorizado. Como trabajo futuro se contempla:

- Persistir el ultimo nivel de riesgo conocido por alumno, para detectar
  transiciones (por ejemplo, de "Medio" a "Alto") y notificar
  automaticamente al director mediante el sistema de notificaciones push
  ya existente (`enviar_push_a_usuario`), evitando notificaciones
  repetidas para un mismo estado.
- Incorporar un minimo de dias de historial por alumno antes de emitir
  una prediccion individual, para reducir el ruido en alumnos recien
  inscritos.
- Evaluar el reemplazo del reentrenamiento en cada consulta por un
  recalculo condicionado a la llegada de nuevos eventos de asistencia
  (o una vez al dia), dado que la asistencia de un alumno no cambia mas
  de una vez por jornada.

## Actualizacion (octubre 2026): panel con submenu y secciones nuevas

### Menu del panel (`web/templates/panel/base_panel.html`)

El panel de personal ahora agrupa las secciones dentro de **Alumnos**, con
un submenu desplegable. Orden actual:

1. **Justificaciones** (`/panel/justificaciones/`): el personal aprueba o
   rechaza las solicitudes que envian los padres y, ademas, puede **justificar
   una falta directamente** cuando el padre aviso por otro medio (llamada,
   WhatsApp o en persona) y no uso la app. La justificacion queda guardada
   con su fecha y motivo. Ojo: no cambia el Registro de asistencia; para que
   ese dia no cuente en el modelo de riesgo, el docente debe marcarlo como
   "Justifico" en el Registro de asistencia.
2. **Tareas** (`/panel/trabajos/`)
3. **Inscripciones** y **Asuntos** (solo personal). La direccion aprueba o rechaza las
   inscripciones; el docente solo ve, sin botones, a los alumnos ya aprobados de su salon
   (sin pendientes, sin DNI ni correo)
4. **Registro de asistencia** (`/panel/registro-ml/`, con su Historial de
   R.A.) -- lo marca el docente de cada aula; y **Convivencia escolar**
   (`/panel/convivencia/`, con su Historial de C.E.) -- de todo el personal,
   cada salon con la suya
5. **Clasificacion ML** (`/panel/riesgo-inasistencia/`)

La familia ve un menu mas corto: Inicio, Informacion familiar (`mis-hijos`)
y Tareas. Estilo: barra lateral navy, tipografia Inter, un solo acento
azul, modo claro y oscuro.

### Modulos agregados a `web/`

| Archivo | Que hace |
|---|---|
| `panel_justificaciones.py` | Pagina Justificaciones: el personal aprueba o rechaza las solicitudes de los padres, ve el historial y puede justificar una falta directamente (cuando el padre aviso por otro medio). |
| `trabajos.py`, `panel_trabajos.py` | **Tareas** (antes "Trabajos"): el personal autoriza a un alumno que no puede asistir (motivo, indicaciones, fecha limite opcional); solo mientras la autorizacion este vigente la familia sube tareas y evidencias (foto, PDF o video corto, guardados en MongoDB con GridFS); el personal revisa y comenta. Colecciones `trabajos_autorizaciones` y `trabajos_entregas`. La misma URL muestra una pantalla u otra segun el rol. |
| `registro_ml.py`, `panel_ml.py` | **Registro de asistencia**: registro diario manual (asistio / no asistio / tardanza / justifico) que alimenta el modelo de ML. Coleccion `registro_asistencia_ml`. Lo marca el **docente de cada aula** (ve y marca solo su salon; direccion o docente sin salon ve todos). |
| `convivencia.py`, `panel_convivencia.py` | **Convivencia escolar**: analisis de una imagen o video corto con Gemini para alertar posibles agresiones. La IA solo alerta, nunca sanciona; no se guarda la imagen ni el video, solo el resultado (coleccion `convivencia_analisis`). **Independiente por salon**: cada analisis guarda su `salon`; el docente ve y revisa solo el de su aula y la direccion ve todos separados por salon (al analizar elige el salon). |
| `movil_ml.py` | Endpoints moviles de Clasificacion ML y Justificaciones (ver abajo). |
| `movil_tareas.py` | Endpoints moviles de Tareas y Convivencia escolar; reutilizan la logica de `trabajos.py` y `convivencia.py`. |

### Clasificacion ML (pagina propia)

El riesgo de inasistencia ahora tiene su propia pagina,
`/panel/riesgo-inasistencia/` (`panel.panel_riesgo_inasistencia`): totales
de riesgo alto y medio y la lista completa de alumnos (sin limite),
calculados con `riesgo_inasistencia_alumnos(limite=None)`. En **Inicio**, el
boton "Revisar alumnos en riesgo" del banner lleva a esta pagina. El
Dashboard conserva el resumen en dona. Los textos dicen "ML" (ya no "IA").

### Endpoints nuevos de la API movil

Mismos decoradores de acceso que el resto (`requiere_token_movil`,
`requiere_personal_movil`, `requiere_director_movil`):

- `GET /api/movil/riesgo-inasistencia/` -> `{total_alto, total_medio,
  alumnos[]}` (personal).
- `GET /api/movil/justificaciones/` -> `{alumnos[], pendientes[],
  historial[]}`; `POST /api/movil/justificaciones/<id>/aprobar/` y
  `.../rechazar/` (cuerpo `{motivo_rechazo}`).
- Tareas: `GET /api/movil/tareas/familia/`, `POST
  /api/movil/tareas/familia/enviar/`, `GET /api/movil/tareas/personal/`,
  `POST .../personal/autorizar/`, `.../revocar/`, `.../<id>/revisar/`,
  borrar y descarga de archivo (`/api/movil/tareas/archivo/<id>/<indice>/`).
- `GET /api/movil/estadisticas/resumen/` ahora incluye `riesgo_resumen
  {alto, medio}` con los conteos completos. `riesgo_alumnos` sigue
  limitado a 10 elementos, asi que los contadores deben usar
  `riesgo_resumen`.

### Pendiente

- Los registros de prueba en Mongo ("PRUEBA MANUAL BORRAR", "PRUEBA
  TERMINAL") siguen sin limpiarse.
- Notificacion proactiva cuando un alumno pasa a riesgo alto, y minimo de
  dias de historial antes de predecir (ver seccion del modelo de ML).
- La app movil sigue redisenandose para igualar este panel (ver el README
  del repo `ColegioCSF_APP`).

## Modo demostracion "Ver como" (solo panel web)

Pensado para la sustentacion: con **una sola cuenta** (la de Admin) se puede
mirar el panel como lo veria cada rol, sin cerrar sesion ni recordar otras
claves. Es una **simulacion de vista**: por dentro sigue siendo la misma
cuenta y no reemplaza a un control de permisos real por docente. La app
movil no cambia.

- **Quien lo ve:** solo usuarios con `es_admin: true` en Mongo. Se activa con
  `python3 manage.py marcar_admin <usuario>` (marca tambien `es_director`);
  `--quitar` lo desactiva. Una cuenta normal no ve el selector ni puede usar
  la ruta `/panel/ver-como/`.
- **Vistas disponibles** (cuadro amarillo "MODO DEMOSTRACION" en el menu):
  Directora, Docente Mariano (4 anos), Docente Rosa (5 anos), Docente Carmen
  (Cuna) y Familia (Aldahir Silva, padre de Alda Silva). Los docentes son
  nombres inventados definidos en `web/demo.py` (`DOCENTES_DEMO`).
- **Salones:** cada alumno aprobado tiene un campo `salon` ("Cuna", "4 anos"
  o "5 anos"). `python3 manage.py cargar_demo` lo asigna segun la edad (3 o
  menos = Cuna, 4, 5 o mas) solo a los que no lo tienen; es idempotente y
  `--simular` muestra el reparto sin guardar.
- **Que ve un docente simulado:** solo los alumnos de su salon en Alumnos,
  Justificaciones, Riesgo de inasistencia y Dashboard (alumnos, asistencias,
  actividad en vivo solo de sus alumnos, riesgo y convivencia; la grafica de timbre
  sigue siendo general porque suena para toda la institucion, y el timbre en la
  Actividad en vivo lo ve solo la direccion). Si ve y marca el
  Registro de asistencia y la Convivencia de su salon. En Inscripciones solo
  consulta (sin botones) a los alumnos ya aprobados de su salon, sin DNI ni
  correo; aprobar o rechazar inscripciones es solo de la direccion (web, API y
  app).
- **Docente real:** con un salon asignado (`asignar_salon`) ve lo mismo que el
  docente simulado de ese salon. **Direccion:** ve todos los salones separados
  (con el nombre del salon) y el total junto; en el Dashboard hay una tarjeta
  con donut por salon (riesgo y convivencia) ademas de los graficos generales.
- **Familia:** muestra el panel de la familia de ejemplo, con su hijo.
- Al cerrar sesion se limpia el modo demostracion.

## Timbre digital

El timbre del sistema es **digital**: el personal registra cada toque
(entrada, recreo o salida) con botones en el panel web y en la app movil.
El toque se guarda con su hora exacta en MongoDB (`eventos_timbre`) y se
muestra en el panel, en el dashboard y a las familias.
