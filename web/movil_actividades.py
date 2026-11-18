"""
API de la app movil para Actividades para casa.

Usa exactamente la misma logica que el panel web (web/actividades.py y
web/actividades_ia.py): aqui solo se traduce a JSON y se valida el token Bearer
con los mismos decoradores de web/movil.py. Los archivos de las respuestas se
descargan con el endpoint de Tareas (api/movil/tareas/archivo/...), que ya
comprueba que la familia solo vea los suyos.

Alcance del personal, igual que en la web: la direccion ve y publica en todos los
salones; un docente con salon asignado (o en modo "Ver como") solo en el suyo.
"""
from django.http import HttpResponse, JsonResponse
from django.utils.http import content_disposition_header
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from . import actividades, actividades_ia, trabajos
from .alumnos import alumnos_de_padre
from .demo import SALONES, salon_registro_movil
from .movil import requiere_personal_movil, requiere_token_movil
from .movil_tareas import _error, _json_cuerpo, _limites

MAX_ADJUNTO_BYTES = max(trabajos.MAX_IMAGEN_BYTES, trabajos.MAX_PDF_BYTES)


def _texto(datos, clave):
    return str(datos.get(clave, "") or "")


# --------------------------------------------------------------- familia
@require_http_methods(["GET"])
@requiere_token_movil
def api_movil_actividades_familia(request):
    """Un bloque por hijo aprobado, con las actividades de su salon y lo que la familia ya envio."""
    if request.usuario_movil.get("rol") != "familia":
        return _error("no autorizado", 403)
    padre_id = request.usuario_movil["_id"]
    try:
        bloques = actividades.para_familia(padre_id, alumnos_de_padre(padre_id))
    except Exception as exc:
        print(f"[actividades-debug] movil familia listar fallo: {type(exc).__name__}: {exc}")
        return _error("No se pudieron cargar las actividades.", 500)
    return JsonResponse({"hijos": bloques, "limites": _limites()})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
def api_movil_actividades_responder(request):
    """multipart/form-data: alumno_id, actividad_id, descripcion, archivos (varios)."""
    if request.usuario_movil.get("rol") != "familia":
        return _error("no autorizado", 403)
    padre_id = request.usuario_movil["_id"]
    hijos = [h for h in alumnos_de_padre(padre_id) if h.get("estado") == "aprobado"]
    try:
        alumno = next((h for h in hijos if str(h["_id"]) == request.POST.get("alumno_id", "")), None)
        if not alumno:
            raise trabajos.TrabajoError("No puedes enviar respuestas de ese alumno.")
        archivos = []
        for f in request.FILES.getlist("archivos"):
            if f.size > trabajos.MAX_VIDEO_BYTES:
                raise trabajos.TrabajoError(f"'{f.name}' es demasiado pesado.")
            archivos.append((f.name, f.read()))
        actividades.guardar_respuesta(
            alumno, padre_id, request.usuario_movil.get("nombre", ""),
            request.POST.get("actividad_id", ""), request.POST.get("descripcion", ""), archivos,
        )
    except trabajos.TrabajoError as error:
        return _error(str(error))
    except Exception as error:
        print(f"[actividades-debug] movil responder fallo: {type(error).__name__}: {error}")
        return _error("Ocurrió un problema al enviar. Intenta de nuevo.", 500)
    return JsonResponse({"ok": True})


