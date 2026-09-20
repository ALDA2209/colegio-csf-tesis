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

enviar_correo() recibe el mismo "cuerpo" en texto plano de siempre, y
además arma automáticamente una version en HTML: cualquier linea que
sea un link (http:// o https://) se convierte en un boton "Aceptar", el
resto del texto queda como parrafos normales. No hace falta tocar los
lugares donde ya se arma el cuerpo del correo (panel.py, views.py, etc).
"""

import os
import re

import requests

REMITENTE = {"name": "Colegio CSF", "email": "1176049@senati.pe"}
RESPONDER_A = "pasivi22@gmail.com"
CORREO_ADMIN = "pasivi22@gmail.com"

_URL_RE = re.compile(r"(https?://\S+)")


def _texto_a_html(cuerpo):
    """Convierte el cuerpo en texto plano a un HTML simple, mostrando
    cualquier link como un boton "Aceptar" en vez de una URL pelada."""
    partes = []
    for linea in cuerpo.split("\n"):
        m = _URL_RE.search(linea)
        if m:
            url = m.group(1)
            partes.append(
                '<p style="text-align:center;margin:28px 0;">'
                '<a href="{url}" style="background-color:#1a73e8;color:#ffffff;'
                'padding:13px 32px;border-radius:6px;text-decoration:none;'
                'font-family:Arial,Helvetica,sans-serif;font-size:16px;'
                'font-weight:bold;display:inline-block;">Aceptar</a></p>'.format(
                    url=url
                )
            )
        elif linea.strip():
            partes.append(
                '<p style="font-family:Arial,Helvetica,sans-serif;'
                'font-size:15px;color:#222222;line-height:1.5;margin:8px 0;">'
                "{}</p>".format(linea)
            )
    return (
        '<div style="max-width:480px;margin:0 auto;padding:20px;">'
        + "".join(partes)
        + "</div>"
    )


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
        "htmlContent": _texto_a_html(cuerpo),
    }
    response = requests.post(url, json=data, headers=headers)
    print("BREVO RESPONSE:", response.status_code, response.text)
