"""
Vistas del panel relacionadas a alumnos: que un padre agregue a su hijo/a
adicional, que el personal apruebe/rechace esos registros, corrija o
elimine los datos de un alumno matriculado, y corrija o elimine un
registro de entrada/salida marcado por error desde el celular.
"""
from datetime import datetime

from bson import ObjectId
from bson.errors import InvalidId
from django.contrib import messages
from django.shortcuts import redirect, render
from .alumnos import (
    alumnos_aprobados,
    alumnos_de_padre,
    alumnos_pendientes,
    aprobar_alumno,
    crear_alumno,
    editar_alumno,
    editar_evento_alumno,
    eliminar_alumno,
    eliminar_evento_alumno,
    eventos_hoy_de_alumno,
    rechazar_alumno,
)
from .auth import requiere_login, usuario_actual, usuario_es_director, usuario_id_actual, usuario_rol
from .correo import enviar_correo
from .demo import salon_registro_web, SALONES, salon_por_edad
from .mongo import get_collection
def _correo_del_padre(padre_id):
    """Devuelve (nombre, email) del padre dueño de ese alumno, o (None, None)
    si no se encuentra o no tiene correo registrado."""
    padre = get_collection("usuarios").find_one({"_id": padre_id})
    if not padre or not padre.get("email"):
        return None, None
    return padre.get("nombre", ""), padre["email"]
@requiere_login
def panel_alumnos(request):
    if usuario_rol(request) != "personal":
        messages.error(request, "No tienes acceso a esa sección.")
        return redirect("panel_inicio")
    pendientes = alumnos_pendientes()
    aprobados = alumnos_aprobados()
    salon = salon_registro_web(request)
    if salon:
        # Modo demostracion: el docente simulado solo ve los alumnos de su salon.
        pendientes = [a for a in pendientes if a.get("salon") == salon]
        aprobados = [a for a in aprobados if a.get("salon") == salon]
    if not usuario_es_director(request):
        # Los pendientes de aprobacion son solo de la direccion; el docente ve a los inscritos.
        pendientes = []
    for a in pendientes:
        a["id"] = str(a["_id"])
    for a in aprobados:
        a["id"] = str(a["_id"])
        a["salon_sugerido"] = salon_por_edad(a.get("edad")) or ""
        a["eventos_hoy"] = eventos_hoy_de_alumno(a["_id"])
    return render(request, "panel/alumnos.html", {
        "usuario_nombre": usuario_actual(request),
        "pendientes": pendientes,
        "aprobados": aprobados,
        "salones": SALONES,
    })
@requiere_login
def panel_aprobar_alumno(request, alumno_id):
    if request.method == "POST" and not usuario_es_director(request):
        messages.error(request, "Solo la direccion puede aprobar o rechazar inscripciones.")
        return redirect("panel_alumnos")
    if request.method == "POST" and usuario_rol(request) == "personal":
        alumno = aprobar_alumno(alumno_id)
        if alumno:
            nombre_padre, email_padre = _correo_del_padre(alumno["padre_id"])
            if email_padre:
                enviar_correo(
                    email_padre,
                    "Inscripción aprobada - IEI Cuna Jardín Carlos Showing Ferrari",
                    "Hola " + (nombre_padre or "") + ",\n\nLa inscripción de tu hijo/a " +
                    alumno.get("nombre", "") + " " + alumno.get("apellidos", "") +
                    " ha sido aprobada.\n\nYa puedes ver sus registros de "
                    "entrada y salida desde el panel (\"Mis hijos\") y desde la aplicación "
                    "móvil.",
                )
        messages.success(request, "Alumno aprobado y se notificó al padre/madre por correo.")
    return redirect("panel_alumnos")
@requiere_login
def panel_rechazar_alumno(request, alumno_id):
    if request.method == "POST" and not usuario_es_director(request):
        messages.error(request, "Solo la direccion puede aprobar o rechazar inscripciones.")
        return redirect("panel_alumnos")
    if request.method == "POST" and usuario_rol(request) == "personal":
        alumno = rechazar_alumno(alumno_id)
        if alumno:
            nombre_padre, email_padre = _correo_del_padre(alumno["padre_id"])
            if email_padre:
                enviar_correo(
                    email_padre,
                    "Sobre el registro de tu hijo/a - IEI Cuna Jardín Carlos Showing Ferrari",
                    "Hola " + (nombre_padre or "") + ",\n\nNo pudimos confirmar el registro de " +
                    alumno.get("nombre", "") + " " + alumno.get("apellidos", "") + " con los "
                    "datos que nos enviaste.\n\nPor favor acércate a la institución (o "
                    "escríbenos desde la sección de Contacto de nuestra página web) para "
                    "resolverlo.",
                )
        messages.success(request, "Registro rechazado y se notificó al padre/madre por correo.")
    return redirect("panel_alumnos")
@requiere_login
def panel_editar_alumno(request, alumno_id):
    if request.method == "POST" and usuario_rol(request) == "personal":
        nombre = request.POST.get("nombre", "").strip()
        apellidos = request.POST.get("apellidos", "").strip()
        edad = request.POST.get("edad", "").strip()
        salon = None
        if usuario_es_director(request) and "salon" in request.POST:
            elegido = request.POST.get("salon", "").strip()
            if elegido == "" or elegido in SALONES:
                salon = elegido
        if nombre and apellidos:
            editar_alumno(alumno_id, nombre, apellidos, edad, salon)
            messages.success(request, "Datos del alumno actualizados.")
        else:
            messages.error(request, "Completa nombre y apellidos.")
    return redirect("panel_alumnos")
@requiere_login
def panel_eliminar_alumno(request, alumno_id):
    if request.method == "POST" and usuario_rol(request) == "personal":
        if eliminar_alumno(alumno_id):
            messages.success(
                request,
                "Alumno eliminado del sistema, junto con sus registros de asistencia.",
            )
        else:
            messages.error(request, "No se encontró ese alumno.")
    return redirect("panel_alumnos")
@requiere_login
def panel_editar_evento_alumno(request, evento_id):
    if request.method == "POST" and usuario_rol(request) == "personal":
        tipo = request.POST.get("tipo")
        hora = request.POST.get("hora")
        try:
            evento = editar_evento_alumno(evento_id, tipo, hora)
            if evento:
                messages.success(request, "Registro corregido correctamente.")
            else:
                messages.error(request, "No se encontró ese registro.")
        except ValueError:
            messages.error(request, "Datos inválidos: revisa el tipo y la hora (formato HH:MM).")
    return redirect("panel_alumnos")
@requiere_login
def panel_eliminar_evento_alumno(request, evento_id):
    if request.method == "POST" and usuario_rol(request) == "personal":
        if eliminar_evento_alumno(evento_id):
            messages.success(request, "Registro eliminado.")
        else:
            messages.error(request, "No se encontró ese registro.")
    return redirect("panel_alumnos")