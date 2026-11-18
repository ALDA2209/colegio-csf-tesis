"""
API para la app móvil (Android) — login por token y endpoints protegidos.
A diferencia del panel web (que usa cookies de sesión firmadas), la app
móvil no puede manejar cookies de la misma forma, así que usa un token:
    1. La app manda usuario/contraseña a POST /api/movil/login/
    2. Si son correctos, el servidor genera un token y lo guarda en la
       colección "tokens_movil", vinculado a ese usuario.
    3. La app guarda ese token, y lo manda en cada petición siguiente en
       el header "Authorization: Bearer <token>".
    4. Las vistas protegidas usan el decorador @requiere_token_movil,
       que valida el token y deja el usuario en request.usuario_movil.
No se usa DRF, igual que el resto del proyecto: vistas planas con
JsonResponse, pymongo directo.
"""
import json
import secrets
from datetime import datetime, timezone
from functools import wraps
from bson import ObjectId
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from .alumnos import (
    TIPOS_VALIDOS,
    alumnos_aprobados,
    alumnos_de_padre,
    alumnos_pendientes,
    alumnos_que_marcaron_entrada_hoy,
    aprobar_alumno,
    crear_alumno,
    editar_alumno,
    editar_evento_alumno,
    eliminar_alumno,
    eliminar_evento_alumno,
    eventos_hoy_de_alumno,
    eventos_recientes_alumnos,
    hijos_con_eventos_de_hoy,
    justificar_falta_alumno,
    listar_justificaciones_de_padre,
    marcar_evento_alumno,
    rechazar_alumno,
    serie_asistencias_ultimos_7_dias,
    solicitar_justificacion_falta,
)
from .auth import (
    aprobar_registro,
    autenticar,
    listar_historial_matriculas,
    listar_registros_pendientes,
    rechazar_registro,
    armar_motivo_rechazo,
    registrar_historial_matricula,
)
from .convivencia import contar_alertas
from .correo import cuerpo_bienvenida, cuerpo_respuesta_asunto, enviar_correo
from .demo import (
    alumnos_del_registro,
    hay_familia_demo,
    opciones_selector,
    puede_marcar_registro_movil,
    resumen_por_salon,
    resumen_dashboard_salon,
    salon_registro_movil,
    vista_efectiva_movil,
)
from .ml_asistencia import riesgo_inasistencia_alumnos
from .mongo import get_collection
from .notificaciones import enviar_push_a_usuario
from .solicitudes import (
    ASUNTO_CHOICES,
    ASUNTO_LABELS,
    RESPUESTA_CHOICES,
    RESPUESTA_TEXTOS,
    buscar_usuario_familia_por_correo,
    crear_solicitud,
    listar_solicitudes,
    listar_solicitudes_de_usuario,
    marcar_atendida,
    obtener_solicitud,
)
from .timbre import (
    TIPOS_VALIDOS as TIPOS_VALIDOS_TIMBRE,
    eventos_timbre_hoy_total,
    eventos_timbre_recientes,
    obtener_horarios,
    obtener_eventos_hoy,
    registrar_evento_manual,
    serie_timbre_ultimos_7_dias,
)
def _coleccion_tokens():
    return get_collection("tokens_movil")
def _coleccion_usuarios():
    return get_collection("usuarios")
def generar_token(usuario_id):
    """Crea un token nuevo para ese usuario y lo guarda en Mongo."""
    token = secrets.token_urlsafe(32)
    _coleccion_tokens().insert_one({
        "token": token,
        "usuario_id": ObjectId(usuario_id),
        "creado": datetime.now(timezone.utc),
    })
    return token
def usuario_por_token(token):
    """Devuelve el documento del usuario dueño de ese token, o None si el
    token no existe (inválido o ya cerró sesión)."""
    if not token:
        return None
    registro = _coleccion_tokens().find_one({"token": token})
    if not registro:
        return None
    return _coleccion_usuarios().find_one({"_id": registro["usuario_id"]})
def revocar_token(token):
    """Elimina un token (logout) — deja de servir para autenticar."""
    _coleccion_tokens().delete_one({"token": token})
def _token_del_header(request):
    """Extrae el token del header 'Authorization: Bearer <token>'."""
    encabezado = request.headers.get("Authorization", "")
    if encabezado.startswith("Bearer "):
        return encabezado[len("Bearer "):].strip()
    return None
def requiere_token_movil(vista):
    """Decorador: protege una vista de la API móvil. Si el token es
    válido, deja el usuario en request.usuario_movil; si no, devuelve 401."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        token = _token_del_header(request)
        usuario = usuario_por_token(token)
        if not usuario:
            return JsonResponse({"error": "token inválido o ausente"}, status=401)
        # Modo demostracion (solo admin): la app puede "ver como" otro rol.
        efectivo, salon, vista_demo = vista_efectiva_movil(usuario)
        request.usuario_movil_real = usuario
        request.usuario_movil = efectivo
        request.demo_salon = salon
        request.demo_vista = vista_demo
        return vista(request, *args, **kwargs)
    return envoltura
def requiere_personal_movil(vista):
    """Decorador extra: además de tener un token válido, exige que el
    usuario sea de rol "personal" (no un padre de familia). Se usa en los
    endpoints donde el personal marca la asistencia de un alumno."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if request.usuario_movil.get("rol") != "personal":
            return JsonResponse({"error": "no autorizado"}, status=403)
        return vista(request, *args, **kwargs)
    return envoltura

