from django.contrib import messages
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.urls import reverse
import requests
import os

from .alumnos import crear_alumno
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

def health(request):
    return JsonResponse({"status": "ok"})
