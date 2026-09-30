"""Vista del panel web para las faltas justificadas: el personal ve el
historial de faltas ya justificadas y puede justificar una nueva
directamente (sin pedir certificado, solo un motivo en texto) -- mismo
proposito que la opcion "justificar" que ya existe en la app movil, pero
para usarla desde una computadora."""
from datetime import datetime

from bson import ObjectId
from bson.errors import InvalidId
from django.contrib import messages
from django.shortcuts import redirect, render

from .alumnos import alumnos_aprobados, justificar_falta_alumno, listar_faltas_justificadas
from .auth import requiere_login, usuario_actual, usuario_id_actual, usuario_rol


@requiere_login
def panel_justificaciones(request):
    if usuario_rol(request) != "personal":
        messages.error(request, "No tienes acceso a esa sección.")
        return redirect("panel_inicio")

    if request.method == "POST":
        alumno_id_str = request.POST.get("alumno_id", "").strip()
        fecha_str = request.POST.get("fecha", "").strip()
        motivo = request.POST.get("motivo", "").strip()
        try:
            alumno_id = ObjectId(alumno_id_str)
            fecha_local = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except (InvalidId, TypeError, ValueError):
            messages.error(request, "Alumno o fecha inválidos.")
            return redirect("panel_justificaciones")

        marcado_por_str = usuario_id_actual(request)
        marcado_por_id = ObjectId(marcado_por_str) if marcado_por_str else None
        justificar_falta_alumno(alumno_id, fecha_local, motivo=motivo, marcado_por_id=marcado_por_id)
        messages.success(request, "Falta justificada correctamente.")
        return redirect("panel_justificaciones")

    alumnos = alumnos_aprobados()
    for a in alumnos:
        a["id"] = str(a["_id"])
    justificaciones = listar_faltas_justificadas()

    return render(request, "panel/justificaciones.html", {
        "usuario_nombre": usuario_actual(request),
        "alumnos": alumnos,
        "justificaciones": justificaciones,
        "total": len(justificaciones),
    })
