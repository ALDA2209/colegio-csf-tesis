"""
Panel: seccion "Trabajos".

- Personal (direccion o docente): autoriza a los alumnos que no pueden asistir,
  recibe y revisa lo que suben las familias.
- Familia: solo puede subir trabajos y evidencias de un hijo mientras el colegio
  lo tenga autorizado.

La misma direccion (/panel/trabajos/) muestra una pantalla u otra segun el rol.
"""
from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import content_disposition_header

from . import trabajos
from .alumnos import alumnos_aprobados, alumnos_de_padre
from .auth import requiere_login, usuario_actual, usuario_id_actual, usuario_rol


def _volver_personal(ver):
    destino = reverse("panel_trabajos")
    return redirect(destino + ("?ver=revisados" if ver == "revisados" else ""))


def _con_enlaces(entregas):
    for e in entregas:
        for a in e["archivos"]:
            a["url"] = reverse("panel_trabajos_archivo", args=[e["id"], a["indice"]])
    return entregas


def _alumno_id_texto(h):
    return str(h["_id"])


# ----------------------------------------------------------------- personal
def _vista_personal(request):
    ver = "revisados" if (request.POST.get("ver") or request.GET.get("ver")) == "revisados" else "pendientes"
    personal_id = usuario_id_actual(request)
    personal_nombre = usuario_actual(request) or ""

    if request.method == "POST":
        accion = request.POST.get("accion", "")
        try:
            if accion == "autorizar":
                trabajos.autorizar(
                    request.POST.get("alumno_id", ""),
                    personal_id,
                    personal_nombre,
                    motivo=request.POST.get("motivo", ""),
                    indicaciones=request.POST.get("indicaciones", ""),
                    hasta=request.POST.get("hasta", ""),
                )
                messages.success(request, "Entrega autorizada. La familia ya puede subir tareas y evidencias.")
            elif accion == "revocar":
                if trabajos.revocar(request.POST.get("autorizacion_id", "")):
                    messages.success(request, "Autorización retirada. La familia ya no puede subir más tareas ni evidencias.")
                else:
                    messages.error(request, "Esa autorización ya no estaba vigente.")
            elif accion == "revisar":
                if trabajos.marcar_revisado(
                    request.POST.get("entrega_id", ""), personal_id, personal_nombre,
                    comentario=request.POST.get("comentario", ""),
                ):
                    messages.success(request, "Entrega marcada como revisada.")
                else:
                    messages.error(request, "No se encontró esa entrega.")
            elif accion == "borrar":
                if trabajos.borrar_entrega(request.POST.get("entrega_id", "")):
                    messages.success(request, "Entrega borrada.")
                else:
                    messages.error(request, "No se pudo borrar (ya no existía).")
        except trabajos.TrabajoError as error:
            messages.error(request, str(error))
        except Exception as error:
            print(f"[trabajos-debug] personal {accion} fallo: {type(error).__name__}: {error}")
            messages.error(request, "Ocurrió un problema. Intenta de nuevo.")
        return _volver_personal(ver)

    try:
        alumnos = [{"id": _alumno_id_texto(a), "nombre": f"{a.get('nombre', '')} {a.get('apellidos', '')}".strip()}
                   for a in alumnos_aprobados()]
        alumnos.sort(key=lambda a: a["nombre"].lower())
        autorizaciones = trabajos.listar_autorizaciones_vigentes()
        n_pendientes, n_revisadas = trabajos.contar_entregas(sin_actividad=True)
        entregas = _con_enlaces(trabajos.listar_entregas(
            estado="revisado" if ver == "revisados" else "pendiente", sin_actividad=True,
        ))
        error = None
    except Exception as exc:
        print(f"[trabajos-debug] personal listar fallo: {type(exc).__name__}: {exc}")
        alumnos, autorizaciones, entregas, n_pendientes, n_revisadas = [], [], [], 0, 0
        error = "No se pudieron cargar las tareas. Intenta recargar la página."
    return render(request, "panel/trabajos_personal.html", {
        "usuario_nombre": personal_nombre,
        "alumnos": alumnos,
        "autorizaciones": autorizaciones,
        "entregas": entregas,
        "ver": ver,
        "n_pendientes": n_pendientes,
        "n_revisadas": n_revisadas,
        "n_autorizaciones": len(autorizaciones),
        "error": error,
    })


