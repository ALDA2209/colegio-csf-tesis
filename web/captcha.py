"""
Verificacion "No soy un robot" (reCAPTCHA v2 de Google) para el login del panel.

Misma idea que en Vox Iudex (portal/captcha.py), con una diferencia pensada para
no dejar a nadie fuera: si en el servidor NO estan puestas las dos claves
(RECAPTCHA_SITE_KEY y RECAPTCHA_SECRET_KEY), la casilla simplemente no se muestra
y el login funciona como siempre. En cuanto se ponen las dos claves en Render,
la casilla aparece y pasa a ser obligatoria.

En desarrollo (DEBUG=True) sin claves reales se usan las claves de PRUEBA oficiales
de Google: muestran la casilla y siempre la aprueban.
"""
import json
import logging
import os
import urllib.parse
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)

# Claves de prueba oficiales de Google (solo con DEBUG=True y sin claves reales).
_PRUEBA_SITE = "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI"
_PRUEBA_SECRETA = "6LeIxAcTAAAAAGG-vFI1TnRWxMZNFuojJ4WifJWe"


def obtener_site_key():
    clave = os.environ.get("RECAPTCHA_SITE_KEY", "").strip()
    if clave:
        return clave
    return _PRUEBA_SITE if settings.DEBUG else ""


def _clave_secreta():
    secreta = os.environ.get("RECAPTCHA_SECRET_KEY", "").strip()
    if secreta:
        return secreta
    return _PRUEBA_SECRETA if settings.DEBUG else ""


def captcha_activo():
    """True solo si estan las dos claves (o si es desarrollo con claves de prueba)."""
    return bool(obtener_site_key() and _clave_secreta())


def verificar_recaptcha(token):
    """True si Google confirma que la casilla la marco una persona.

    - Sin token (casilla sin marcar) -> False.
    - Google responde que no es valido -> False.
    - Si el servidor no logra hablar con Google (red caida), no se bloquea el
      login: se deja pasar y se anota en el registro. Un robot no puede provocar
      ese fallo desde afuera.
    """
    if not token:
        return False
    secreta = _clave_secreta()
    if not secreta:
        return False
    datos = urllib.parse.urlencode({"secret": secreta, "response": token}).encode()
    try:
        with urllib.request.urlopen(
            "https://www.google.com/recaptcha/api/siteverify", data=datos, timeout=6
        ) as r:
            return bool(json.load(r).get("success"))
    except Exception:
        logger.warning("No se pudo contactar a Google para verificar reCAPTCHA; se deja pasar.")
        return True
