from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from .alumnos import alumnos_de_padre, aprobar_alumno, rechazar_alumno
from .auth import (
    aprobar_registro,
    autenticar,
    cerrar_sesion,
    iniciar_sesion,
    listar_registros_pendientes,
    rechazar_registro,
    requiere_login,
    usuario_actual,
    usuario_rol,
)
from .correo import enviar_correo
from .movil import resumen_dashboard
from .notificaciones import enviar_push_a_usuario
from .solicitudes import (
    ASUNTO_LABELS,
    RESPUESTA_CHOICES,
    RESPUESTA_TEXTOS,
    buscar_usuario_familia_por_correo,
    listar_solicitudes,
    marcar_atendida,
    obtener_solicitud,
)
from .timbre import (
    TIPO_LABELS,
    TIPOS_VALIDOS,
    obtener_eventos_hoy,
    obtener_horarios,
    registrar_evento_manual,
)


def panel_login(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        resultado = autenticar(username, password)
        if resultado == "rechazado":
            messages.error(
                request,
                "Tu registro no fue aprobado por la institución. Si crees que es un error, "
                "comunícate con nosotros desde la sección de Contacto.",
            )
        elif resultado == "pendiente":
            messages.error(
                request,
                "Tu registro todavía está siendo revisado por la institución. "
                "Te avisaremos por correo en cuanto sea aprobado.",
            )
        elif resultado == "correo_no_confirmado":
            messages.error(
                request,
                "Tu registro ya fue aprobado. Revisa la bandeja de entrada (y spam) del "
                "correo con el que te registraste, y haz clic en el link de confirmación "
                "que te enviamos.",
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
def panel_timbre(request):
    return render(request, "panel/timbre.html", {
        "usuario_nombre": usuario_actual(request),
        "horarios": obtener_horarios(),
        "eventos_hoy": obtener_eventos_hoy(),
    })


@requiere_login
def panel_tocar_timbre(request, tipo):
    if request.method == "POST" and usuario_rol(request) == "personal" and tipo in TIPOS_VALIDOS:
        registrar_evento_manual(tipo)
        messages.success(request, f"Timbre de {TIPO_LABELS.get(tipo, tipo)} registrado.")
    else:
        messages.error(request, "No se pudo registrar el toque del timbre.")
    return redirect("panel_timbre")


@requiere_login
def panel_dashboard(request):
    if usuario_rol(request) != "personal":
        return redirect("panel_inicio")
    return render(request, "panel/dashboard.html", {
        "usuario_nombre": usuario_actual(request),
        "datos_iniciales": resumen_dashboard(),
    })


@requiere_login
def panel_dashboard_datos(request):
    if usuario_rol(request) != "personal":
        return JsonResponse({"error": "no autorizado"}, status=403)
    return JsonResponse(resumen_dashboard())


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

    pendientes_registro = listar_registros_pendientes()
    for p in pendientes_registro:
        p["id"] = str(p["_id"])
        if p.get("rol") == "familia":
            p["hijos"] = alumnos_de_padre(p["_id"])

    contexto = {
        "usuario_nombre": usuario_actual(request),
        "solicitudes": solicitudes,
        "pendientes": sum(1 for s in solicitudes if not s.get("atendida")),
        "total": len(solicitudes),
        "pendientes_registro": pendientes_registro,
        "eventos_hoy": obtener_eventos_hoy(),
        "respuesta_choices": RESPUESTA_CHOICES,
        "motivo_rechazo_choices": MOTIVO_RECHAZO_CHOICES,
    }
    return render(request, "panel/inicio.html", contexto)


@requiere_login
def panel_marcar_atendida(request, solicitud_id):
    if request.method == "POST":
        respuesta_clave = request.POST.get("respuesta_clave", "").strip()
        respuesta = RESPUESTA_TEXTOS.get(respuesta_clave, "")
        fecha_visita = request.POST.get("fecha_visita", "").strip()
        solicitud = obtener_solicitud(solicitud_id)

        marcar_atendida(solicitud_id, atendida=True, respuesta=respuesta, fecha_visita=fecha_visita)

        if solicitud and solicitud.get("email"):
            cuerpo = respuesta or "Tu solicitud fue atendida por la institucion."
            if fecha_visita:
                cuerpo += "\n\nFecha propuesta: " + fecha_visita

            usuario_familia = buscar_usuario_familia_por_correo(solicitud["email"])
            if usuario_familia:
                enviar_push_a_usuario(
                    usuario_familia["_id"],
                    "Respuesta a tu solicitud",
                    cuerpo,
                )

            enviar_correo(
                solicitud["email"],
                "Respuesta a tu solicitud - IEI Cuna Jardin Carlos Showing Ferrari",
                cuerpo,
            )
        messages.success(request, "Solicitud marcada como atendida. Se notifico a la persona.")
    return redirect("panel_inicio")


def _hijos_pendientes_texto(usuario):
    """Si esta cuenta es de una familia, devuelve (nombres, documentos) de
    sus hijos que todavía están en estado "pendiente" — para aprobarlos o
    rechazarlos junto con la cuenta, en un solo paso."""
    if usuario.get("rol") != "familia":
        return [], []
    hijos = alumnos_de_padre(usuario["_id"])
    pendientes = [h for h in hijos if h.get("estado") == "pendiente"]
    nombres = [f"{h.get('nombre', '')} {h.get('apellidos', '')}".strip() for h in pendientes]
    return nombres, pendientes


@requiere_login
def panel_aprobar_registro(request, usuario_id):
    if request.method == "POST":
        usuario = aprobar_registro(usuario_id)
        if usuario:
            nombres_hijos, hijos_pendientes = _hijos_pendientes_texto(usuario)
            for hijo in hijos_pendientes:
                aprobar_alumno(hijo["_id"])

            if usuario.get("email"):
                link = request.build_absolute_uri(
                    reverse("confirmar_correo", args=[usuario["token_confirmacion"]])
                )
                print("LINK DE CONFIRMACION DE CORREO:", link)
                cuerpo = (
                    "Hola " + usuario.get("nombre", "") + ",\n\nTu registro fue aprobado por "
                    "la institución."
                )
                if nombres_hijos:
                    cuerpo += " La matrícula de " + ", ".join(nombres_hijos) + " también quedó confirmada."
                cuerpo += (
                    "\n\nPara activar tu cuenta, confirma tu correo electrónico entrando a "
                    "este link:\n\n" + link + "\n\nDespués de confirmarlo ya podrás iniciar "
                    "sesión con tu usuario y contraseña" +
                    (" y ver los registros de entrada/salida de tu hijo/a." if nombres_hijos else ".")
                )
                enviar_correo(
                    usuario["email"],
                    "Tu registro fue aprobado - confirma tu correo",
                    cuerpo,
                )
        messages.success(
            request,
            "Registro aprobado (junto con su hijo/a, si aplica). Se le envió el correo de confirmación.",
        )
    return redirect("panel_inicio")


MOTIVO_RECHAZO_CHOICES = [
    ("cupos_llenos", "No hay cupos disponibles para esta edad por el momento"),
    ("documentacion", "La documentacion enviada esta incompleta o no es valida"),
    ("edad", "La edad del nino/a no corresponde a los programas que ofrecemos"),
    ("otro", "Tu registro no pudo ser aprobado con los datos enviados"),
]
MOTIVO_RECHAZO_TEXTOS = dict(MOTIVO_RECHAZO_CHOICES)


@requiere_login
def panel_rechazar_registro(request, usuario_id):
    if request.method == "POST":
        motivo_clave = request.POST.get("motivo_clave", "").strip()
        motivo_texto = MOTIVO_RECHAZO_TEXTOS.get(motivo_clave, MOTIVO_RECHAZO_TEXTOS["otro"])
        usuario = rechazar_registro(usuario_id)
        if usuario:
            nombres_hijos, hijos_pendientes = _hijos_pendientes_texto(usuario)
            for hijo in hijos_pendientes:
                rechazar_alumno(hijo["_id"])

            if usuario.get("email"):
                cuerpo = (
                    "Hola " + usuario.get("nombre", "") + ",\n\nLamentamos informarte que tu "
                    "registro en el sistema no pudo ser aprobado: " + motivo_texto
                )
                if nombres_hijos:
                    cuerpo += " (incluyendo el de " + ", ".join(nombres_hijos) + ")"
                cuerpo += (
                    ".\n\nPor favor acércate a la institución (o escríbenos desde la sección "
                    "de Contacto de nuestra página web) para resolverlo."
                )
                enviar_correo(
                    usuario["email"],
                    "Sobre tu registro - IEI Cuna Jardín Carlos Showing Ferrari",
                    cuerpo,
                )
        messages.success(request, "Registro rechazado (junto con su hijo/a, si aplica) y se notificó por correo.")
    return redirect("panel_inicio")