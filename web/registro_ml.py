"""
Registro diario manual de asistencia, dedicado exclusivamente a alimentar
el modelo de Machine Learning de riesgo de inasistencia
(ml_asistencia.py).

Es independiente del marcado individual de asistencia que ya existe (el
que manda notificacion push a los padres) -- ese sigue funcionando igual
para su propio proposito operativo, pero ya no alimenta al modelo. Aqui
el docente de cada aula (la persona que esta cerca de los ninos) marca,
alumno por alumno y dia por dia, uno de cuatro estados: asistio, no_asistio,
tardanza o justifico.
"""
from datetime import date, datetime, timedelta, timezone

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


def _dia_habil_anterior(fecha):
    """Retrocede un dia (saltandose sabado y domingo)."""
    anterior = fecha - timedelta(days=1)
    while anterior.weekday() >= 5:  # 5=sabado, 6=domingo
        anterior -= timedelta(days=1)
    return anterior


def marcar_estado_alumno(alumno_id, fecha, estado, motivo=None, marcado_por_id=None):
    if estado not in ESTADOS_VALIDOS:
        raise ValueError("estado inválido")

    coleccion = _coleccion()
    fecha_destino = fecha
    fecha_str = _fecha_a_str(fecha_destino)

    # Si ya existe un registro para este alumno en esa fecha, no se pisa:
    # se retrocede al dia habil mas cercano que todavia este libre y se
    # guarda ahi. Asi, marcar al mismo alumno varias veces en un mismo
    # dia real va llenando dias distintos de historial (util para probar
    # el modelo sin esperar dias reales) en vez de perder las marcas
    # anteriores. Nunca sobreescribe un dato que ya existe.
    while coleccion.find_one({"alumno_id": alumno_id, "fecha": fecha_str}) is not None:
        fecha_destino = _dia_habil_anterior(fecha_destino)
        fecha_str = _fecha_a_str(fecha_destino)

    coleccion.update_one(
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
    return fecha_str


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


def obtener_registros_mes(alumnos_ids, anio, mes):
    """Devuelve {alumno_id: {"YYYY-MM-DD": estado}} con las marcas de ese mes
    (para el PDF mensual de asistencia)."""
    desde = date(anio, mes, 1)
    hasta = date(anio + (mes == 12), mes % 12 + 1, 1)
    docs = _coleccion().find({
        "alumno_id": {"$in": alumnos_ids},
        "fecha": {"$gte": desde.isoformat(), "$lt": hasta.isoformat()},
    })
    resultado = {}
    for d in docs:
        resultado.setdefault(d["alumno_id"], {})[d["fecha"]] = d.get("estado")
    return resultado


def resumen_por_fechas(limite=30, alumnos_ids=None):
    """Para el historial: las ultimas `limite` fechas que tienen registros, de la
    mas reciente a la mas antigua, con cuantos alumnos hay en cada estado.
    Devuelve una lista de {"fecha": "YYYY-MM-DD", "total": n, "asistio": n, ...}.
    Si se pasa `alumnos_ids`, solo cuenta a esos alumnos (ej. el salon de un docente)."""
    por_fecha = {}
    filtro = {} if alumnos_ids is None else {"alumno_id": {"$in": alumnos_ids}}
    for d in _coleccion().find(filtro, {"fecha": 1, "estado": 1}):
        fila = por_fecha.setdefault(
            d["fecha"], {"fecha": d["fecha"], "total": 0, **{e: 0 for e in ESTADOS_VALIDOS}}
        )
        fila["total"] += 1
        if d.get("estado") in ESTADOS_VALIDOS:
            fila[d["estado"]] += 1
    return sorted(por_fecha.values(), key=lambda f: f["fecha"], reverse=True)[:limite]
