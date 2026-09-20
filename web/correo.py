"""
Envío de correos transaccionales vía la API HTTP de Brevo.

Mismo patrón que ya usaba web/views.py en contacto() — se reutiliza acá
para las notificaciones del registro público (/registro/): aviso al
personal de que su inscripción está en proceso, aviso al administrador
de que hay un registro nuevo por aprobar, y aviso de aprobación.

Nota: el remitente es una cuenta de SENATI (1176049@senati.pe) y no un
Gmail, porque Gmail rechaza (hard bounce) los correos que dicen venir de
un @gmail.com pero en realidad salen de un servidor externo como Brevo.
Las respuestas de los destinatarios siguen llegando a pasivi22@gmail.com
via el header Reply-To.
"""

import os

import requests

REMITENTE = {"name": "Colegio CSF", "email": "1176049@senati.pe"}
RESPONDER_A = "pasivi22@gmail.com"
CORREO_ADMIN = "pasivi22@gmail.com"


def enviar_correo(destinatario, asunto, cuerpo):
    api_key = os.environ.get("BREVO_API_KEY", "")
    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": api_key,
        "content-type": "application/json",
    }
    data = {
        "sender": REMITENTE,
        "to": [{"email": destinatario}],
        "replyTo": {"email": RESPONDER_A},
        "subject": asunto,
        "textContent": cuerpo,
    }
    response = requests.post(url, json=data, headers=headers)
    print("BREVO RESPONSE:", response.status_code, response.text)