def _solo_salon(request, alumnos):
    """Si quien consulta es un docente (real con salon asignado, o simulado en el
    modo demostracion), deja solo los alumnos de su salon (igual que el panel
    web). La direccion ve todos."""
    salon = salon_registro_movil(request)
    if not salon:
        return alumnos
    return [a for a in alumnos if a.get("salon") == salon]


def requiere_docente_movil(vista):
    """Decorador extra: Registro de asistencia (ML) lo marca el docente de
    cada aula. La direccion no lo marca (solo consulta el Historial de R.A.)."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not puede_marcar_registro_movil(request):
            return JsonResponse({"error": "el registro lo marca el docente de cada aula"}, status=403)
        return vista(request, *args, **kwargs)
    return envoltura


def requiere_director_movil(vista):
    """Decorador extra: exige que el usuario tenga es_director=True.
    Ya no protege Convivencia escolar: esa seccion es de todo el personal,
    cada salon con la suya (el docente solo ve su aula; la direccion, todas).
    Registro de asistencia (ML) lo marca el docente de cada aula."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not request.usuario_movil.get("es_director"):
            return JsonResponse({"error": "no autorizado"}, status=403)
        return vista(request, *args, **kwargs)
    return envoltura
def _usuario_publico(usuario):
    """Versión del documento de usuario segura para devolver por API
    (sin password_hash ni tokens)."""
    return {
        "id": str(usuario["_id"]),
        "username": usuario.get("username"),
        "nombre": usuario.get("nombre"),
        "email": usuario.get("email", ""),
        "rol": usuario.get("rol"),
        "es_director": bool(usuario.get("es_director", False)),
        "es_admin": bool(usuario.get("es_admin", False)),
    }
def _alumno_con_eventos_publico(alumno):
    return {
        "id": str(alumno["_id"]),
        "nombre": alumno.get("nombre", ""),
        "apellidos": alumno.get("apellidos", ""),
        "edad": alumno.get("edad"),
        "eventos_hoy": eventos_hoy_de_alumno(alumno["_id"]),
    }
def _alumno_pendiente_publico(alumno):
    return {
        "id": str(alumno["_id"]),
        "nombre": alumno.get("nombre", ""),
        "apellidos": alumno.get("apellidos", ""),
        "edad": alumno.get("edad"),
        "padre_nombre": alumno.get("padre_nombre", ""),
    }
def _correo_del_padre_alumno(padre_id):
    if not padre_id:
        return None, None
    padre = _coleccion_usuarios().find_one({"_id": padre_id})
    if not padre or not padre.get("email"):
        return None, None
    return padre.get("nombre", ""), padre["email"]
@csrf_exempt
@require_http_methods(["POST"])
def api_movil_login(request):
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    username = (datos.get("username") or "").strip()
    password = datos.get("password", "")
    resultado = autenticar(username, password)
    if resultado == "correo_no_confirmado":
        return JsonResponse(
            {
                "error": "correo_no_confirmado",
                "mensaje": "Todavía no confirmaste tu correo electrónico.",
            },
            status=403,
        )
    if resultado == "pendiente":
        return JsonResponse(
            {
                "error": "pendiente",
                "mensaje": "Tu cuenta todavía está pendiente de aprobación.",
            },
            status=403,
        )
    if not resultado:
        return JsonResponse(
            {"error": "credenciales_invalidas", "mensaje": "Usuario o contraseña incorrectos."},
            status=401,
        )
    token = generar_token(resultado["_id"])
    # Modo demostracion: al iniciar sesion siempre se parte de la vista real.
    _coleccion_usuarios().update_one({"_id": resultado["_id"]}, {"$unset": {"demo_vista": ""}})
    return JsonResponse({"token": token, "usuario": _usuario_publico(resultado)})
@csrf_exempt
@require_http_methods(["POST"])
def api_movil_logout(request):
    token = _token_del_header(request)
    if token:
        revocar_token(token)
    return JsonResponse({"ok": True})
import os as _os_codigo_director


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
def api_movil_verificar_codigo_director(request):
    """Verifica el codigo secreto de director/a. Si coincide, marca la
    cuenta del usuario autenticado como es_director=True de forma
    permanente (queda guardado en Mongo, no solo en esa sesion)."""
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "cuerpo invalido"}, status=400)

    codigo_ingresado = (datos.get("codigo") or "").strip()
    codigo_real = _os_codigo_director.environ.get("CODIGO_DIRECTOR", "")

    if not codigo_real or codigo_ingresado != codigo_real:
        return JsonResponse({"error": "codigo incorrecto"}, status=400)

    usuario_id = request.usuario_movil["_id"]
    _coleccion_usuarios().update_one(
        {"_id": usuario_id},
        {"$set": {"es_director": True}},
    )
    usuario_actualizado = _coleccion_usuarios().find_one({"_id": usuario_id})
    return JsonResponse({"ok": True, "usuario": _usuario_publico(usuario_actualizado)})


@require_http_methods(["GET"])
@requiere_token_movil
def api_movil_perfil(request):
    return JsonResponse({"usuario": _usuario_publico(request.usuario_movil)})
