# Colegio CSF - Sistema web (IEI Cuna Jardin "Carlos Showing Ferrari")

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
  ESP32/timbre como los de la app movil) son vistas planas de Django que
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
| `panel.py` | Vistas del panel de gestion (personal/familia): inicio, timbre, dashboard, matriculas, asuntos. |
| `panel_alumnos.py` | Vistas del panel para gestionar alumnos (aprobar/rechazar/editar/eliminar alumno y sus eventos). |
| `alumnos.py` | Logica de negocio de alumnos y su asistencia (colecciones `alumnos`, `eventos_alumno`, `faltas_justificadas`). |
| `timbre.py` | Sistema de timbre IoT (colecciones `horarios`, `eventos_timbre`). Lo consume el ESP32 (Wokwi) y tambien se puede tocar manualmente. |
| `solicitudes.py` | Solicitudes de contacto del formulario publico (coleccion `solicitudes`) -- lo que en el panel se llama "Asuntos". |
| `correo.py` | Envio de correos via Brevo API. Ver seccion "Correo". |
| `notificaciones.py` | Push notifications (Firebase) a usuarios de la app movil. |
| `ml_asistencia.py` | Modelo de Machine Learning (RandomForestClassifier de scikit-learn, entrenado al vuelo en cada request) que predice riesgo de inasistencia por alumno. |
| `movil.py` | **API completa para la app Android.** Todos los endpoints `/api/movil/...`. Ver seccion dedicada abajo. |
| `urls.py` | Todas las rutas del proyecto. |
| `mongo.py` | Conexion a MongoDB Atlas (`get_collection(nombre)`). |

Colecciones de Mongo en uso: `usuarios`, `alumnos`, `eventos_alumno`,
`faltas_justificadas`, `horarios`, `eventos_timbre`, `solicitudes`,
`historial_matriculas`, `tokens_movil`.

## Variables de entorno (configuradas en Render, no en el repo)

| Variable | Para que |
|---|---|
| `BREVO_API_KEY` | Enviar correos transaccionales. |
| `CODIGO_DIRECTOR` | Codigo secreto que desbloquea permanentemente el rol de director/a en la app movil (ver seccion "Codigo de director"). Solo lo conoce el dueno del proyecto. |
| `TIMBRE_API_KEY` | Clave opcional para que el ESP32 se autentique al reportar toques de timbre (`X-API-Key`). Si no esta configurada, no se exige. |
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
- `POST /api/movil/chatbot/` -- chatbot institucional (via Gemini) --
  **actualmente reportado como no funcional, pendiente de revisar**

**Secciones restringidas (requieren `es_director: true`):**

- Alumnos: `GET /api/movil/alumnos/admin/`, aprobar/rechazar/editar/
  eliminar alumno, editar/eliminar evento de asistencia.
- Timbre: `GET /api/movil/timbre/admin/`, `POST /api/movil/timbre/tocar/`
  (toca el timbre manualmente, reemplaza el boton fisico del ESP32).
- Matriculas: `GET /api/movil/matriculas/admin/`, aprobar/rechazar
  registros de cuenta pendientes (con motivo de rechazo e historial).
- Asuntos: `GET /api/movil/asuntos/admin/`, `POST
  /api/movil/asuntos/<id>/atender/` (responder solicitudes de contacto de
  la web publica, con respuesta predefinida y fecha de visita opcional).

Todos estos endpoints replican exactamente la misma logica de negocio que
ya usaba el panel web (mismas funciones de `alumnos.py`, `timbre.py`,
`auth.py`, `solicitudes.py`) -- no hay datos duplicados ni una version
"simplificada" para el app: es la misma base de datos, en tiempo real.

## Estado actual / pendientes conocidos

- El **chatbot** (`web/chatbot.py`, usa Gemini) fue mencionado por el
  dueno como "no funciona bien todavia" -- pendiente de diagnosticar.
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


## Actualizacion (chatbot): migracion a Flowise

Se decidio reemplazar la implementacion actual del chatbot (`web/chatbot.py` + Gemini)
por **Flowise** (https://flowiseai.com), una plataforma low-code para armar flujos de
chatbots/agentes con LLM sin programar toda la logica a mano.

- El flujo se administra en Flowise Cloud (`cloud.flowiseai.com`), dentro del proyecto "TESIS-1".
- La integracion se hace embebiendo el widget oficial `flowise-embed` (via CDN jsDelivr),
  apuntando al `chatflowid` del flujo propio y a `apiHost: https://cloud.flowiseai.com`.
  Ejemplo del snippet de embed:

```html
  <script type="module">
    import Chatbot from "https://cdn.jsdelivr.net/npm/flowise-embed/dist/web.js"
    Chatbot.init({
      chatflowid: "<id-del-chatflow>",
      apiHost: "https://cloud.flowiseai.com",
    })
  </script>
```

- Pendiente: retirar o dejar en desuso la logica actual en `web/chatbot.py` y su endpoint
  asociado en `movil.py` una vez que Flowise este embebido y funcionando en el panel web.
- Pendiente de decidir: si el chatbot dentro de la app Android tambien se conecta a este
  mismo flujo de Flowise (llamando directo a su API o embebiendolo en un WebView), o si el
  chatbot queda solo disponible en el panel web.
