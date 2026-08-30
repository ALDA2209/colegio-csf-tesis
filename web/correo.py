"""
Envío de correos transaccionales vía la API HTTP de Brevo.

Mismo patrón que ya usaba web/views.py en contacto() — se reutiliza acá
para las notificaciones del registro público (/registro/): aviso al
personal de que su inscripción está en proceso, aviso al administrador
de que hay un registro nuevo por aprobar, y aviso de aprobación.

Nota: BREVO_API_KEY está vacío en .env por ahora, así que estos correos
no se van a enviar de verdad hasta que se configure una clave real; el
resto del flujo (cuenta creada / pendiente / aprobada en Mongo) funciona
igual sin eso.
"""

import os

import requests

REMITENTE = {"name": "Colegio CSF", "email": "pasivi22@gmail.com"}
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
        "subject": asunto,
        "textContent": cuerpo,
    }
    response = requests.post(url, json=data, headers=headers)
    print("BREVO RESPONSE:", response.status_code, response.text)