@require_http_methods(["GET"])
@requiere_token_movil
def api_movil_dashboard(request):
    usuario = request.usuario_movil
    datos = {
        "horarios": obtener_horarios(),
        "eventos_hoy": obtener_eventos_hoy(),
        "hijos": [],
    }
    if usuario.get("rol") == "familia":
        datos["hijos"] = hijos_con_eventos_de_hoy(usuario["_id"])
    return JsonResponse(datos)
@require_http_methods(["GET"])
@requiere_token_movil
def api_movil_mis_hijos(request):
    """Datos para la pantalla 'Informacion familiar' de la app movil (rol
    familia): sus hijos (en cualquier estado) y sus solicitudes de
    justificacion de falta -- mismo contenido que panel_mis_hijos en la
    web, en formato JSON."""
    padre_id = request.usuario_movil["_id"]
    hijos = alumnos_de_padre(padre_id)
    resultado_hijos = []
    for h in hijos:
        item = {
            "id": str(h["_id"]),
            "nombre": h.get("nombre", ""),
            "apellidos": h.get("apellidos", ""),
            "edad": h.get("edad"),
            "estado": h.get("estado", "pendiente"),
        }
        if h.get("estado") == "aprobado":
            item["eventos_hoy"] = eventos_hoy_de_alumno(h["_id"], para_familia=True)
        resultado_hijos.append(item)

    justificaciones = listar_justificaciones_de_padre(padre_id)
    resultado_justificaciones = [
        {
            "id": j["id"],
            "alumno_nombre": j["alumno_nombre"],
            "fecha": j["fecha"].isoformat(),
            "motivo": j["motivo"],
            "estado": j["estado"],
            "motivo_rechazo": j["motivo_rechazo"],
        }
        for j in justificaciones
    ]

    return JsonResponse({
        "hijos": resultado_hijos,
        "justificaciones": resultado_justificaciones,
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
def api_movil_solicitar_justificacion(request):
    """El padre solicita, desde la app, que se justifique la falta de su
    hijo/a en una fecha especifica. Queda pendiente hasta que el personal
    la apruebe o rechace desde el panel. Body: {"alumno_id": "...",
    "fecha": "YYYY-MM-DD", "motivo": "..."}."""
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON invalido"}, status=400)

    padre_id = request.usuario_movil["_id"]
    alumno_id_str = (datos.get("alumno_id") or "").strip()
    fecha_str = (datos.get("fecha") or "").strip()
    motivo = datos.get("motivo", "")

    hijos_ids = {
        str(h["_id"]) for h in alumnos_de_padre(padre_id)
        if h.get("estado") == "aprobado"
    }
    if alumno_id_str not in hijos_ids:
        return JsonResponse({"error": "no puedes solicitar justificacion para ese alumno"}, status=400)

    try:
        fecha_local = datetime.strptime(fecha_str, "%Y-%m-%d").date()
    except ValueError:
        return JsonResponse({"error": "fecha invalida, formato esperado YYYY-MM-DD"}, status=400)

    solicitar_justificacion_falta(alumno_id_str, fecha_local, motivo=motivo, padre_id=padre_id)
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
def api_movil_solicitar_matricula_hijo(request):
    """El padre agrega, desde la app, a un hijo/a adicional. Queda
    pendiente de aprobacion del personal, igual que '+ Agregar hijo/a' en
    el panel web. Body: {"nombre": "...", "apellidos": "...", "edad": 3}."""
    # Desactivado: cada hijo/a se inscribe desde la cuenta de su propio apoderado.
    return JsonResponse(
        {"error": "Cada hijo/a se inscribe desde la cuenta de su apoderado, en la pagina de inscripcion."},
        status=403,
    )


@require_http_methods(["GET"])
@requiere_token_movil
def api_movil_asuntos_familia(request):
    """Datos para la seccion 'Asuntos' de la app movil (rol familia): el
    historial de sus propios asuntos enviados al colegio -- mismo
    contenido que _panel_historial_asuntos_familia en la web -- mas las
    opciones del selector de asunto para el formulario de envio."""
    usuario_id = str(request.usuario_movil["_id"])
    solicitudes = listar_solicitudes_de_usuario(usuario_id)
    resultado = []
    for s in solicitudes:
        resultado.append({
            "id": str(s["_id"]),
            "asunto_label": ASUNTO_LABELS.get(s.get("asunto"), s.get("asunto")),
            "mensaje": s.get("mensaje", ""),
            "fecha_creacion": s["fecha_creacion"].isoformat() if s.get("fecha_creacion") else "",
            "atendida": bool(s.get("atendida")),
            "respuesta": s.get("respuesta", ""),
            "fecha_visita": s.get("fecha_visita", ""),
        })
    return JsonResponse({
        "solicitudes": resultado,
        "asunto_choices": [{"clave": c, "texto": t} for c, t in ASUNTO_CHOICES],
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
def api_movil_asuntos_enviar(request):
    """La familia envia un asunto (consulta) al colegio desde la app,
    igual que _panel_asuntos_familia en la web. Body: {"asunto": "...",
    "mensaje": "..."}."""
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON invalido"}, status=400)

    mensaje = (datos.get("mensaje") or "").strip()
    if not mensaje:
        return JsonResponse({"error": "escribe un mensaje antes de enviar"}, status=400)

    usuario = request.usuario_movil
    nombre_completo = usuario.get("nombre", "") or ""
    partes = nombre_completo.split(" ", 1)
    nombre = partes[0] if partes else ""
    apellido = partes[1] if len(partes) > 1 else ""

    crear_solicitud({
        "nombre": nombre,
        "apellido": apellido,
        "email": usuario.get("email", "") or "",
        "asunto": (datos.get("asunto") or "").strip(),
        "mensaje": mensaje,
        "usuario_id": str(usuario["_id"]),
    })
    return JsonResponse({"ok": True})


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_alumnos(request):
    """Lista de alumnos aprobados, con sus toques de entrada/salida de
    hoy — para que el personal marque asistencia desde el celular."""
    alumnos = _solo_salon(request, alumnos_aprobados())
    return JsonResponse({
        "alumnos": [_alumno_con_eventos_publico(a) for a in alumnos],
    })
@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_marcar_evento_alumno(request, alumno_id):
    """El personal marca 'entrada' o 'salida' de un alumno específico
    desde el celular. Body: {"tipo": "entrada", "tardanza": false} o
    {"tipo": "salida"}. "tardanza" es opcional y solo aplica a "entrada"."""
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    tipo = (datos.get("tipo") or "").strip()
    if tipo not in TIPOS_VALIDOS:
        return JsonResponse({"error": "tipo inválido, debe ser 'entrada' o 'salida'"}, status=400)
    tardanza = bool(datos.get("tardanza", False))
    try:
        marcar_evento_alumno(alumno_id, tipo, marcado_por_id=request.usuario_movil["_id"], tardanza=tardanza)
    except Exception:
        return JsonResponse({"error": "no se pudo marcar el evento"}, status=400)
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_justificar_falta_alumno(request, alumno_id):
    """El personal marca que la falta de un alumno en una fecha fue
    justificada (con permiso), para que el modelo de riesgo no la cuente.
    Body: {"fecha": "YYYY-MM-DD", "motivo": "..."}."""
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    fecha_str = (datos.get("fecha") or "").strip()
    try:
        fecha_local = datetime.strptime(fecha_str, "%Y-%m-%d").date()
    except ValueError:
        return JsonResponse({"error": "fecha inválida, formato esperado YYYY-MM-DD"}, status=400)
    motivo = datos.get("motivo", "")
    try:
        justificar_falta_alumno(alumno_id, fecha_local, motivo=motivo, marcado_por_id=request.usuario_movil["_id"])
    except Exception:
        return JsonResponse({"error": "no se pudo justificar la falta"}, status=400)
    return JsonResponse({"ok": True})


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_alumnos_admin(request):
    """Lista completa para la seccion restringida 'Alumnos': pendientes
    de aprobacion y aprobados con sus eventos de hoy -- para
    aprobar/rechazar/editar/eliminar desde el app, igual que en el panel
    web."""
    pendientes = _solo_salon(request, alumnos_pendientes())
    aprobados = _solo_salon(request, alumnos_aprobados())
    if not request.usuario_movil.get("es_director") or getattr(request, "demo_salon", ""):
        # Los pendientes de aprobacion son solo de la direccion; el docente ve a los inscritos.
        pendientes = []
    return JsonResponse({
        "pendientes": [_alumno_pendiente_publico(a) for a in pendientes],
        "aprobados": [_alumno_con_eventos_publico(a) for a in aprobados],
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
@requiere_director_movil
def api_movil_aprobar_alumno(request, alumno_id):
    alumno = aprobar_alumno(alumno_id)
    if not alumno:
        return JsonResponse({"error": "no encontrado"}, status=404)
    nombre_padre, email_padre = _correo_del_padre_alumno(alumno.get("padre_id"))
    if email_padre:
        enviar_correo(
            email_padre,
            "Inscripcion aprobada - IEI Cuna Jardin Carlos Showing Ferrari",
            "Hola " + (nombre_padre or "") + ",\n\nLa inscripcion de tu hijo/a " +
            alumno.get("nombre", "") + " " + alumno.get("apellidos", "") +
            " ha sido aprobada.\n\nYa puedes ver sus registros de "
            "entrada y salida desde el panel (\"Mis hijos\") y desde la aplicacion "
            "movil.",
        )
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
@requiere_director_movil
def api_movil_rechazar_alumno(request, alumno_id):
    alumno = rechazar_alumno(alumno_id)
    if not alumno:
        return JsonResponse({"error": "no encontrado"}, status=404)
    nombre_padre, email_padre = _correo_del_padre_alumno(alumno.get("padre_id"))
    if email_padre:
        enviar_correo(
            email_padre,
            "Sobre el registro de tu hijo/a - IEI Cuna Jardin Carlos Showing Ferrari",
            "Hola " + (nombre_padre or "") + ",\n\nNo pudimos confirmar el registro de " +
            alumno.get("nombre", "") + " " + alumno.get("apellidos", "") + " con los "
            "datos que nos enviaste.\n\nPor favor acercate a la institucion para "
            "resolverlo.",
        )
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_editar_alumno(request, alumno_id):
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON invalido"}, status=400)
    nombre = (datos.get("nombre") or "").strip()
    apellidos = (datos.get("apellidos") or "").strip()
    edad = datos.get("edad")
    if not nombre or not apellidos:
        return JsonResponse({"error": "nombre y apellidos son requeridos"}, status=400)
    alumno = editar_alumno(alumno_id, nombre, apellidos, edad)
    if not alumno:
        return JsonResponse({"error": "no encontrado"}, status=404)
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_eliminar_alumno(request, alumno_id):
    if eliminar_alumno(alumno_id):
        return JsonResponse({"ok": True})
    return JsonResponse({"error": "no encontrado"}, status=404)


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_editar_evento_alumno(request, evento_id):
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON invalido"}, status=400)
    tipo = datos.get("tipo")
    hora = datos.get("hora")
    try:
        evento = editar_evento_alumno(evento_id, tipo, hora)
    except ValueError:
        return JsonResponse({"error": "datos invalidos: revisa tipo y hora (HH:MM)"}, status=400)
    if not evento:
        return JsonResponse({"error": "no encontrado"}, status=404)
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_eliminar_evento_alumno(request, evento_id):
    if eliminar_evento_alumno(evento_id):
        return JsonResponse({"ok": True})
    return JsonResponse({"error": "no encontrado"}, status=404)


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_timbre_admin(request):
    """Datos para la seccion restringida 'Timbre': horarios actuales y
    los toques de hoy, para la pantalla del app donde el personal puede
    tocar el timbre manualmente."""
    return JsonResponse({
        "horarios": obtener_horarios(),
        "eventos_hoy": obtener_eventos_hoy(),
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_tocar_timbre(request):
    """El personal toca el timbre manualmente desde el app -- reemplaza
    el boton fisico del ESP32. Body: {"tipo": "entrada"|"recreo"|"salida"}."""
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON invalido"}, status=400)
    tipo = (datos.get("tipo") or "").strip()
    if tipo not in TIPOS_VALIDOS_TIMBRE:
        return JsonResponse({"error": "tipo invalido"}, status=400)
    registrar_evento_manual(tipo, origen=request.usuario_movil.get("nombre", "app"))
    return JsonResponse({"ok": True})


_MOTIVO_RECHAZO_CHOICES_MOVIL = [
    ("cupos_llenos", "No hay cupos disponibles para esta edad por el momento"),
    ("documentacion", "La documentacion enviada esta incompleta o no es valida"),
    ("edad", "La edad del nino/a no corresponde a los programas que ofrecemos"),
    ("otro", "Tu registro no pudo ser aprobado con los datos enviados"),
]
_MOTIVO_RECHAZO_TEXTOS_MOVIL = dict(_MOTIVO_RECHAZO_CHOICES_MOVIL)


def _hijos_pendientes_de(usuario):
    if usuario.get("rol") != "familia":
        return [], []
    hijos = alumnos_de_padre(usuario["_id"])
    pendientes = [h for h in hijos if h.get("estado") == "pendiente"]
    nombres = [f"{h.get('nombre', '')} {h.get('apellidos', '')}".strip() for h in pendientes]
    return nombres, pendientes


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
@requiere_director_movil
def api_movil_matriculas_admin(request):
    """Datos para la seccion restringida 'Matriculas': registros de
    cuentas (personal o familia) pendientes de aprobacion, e historial de
    decisiones tomadas -- igual que el panel web."""
    if getattr(request, "demo_salon", ""):
        # Modo demostracion: el docente simulado no ve Matriculas (igual que en la web).
        return JsonResponse({
            "pendientes": [],
            "historial": [],
            "motivos_rechazo": [{"clave": c, "texto": t} for c, t in _MOTIVO_RECHAZO_CHOICES_MOVIL],
        })
    pendientes = listar_registros_pendientes()
    resultado_pendientes = []
    for p in pendientes:
        item = {
            "id": str(p["_id"]),
            "nombre": p.get("nombre", ""),
            "rol": p.get("rol", ""),
            "username": p.get("username", ""),
            "dni": p.get("dni", ""),
            "email": p.get("email", ""),
            "fecha_registro": p["fecha_registro"].isoformat() if p.get("fecha_registro") else "",
            "hijos": [],
        }
        if p.get("rol") == "familia":
            item["hijos"] = [
                {"nombre": h.get("nombre", ""), "apellidos": h.get("apellidos", ""), "edad": h.get("edad")}
                for h in alumnos_de_padre(p["_id"])
            ]
        resultado_pendientes.append(item)

    historial = listar_historial_matriculas()
    resultado_historial = [
        {
            "id": str(h["_id"]),
            "nombre": h.get("nombre", ""),
            "rol": h.get("rol", ""),
            "decision": h.get("decision", ""),
            "motivo": h.get("motivo", ""),
            "hijos": h.get("hijos", []),
            "fecha": h["fecha"].isoformat() if h.get("fecha") else "",
        }
        for h in historial
    ]

    return JsonResponse({
        "pendientes": resultado_pendientes,
        "historial": resultado_historial,
        "motivos_rechazo": [{"clave": c, "texto": t} for c, t in _MOTIVO_RECHAZO_CHOICES_MOVIL],
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
@requiere_director_movil
def api_movil_aprobar_registro(request, usuario_id):
    if getattr(request, "demo_salon", ""):
        return JsonResponse({"error": "no disponible para el docente"}, status=403)
    usuario = aprobar_registro(usuario_id)
    if not usuario:
        return JsonResponse({"error": "no encontrado"}, status=404)
    nombres_hijos, hijos_pendientes = _hijos_pendientes_de(usuario)
    for hijo in hijos_pendientes:
        aprobar_alumno(hijo["_id"])

    registrar_historial_matricula(usuario, "aprobado", hijos=nombres_hijos)

    if usuario.get("email"):
        cuerpo = cuerpo_bienvenida(usuario.get("nombre", ""), nombres_hijos)
        enviar_correo(usuario["email"], "¡Bienvenido/a al colegio! Tu registro fue aprobado", cuerpo)

    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
@requiere_director_movil
def api_movil_rechazar_registro(request, usuario_id):
    if getattr(request, "demo_salon", ""):
        return JsonResponse({"error": "no disponible para el docente"}, status=403)
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON invalido"}, status=400)
    motivo_clave = (datos.get("motivo_clave") or "").strip()
    motivo_texto = armar_motivo_rechazo(
        _MOTIVO_RECHAZO_TEXTOS_MOVIL.get(motivo_clave, _MOTIVO_RECHAZO_TEXTOS_MOVIL["otro"]),
        datos.get("motivo_detalle") or "",
    )

    usuario = rechazar_registro(usuario_id)
    if not usuario:
        return JsonResponse({"error": "no encontrado"}, status=404)
    nombres_hijos, hijos_pendientes = _hijos_pendientes_de(usuario)
    for hijo in hijos_pendientes:
        rechazar_alumno(hijo["_id"])

    registrar_historial_matricula(usuario, "rechazado", motivo=motivo_texto, hijos=nombres_hijos)

    if usuario.get("email"):
        cuerpo = (
            "Hola " + usuario.get("nombre", "") +
            ",\n\nLamentamos informarte que tu registro en el sistema no pudo ser aprobado: " + motivo_texto
        )
        if nombres_hijos:
            cuerpo += " (incluyendo el de " + ", ".join(nombres_hijos) + ")"
        cuerpo += ".\n\nPor favor acercate a la institucion para resolverlo."
        enviar_correo(usuario["email"], "Sobre tu registro - IEI Cuna Jardin Carlos Showing Ferrari", cuerpo)

    return JsonResponse({"ok": True})


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_asuntos_admin(request):
    """Datos para la seccion restringida 'Asuntos': solicitudes de
    contacto recibidas desde la web publica, con su estado."""
    solicitudes = listar_solicitudes()
    resultado = []
    for s in solicitudes:
        resultado.append({
            "id": str(s["_id"]),
            "nombre": s.get("nombre", ""),
            "apellido": s.get("apellido", ""),
            "email": s.get("email", ""),
            "telefono": s.get("telefono", ""),
            "nombre_nino": s.get("nombre_nino", ""),
            "edad": s.get("edad", ""),
            "asunto_label": ASUNTO_LABELS.get(s.get("asunto"), s.get("asunto")),
            "mensaje": s.get("mensaje", ""),
            "fecha_creacion": s["fecha_creacion"].isoformat() if s.get("fecha_creacion") else "",
            "atendida": bool(s.get("atendida")),
            "respuesta": s.get("respuesta", ""),
            "fecha_visita": s.get("fecha_visita", ""),
        })
    return JsonResponse({
        "solicitudes": resultado,
        "respuesta_choices": [{"clave": c, "texto": t} for c, t in RESPUESTA_CHOICES],
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_atender_solicitud(request, solicitud_id):
    """El personal marca una solicitud de contacto como atendida, con una
    respuesta predefinida y opcionalmente una fecha de visita propuesta.
    Body: {"respuesta_clave": "...", "fecha_visita": "YYYY-MM-DD"}."""
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON invalido"}, status=400)
    respuesta_clave = (datos.get("respuesta_clave") or "").strip()
    respuesta = RESPUESTA_TEXTOS.get(respuesta_clave, "")
    fecha_visita = (datos.get("fecha_visita") or "").strip()
    solicitud = obtener_solicitud(solicitud_id)
    if not solicitud:
        return JsonResponse({"error": "no encontrada"}, status=404)

    marcar_atendida(solicitud_id, atendida=True, respuesta=respuesta, fecha_visita=fecha_visita)

    if solicitud.get("email"):
        cuerpo = respuesta or "Tu solicitud fue atendida por la institucion."
        if fecha_visita:
            cuerpo += "\n\nFecha propuesta: " + fecha_visita
        usuario_familia = buscar_usuario_familia_por_correo(solicitud["email"])
        if usuario_familia:
            enviar_push_a_usuario(usuario_familia["_id"], "Respuesta a tu solicitud", cuerpo)
        enviar_correo(solicitud["email"], "Respuesta a tu solicitud - IEI Cuna Jardin Carlos Showing Ferrari",
                       cuerpo_respuesta_asunto(solicitud.get("nombre", ""), respuesta_clave, fecha_visita))

    return JsonResponse({"ok": True})


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_docente_movil
def api_movil_registro_ml(request):
    """Lista de alumnos aprobados junto a su estado de asistencia (para
    el modelo de ML) en una fecha dada (por defecto, hoy). No tiene nada
    que ver con el marcado individual de asistencia que avisa a los
    padres -- este es un registro aparte, dedicado solo al modelo."""
    from .registro_ml import ESTADOS_LABELS, fecha_hoy_peru, listar_registro_fecha

    fecha_str = request.GET.get("fecha")
    if fecha_str:
        try:
            fecha = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except ValueError:
            return JsonResponse({"error": "fecha inválida, use YYYY-MM-DD"}, status=400)
    else:
        fecha = fecha_hoy_peru()

    # El docente solo ve a los alumnos de su aula; la direccion, a todos.
    alumnos = alumnos_del_registro(alumnos_aprobados(), salon_registro_movil(request))
    alumnos_ids = [a["_id"] for a in alumnos]
    registros = listar_registro_fecha(fecha, alumnos_ids)

    resultado = []
    for a in alumnos:
        reg = registros.get(a["_id"])
        resultado.append({
            "alumno_id": str(a["_id"]),
            "nombre": f"{a.get('nombre', '')} {a.get('apellidos', '')}".strip(),
            "estado": reg["estado"] if reg else None,
        })
    return JsonResponse({
        "fecha": fecha.isoformat(),
        "alumnos": resultado,
        "estados_disponibles": ESTADOS_LABELS,
    })


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_registro_ml_historial(request):
    """Historial del registro de asistencia: las fechas que tienen registros
    (con su resumen) y el estado de cada alumno en la fecha elegida
    (?fecha=YYYY-MM-DD; por defecto la mas reciente con datos)."""
    from .registro_ml import ESTADOS_LABELS, listar_registro_fecha, resumen_por_fechas

    alumnos = alumnos_del_registro(alumnos_aprobados(), salon_registro_movil(request))
    # Por salones: Cuna, 4 años, 5 años y luego los que no tienen salon.
    _orden = ["Cuna", "4 años", "5 años"]
    alumnos.sort(key=lambda a: (_orden.index(a.get("salon")) if a.get("salon") in _orden else len(_orden), a.get("nombre", "")))
    fechas = resumen_por_fechas(alumnos_ids=[a["_id"] for a in alumnos])
    fecha_str = request.GET.get("fecha")
    if fecha_str:
        try:
            fecha = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except ValueError:
            return JsonResponse({"error": "fecha inválida, use YYYY-MM-DD"}, status=400)
    elif fechas:
        fecha = datetime.strptime(fechas[0]["fecha"], "%Y-%m-%d").date()
    else:
        fecha = None

    alumnos_resultado = []
    if fecha is not None:
        registros = listar_registro_fecha(fecha, [a["_id"] for a in alumnos])
        for a in alumnos:
            reg = registros.get(a["_id"])
            estado = reg["estado"] if reg else None
            alumnos_resultado.append({
                "salon": a.get("salon") or "",
                "alumno_id": str(a["_id"]),
                "nombre": f"{a.get('nombre', '')} {a.get('apellidos', '')}".strip(),
                "estado": estado,
                "estado_label": ESTADOS_LABELS.get(estado, "Sin marcar"),
            })

    def _fmt(f):
        y, m, d = f.split("-")
        return f"{d}/{m}/{y}"

    return JsonResponse({
        "fecha": fecha.isoformat() if fecha else "",
        "fecha_txt": _fmt(fecha.isoformat()) if fecha else "",
        "fechas": [{**f, "fecha_txt": _fmt(f["fecha"])} for f in fechas],
        "alumnos": alumnos_resultado,
    })


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_registro_ml_pdf(request):
    """Reporte mensual de la lista de asistencia (el mismo del panel web), en PDF o,
    con ?formato=excel, en Excel. ?mes=AAAA-MM (por defecto, este mes). El docente
    recibe el de su aula; la direccion, el de todas las aulas o el de una (?salon=)."""
    from django.http import HttpResponse
    from .reporte_asistencia import armar_reporte

    contenido, nombre, tipo = armar_reporte(
        salon_registro_movil(request),
        request.GET.get("mes", ""),
        request.GET.get("salon", ""),
        request.GET.get("formato", ""),
    )
    respuesta = HttpResponse(contenido, content_type=tipo)
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return respuesta


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_docente_movil
def api_movil_marcar_registro_ml(request):
    """Marca (o corrige) el estado de asistencia de un alumno en una
    fecha, dentro del registro dedicado al modelo de ML."""
    from bson import ObjectId
    from bson.errors import InvalidId

    from .registro_ml import ESTADOS_VALIDOS, fecha_hoy_peru, marcar_estado_alumno

    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)

    alumno_id_str = (datos.get("alumno_id") or "").strip()
    estado = (datos.get("estado") or "").strip()
    fecha_str = (datos.get("fecha") or "").strip()
    motivo = datos.get("motivo")

    if not alumno_id_str or estado not in ESTADOS_VALIDOS:
        return JsonResponse({"error": "alumno_id y un estado válido son requeridos"}, status=400)

    try:
        alumno_id = ObjectId(alumno_id_str)
    except (InvalidId, TypeError):
        return JsonResponse({"error": "alumno_id inválido"}, status=400)

    # Un docente solo puede marcar a los alumnos de su aula.
    salon = salon_registro_movil(request)
    if salon:
        alumno = get_collection("alumnos").find_one({"_id": alumno_id, "estado": "aprobado"})
        if not alumno or alumno.get("salon") != salon:
            return JsonResponse({"error": "ese alumno no es de tu aula"}, status=403)

    if fecha_str:
        try:
            fecha = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except ValueError:
            return JsonResponse({"error": "fecha inválida, use YYYY-MM-DD"}, status=400)
    else:
        fecha = fecha_hoy_peru()

    fecha_guardado = marcar_estado_alumno(
        alumno_id, fecha, estado, motivo=motivo, marcado_por_id=request.usuario_movil["_id"],
    )
    return JsonResponse({"ok": True, "fecha_guardado": fecha_guardado})


def resumen_dashboard():
    """Resumen completo para la pantalla de 'Graficos y estadisticas':
    totales de hoy, la serie de los ultimos 7 dias (para las dos graficas
    de barras) y un feed combinado de actividad reciente (alumnos +
    timbre). Todo se calcula al vuelo contra Mongo en cada llamada --
    nada queda guardado en cache. La usan tanto la API de la app movil
    como el Dashboard del panel web, para que ambos muestren siempre los
    mismos numeros."""
    total_alumnos = len(alumnos_aprobados())
    asistencias_hoy = alumnos_que_marcaron_entrada_hoy()
    eventos_timbre_hoy = eventos_timbre_hoy_total()
    serie_asistencias = serie_asistencias_ultimos_7_dias()
    serie_timbre = serie_timbre_ultimos_7_dias()
    registros = eventos_recientes_alumnos(20) + eventos_timbre_recientes(20)
    registros.sort(key=lambda r: r["_timestamp_orden"], reverse=True)
    registros = registros[:20]
    for r in registros:
        r.pop("_timestamp_orden", None)
        r.pop("_alumno_id", None)
    riesgo_completo = riesgo_inasistencia_alumnos(limite=None)
    try:
        con_alerta, sin_alerta = contar_alertas()
    except Exception as exc:
        print(f"[dashboard-debug] contar_alertas fallo: {type(exc).__name__}: {exc}")
        con_alerta, sin_alerta = 0, 0
    return {
        "total_alumnos": total_alumnos,
        "por_salon": resumen_por_salon(alumnos_aprobados(), riesgo_completo),
        "asistencias_hoy": asistencias_hoy,
        "eventos_timbre_hoy": eventos_timbre_hoy,
        "serie_asistencias": serie_asistencias,
        "serie_timbre": serie_timbre,
        "registros": registros,
        "riesgo_alumnos": riesgo_completo[:10],
        "riesgo_resumen": {
            "alto": sum(1 for r in riesgo_completo if r["riesgo"] == "Alto"),
            "medio": sum(1 for r in riesgo_completo if r["riesgo"] == "Medio"),
        },
        "convivencia_resumen": {
            "alerta": con_alerta,
            "sin_alerta": sin_alerta,
        },
    }


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_estadisticas_resumen(request):
    """Resumen completo para la pantalla de 'Graficos y estadisticas' de
    la app movil -- ver resumen_dashboard()."""
    salon_datos = salon_registro_movil(request)
    if salon_datos:
        return JsonResponse(resumen_dashboard_salon(salon_datos))
    return JsonResponse(resumen_dashboard())


@require_http_methods(["GET"])
@requiere_token_movil
def api_movil_demo_info(request):
    """Modo demostracion: vista activa y opciones. Solo la cuenta admin."""
    real = request.usuario_movil_real
    if not real.get("es_admin"):
        return JsonResponse({"es_admin": False, "vista": "", "opciones": []})
    return JsonResponse({
        "es_admin": True,
        "vista": real.get("demo_vista") or "directora",
        "opciones": [{"clave": k, "etiqueta": e} for k, e in opciones_selector()],
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
def api_movil_demo_ver_como(request):
    """Modo demostracion: cambia la vista de la cuenta admin. Devuelve el
    usuario "efectivo" para que la app arme el menu de ese rol."""
    real = request.usuario_movil_real
    if not real.get("es_admin"):
        return JsonResponse({"error": "no autorizado"}, status=403)
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    vista = datos.get("vista", "directora")
    if vista not in {k for k, _ in opciones_selector()}:
        vista = "directora"
    if vista == "familia" and not hay_familia_demo():
        return JsonResponse({"error": "No se encontro la familia de ejemplo (Aldahir Silva)."}, status=404)
    _coleccion_usuarios().update_one({"_id": real["_id"]}, {"$set": {"demo_vista": vista}})
    real = dict(real)
    real["demo_vista"] = vista
    efectivo, _salon, _vista = vista_efectiva_movil(real)
    return JsonResponse({"ok": True, "vista": vista, "usuario": _usuario_publico(efectivo)})
@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
def api_movil_guardar_token_fcm(request):
    """La app movil manda aqui el token de notificaciones push (Firebase)
    justo despues de un login exitoso, o cuando Firebase genera uno nuevo.
    Se guarda en el propio documento del usuario, en Mongo."""
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido"}, status=400)
    token_fcm = (datos.get("token_fcm") or "").strip()
    if not token_fcm:
        return JsonResponse({"error": "token_fcm requerido"}, status=400)
    _coleccion_usuarios().update_one(
        {"_id": request.usuario_movil["_id"]},
        {"$set": {"token_fcm": token_fcm}},
    )
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
def api_movil_chatbot(request):
    """La app movil manda aqui la pregunta del padre para el chatbot
    institucional (FAQ). Responde usando Gemini, sin tocar datos de
    ningun alumno en especifico."""
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON invalido"}, status=400)
    pregunta = (datos.get("mensaje") or "").strip()
    if not pregunta:
        return JsonResponse({"error": "mensaje requerido"}, status=400)
    from .chatbot import responder_pregunta
    respuesta = responder_pregunta(pregunta)
    return JsonResponse({"respuesta": respuesta})
