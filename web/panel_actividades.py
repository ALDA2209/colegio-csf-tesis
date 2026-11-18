"""
Panel: Tareas > Actividades para casa.

- Personal: la docente publica una actividad para su salon (con ayuda opcional de
  la IA), ve cuantas familias enviaron y quienes faltan, y revisa las respuestas.
  La direccion ve y publica para cualquier salon; un docente con salon asignado
  (o en modo "Ver como") solo el suyo.
- Familia: ve las actividades del salon de cada hijo y responde con fotos, videos o PDF.

La misma direccion (/panel/actividades/) muestra una pantalla u otra segun el rol.
La entrega por inasistencia sigue en /panel/trabajos/ (web/panel_trabajos.py).
"""
import json

from django.contrib import messages
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_POST

from . import actividades, actividades_ia, trabajos
from .alumnos import alumnos_de_padre
from .auth import requiere_login, usuario_actual, usuario_id_actual, usuario_rol
from .demo import SALONES, salon_registro_web

MAX_ADJUNTO_BYTES = max(trabajos.MAX_IMAGEN_BYTES, trabajos.MAX_PDF_BYTES)


def _volver(ancla=""):
    return redirect(reverse("panel_actividades") + (f"#act-{ancla}" if ancla else ""))


def _con_enlaces(entregas):
    for e in entregas:
        for a in e["archivos"]:
            a["url"] = reverse("panel_trabajos_archivo", args=[e["id"], a["indice"]])
    return entregas


# ----------------------------------------------------------------- personal
def _vista_personal(request):
    alcance = salon_registro_web(request)
    personal_id = usuario_id_actual(request)
    personal_nombre = usuario_actual(request) or ""

    if request.method == "POST":
        accion = request.POST.get("accion", "")
        ancla = request.POST.get("actividad_id", "")
        try:
            if accion == "publicar":
                adjunto = None
                archivo = request.FILES.get("adjunto")
                if archivo:
                    if archivo.size > MAX_ADJUNTO_BYTES:
                        raise trabajos.TrabajoError(f"'{archivo.name}' es demasiado pesado.")
                    adjunto = (archivo.name, archivo.read())
                salon = alcance or request.POST.get("salon", "")
                doc = actividades.crear(
                    salon,
                    request.POST.get("titulo", ""),
                    request.POST.get("indicaciones", ""),
                    personal_id,
                    personal_nombre,
                    materiales=request.POST.get("materiales", ""),
                    que_enviar=request.POST.get("que_enviar", ""),
                    duracion_min=request.POST.get("duracion_min", ""),
                    area=request.POST.get("area", ""),
                    competencia=request.POST.get("competencia", ""),
                    tema=request.POST.get("tema", ""),
                    hasta=request.POST.get("hasta", ""),
                    adjunto=adjunto,
                    origen_ia=request.POST.get("origen_ia") == "1",
                    modelo_ia=request.POST.get("modelo_ia", ""),
                )
                ancla = str(doc["_id"])
                messages.success(request, f"Actividad publicada. Las familias de {salon} ya pueden verla y recibirán un aviso.")
            elif accion == "cerrar":
                if actividades.cerrar(ancla, alcance):
                    messages.success(request, "Actividad cerrada. Las familias ya no pueden enviar más respuestas.")
                else:
                    messages.error(request, "No se pudo cerrar la actividad.")
            elif accion == "borrar":
                if actividades.borrar(ancla, alcance):
                    ancla = ""
                    messages.success(request, "Actividad borrada junto con sus respuestas.")
                else:
                    messages.error(request, "No se pudo borrar la actividad.")
            elif accion == "recordar":
                n = actividades.recordar(ancla, alcance)
                messages.success(request, f"Recordatorio enviado a {n} familia{'s' if n != 1 else ''}.")
            elif accion == "revisar":
                if actividades.revisar(
                    request.POST.get("entrega_id", ""), personal_id, personal_nombre,
                    comentario=request.POST.get("comentario", ""), salon_alcance=alcance,
                ):
                    messages.success(request, "Respuesta marcada como revisada.")
                else:
                    messages.error(request, "No se encontró esa respuesta.")
            elif accion == "borrar_respuesta":
                if actividades.borrar_respuesta(request.POST.get("entrega_id", ""), alcance):
                    messages.success(request, "Respuesta borrada.")
                else:
                    messages.error(request, "No se pudo borrar (ya no existía).")
        except trabajos.TrabajoError as error:
            messages.error(request, str(error))
        except Exception as error:
            print(f"[actividades-debug] personal {accion} fallo: {type(error).__name__}: {error}")
            messages.error(request, "Ocurrió un problema. Intenta de nuevo.")
        return _volver(ancla)

    try:
        lista = actividades.listar_del_personal(alcance)
        for a in lista:
            _con_enlaces(a["entregas"])
        n_abiertas, n_por_revisar, n_enviaron = actividades.totales_del_personal(lista)
        error = None
    except Exception as exc:
        print(f"[actividades-debug] personal listar fallo: {type(exc).__name__}: {exc}")
        lista, n_abiertas, n_por_revisar, n_enviaron = [], 0, 0, 0
        error = "No se pudieron cargar las actividades. Intenta recargar la página."
    return render(request, "panel/actividades_personal.html", {
        "usuario_nombre": personal_nombre,
        "pestana": "actividades",
        "salones": [alcance] if alcance else list(SALONES),
        "salon_fijo": alcance or "",
        "curriculo": actividades_ia.CURRICULO,
        "actividades": lista,
        "n_abiertas": n_abiertas,
        "n_por_revisar": n_por_revisar,
        "n_enviaron": n_enviaron,
        "max_adjunto_mb": MAX_ADJUNTO_BYTES // (1024 * 1024),
        "error": error,
    })


