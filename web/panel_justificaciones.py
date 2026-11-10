"""Vista del panel web para las justificaciones de falta: el personal
aprueba o rechaza las solicitudes que mandan los padres desde la app, ve
el historial ya resuelto, y tambien puede justificar una falta
directamente el mismo -- para cuando el padre avisa por otro medio
(telefono, en persona) y no hizo la solicitud desde la app."""
from datetime import datetime

from bson import ObjectId
from bson.errors import InvalidId
from django.contrib import messages
from django.shortcuts import redirect, render

from .alumnos import (
    alumnos_aprobados,
    alumnos_de_padre,
    aprobar_justificacion,
    justificar_falta_alumno,
    listar_faltas_justificadas,
    listar_justificaciones_de_padre,
    listar_solicitudes_pendientes,
    rechazar_justificacion,
    solicitar_justificacion_falta,
)
from .auth import requiere_login, usuario_actual, usuario_id_actual, usuario_rol
from .demo import nombres_alumnos_del_salon, salon_registro_web


@requiere_login
def panel_justificaciones(request):
    rol = usuario_rol(request)
    if rol == "familia":
        return _panel_justificaciones_familia(request)
    if rol != "personal":
        messages.error(request, "No tienes acceso a esa sección.")
        return redirect("panel_inicio")

    if request.method == "POST":
        accion = request.POST.get("accion", "crear")
        personal_id = usuario_id_actual(request)

        if accion == "aprobar":
            justificacion_id = request.POST.get("justificacion_id", "").strip()
            try:
                aprobar_justificacion(justificacion_id, personal_id)
                messages.success(request, "Solicitud aprobada.")
            except (InvalidId, TypeError, ValueError):
                messages.error(request, "No se pudo aprobar la solicitud.")
            return redirect("panel_justificaciones")

        if accion == "rechazar":
            justificacion_id = request.POST.get("justificacion_id", "").strip()
            motivo_rechazo = request.POST.get("motivo_rechazo", "")
            try:
                rechazar_justificacion(justificacion_id, personal_id, motivo_rechazo=motivo_rechazo)
                messages.success(request, "Solicitud rechazada.")
            except (InvalidId, TypeError, ValueError):
                messages.error(request, "No se pudo rechazar la solicitud.")
            return redirect("panel_justificaciones")

        alumno_id_str = request.POST.get("alumno_id", "").strip()
        fecha_str = request.POST.get("fecha", "").strip()
        motivo = request.POST.get("motivo", "").strip()
        try:
            alumno_id = ObjectId(alumno_id_str)
            fecha_local = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except (InvalidId, TypeError, ValueError):
            messages.error(request, "Alumno o fecha inválidos.")
            return redirect("panel_justificaciones")

        marcado_por_id = ObjectId(personal_id) if personal_id else None
        justificar_falta_alumno(alumno_id, fecha_local, motivo=motivo, marcado_por_id=marcado_por_id)
        messages.success(request, "Falta justificada correctamente.")
        return redirect("panel_justificaciones")

    alumnos = alumnos_aprobados()
    pendientes = listar_solicitudes_pendientes()
    justificaciones = listar_faltas_justificadas()
    salon = salon_registro_web(request)
    if salon:
        # Modo demostracion: el docente simulado solo ve los de su salon.
        propios = nombres_alumnos_del_salon(salon)
        alumnos = [a for a in alumnos if a.get("salon") == salon]
        pendientes = [p for p in pendientes if p.get("alumno_nombre") in propios]
        justificaciones = [j for j in justificaciones if j.get("alumno_nombre") in propios]
    for a in alumnos:
        a["id"] = str(a["_id"])

    return render(request, "panel/justificaciones.html", {
        "usuario_nombre": usuario_actual(request),
        "alumnos": alumnos,
        "pendientes": pendientes,
        "justificaciones": justificaciones,
        "total_pendientes": len(pendientes),
        "total": len(justificaciones),
    })


def _panel_justificaciones_familia(request):
    """La familia solicita que se justifique una falta de su hijo/a y ve
    el estado de sus solicitudes (antes vivia dentro de "Informacion
    familiar", ahora es su propio modulo)."""
    padre_id = usuario_id_actual(request)

    if request.method == "POST":
        alumno_id_str = request.POST.get("alumno_id", "").strip()
        fecha_str = request.POST.get("fecha", "").strip()
        motivo = request.POST.get("motivo", "").strip()
        hijos_ids = {
            str(h["_id"]) for h in alumnos_de_padre(padre_id)
            if h.get("estado") == "aprobado"
        }
        if alumno_id_str not in hijos_ids:
            messages.error(request, "No puedes solicitar justificación para ese alumno.")
            return redirect("panel_justificaciones")
        try:
            alumno_id = ObjectId(alumno_id_str)
            fecha_local = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except (InvalidId, ValueError, TypeError):
            messages.error(request, "Fecha inválida.")
            return redirect("panel_justificaciones")
        solicitar_justificacion_falta(alumno_id, fecha_local, motivo=motivo, padre_id=padre_id)
        messages.success(request, "Tu solicitud fue enviada. El colegio la revisará pronto.")
        return redirect("panel_justificaciones")

    hijos_aprobados = [h for h in alumnos_de_padre(padre_id) if h.get("estado") == "aprobado"]
    for h in hijos_aprobados:
        h["id"] = str(h["_id"])

    return render(request, "panel/justificaciones_familia.html", {
        "usuario_nombre": usuario_actual(request),
        "hijos_aprobados": hijos_aprobados,
    })


@requiere_login
def panel_historial_justificaciones(request):
    """Submenu de Justificaciones (familia): el historial de sus propias
    solicitudes, separado del formulario para pedir una nueva."""
    if usuario_rol(request) != "familia":
        return redirect("panel_justificaciones")

    padre_id = usuario_id_actual(request)
    mis_justificaciones = listar_justificaciones_de_padre(padre_id)

    return render(request, "panel/historial_justificaciones_familia.html", {
        "usuario_nombre": usuario_actual(request),
        "mis_justificaciones": mis_justificaciones,
    })
