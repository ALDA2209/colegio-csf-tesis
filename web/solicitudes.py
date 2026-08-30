from datetime import datetime, timezone

from bson import ObjectId

from .mongo import get_collection

ASUNTO_CHOICES = [
    ("programas", "Consulta sobre programas educativos"),
    ("visita", "Solicitar visita al colegio"),
    ("otro", "Otro"),
]
ASUNTO_LABELS = dict(ASUNTO_CHOICES)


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
        "fecha_creacion": datetime.now(timezone.utc),
        "atendida": False,
    }
    resultado = _coleccion().insert_one(documento)
    documento["_id"] = resultado.inserted_id
    return documento


def listar_solicitudes(solo_pendientes=False):
    filtro = {"atendida": False} if solo_pendientes else {}
    return list(_coleccion().find(filtro).sort("fecha_creacion", -1))


def marcar_atendida(solicitud_id, atendida=True):
    _coleccion().update_one(
        {"_id": ObjectId(solicitud_id)},
        {"$set": {"atendida": atendida}},
    )