# ------------------------------------------------------------------ familia
def _vista_familia(request):
    padre_id = usuario_id_actual(request)
    padre_nombre = usuario_actual(request) or ""
    hijos = [h for h in alumnos_de_padre(padre_id) if h.get("estado") == "aprobado"]

    if request.method == "POST":
        accion = request.POST.get("accion", "")
        try:
            if accion == "entregar":
                alumno = next((h for h in hijos if _alumno_id_texto(h) == request.POST.get("alumno_id", "")), None)
                if not alumno:
                    raise trabajos.TrabajoError("No puedes enviar trabajos de ese alumno.")
                archivos = []
                for f in request.FILES.getlist("archivos"):
                    if f.size > trabajos.MAX_VIDEO_BYTES:
                        raise trabajos.TrabajoError(f"'{f.name}' es demasiado pesado.")
                    archivos.append((f.name, f.read()))
                trabajos.guardar_entrega(
                    alumno, padre_id, padre_nombre,
                    request.POST.get("tipo", ""), request.POST.get("titulo", ""),
                    request.POST.get("descripcion", ""), archivos,
                )
                messages.success(request, "Listo, el colegio recibió tu envío.")
        except trabajos.TrabajoError as error:
            messages.error(request, str(error))
        except Exception as error:
            print(f"[trabajos-debug] familia {accion} fallo: {type(error).__name__}: {error}")
            messages.error(request, "Ocurrió un problema al enviar. Intenta de nuevo.")
        return redirect("panel_trabajos")

    try:
        autorizaciones = trabajos.autorizaciones_de_alumnos([h["_id"] for h in hijos])
        error = None
    except Exception as exc:
        print(f"[trabajos-debug] familia listar fallo: {type(exc).__name__}: {exc}")
        autorizaciones = {}
        error = "No se pudieron cargar las tareas. Intenta recargar la página."
    bloques = []
    for h in hijos:
        alumno_id = _alumno_id_texto(h)
        nombre = f"{h.get('nombre', '')} {h.get('apellidos', '')}".strip()
        bloques.append({
            "id": alumno_id,
            "nombre": nombre,
            "inicial": (nombre[:1] or "?").upper(),
            "autorizacion": autorizaciones.get(alumno_id),
        })
    return render(request, "panel/trabajos_familia.html", {
        "usuario_nombre": padre_nombre,
        "bloques": bloques,
        "max_archivos": trabajos.MAX_ARCHIVOS,
        "max_video_mb": trabajos.MAX_VIDEO_BYTES // (1024 * 1024),
        "max_pdf_mb": trabajos.MAX_PDF_BYTES // (1024 * 1024),
        "error": error,
    })


def _historial_vista_familia(request):
    """Submenu de Tareas (familia): el historial de sus propios envios
    (y borrarlos), separado del formulario para enviar uno nuevo."""
    padre_id = usuario_id_actual(request)

    if request.method == "POST" and request.POST.get("accion") == "borrar":
        if trabajos.borrar_entrega(request.POST.get("entrega_id", ""), padre_id=padre_id):
            messages.success(request, "Envío borrado.")
        else:
            messages.error(request, "No se puede borrar: ya fue revisado o no es tuyo.")
        return redirect("panel_historial_trabajos")

    try:
        entregas = _con_enlaces(trabajos.listar_entregas(padre_id=padre_id))
        error = None
    except Exception as exc:
        print(f"[trabajos-debug] familia historial fallo: {type(exc).__name__}: {exc}")
        entregas = []
        error = "No se pudieron cargar los envíos. Intenta recargar la página."

    return render(request, "panel/historial_trabajos_familia.html", {
        "usuario_nombre": usuario_actual(request),
        "entregas": entregas,
        "error": error,
    })


@requiere_login
def panel_trabajos(request):
    if usuario_rol(request) == "familia":
        return _vista_familia(request)
    return _vista_personal(request)


@requiere_login
def panel_historial_trabajos(request):
    if usuario_rol(request) != "familia":
        return redirect("panel_trabajos")
    return _historial_vista_familia(request)


@requiere_login
def panel_trabajos_archivo(request, entrega_id, indice):
    """Entrega un archivo guardado. Personal: cualquiera. Familia: solo los de sus hijos."""
    entrega = trabajos.obtener_entrega(entrega_id)
    if not entrega:
        raise Http404()
    if usuario_rol(request) == "familia" and str(entrega.get("padre_id")) != str(usuario_id_actual(request)):
        raise Http404()
    leido = trabajos.leer_archivo(entrega, indice)
    if not leido:
        raise Http404()
    datos, nombre, mime = leido
    descargar = request.GET.get("descargar") == "1" or mime == "application/pdf"  # PDF siempre como descarga
    respuesta = HttpResponse(datos, content_type=mime)
    respuesta["Content-Disposition"] = content_disposition_header(descargar, nombre)
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Cache-Control"] = "private, max-age=300"
    return respuesta
