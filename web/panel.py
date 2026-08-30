from django.contrib import messages
from django.shortcuts import redirect, render

from .auth import (
    aprobar_personal,
    autenticar,
    cerrar_sesion,
    iniciar_sesion,
    listar_pendientes_personal,
    requiere_login,
    usuario_actual,
    usuario_rol,
)
from .correo import enviar_correo
from .solicitudes import ASUNTO_LABELS, listar_solicitudes, marcar_atendida
from .timbre import obtener_eventos_hoy, obtener_horarios


def panel_login(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        resultado = autenticar(username, password)
        if resultado == "correo_no_confirmado":
            messages.error(
                request,
                "Todavía no confirmaste tu correo electrónico. Revisa la bandeja de entrada "
                "(y spam) del correo con el que te registraste y haz clic en el link que te "
                "enviamos.",
            )
        elif resultado == "pendiente":
            messages.error(
                request,
                "Tu inscripción como personal todavía está siendo procesada. "
                "Te avisaremos por correo cuando sea aprobada (dentro de las próximas 24 horas).",
            )
        elif resultado:
            iniciar_sesion(request, resultado)
            siguiente = request.GET.get("siguiente") or request.POST.get("siguiente") or "/panel/"
            return redirect(siguiente)
        else:
            messages.error(request, "Usuario o contraseña incorrectos.")
    return render(request, "panel/login.html")


def panel_logout(request):
    cerrar_sesion(request)
    return redirect("panel_login")


@requiere_login
def panel_inicio(request):
    if usuario_rol(request) == "familia":
        return render(request, "panel/inicio_familia.html", {
            "usuario_nombre": usuario_actual(request),
            "horarios": obtener_horarios(),
            "eventos_hoy": obtener_eventos_hoy(),
        })

    solicitudes = listar_solicitudes()
    for s in solicitudes:
        s["asunto_label"] = ASUNTO_LABELS.get(s.get("asunto"), s.get("asunto"))
        s["id"] = str(s["_id"])

    pendientes_personal = listar_pendientes_personal()
    for p in pendientes_personal:
        p["id"] = str(p["_id"])

    contexto = {
        "usuario_nombre": usuario_actual(request),
        "solicitudes": solicitudes,
        "pendientes": sum(1 for s in solicitudes if not s.get("atendida")),
        "total": len(solicitudes),
        "pendientes_personal": pendientes_personal,
        "eventos_hoy": obtener_eventos_hoy(),
    }
    return render(request, "panel/inicio.html", contexto)


@requiere_login
def panel_marcar_atendida(request, solicitud_id):
    if request.method == "POST":
        marcar_atendida(solicitud_id, atendida=True)
    return redirect("panel_inicio")


@requiere_login
def panel_aprobar_personal(request, usuario_id):
    if request.method == "POST":
        usuario = aprobar_personal(usuario_id)
        if usuario and usuario.get("email"):
            enviar_correo(
                usuario["email"],
                "Tu registro fue aprobado",
                "Hola " + usuario.get("nombre", "") + ",\n\nTu registro como personal de la "
                "institución fue aprobado. Ya puedes iniciar sesión en el panel con tu usuario "
                "y contraseña.",
            )
        messages.success(request, "Registro aprobado correctamente.")
    return redirect("panel_inicio")
