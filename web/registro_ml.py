"""
Registro diario manual de asistencia, dedicado exclusivamente a alimentar
el modelo de Machine Learning de riesgo de inasistencia
(ml_asistencia.py).

Es independiente del marcado individual de asistencia que ya existe (el
que manda notificacion push a los padres) -- ese sigue funcionando igual
para su propio proposito operativo, pero ya no alimenta al modelo. Aqui
el director (o personal con acceso a la zona restringida) marca, alumno
por alumno y dia por dia, uno de cuatro estados: asistio, no_asistio,
tardanza o justifico.
"""
from datetime import datetime, timedelta, timezone

from .mongo import get_collection

_ZONA_PERU = timezone(timedelta(hours=-5))

ESTADOS_VALIDOS = ("asistio", "no_asistio", "tardanza", "justifico")
ESTADOS_LABELS = {
    "asistio": "Asistió",
    "no_asistio": "No asistió",
    "tardanza": "Tardanza",
    "justifico": "Justificó",
}


def _coleccion():
    return get_collection("registro_asistencia_ml")


def fecha_hoy_peru():
    return datetime.now(_ZONA_PERU).date()


def _fecha_a_str(fecha):
    return fecha.isoformat() if hasattr(fecha, "isoformat") else str(fecha)


def marcar_estado_alumno(alumno_id, fecha, estado, motivo=None, marcado_por_id=None):
    if estado not in ESTADOS_VALIDOS:
        raise ValueError("estado inválido")
    fecha_str = _fecha_a_str(fecha)
    _coleccion().update_one(
        {"alumno_id": alumno_id, "fecha": fecha_str},
        {
            "$set": {
                "alumno_id": alumno_id,
                "fecha": fecha_str,
                "estado": estado,
                "motivo": motivo,
                "marcado_por_id": marcado_por_id,
                "actualizado_en": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )


def listar_registro_fecha(fecha, alumnos_ids):
    """Devuelve {alumno_id: documento} solo para esa fecha exacta."""
    fecha_str = _fecha_a_str(fecha)
    docs = _coleccion().find({"fecha": fecha_str, "alumno_id": {"$in": alumnos_ids}})
    return {d["alumno_id"]: d for d in docs}


def obtener_registros_ventana(alumnos_ids, desde_fecha):
    """Devuelve {alumno_id: {fecha(date): estado}} para todos los
    registros desde `desde_fecha` (inclusive) hasta hoy."""
    desde_str = _fecha_a_str(desde_fecha)
    docs = _coleccion().find({"alumno_id": {"$in": alumnos_ids}, "fecha": {"$gte": desde_str}})
    resultado = {}
    for d in docs:
        alumno_id = d["alumno_id"]
        fecha = datetime.strptime(d["fecha"], "%Y-%m-%d").date()
        resultado.setdefault(alumno_id, {})[fecha] = d["estado"]
    return resultado
