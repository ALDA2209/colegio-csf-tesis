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
sea un link (http:// o https://) se convierte en un boton "Aceptar", las
lineas "Etiqueta: valor" se agrupan en un recuadro y el resto queda como
parrafos. El correo lleva el escudo y los colores del colegio. No hace falta tocar los
lugares donde ya se arma el cuerpo del correo (panel.py, views.py, etc).
"""

import html
import os
import re

import requests

REMITENTE = {"name": "Colegio CSF", "email": "1176049@senati.pe"}
RESPONDER_A = "pasivi22@gmail.com"
CORREO_ADMIN = "pasivi22@gmail.com"

# El logo se carga desde el propio sitio (los correos no pueden llevar
# archivos locales). SITE_URL permite cambiar el dominio sin tocar el codigo.
SITE_URL = os.environ.get("SITE_URL", "https://colegio-csf-tesis.onrender.com").rstrip("/")
LOGO_URL = SITE_URL + "/static/web/img/logo.png"
NOMBRE_COLEGIO = "I.E.I. Cuna Jardín «Carlos Showing Ferrari»"

# Colores del colegio (los mismos del sitio y del panel).
AZUL = "#0D1B3E"
AMARILLO = "#F5C800"
GRIS_BORDE = "#E4E7EC"
GRIS_FONDO = "#F2F4F7"
FUENTE = "font-family:Arial,Helvetica,sans-serif;"

_URL_RE = re.compile(r"(https?://\S+)")
# "Etiqueta: valor" (etiqueta corta, sin comas), ej. "Fecha propuesta: 2026-11-04"
_CAMPO_RE = re.compile(r"^([^:,]{2,28}):\s+(\S.*)$")


def _tabla_campos(campos):
    filas = "".join(
        '<tr><td style="{f}font-size:13px;color:#475467;padding:6px 12px 6px 14px;'
        'white-space:nowrap;vertical-align:top;width:130px;">{k}</td>'
        '<td style="{f}font-size:14px;color:#101828;padding:6px 14px 6px 0;'
        'font-weight:bold;">{v}</td></tr>'.format(
            f=FUENTE, k=html.escape(k), v=html.escape(v)
        )
        for k, v in campos
    )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="background:{bg};border-radius:8px;margin:14px 0;">{filas}</table>'.format(
            bg=GRIS_FONDO, filas=filas
        )
    )


def _texto_a_html(cuerpo):
    """Convierte el cuerpo en texto plano a un correo HTML con el escudo y los
    colores del colegio. Un link se muestra como boton "Aceptar"; las lineas
    "Etiqueta: valor" se agrupan en un recuadro; el resto son parrafos.
    Todo el texto se escapa para que un mensaje externo no pueda meter HTML."""
    bloques = []
    campos = []

    def cerrar_campos():
        if campos:
            bloques.append(_tabla_campos(campos))
            campos.clear()

    for linea in cuerpo.split("\n"):
        linea = linea.rstrip()
        m = _URL_RE.search(linea)
        if m:
            cerrar_campos()
            url = html.escape(m.group(1), quote=True)
            bloques.append(
                '<p style="text-align:center;margin:26px 0;">'
                '<a href="{url}" style="background-color:{am};color:{az};'
                'padding:14px 36px;border-radius:8px;text-decoration:none;{f}'
                'font-size:16px;font-weight:bold;display:inline-block;">'
                "Aceptar</a></p>".format(url=url, am=AMARILLO, az=AZUL, f=FUENTE)
            )
            continue
        c = _CAMPO_RE.match(linea.strip())
        if c:
            campos.append((c.group(1), c.group(2)))
            continue
        cerrar_campos()
        if not linea.strip():
            continue
        if linea.strip().endswith(":"):
            estilo = "font-size:13px;color:#475467;font-weight:bold;margin:16px 0 4px;"
        else:
            estilo = "font-size:15px;color:#101828;line-height:1.6;margin:10px 0;"
        bloques.append('<p style="{f}{e}">{t}</p>'.format(f=FUENTE, e=estilo, t=html.escape(linea.strip())))
    cerrar_campos()

    return (
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        '<body style="margin:0;padding:0;background:{fondo};">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="background:{fondo};padding:24px 12px;"><tr><td align="center">'
        '<table role="presentation" width="560" cellpadding="0" cellspacing="0" '
        'style="max-width:560px;width:100%;background:#ffffff;border:1px solid {borde};'
        'border-radius:12px;overflow:hidden;">'
        # encabezado con el escudo
        '<tr><td align="center" style="background:{azul};padding:26px 20px 20px;">'
        '<img src="{logo}" width="76" alt="Escudo del colegio" '
        'style="display:block;margin:0 auto 12px;border:0;height:auto;">'
        '<div style="{f}font-size:17px;font-weight:bold;color:#ffffff;line-height:1.3;">{nombre}</div>'
        '<div style="{f}font-size:12px;color:{am};letter-spacing:2px;margin-top:6px;">HUÁNUCO</div>'
        '</td></tr>'
        '<tr><td style="background:{am};height:4px;line-height:4px;font-size:0;">&nbsp;</td></tr>'
        # cuerpo
        '<tr><td style="padding:24px 30px 10px;">{cuerpo}</td></tr>'
        # pie
        '<tr><td style="padding:16px 30px 22px;border-top:1px solid {borde};">'
        '<p style="{f}font-size:12px;color:#667085;line-height:1.5;margin:0;text-align:center;">'
        "Mensaje automático de {nombre}.<br>Si tienes alguna duda, responde a este correo."
        "</p></td></tr>"
        "</table></td></tr></table></body></html>"
    ).format(
        fondo=GRIS_FONDO, borde=GRIS_BORDE, azul=AZUL, am=AMARILLO, f=FUENTE,
        logo=LOGO_URL, nombre=html.escape(NOMBRE_COLEGIO), cuerpo="".join(bloques),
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
