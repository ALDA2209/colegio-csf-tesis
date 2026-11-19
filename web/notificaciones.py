"""
Notificaciones push a los celulares de los usuarios, via Firebase Cloud
Messaging. Si un usuario no tiene token_fcm guardado (no instalo la app,
o nunca inicio sesion desde ahi), simplemente no se le manda nada -- esto
nunca debe romper el flujo principal (marcar asistencia, timbre, etc.)
por un error de notificaciones.
"""
import json
import logging

import firebase_admin
from django.conf import settings
from firebase_admin import credentials, messaging

from .mongo import get_collection

logger = logging.getLogger(__name__)

_app_firebase = None
_firebase_no_disponible = False


def _obtener_app_firebase():
    global _app_firebase, _firebase_no_disponible
    if _app_firebase is not None or _firebase_no_disponible:
        return _app_firebase

    try:
        if settings.FIREBASE_CREDENTIALS_JSON:
            info = json.loads(settings.FIREBASE_CREDENTIALS_JSON)
            cred = credentials.Certificate(info)
        else:
            cred = credentials.Certificate(settings.FIREBASE_CREDENTIALS_PATH)
        _app_firebase = firebase_admin.initialize_app(cred)
    except Exception:
        logger.exception("No se pudo inicializar Firebase Admin; los push quedan desactivados.")
        _firebase_no_disponible = True
        _app_firebase = None

    return _app_firebase


def _coleccion_usuarios():
    return get_collection("usuarios")


def enviar_push_a_usuario(usuario_id, titulo, cuerpo):
    """Manda una notificacion push al celular del usuario indicado, si
    tiene un token guardado. No lanza excepciones: un fallo de push nunca
    debe tumbar el flujo que lo llamo (marcar asistencia, timbre, etc.)."""
    if not usuario_id:
        return

    app = _obtener_app_firebase()
    if app is None:
        return

    usuario = _coleccion_usuarios().find_one({"_id": usuario_id})
    token_fcm = (usuario or {}).get("token_fcm")
    if not token_fcm:
        return

    mensaje = messaging.Message(
        notification=messaging.Notification(title=titulo, body=cuerpo),
        token=token_fcm,
    )
    try:
        messaging.send(mensaje, app=app)
    except Exception:
        logger.exception("No se pudo enviar la notificacion push a %s", usuario_id)


def enviar_push_a_varios_usuarios(usuarios_ids, titulo, cuerpo):
    """Igual que enviar_push_a_usuario, pero para varios usuarios a la vez
    (por ejemplo, todos los padres, cuando suena el timbre general)."""
    for usuario_id in usuarios_ids:
        enviar_push_a_usuario(usuario_id, titulo, cuerpo)


def enviar_push_masivo(usuarios_ids, titulo, cuerpo):
    """Manda el mismo aviso a muchos usuarios a la vez, en tandas de hasta 500
    celulares (el maximo de Firebase por llamada). Es mucho mas rapido que mandar
    uno por uno, por eso lo usa el timbre: las familias lo reciben casi al mismo
    tiempo. Devuelve cuantos celulares lo recibieron. No lanza excepciones."""
    usuarios_ids = list(usuarios_ids or [])
    if not usuarios_ids:
        return 0
    app = _obtener_app_firebase()
    if app is None:
        return 0

    filtro = {"_id": {"$in": usuarios_ids}, "token_fcm": {"$exists": True, "$ne": ""}}
    tokens = [u["token_fcm"] for u in _coleccion_usuarios().find(filtro, {"token_fcm": 1})]
    enviados = 0
    for inicio in range(0, len(tokens), 500):
        mensaje = messaging.MulticastMessage(
            notification=messaging.Notification(title=titulo, body=cuerpo),
            tokens=tokens[inicio:inicio + 500],
        )
        try:
            enviados += messaging.send_each_for_multicast(mensaje, app=app).success_count
        except Exception:
            logger.exception("No se pudo enviar la tanda de notificaciones push")
    return enviados


def ids_de_usuarios_con_token(rol=None):
    """IDs de todos los usuarios que tienen un token_fcm guardado (listos
    para recibir push), opcionalmente filtrando por rol."""
    filtro = {"token_fcm": {"$exists": True, "$ne": ""}}
    if rol:
        filtro["rol"] = rol
    return [u["_id"] for u in _coleccion_usuarios().find(filtro, {"_id": 1})]
