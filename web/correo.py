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
lineas "Etiqueta: valor" llevan la etiqueta en negrita y el resto queda como
parrafos, con un saludo y una firma amable. El correo lleva el escudo del colegio. No hace falta tocar los
lugares donde ya se arma el cuerpo del correo (panel.py, views.py, etc).
"""

import html
import os
import re
from datetime import datetime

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
AZUL_LINK = "#1a3270"
AMARILLO = "#F5C800"
GRIS_BORDE = "#E4E7EC"
GRIS_FONDO = "#F7F8FA"
FUENTE = "font-family:Arial,Helvetica,sans-serif;"

_URL_RE = re.compile(r"(https?://\S+)")
# "Etiqueta: valor" (etiqueta corta, sin comas), ej. "Correo: ana@mail.com"
_CAMPO_RE = re.compile(r"^([^:,]{2,28}):\s+(\S.*)$")

_MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "setiembre", "octubre", "noviembre", "diciembre"]
_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def fecha_legible(iso):
    """'2026-11-04' -> 'miércoles 4 de noviembre de 2026'. Si no se entiende
    la fecha, la devuelve tal cual."""
    try:
        d = datetime.strptime(iso, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return iso
    return "{} {} de {} de {}".format(_DIAS[d.weekday()], d.day, _MESES[d.month - 1], d.year)


def _primer_nombre(nombre):
    partes = (nombre or "").strip().split()
    return partes[0].capitalize() if partes else ""


def _saludo(nombre):
    n = _primer_nombre(nombre)
    return "¡Hola, {}!".format(n) if n else "¡Hola!"


def cuerpo_respuesta_asunto(nombre, clave, fecha_visita=""):
    """Texto amigable para la respuesta a una solicitud de contacto (Asuntos)."""
    fecha = fecha_legible(fecha_visita) if fecha_visita else ""
    partes = [_saludo(nombre), "Gracias por escribirnos."]
    if clave == "aprobada":
        if fecha:
            partes.append("Con mucho gusto te confirmamos tu solicitud: te esperamos en el colegio el {}. Será un gusto recibirte.".format(fecha))
        else:
            partes.append("Con mucho gusto te confirmamos tu solicitud. Muy pronto te avisaremos la fecha de tu visita.")
    else:
        textos = {
            "sin_cupo": "Por el momento no tenemos vacantes disponibles, pero te avisaremos apenas haya un cupo.",
            "mas_info": "Recibimos tu mensaje y alguien de nuestro equipo se pondrá en contacto contigo muy pronto para darte más información.",
            "recibido": "Recibimos tu solicitud y te responderemos pronto.",
        }
        partes.append(textos.get(clave, "Tu solicitud ya fue atendida por el colegio."))
        if fecha:
            partes.append("Fecha propuesta para tu visita: {}.".format(fecha))
    return "\n\n".join(partes)


def cuerpo_registro_aprobado(nombre, nombres_hijos, link):
    """Texto amigable para avisar que el registro fue aprobado (con el link
    para activar la cuenta, que se muestra como enlace de texto)."""
    aprobado = "Tu registro fue aprobado. ¡Qué alegría tenerte en nuestra comunidad!"
    if nombres_hijos:
        aprobado += " La inscripción de " + ", ".join(nombres_hijos) + " también quedó aprobada."
    final = "Cuando lo hagas, ya podrás iniciar sesión con tu usuario y contraseña" + (
        " y ver los registros de entrada y salida de tu hijo/a." if nombres_hijos else ".")
    return "\n\n".join([
        _saludo(nombre), aprobado,
        "Solo falta un paso para que puedas entrar: confirma tu correo en este enlace.",
        link, final,
    ])


def _p(texto, estilo):
    return '<p style="{f}{e}">{t}</p>'.format(f=FUENTE, e=estilo, t=texto)


def _texto_a_html(cuerpo, firma=True):
    """Convierte el cuerpo en texto plano a un correo HTML sencillo y calido,
    con el escudo del colegio. El primer renglon que empieza con "¡" u "Hola"
    es el saludo; un link se muestra como enlace de texto; las lineas
    "Etiqueta: valor" van con la etiqueta en negrita; el resto son parrafos.
    Todo el texto se escapa para que un mensaje externo no pueda meter HTML."""
    bloques = []
    campos = []

    def cerrar_campos():
        if campos:
            filas = "".join(
                _p("<b>{}:</b> {}".format(html.escape(k), html.escape(v)),
                   "font-size:15px;color:#344054;line-height:1.5;margin:3px 0;")
                for k, v in campos)
            bloques.append('<div style="margin:12px 0;">' + filas + "</div>")
            campos.clear()

    saludo_hecho = False
    for linea in cuerpo.split("\n"):
        linea = linea.strip()
        # Solo una linea que es unicamente un link se muestra como enlace
        # (el de activar la cuenta); en los avisos internos queda como texto.
        m = _URL_RE.fullmatch(linea) if firma else None
        if m:
            cerrar_campos()
            url = html.escape(m.group(1), quote=True)
            bloques.append(_p(
                '<a href="{u}" style="color:{c};font-weight:bold;text-decoration:underline;">'
                "Activar mi cuenta</a>".format(u=url, c=AZUL_LINK),
                "font-size:17px;margin:18px 0;"))
            continue
        c = _CAMPO_RE.match(linea)
        if c:
            campos.append((c.group(1), c.group(2)))
            continue
        cerrar_campos()
        if not linea:
            continue
        txt = html.escape(linea)
        if not saludo_hecho and (linea.startswith("¡") or linea.startswith("Hola")):
            saludo_hecho = True
            bloques.append(_p(txt, "font-size:22px;font-weight:bold;color:{};margin:10px 0 8px;".format(AZUL)))
        elif linea.endswith(":"):
            bloques.append(_p(txt, "font-size:14px;color:{};font-weight:bold;margin:16px 0 4px;".format(AZUL)))
        else:
            bloques.append(_p(txt, "font-size:16px;color:#344054;line-height:1.65;margin:10px 0;"))
    cerrar_campos()

    if firma:
        bloques.append(_p(
            "Con cariño,<br><b style=\"color:{}\">Equipo de {}</b>".format(AZUL, html.escape(NOMBRE_COLEGIO)),
            "font-size:15px;color:#344054;line-height:1.6;margin:26px 0 8px;"))

    return (
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        '<body style="margin:0;padding:0;background:{fondo};">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="background:{fondo};padding:24px 12px;"><tr><td align="center">'
        '<table role="presentation" width="560" cellpadding="0" cellspacing="0" '
        'style="max-width:560px;width:100%;background:#ffffff;border:1px solid {borde};'
        'border-top:5px solid {am};border-radius:14px;">'
        # escudo y nombre
        '<tr><td align="center" style="padding:28px 30px 4px;">'
        '<img src="{logo}" width="64" alt="Escudo del colegio" '
        'style="display:block;margin:0 auto 10px;border:0;height:auto;">'
        '<div style="{f}font-size:14px;font-weight:bold;color:{azul};letter-spacing:.3px;">{nombre}</div>'
        '</td></tr>'
        # cuerpo
        '<tr><td style="padding:10px 36px 14px;">{cuerpo}</td></tr>'
        # pie
        '<tr><td style="padding:14px 30px 20px;border-top:1px solid {borde};">'
        '<p style="{f}font-size:12px;color:#667085;line-height:1.5;margin:0;text-align:center;">'
        "{pie}"
        "</p></td></tr>"
        "</table></td></tr></table></body></html>"
    ).format(
        pie=("Si tienes alguna duda, solo responde a este correo." if firma
             else "Aviso automático del sistema del colegio."),
        fondo=GRIS_FONDO, borde=GRIS_BORDE, azul=AZUL, am=AMARILLO, f=FUENTE,
        logo=LOGO_URL, nombre=html.escape(NOMBRE_COLEGIO), cuerpo="".join(bloques),
    )


def enviar_correo(destinatario, asunto, cuerpo, firma=True):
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
        "htmlContent": _texto_a_html(cuerpo, firma=firma),
    }
    response = requests.post(url, json=data, headers=headers)
    print("BREVO RESPONSE:", response.status_code, response.text)