# --------------------------------------------------------------- personal
@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_actividades_personal(request):
    alcance = salon_registro_movil(request)
    try:
        lista = actividades.listar_del_personal(alcance)
        n_abiertas, n_por_revisar, n_enviaron = actividades.totales_del_personal(lista)
    except Exception as exc:
        print(f"[actividades-debug] movil personal listar fallo: {type(exc).__name__}: {exc}")
        return _error("No se pudieron cargar las actividades.", 500)
    return JsonResponse({
        "salon": alcance or "",
        "salones": [alcance] if alcance else list(SALONES),
        "curriculo": actividades_ia.CURRICULO,
        "actividades": lista,
        "n_abiertas": n_abiertas,
        "n_por_revisar": n_por_revisar,
        "n_enviaron": n_enviaron,
        "limites": _limites(),
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_actividades_sugerir(request):
    """Body: {"salon", "area", "competencia", "tema"}. Propuesta de la IA; no guarda nada."""
    datos = _json_cuerpo(request)
    if datos is None:
        return _error("JSON invalido")
    alcance = salon_registro_movil(request)
    respuesta = actividades_ia.sugerir_actividad(
        alcance or _texto(datos, "salon"), _texto(datos, "area"),
        _texto(datos, "competencia"), _texto(datos, "tema"),
    )
    if not respuesta["ok"]:
        return _error(respuesta["error"], 502)
    return JsonResponse(respuesta)


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_actividades_temas(request):
    """Body: {"salon", "area", "competencia", "evitar": [temas ya mostrados]}. Ideas de tema de la IA;
    no guarda nada. Devuelve {"ok": true, "temas": [...], "modelo": ...}."""
    datos = _json_cuerpo(request)
    if datos is None:
        return _error("JSON invalido")
    alcance = salon_registro_movil(request)
    evitar = datos.get("evitar") if isinstance(datos.get("evitar"), list) else []
    respuesta = actividades_ia.sugerir_temas(
        alcance or _texto(datos, "salon"), _texto(datos, "area"), _texto(datos, "competencia"), evitar,
    )
    if not respuesta["ok"]:
        return _error(respuesta["error"], 502)
    return JsonResponse(respuesta)


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_actividades_crear(request):
    """Body JSON: salon, titulo, indicaciones, materiales, que_enviar, duracion_min,
    area, competencia, tema, hasta (YYYY-MM-DD), origen_ia, modelo_ia."""
    datos = _json_cuerpo(request)
    if datos is None:
        return _error("JSON invalido")
    usuario = request.usuario_movil
    alcance = salon_registro_movil(request)
    try:
        doc = actividades.crear(
            alcance or _texto(datos, "salon"), _texto(datos, "titulo"), _texto(datos, "indicaciones"),
            str(usuario["_id"]), usuario.get("nombre", ""),
            materiales=_texto(datos, "materiales"), que_enviar=_texto(datos, "que_enviar"),
            duracion_min=_texto(datos, "duracion_min"), area=_texto(datos, "area"),
            competencia=_texto(datos, "competencia"), tema=_texto(datos, "tema"),
            hasta=_texto(datos, "hasta"), origen_ia=bool(datos.get("origen_ia")),
            modelo_ia=_texto(datos, "modelo_ia"),
        )
    except trabajos.TrabajoError as error:
        return _error(str(error))
    except Exception as error:
        print(f"[actividades-debug] movil crear fallo: {type(error).__name__}: {error}")
        return _error("Ocurrió un problema. Intenta de nuevo.", 500)
    return JsonResponse({"ok": True, "id": str(doc["_id"])})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_actividades_cerrar(request, actividad_id):
    if actividades.cerrar(actividad_id, salon_registro_movil(request)):
        return JsonResponse({"ok": True})
    return _error("No se pudo cerrar la actividad.", 404)


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_actividades_borrar(request, actividad_id):
    if actividades.borrar(actividad_id, salon_registro_movil(request)):
        return JsonResponse({"ok": True})
    return _error("No se pudo borrar la actividad.", 404)


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_actividades_recordar(request, actividad_id):
    try:
        n = actividades.recordar(actividad_id, salon_registro_movil(request))
    except trabajos.TrabajoError as error:
        return _error(str(error))
    return JsonResponse({"ok": True, "familias": n})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_actividades_revisar(request, entrega_id):
    """Body: {"comentario"} (opcional). Marca la respuesta como revisada y avisa a la familia."""
    datos = _json_cuerpo(request)
    if datos is None:
        return _error("JSON invalido")
    usuario = request.usuario_movil
    if actividades.revisar(
        entrega_id, str(usuario["_id"]), usuario.get("nombre", ""),
        comentario=_texto(datos, "comentario"), salon_alcance=salon_registro_movil(request),
    ):
        return JsonResponse({"ok": True})
    return _error("No se encontró esa respuesta.", 404)


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_actividades_borrar_respuesta(request, entrega_id):
    if actividades.borrar_respuesta(entrega_id, salon_registro_movil(request)):
        return JsonResponse({"ok": True})
    return _error("No se pudo borrar (ya no existía).", 404)


# ---------------------------------------------------------------- adjunto
@require_http_methods(["GET"])
@requiere_token_movil
def api_movil_actividades_adjunto(request, actividad_id):
    """Adjunto (foto o PDF) de una actividad. Personal: el de su alcance. Familia: solo el de su salon."""
    doc = actividades.obtener(actividad_id)
    if not doc or not doc.get("adjunto"):
        return _error("no encontrado", 404)
    usuario = request.usuario_movil
    if usuario.get("rol") == "familia":
        salones = {h.get("salon") for h in alumnos_de_padre(usuario["_id"]) if h.get("estado") == "aprobado"}
        if doc["salon"] not in salones:
            return _error("no encontrado", 404)
    else:
        alcance = salon_registro_movil(request)
        if alcance and doc["salon"] != alcance:
            return _error("no encontrado", 404)
    leido = actividades.leer_adjunto(doc)
    if not leido:
        return _error("no encontrado", 404)
    datos, nombre, mime = leido
    respuesta = HttpResponse(datos, content_type=mime)
    respuesta["Content-Disposition"] = content_disposition_header(False, nombre)
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Cache-Control"] = "private, max-age=300"
    return respuesta
