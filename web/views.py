from django.contrib import messages
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.urls import reverse
import requests
import os

from .auth import confirmar_correo, registrar_usuario_publico
from .correo import CORREO_ADMIN, enviar_correo
from .solicitudes import crear_solicitud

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
    if request.method == "POST":
        nombre = request.POST.get("nombre", "")
        apellido = request.POST.get("apellido", "")
        email = request.POST.get("email", "")
        telefono = request.POST.get("telefono", "")
        nombre_nino = request.POST.get("nombre_nino", "")
        edad = request.POST.get("edad", "")
        asunto = request.POST.get("asunto", "")
        mensaje = request.POST.get("mensaje", "")
        cuerpo = "Nombre: " + nombre + " " + apellido + "\nCorreo: " + email + "\nTelefono: " + telefono + "\nNino: " + nombre_nino + "\nEdad: " + edad + "\nAsunto: " + asunto + "\n\nMensaje:\n" + mensaje

        crear_solicitud({
            "nombre": nombre, "apellido": apellido, "email": email, "telefono": telefono,
            "nombre_nino": nombre_nino, "edad": edad, "asunto": asunto, "mensaje": mensaje,
        })

        api_key = os.environ.get("BREVO_API_KEY", "")
        url = "https://api.brevo.com/v3/smtp/email"
        headers = {
            "accept": "application/json",
            "api-key": api_key,
            "content-type": "application/json"
        }
        data = {
            "sender": {"name": "Colegio CSF", "email": "pasivi22@gmail.com"},
            "to": [{"email": "pasivi22@gmail.com"}],
            "subject": "Nuevo mensaje - " + nombre + " " + apellido,
            "textContent": cuerpo
        }
        response = requests.post(url, json=data, headers=headers)
        print('BREVO RESPONSE:', response.status_code, response.text)
        enviado = True
    return render(request, "web/contacto.html", {"enviado": enviado})

def registro(request):
    """Registro público (/registro/): personal de la institución o familia/usuario.

    Para cualquiera de los dos roles, la cuenta se crea sin poder iniciar
    sesión todavía: se le manda un correo con un link para confirmar su
    correo electrónico (ver confirmar_correo_vista).

    - Familia/usuario: al confirmar el correo, la cuenta queda activa y ya
      puede iniciar sesión.
    - Personal de la institución: al confirmar el correo, la cuenta queda
      pendiente de aprobación por un administrador desde el panel; recién
      ahí se le avisa a la persona (procesará en 24 hrs) y al admin
      (pasivi22@gmail.com) para que la apruebe.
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

        usuario = registrar_usuario_publico({
            "username": username, "password": password, "nombre": nombre,
            "dni": dni, "email": email, "rol": rol,
        })

        if usuario is None:
            messages.error(request, "Ya existe una cuenta con ese usuario. Prueba con otro.")
        else:
            link = request.build_absolute_uri(
                reverse("confirmar_correo", args=[usuario["token_confirmacion"]])
            )
            print("LINK DE CONFIRMACION DE CORREO:", link)
            if email:
                enviar_correo(
                    email,
                    "Confirma tu correo - IEI Cuna Jardín Carlos Showing Ferrari",
                    "Hola " + nombre + ",\n\nGracias por registrarte. Para activar tu cuenta, "
                    "confirma tu correo electrónico entrando a este link:\n\n" + link +
                    "\n\nSi no creaste esta cuenta, ignora este mensaje.",
                )
            registrado = True
    return render(request, "web/registro.html", {"registrado": registrado})

def confirmar_correo_vista(request, token):
    """Vista del link que llega por correo tras registrarse en /registro/."""
    usuario = confirmar_correo(token)
    if usuario is None:
        return render(request, "web/confirmar_correo.html", {"exito": False})

    if usuario.get("rol") == "personal":
        nombre = usuario.get("nombre", usuario.get("username", ""))
        if usuario.get("email"):
            enviar_correo(
                usuario["email"],
                "Tu inscripción está siendo procesada",
                "Hola " + nombre + ",\n\nConfirmamos tu correo. Tu inscripción como personal "
                "de la institución será revisada y procesada dentro de las próximas 24 "
                "horas.\n\nTe avisaremos a este mismo correo en cuanto quede aprobada.",
            )
        enviar_correo(
            CORREO_ADMIN,
            "Nuevo registro de personal pendiente de aprobación",
            "Se confirmó el correo de una nueva cuenta como personal de la institución:\n\n"
            "Nombre: " + nombre + "\nUsuario: " + usuario.get("username", "") + "\nDNI: " +
            usuario.get("dni", "") + "\nCorreo: " + usuario.get("email", "") +
            "\n\nIngresa al panel para aprobarla.",
        )

    return render(request, "web/confirmar_correo.html", {
        "exito": True,
        "rol": usuario.get("rol"),
    })

def health(request):
    return JsonResponse({"status": "ok"})
