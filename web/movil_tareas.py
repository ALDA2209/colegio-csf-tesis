"""
API de la app movil para dos secciones nuevas de la web:

- Tareas (antes "Trabajos"): la familia sube tareas y evidencias de un hijo
  mientras el colegio lo tenga autorizado; el personal autoriza y revisa.
- Convivencia escolar (solo director): analisis de una imagen o video con IA.

Usa exactamente la misma logica que el panel web (web/trabajos.py y
web/convivencia.py): aqui solo se traduce a JSON y se valida el token
Bearer con los mismos decoradores de web/movil.py.
"""
import json

from django.http import HttpResponse, JsonResponse
from django.utils.http import content_disposition_header
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from . import convivencia, trabajos
from .alumnos import alumnos_aprobados, alumnos_de_padre
from .demo import SALONES, salon_para_guardar, salon_registro_movil
from .movil import (
    requiere_personal_movil,
    requiere_token_movil,
)


def _json_cuerpo(request):
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return None
    return datos if isinstance(datos, dict) else None


def _error(mensaje, estado=400):
    return JsonResponse({"error": mensaje}, status=estado)


def _nombre(h):
    return f"{h.get('nombre', '')} {h.get('apellidos', '')}".strip()


def _limites():
    return {
        "max_archivos": trabajos.MAX_ARCHIVOS,
        "max_imagen_mb": trabajos.MAX_IMAGEN_BYTES // (1024 * 1024),
        "max_pdf_mb": trabajos.MAX_PDF_BYTES // (1024 * 1024),
        "max_video_mb": trabajos.MAX_VIDEO_BYTES // (1024 * 1024),
    }