@require_POST
@requiere_login
def panel_actividades_sugerir(request):
    """JSON: propuesta de la IA para el formulario. Solo personal. No guarda nada."""
    if usuario_rol(request) != "personal":
        return JsonResponse({"ok": False, "error": "Esta ayuda es solo para el personal."}, status=403)
    alcance = salon_registro_web(request)
    respuesta = actividades_ia.sugerir_actividad(
        alcance or request.POST.get("salon", ""),
        request.POST.get("area", ""),
        request.POST.get("competencia", ""),
        request.POST.get("tema", ""),
    )
    return JsonResponse(respuesta)


@require_POST
@requiere_login
def panel_actividades_temas(request):
    """JSON: ideas de tema de la IA segun la competencia. Solo personal. No guarda nada.
    `evitar` (opcional) es una lista JSON con los temas que ya se mostraron."""
    if usuario_rol(request) != "personal":
        return JsonResponse({"ok": False, "error": "Esta ayuda es solo para el personal."}, status=403)
    try:
        evitar = json.loads(request.POST.get("evitar") or "[]")
    except ValueError:
        evitar = []
    alcance = salon_registro_web(request)
    return JsonResponse(actividades_ia.sugerir_temas(
        alcance or request.POST.get("salon", ""),
        request.POST.get("area", ""),
        request.POST.get("competencia", ""),
        evitar,
    ))


# ------------------------------------------------------------------ familia
def _vista_familia(request):
    padre_id = usuario_id_actual(request)
    padre_nombre = usuario_actual(request) or ""
    hijos = [h for h in alumnos_de_padre(padre_id) if h.get("estado") == "aprobado"]

    if request.method == "POST":
        try:
            if request.POST.get("accion") == "responder":
                alumno = next((h for h in hijos if str(h["_id"]) == request.POST.get("alumno_id", "")), None)
                if not alumno:
                    raise trabajos.TrabajoError("No puedes enviar respuestas de ese alumno.")
                archivos = []
                for f in request.FILES.getlist("archivos"):
                    if f.size > trabajos.MAX_VIDEO_BYTES:
                        raise trabajos.TrabajoError(f"'{f.name}' es demasiado pesado.")
                    archivos.append((f.name, f.read()))
                actividades.guardar_respuesta(
                    alumno, padre_id, padre_nombre,
                    request.POST.get("actividad_id", ""), request.POST.get("descripcion", ""), archivos,
                )
                messages.success(request, "Listo, la docente recibió tu respuesta.")
        except trabajos.TrabajoError as error:
            messages.error(request, str(error))
        except Exception as error:
            print(f"[actividades-debug] familia responder fallo: {type(error).__name__}: {error}")
            messages.error(request, "Ocurrió un problema al enviar. Intenta de nuevo.")
        return _volver(request.POST.get("actividad_id", ""))

    try:
        bloques = actividades.para_familia(padre_id, hijos)
        for b in bloques:
            for a in b["actividades"]:
                _con_enlaces(a["entregas"])
                if a["adjunto"]:
                    a["adjunto"]["url"] = reverse("panel_actividades_adjunto", args=[a["id"]])
        error = None
    except Exception as exc:
        print(f"[actividades-debug] familia listar fallo: {type(exc).__name__}: {exc}")
        bloques = []
        error = "No se pudieron cargar las actividades. Intenta recargar la página."
    return render(request, "panel/actividades_familia.html", {
        "usuario_nombre": padre_nombre,
        "pestana": "actividades",
        "bloques": bloques,
        "max_archivos": trabajos.MAX_ARCHIVOS,
        "max_video_mb": trabajos.MAX_VIDEO_BYTES // (1024 * 1024),
        "max_pdf_mb": trabajos.MAX_PDF_BYTES // (1024 * 1024),
        "error": error,
    })


@requiere_login
def panel_actividades(request):
    if usuario_rol(request) == "familia":
        return _vista_familia(request)
    return _vista_personal(request)


@requiere_login
def panel_actividades_adjunto(request, actividad_id):
    """Entrega el adjunto de una actividad. Personal: el de su alcance. Familia: solo si su hijo es de ese salon."""
    doc = actividades.obtener(actividad_id)
    if not doc or not doc.get("adjunto"):
        raise Http404()
    if usuario_rol(request) == "familia":
        salones = {h.get("salon") for h in alumnos_de_padre(usuario_id_actual(request)) if h.get("estado") == "aprobado"}
        if doc["salon"] not in salones:
            raise Http404()
    else:
        alcance = salon_registro_web(request)
        if alcance and doc["salon"] != alcance:
            raise Http404()
    leido = actividades.leer_adjunto(doc)
    if not leido:
        raise Http404()
    datos, nombre, mime = leido
    respuesta = HttpResponse(datos, content_type=mime)
    respuesta["Content-Disposition"] = content_disposition_header(mime == "application/pdf", nombre)
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Cache-Control"] = "private, max-age=300"
    return respuesta
