import re
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId

from .mongo import get_collection

ASUNTO_CHOICES = [
    ("administrativa", "Consulta administrativa"),
    ("reunion", "Solicitar reunión con la dirección"),
    ("queja", "Queja o reclamo"),
    ("otro", "Otro"),
]
ASUNTO_LABELS = dict(ASUNTO_CHOICES)

RESPUESTA_CHOICES = [
    ("aprobada", "Solicitud aprobada, le esperamos en la fecha indicada"),
    ("sin_cupo", "Por el momento no tenemos disponibilidad, nos pondremos en contacto en cuanto haya un cupo"),
    ("mas_info", "Hemos recibido su mensaje, un miembro de nuestro equipo se pondra en contacto para brindarle mas informacion"),
    ("recibido", "Hemos recibido su solicitud, gracias por contactarnos"),
]
RESPUESTA_TEXTOS = dict(RESPUESTA_CHOICES)


def _coleccion():
    return get_collection("solicitudes")


def crear_solicitud(datos):
    documento = {
        "nombre": datos.get("nombre", ""),
        "apellido": datos.get("apellido", ""),
        "email": datos.get("email", ""),
        "telefono": datos.get("telefono", ""),
        "nombre_nino": datos.get("nombre_nino", ""),
        "edad": datos.get("edad", ""),
        "asunto": datos.get("asunto", ""),
        "mensaje": datos.get("mensaje", ""),
        # Cuenta de familia que la creo desde el panel (ya no hay formulario
        # publico): sirve para que cada quien vea solo sus propias
        # solicitudes en "Asuntos", sin depender de que el correo coincida.
        "usuario_id": ObjectId(datos["usuario_id"]) if datos.get("usuario_id") else None,
        "fecha_creacion": datetime.now(timezone.utc),
        "atendida": False,
    }
    resultado = _coleccion().insert_one(documento)
    documento["_id"] = resultado.inserted_id
    return documento


def listar_solicitudes(solo_pendientes=False):
    filtro = {"atendida": False} if solo_pendientes else {}
    return list(_coleccion().find(filtro).sort("fecha_creacion", -1))


def listar_solicitudes_de_usuario(usuario_id, limite=100):
    """Las solicitudes (Asuntos) creadas por esta cuenta de familia, de la
    mas reciente a la mas antigua."""
    try:
        usuario_oid = ObjectId(usuario_id) if usuario_id else None
    except (InvalidId, TypeError, ValueError):
        return []
    if not usuario_oid:
        return []
    return list(
        _coleccion().find({"usuario_id": usuario_oid}).sort("fecha_creacion", -1).limit(limite)
    )


def marcar_atendida(solicitud_id, atendida=True, respuesta="", fecha_visita=None):
    """Marca la solicitud como atendida. Opcionalmente guarda la respuesta
    que el personal le dio y una fecha de visita propuesta (string
    'YYYY-MM-DD'), para poder notificarle despues."""
    cambios = {"atendida": atendida}
    if respuesta:
        cambios["respuesta"] = respuesta
    if fecha_visita:
        cambios["fecha_visita"] = fecha_visita
    _coleccion().update_one(
        {"_id": ObjectId(solicitud_id)},
        {"$set": cambios},
    )


def obtener_solicitud(solicitud_id):
    """Devuelve una solicitud por su id, o None si no existe."""
    return _coleccion().find_one({"_id": ObjectId(solicitud_id)})


def eliminar_solicitud(solicitud_id):
    """Elimina una solicitud por su id. Devuelve True si borro algo."""
    resultado = _coleccion().delete_one({"_id": ObjectId(solicitud_id)})
    return resultado.deleted_count > 0


def eliminar_solicitudes(ids):
    """Elimina varias solicitudes por una lista de ids (las que el usuario seleccione).
    Devuelve cuantas borro."""
    object_ids = [ObjectId(i) for i in ids]
    resultado = _coleccion().delete_many({"_id": {"$in": object_ids}})
    return resultado.deleted_count


def limpiar_solicitudes(estado=None):
    """Elimina solicitudes. estado=None/"todas" borra todo; "atendidas" o "pendientes"
    borra solo las que tengan ese estado. Devuelve cuantas borro."""
    if estado == "atendidas":
        filtro = {"atendida": True}
    elif estado == "pendientes":
        filtro = {"atendida": {"$ne": True}}
    else:
        filtro = {}
    return _coleccion().delete_many(filtro).deleted_count


def buscar_usuario_familia_por_correo(email):
    """Busca una cuenta de rol 'familia' cuyo correo coincida (sin
    distinguir mayusculas/minusculas) -- para saber si se le puede mandar
    una notificacion push ademas del correo. Devuelve None si no existe
    ninguna cuenta con ese correo."""
    if not email:
        return None
    return get_collection("usuarios").find_one({
        "email": {"$regex": "^" + re.escape(email) + "$", "$options": "i"},
        "rol": "familia",
    })