# --------------------------------------------------------- Tareas: familia
@require_http_methods(["GET"])
@requiere_token_movil
def api_movil_tareas_familia(request):
    """Hijos aprobados con su autorizacion vigente (o null) y los envios de la familia."""
    if request.usuario_movil.get("rol") != "familia":
        return _error("no autorizado", 403)
    padre_id = request.usuario_movil["_id"]
    hijos = [h for h in alumnos_de_padre(padre_id) if h.get("estado") == "aprobado"]
    try:
        autorizaciones = trabajos.autorizaciones_de_alumnos([h["_id"] for h in hijos])
        entregas = trabajos.listar_entregas(padre_id=padre_id)
    except Exception as exc:
        print(f"[trabajos-debug] movil familia listar fallo: {type(exc).__name__}: {exc}")
        return _error("No se pudieron cargar las tareas.", 500)
    return JsonResponse({
        "hijos": [
            {"id": str(h["_id"]), "nombre": _nombre(h), "autorizacion": autorizaciones.get(str(h["_id"]))}
            for h in hijos
        ],
        "entregas": entregas,
        "limites": _limites(),
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
def api_movil_tareas_enviar(request):
    """multipart/form-data: alumno_id, tipo (trabajo|evidencia), titulo, descripcion, archivos (varios)."""
    if request.usuario_movil.get("rol") != "familia":
        return _error("no autorizado", 403)
    padre_id = request.usuario_movil["_id"]
    hijos = [h for h in alumnos_de_padre(padre_id) if h.get("estado") == "aprobado"]
    try:
        alumno_id = request.POST.get("alumno_id", "")
        alumno = next((h for h in hijos if str(h["_id"]) == alumno_id), None)
        if not alumno:
            raise trabajos.TrabajoError("No puedes enviar tareas de ese alumno.")
        archivos = []
        for f in request.FILES.getlist("archivos"):
            if f.size > trabajos.MAX_VIDEO_BYTES:
                raise trabajos.TrabajoError(f"'{f.name}' es demasiado pesado.")
            archivos.append((f.name, f.read()))
        trabajos.guardar_entrega(
            alumno, padre_id, request.usuario_movil.get("nombre", ""),
            request.POST.get("tipo", ""), request.POST.get("titulo", ""),
            request.POST.get("descripcion", ""), archivos,
        )
    except trabajos.TrabajoError as error:
        return _error(str(error))
    except Exception as error:
        print(f"[trabajos-debug] movil entregar fallo: {type(error).__name__}: {error}")
        return _error("Ocurrió un problema al enviar. Intenta de nuevo.", 500)
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
def api_movil_tareas_borrar_familia(request, entrega_id):
    if request.usuario_movil.get("rol") != "familia":
        return _error("no autorizado", 403)
    if trabajos.borrar_entrega(entrega_id, padre_id=request.usuario_movil["_id"]):
        return JsonResponse({"ok": True})
    return _error("No se puede borrar: ya fue revisado o no es tuyo.", 404)


# -------------------------------------------------------- Tareas: personal
@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_tareas_personal(request):
    ver = "revisados" if request.GET.get("ver") == "revisados" else "pendientes"
    try:
        alumnos = [{"id": str(a["_id"]), "nombre": _nombre(a)} for a in alumnos_aprobados()]
        alumnos.sort(key=lambda a: a["nombre"].lower())
        autorizaciones = trabajos.listar_autorizaciones_vigentes()
        n_pendientes, n_revisadas = trabajos.contar_entregas()
        entregas = trabajos.listar_entregas(estado="revisado" if ver == "revisados" else "pendiente")
    except Exception as exc:
        print(f"[trabajos-debug] movil personal listar fallo: {type(exc).__name__}: {exc}")
        return _error("No se pudieron cargar las tareas.", 500)
    return JsonResponse({
        "ver": ver,
        "alumnos": alumnos,
        "autorizaciones": autorizaciones,
        "entregas": entregas,
        "n_pendientes": n_pendientes,
        "n_revisadas": n_revisadas,
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_tareas_autorizar(request):
    """Body: {"alumno_id", "motivo", "indicaciones", "hasta": "YYYY-MM-DD" (opcional)}."""
    datos = _json_cuerpo(request)
    if datos is None:
        return _error("JSON invalido")
    usuario = request.usuario_movil
    try:
        trabajos.autorizar(
            str(datos.get("alumno_id", "")), str(usuario["_id"]), usuario.get("nombre", ""),
            motivo=str(datos.get("motivo", "") or ""),
            indicaciones=str(datos.get("indicaciones", "") or ""),
            hasta=str(datos.get("hasta", "") or ""),
        )
    except trabajos.TrabajoError as error:
        return _error(str(error))
    except Exception as error:
        print(f"[trabajos-debug] movil autorizar fallo: {type(error).__name__}: {error}")
        return _error("Ocurrió un problema. Intenta de nuevo.", 500)
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_tareas_revocar(request):
    """Body: {"autorizacion_id"}."""
    datos = _json_cuerpo(request)
    if datos is None:
        return _error("JSON invalido")
    if trabajos.revocar(str(datos.get("autorizacion_id", ""))):
        return JsonResponse({"ok": True})
    return _error("Esa autorización ya no estaba vigente.", 404)


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_tareas_revisar(request, entrega_id):
    """Body: {"comentario"} (opcional). Marca la entrega como revisada."""
    datos = _json_cuerpo(request)
    if datos is None:
        return _error("JSON invalido")
    usuario = request.usuario_movil
    if trabajos.marcar_revisado(
        entrega_id, str(usuario["_id"]), usuario.get("nombre", ""),
        comentario=str(datos.get("comentario", "") or ""),
    ):
        return JsonResponse({"ok": True})
    return _error("No se encontró esa entrega.", 404)


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_tareas_borrar_personal(request, entrega_id):
    if trabajos.borrar_entrega(entrega_id):
        return JsonResponse({"ok": True})
    return _error("No se pudo borrar (ya no existía).", 404)


# ------------------------------------------------------ Tareas: un archivo
@require_http_methods(["GET"])
@requiere_token_movil
def api_movil_tareas_archivo(request, entrega_id, indice):
    """Entrega un archivo guardado. Personal: cualquiera. Familia: solo los de sus hijos."""
    entrega = trabajos.obtener_entrega(entrega_id)
    if not entrega:
        return _error("no encontrado", 404)
    usuario = request.usuario_movil
    if usuario.get("rol") == "familia" and str(entrega.get("padre_id")) != str(usuario["_id"]):
        return _error("no encontrado", 404)
    leido = trabajos.leer_archivo(entrega, indice)
    if not leido:
        return _error("no encontrado", 404)
    datos, nombre, mime = leido
    respuesta = HttpResponse(datos, content_type=mime)
    respuesta["Content-Disposition"] = content_disposition_header(False, nombre)
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Cache-Control"] = "private, max-age=300"
    return respuesta


# ------------------------------------------------------------ Convivencia
def _conteos_convivencia(salon=None):
    try:
        return convivencia.contar_analisis(salon)
    except Exception as error:
        print(f"[convivencia-debug] movil contar fallo: {type(error).__name__}: {error}")
        return 0, 0


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_convivencia(request):
    """Convivencia independiente por salon: el docente recibe solo lo de su aula;
    la direccion recibe todo, y cada fila trae su 'salon' (ordenado por salon)."""
    ver = "revisados" if request.GET.get("ver") == "revisados" else "pendientes"
    salon = salon_registro_movil(request)
    try:
        if salon:
            historial = convivencia.listar_analisis(ver=ver, salon=salon)
        else:
            historial = [f for g in convivencia.listar_analisis_por_salon(ver=ver) for f in g["filas"]]
    except Exception as error:
        print(f"[convivencia-debug] movil listar fallo: {type(error).__name__}: {error}")
        historial = []
    n_pendientes, n_revisados = _conteos_convivencia(salon)
    return JsonResponse({
        "ver": ver,
        "salon": salon or "",
        "salones": list(SALONES),
        "historial": historial,
        "n_pendientes": n_pendientes,
        "n_revisados": n_revisados,
        "umbral_pct": int(convivencia.UMBRAL_ALERTA * 100),
        "max_imagen_mb": convivencia.MAX_IMAGEN_BYTES // (1024 * 1024),
        "max_video_mb": convivencia.MAX_VIDEO_BYTES // (1024 * 1024),
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_convivencia_analizar(request):
    """multipart/form-data: archivo (imagen o video corto). Devuelve el resultado del analisis."""
    archivo = request.FILES.get("archivo")
    if not archivo:
        return _error("Elige una imagen o un video para analizar.")
    salon = salon_para_guardar(salon_registro_movil(request), request.POST.get("salon", ""))
    # La direccion puede analizar sin elegir salon: queda en "Sin salon".
    # El personal docente si necesita tener un salon asignado.
    if not salon and not request.usuario_movil.get("es_director"):
        return _error("Elige el salon que estas analizando.")
    clasificado = convivencia.tipo_archivo(archivo.name, archivo.content_type)
    if clasificado is None:
        return _error("Formato no valido. Usa JPG, PNG o WEBP para imagenes, y MP4, WEBM o MOV para videos.")
    tipo, mime = clasificado
    limite = convivencia.MAX_IMAGEN_BYTES if tipo == "imagen" else convivencia.MAX_VIDEO_BYTES
    if archivo.size > limite:
        return _error(f"El archivo pesa demasiado (maximo {limite // (1024 * 1024)} MB para {tipo}s).")
    try:
        datos = archivo.read()
        if tipo == "imagen":
            datos, mime = convivencia.preparar_imagen(datos)
        respuesta = convivencia.analizar(datos, mime)
    except ValueError as exc:
        respuesta = {"ok": False, "error": str(exc)}
    except Exception as exc:
        print(f"[convivencia-debug] movil analisis fallo: {type(exc).__name__}: {exc}")
        respuesta = {"ok": False, "error": "Ocurrio un error al analizar el archivo."}
    if not respuesta["ok"]:
        return _error(respuesta["error"], 502)
    resultado = respuesta["resultado"]
    resultado["archivo"] = archivo.name
    resultado["tipo_archivo"] = tipo
    resultado["modelo"] = respuesta["modelo"]
    guardado = True
    # Camara en vivo: se manda un fotograma cada pocos segundos. Para no llenar el
    # historial, solo se guarda si la IA ve algo (alerta o posible agresion).
    en_vivo = request.POST.get("en_vivo") == "1"
    hay_novedad = bool(resultado.get("alerta") or resultado.get("posible_agresion"))
    if en_vivo:
        try:
            convivencia.guardar_registro_vivo(
                str(request.usuario_movil["_id"]), archivo.name, respuesta["modelo"], resultado, salon,
            )
        except Exception as exc:
            print(f"[convivencia-debug] movil registro vivo fallo: {type(exc).__name__}: {exc}")
    if not en_vivo or hay_novedad:
        try:
            resultado["id"] = convivencia.guardar_analisis(
                str(request.usuario_movil["_id"]), archivo.name, tipo, respuesta["modelo"], resultado, salon,
            )
        except Exception as exc:
            print(f"[convivencia-debug] movil guardar fallo: {type(exc).__name__}: {exc}")
            guardado = False
    resultado.pop("_id", None)
    return JsonResponse({"ok": True, "guardado": guardado, "resultado": resultado})


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_convivencia_completo(request):
    """Historial completo de la camara en vivo (con y sin alerta).
    ?filtro=todos | alertas | sin_novedad"""
    filtro = request.GET.get("filtro", "todos")
    if filtro not in convivencia.FILTROS_COMPLETO:
        filtro = "todos"
    salon = salon_registro_movil(request)
    if not salon and request.GET.get("salon") in convivencia.salones_con_orden():
        salon = request.GET["salon"]  # la direccion puede ver un salon a la vez
    try:
        registros = convivencia.listar_registro_vivo(filtro, salon=salon)
        total, con_novedad, sin_novedad = convivencia.contar_registro_vivo(salon)
    except Exception as error:
        print(f"[convivencia-debug] movil completo fallo: {type(error).__name__}: {error}")
        registros, total, con_novedad, sin_novedad = [], 0, 0, 0
    return JsonResponse({
        "filtro": filtro,
        "registros": registros,
        "total": total,
        "n_alertas": con_novedad,
        "n_sin_novedad": sin_novedad,
        "dias_sin_novedad": convivencia.DIAS_SIN_NOVEDAD,
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_convivencia_revisar(request, analisis_id):
    """Body: {"revision": "confirmada" | "falsa_alarma"}."""
    datos = _json_cuerpo(request)
    if datos is None:
        return _error("JSON invalido")
    ok = False
    try:
        ok = convivencia.marcar_revision(
            analisis_id, str(datos.get("revision", "")), str(request.usuario_movil["_id"]),
            salon_registro_movil(request),
        )
    except Exception as exc:
        print(f"[convivencia-debug] movil revisar fallo: {type(exc).__name__}: {exc}")
    if ok:
        return JsonResponse({"ok": True})
    return _error("No se pudo guardar la revisión.")


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_convivencia_borrar(request, analisis_id):
    try:
        borrados = convivencia.borrar_analisis(analisis_id, salon_registro_movil(request))
    except Exception as exc:
        print(f"[convivencia-debug] movil borrar fallo: {type(exc).__name__}: {exc}")
        borrados = 0
    if borrados:
        return JsonResponse({"ok": True})
    return _error("No se pudo borrar.", 404)


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_convivencia_limpiar(request):
    try:
        borrados = convivencia.borrar_todos(salon_registro_movil(request))
    except Exception as exc:
        print(f"[convivencia-debug] movil limpiar fallo: {type(exc).__name__}: {exc}")
        borrados = 0
    return JsonResponse({"ok": True, "borrados": borrados})
