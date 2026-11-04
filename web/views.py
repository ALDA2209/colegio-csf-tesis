from django.contrib import messages
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.urls import reverse
import requests
import os

from .alumnos import crear_alumno
from .auth import confirmar_correo, registrar_usuario_publico
from .captcha import captcha_activo, obtener_site_key, verificar_recaptcha
from .correo import CORREO_ADMIN, enviar_correo
from .solicitudes import ASUNTO_LABELS, crear_solicitud

def inicio(request):
    return render(request, 'web/index.html')

def nosotros(request):
    return render(request, 'web/nosotros.html')

def programas(request):
    return render(request, 'web/programas.html')

def cuna(request):
    return render(request, 'web/cuna.html')

def jardin3(request):
    return render(request, 'web/jardin3.html')

def jardin4(request):
    return render(request, 'web/jardin4.html')

def jardin5(request):
    return render(request, 'web/jardin5.html')

def galeria(request):
    return render(request, 'web/galeria.html')

def docentes(request):
    return render(request, 'web/docentes.html')

def contacto(request):
    enviado = False
    error_captcha = False
    usa_captcha = captcha_activo()
    if request.method == "POST":
        if usa_captcha and not verificar_recaptcha(request.POST.get("g-recaptcha-response", "")):
            error_captcha = True
        else:
            nombre = request.POST.get("nombre", "")
            apellido = request.POST.get("apellido", "")
            email = request.POST.get("email", "")
            telefono = request.POST.get("telefono", "")
            edad = request.POST.get("edad", "")
            asunto = request.POST.get("asunto", "")
            mensaje = request.POST.get("mensaje", "")
            lineas = ["¡Tienes un mensaje nuevo desde la página web!", "",
                      "Nombre: " + (nombre + " " + apellido).strip(), "Correo: " + email]
            if telefono:
                lineas.append("Teléfono: " + telefono)
            if edad:
                lineas.append("Edad del niño: " + edad)
            lineas += ["Asunto: " + ASUNTO_LABELS.get(asunto, asunto), "", "Mensaje:", mensaje, "",
                       "Para responderle, entra al panel, a la sección Asuntos."]
            cuerpo = "\n".join(lineas)

            crear_solicitud({
                "nombre": nombre, "apellido": apellido, "email": email, "telefono": telefono,
                "edad": edad, "asunto": asunto, "mensaje": mensaje,
            })

            enviar_correo(CORREO_ADMIN, "Nuevo mensaje - " + nombre + " " + apellido, cuerpo, firma=False)
            enviado = True
    return render(request, "web/contacto.html", {
        "enviado": enviado,
        "error_captcha": error_captcha,
        "recaptcha_site_key": obtener_site_key() if usa_captcha else "",
    })

def registro(request):
    """Registro público (/registro/): personal de la institución o familia/usuario.

    La cuenta se crea inactiva, sin mandar ningún correo todavía. Un
    administrador tiene que revisarla y aprobarla desde el panel
    ("Registros pendientes de aprobación") — recién en ese momento se le
    manda el correo de confirmación (ver panel.panel_aprobar_registro).
    Solo después de confirmar ese correo la persona puede iniciar sesión.

    Si el rol es "familia", el formulario también exige los datos del
    hijo/a (nombre, apellidos, edad); ese alumno queda registrado con
    estado "pendiente", a la espera de que el personal lo apruebe por
    separado desde "Alumnos y asistencia".
    """
    registrado = False
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        nombre_pila = request.POST.get("nombre", "").strip()
        apellido = request.POST.get("apellido", "").strip()
        nombre = (nombre_pila + " " + apellido).strip()
        dni = request.POST.get("dni", "").strip()
        email = request.POST.get("email", "").strip()
        rol = request.POST.get("rol", "familia")
        nombre_alumno = request.POST.get("nombre_alumno", "").strip()
        apellidos_alumno = request.POST.get("apellidos_alumno", "").strip()
        edad_alumno = request.POST.get("edad_alumno", "").strip()

        if rol == "familia" and not (nombre_alumno and apellidos_alumno and edad_alumno):
            messages.error(request, "Completa los datos de tu hijo/a: nombre, apellidos y edad.")
            return render(request, "web/registro.html", {"registrado": registrado})

        usuario = registrar_usuario_publico({
            "username": username, "password": password, "nombre": nombre,
            "dni": dni, "email": email, "rol": rol,
        })

        if usuario is None:
            messages.error(request, "Ya existe una cuenta con ese usuario. Prueba con otro.")
        else:
            if rol == "familia":
                crear_alumno(usuario["_id"], nombre_alumno, apellidos_alumno, edad_alumno)

            rol_label = "Personal de la institución" if rol == "personal" else "Familia"
            enviar_correo(
                CORREO_ADMIN,
                "Nuevo registro pendiente de aprobación",
                "Hay un nuevo registro esperando tu revisión en el panel:\n\n"
                "Nombre: " + nombre + "\nTipo: " + rol_label + "\nUsuario: " + username +
                "\nDNI: " + dni + "\nCorreo: " + email +
                ("\nHijo/a: " + nombre_alumno + " " + apellidos_alumno if rol == "familia" else "") +
                "\n\nIngresa al panel para aprobarlo o rechazarlo.",
            )
            registrado = True
    return render(request, "web/registro.html", {"registrado": registrado})

def confirmar_correo_vista(request, token):
    """Vista del link que llega por correo tras ser aprobado en el panel."""
    usuario = confirmar_correo(token)
    if usuario is None:
        return render(request, "web/confirmar_correo.html", {"exito": False})

    return render(request, "web/confirmar_correo.html", {
        "exito": True,
        "rol": usuario.get("rol"),
    })

def _ip_cliente(request):
    adelante = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if adelante:
        return adelante.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "desconocida")


@csrf_exempt
@require_POST
def chatbot_publico(request):
    """Asistente del colegio para visitantes de la pagina publica (sin login).
    Solo responde preguntas generales (FAQ). Limita el uso por IP para que
    nadie gaste la cuota de Gemini."""
    import json
    from django.core.cache import cache
    ip = _ip_cliente(request)
    clave = f"chatbot_pub_{ip}"
    usos = cache.get(clave, 0)
    if usos >= 10:
        return JsonResponse({
            "respuesta": "Has hecho muchas preguntas seguidas. Espera un minuto e intenta de nuevo, "
                         "o escribenos desde la seccion de Contacto."
        }, status=429)
    cache.set(clave, usos + 1, 60)
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON invalido"}, status=400)
    pregunta = (datos.get("mensaje") or "").strip()[:300]
    if not pregunta:
        return JsonResponse({"error": "mensaje requerido"}, status=400)
    from .chatbot import responder_pregunta
    return JsonResponse({"respuesta": responder_pregunta(pregunta)})


def health(request):
    return JsonResponse({"status": "ok"})
