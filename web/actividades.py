"""
Actividades para casa.

Flujo:
1. La docente (o la direccion) publica una actividad para un SALON: titulo,
   indicaciones, materiales, que foto o video enviar, fecha limite opcional y,
   si quiere, un adjunto (foto o PDF). Puede apoyarse en la IA (web/actividades_ia.py),
   pero siempre revisa y publica ella.
2. Las familias de ese salon la ven en Tareas y responden con fotos, videos o PDF.
3. La docente ve cuantas familias enviaron y quienes faltan, revisa cada respuesta
   y deja un comentario. A la familia le llega un aviso al publicar y al revisar.

Colecciones: actividades_casa (la actividad) y trabajos_entregas (las respuestas,
con tipo "actividad" y el campo actividad_id). Los archivos van en el mismo bucket
de GridFS que usa web/trabajos.py. La entrega por inasistencia (web/trabajos.py)
sigue funcionando aparte.
"""
import threading
from datetime import datetime, timedelta, timezone

from bson import ObjectId

from . import trabajos
from .actividades_ia import competencia_valida
from .demo import SALONES
from .mongo import get_collection
from .notificaciones import enviar_push_a_usuario, enviar_push_a_varios_usuarios

TrabajoError = trabajos.TrabajoError
MAX_TITULO = 120
MAX_INDICACIONES = 1500
MAX_MATERIALES = 300
MAX_QUE_ENVIAR = 200
HORAS_ENTRE_RECORDATORIOS = 6
LIMITE_LISTA = 30


def _col():
    return get_collection("actividades_casa")


def _oid(valor):
    return trabajos._oid(valor)


def _en_alcance(doc, salon_alcance):
    """Un docente con salon solo toca lo de su salon; la direccion (alcance None), todo."""
    return not salon_alcance or doc.get("salon") == salon_alcance


def _abierta(doc):
    if not doc or not doc.get("activa"):
        return False
    hasta = doc.get("hasta")
    return not hasta or hasta >= trabajos.hoy_peru().isoformat()


def _publica(doc):
    hasta = doc.get("hasta") or ""
    if not doc.get("activa"):
        estado = "cerrada"
    elif not _abierta(doc):
        estado = "vencida"
    else:
        estado = "abierta"
    adjunto = doc.get("adjunto")
    return {
        "id": str(doc["_id"]),
        "salon": doc.get("salon", ""),
        "titulo": doc.get("titulo", ""),
        "indicaciones": doc.get("indicaciones", ""),
        "materiales": doc.get("materiales", ""),
        "que_enviar": doc.get("que_enviar", ""),
        "duracion_min": doc.get("duracion_min") or "",
        "area": doc.get("area", ""),
        "competencia": doc.get("competencia", ""),
        "tema": doc.get("tema", ""),
        "hasta": hasta,
        "hasta_texto": trabajos._dia_texto(hasta) if hasta else "",
        "estado": estado,
        "estado_texto": {"abierta": "Abierta", "vencida": "Vencida", "cerrada": "Cerrada"}[estado],
        "por": doc.get("creada_por_nombre", ""),
        "fecha": trabajos._fecha_texto(doc.get("creada_en")),
        "con_ia": bool(doc.get("origen_ia")),
        "adjunto": {
            "nombre": adjunto.get("nombre", "archivo"),
            "es_imagen": adjunto.get("mime", "").startswith("image/"),
            "tamano": trabajos._tamano_texto(adjunto.get("size", 0)),
        } if adjunto else None,
    }


def obtener(actividad_id):
    oid = _oid(actividad_id)
    return _col().find_one({"_id": oid}) if oid else None


# ------------------------------------------------------------------ publicar
def crear(salon, titulo, indicaciones, personal_id, personal_nombre, materiales="", que_enviar="",
          duracion_min="", area="", competencia="", tema="", hasta="", adjunto=None,
          origen_ia=False, modelo_ia=""):
    """Publica una actividad para un salon. `adjunto` es (nombre, bytes) o None.
    Lanza TrabajoError con un mensaje para mostrar a la persona."""
    if salon not in SALONES:
        raise TrabajoError("Elige el salón.")
    titulo = (titulo or "").strip()
    if not titulo:
        raise TrabajoError("Escribe un título corto (por ejemplo: Buscamos cosas rojas).")
    indicaciones = (indicaciones or "").strip()
    if not indicaciones:
        raise TrabajoError("Escribe qué debe hacer la familia con su hijo/a.")
    if len(titulo) > MAX_TITULO:
        raise TrabajoError(f"El título es muy largo (máximo {MAX_TITULO} letras).")
    if len(indicaciones) > MAX_INDICACIONES:
        raise TrabajoError(f"Las indicaciones son muy largas (máximo {MAX_INDICACIONES} letras).")
    area, competencia = (area or "").strip(), (competencia or "").strip()
    if (area or competencia) and not competencia_valida(area, competencia):
        raise TrabajoError("Elige un área y una competencia de la lista.")
    try:
        duracion = int(str(duracion_min).strip()) if str(duracion_min or "").strip() else None
    except ValueError:
        raise TrabajoError("La duración debe ser un número de minutos.")
    if duracion is not None and not 1 <= duracion <= 120:
        raise TrabajoError("La duración debe estar entre 1 y 120 minutos.")
    hasta = (hasta or "").strip()
    if hasta:
        try:
            limite = datetime.strptime(hasta, "%Y-%m-%d").date()
        except ValueError:
            raise TrabajoError("La fecha límite no es válida.")
        if limite < trabajos.hoy_peru():
            raise TrabajoError("La fecha límite ya pasó.")

    guardado = None
    if adjunto:
        nombre, mime, datos = trabajos.preparar_archivo(*adjunto)
        if mime.startswith("video/"):
            raise TrabajoError("El adjunto de la actividad puede ser una foto o un PDF.")
        guardado = trabajos.guardar_preparados([(nombre, mime, datos)])[0]

    documento = {
        "salon": salon,
        "titulo": titulo,
        "indicaciones": indicaciones,
        "materiales": (materiales or "").strip()[:MAX_MATERIALES],
        "que_enviar": (que_enviar or "").strip()[:MAX_QUE_ENVIAR],
        "duracion_min": duracion,
        "area": area,
        "competencia": competencia,
        "tema": (tema or "").strip()[:120],
        "hasta": hasta or None,
        "adjunto": guardado,
        "origen_ia": bool(origen_ia),
        "modelo_ia": modelo_ia or "",
        "activa": True,
        "creada_por": _oid(personal_id),
        "creada_por_nombre": personal_nombre or "",
        "creada_en": datetime.now(timezone.utc),
    }
    try:
        documento["_id"] = _col().insert_one(documento).inserted_id
    except Exception:
        if guardado:
            try:
                trabajos._archivos().delete(guardado["file_id"])
            except Exception:
                pass
        raise
    avisar_familias(documento)
    return documento


def cerrar(actividad_id, salon_alcance=None):
    doc = obtener(actividad_id)
    if not doc or not _en_alcance(doc, salon_alcance):
        return 0
    return _col().update_one(
        {"_id": doc["_id"], "activa": True},
        {"$set": {"activa": False, "cerrada_en": datetime.now(timezone.utc)}},
    ).modified_count


def borrar(actividad_id, salon_alcance=None):
    """Borra la actividad, sus respuestas y todos los archivos. Devuelve cuantas actividades borro."""
    doc = obtener(actividad_id)
    if not doc or not _en_alcance(doc, salon_alcance):
        return 0
    for e in trabajos._entregas().find({"actividad_id": doc["_id"]}, {"_id": 1}):
        trabajos.borrar_entrega(str(e["_id"]))
    if doc.get("adjunto"):
        try:
            trabajos._archivos().delete(doc["adjunto"]["file_id"])
        except Exception:
            pass
    return _col().delete_one({"_id": doc["_id"]}).deleted_count


def leer_adjunto(doc):
    """(bytes, nombre, mime) del adjunto de la actividad, o None."""
    adjunto = (doc or {}).get("adjunto")
    if not adjunto:
        return None
    try:
        datos = trabajos._archivos().get(adjunto["file_id"]).read()
    except Exception:
        return None
    return datos, adjunto.get("nombre", "archivo"), adjunto.get("mime", "application/octet-stream")


# ------------------------------------------------------------------- avisos
def padres_del_salon(salon):
    filas = get_collection("alumnos").find({"estado": "aprobado", "salon": salon}, {"padre_id": 1})
    return list({a["padre_id"] for a in filas if a.get("padre_id")})


def _en_segundo_plano(funcion, *args):
    """Los push tardan: se mandan aparte para no hacer esperar a quien publica."""
    def _trabajo():
        try:
            funcion(*args)
        except Exception as error:
            print(f"[actividades-debug] push fallo: {type(error).__name__}: {error}")
    threading.Thread(target=_trabajo, daemon=True).start()


def avisar_familias(doc):
    ids = padres_del_salon(doc["salon"])
    if ids:
        _en_segundo_plano(
            enviar_push_a_varios_usuarios, ids,
            "Nueva actividad para casa", f"{doc['titulo']} · {doc['salon']}",
        )


def recordar(actividad_id, salon_alcance=None):
    """Push a las familias que todavia no enviaron. Devuelve cuantas familias recibieron
    el recordatorio. Lanza TrabajoError si no corresponde."""
    doc = obtener(actividad_id)
    if not doc or not _en_alcance(doc, salon_alcance):
        raise TrabajoError("No se encontró la actividad.")
    if not _abierta(doc):
        raise TrabajoError("La actividad ya no está abierta.")
    ultimo = doc.get("recordado_en")
    if ultimo:
        if ultimo.tzinfo is None:
            ultimo = ultimo.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - ultimo < timedelta(hours=HORAS_ENTRE_RECORDATORIOS):
            raise TrabajoError("Ya enviaste un recordatorio hace poco. Espera unas horas para volver a hacerlo.")
    enviaron = {
        e["alumno_id"] for e in trabajos._entregas().find({"actividad_id": doc["_id"]}, {"alumno_id": 1})
    }
    ids = list({
        a["padre_id"] for a in get_collection("alumnos").find({"estado": "aprobado", "salon": doc["salon"]})
        if a.get("padre_id") and a["_id"] not in enviaron
    })
    if not ids:
        raise TrabajoError("Todas las familias ya enviaron su respuesta.")
    _col().update_one({"_id": doc["_id"]}, {"$set": {"recordado_en": datetime.now(timezone.utc)}})
    _en_segundo_plano(
        enviar_push_a_varios_usuarios, ids,
        "Recordatorio: actividad para casa", f"{doc['titulo']} · {doc['salon']}",
    )
    return len(ids)


# ------------------------------------------------------------- lado personal
def _resumenes(docs):
    """{actividad_id: {enviaron, total, por_revisar, faltan:[nombres]}} con pocas consultas."""
    if not docs:
        return {}, {}
    ids = [d["_id"] for d in docs]
    salones = list({d["salon"] for d in docs})
    por_salon = {}
    for a in get_collection("alumnos").find({"estado": "aprobado", "salon": {"$in": salones}}):
        por_salon.setdefault(a["salon"], []).append(a)
    entregas_por_act = {}
    for e in trabajos._entregas().find({"actividad_id": {"$in": ids}}).sort("fecha", -1):
        entregas_por_act.setdefault(e["actividad_id"], []).append(e)
    resumen = {}
    entregas_publicas = {}
    for d in docs:
        entregas = entregas_por_act.get(d["_id"], [])
        enviaron_ids = {e["alumno_id"] for e in entregas}
        alumnos = por_salon.get(d["salon"], [])
        faltan = sorted(trabajos._nombre_alumno(a) for a in alumnos if a["_id"] not in enviaron_ids)
        resumen[str(d["_id"])] = {
            "enviaron": len(enviaron_ids),
            "total": len(alumnos),
            "por_revisar": sum(1 for e in entregas if e.get("estado") != "revisado"),
            "faltan": faltan,
        }
        entregas_publicas[str(d["_id"])] = [trabajos._entrega_publica(e) for e in entregas]
    return resumen, entregas_publicas


def listar_del_personal(salon_alcance=None, limite=LIMITE_LISTA):
    """Actividades del salon (o de todos) con su resumen y sus respuestas."""
    filtro = {"salon": salon_alcance} if salon_alcance else {}
    docs = list(_col().find(filtro).sort("creada_en", -1).limit(limite))
    resumen, entregas = _resumenes(docs)
    lista = []
    for d in docs:
        p = _publica(d)
        p["resumen"] = resumen[p["id"]]
        p["porcentaje"] = round(100 * p["resumen"]["enviaron"] / p["resumen"]["total"]) if p["resumen"]["total"] else 0
        p["entregas"] = entregas[p["id"]]
        lista.append(p)
    return lista


def totales_del_personal(lista):
    """(abiertas, por_revisar, familias_que_enviaron_en_abiertas) de una lista ya armada."""
    abiertas = [a for a in lista if a["estado"] == "abierta"]
    return (
        len(abiertas),
        sum(a["resumen"]["por_revisar"] for a in lista),
        sum(a["resumen"]["enviaron"] for a in abiertas),
    )


def _de_actividad(entrega_id):
    entrega = trabajos.obtener_entrega(entrega_id)
    if not entrega or not entrega.get("actividad_id"):
        return None, None
    return entrega, obtener(entrega["actividad_id"])


def revisar(entrega_id, personal_id, personal_nombre, comentario="", salon_alcance=None):
    entrega, actividad = _de_actividad(entrega_id)
    if not actividad or not _en_alcance(actividad, salon_alcance):
        return 0
    cambiado = trabajos.marcar_revisado(entrega_id, personal_id, personal_nombre, comentario=comentario)
    if cambiado and entrega.get("estado") != "revisado" and entrega.get("padre_id"):
        _en_segundo_plano(
            enviar_push_a_usuario, entrega["padre_id"],
            "Actividad revisada", f"{entrega.get('alumno_nombre', 'Tu hijo/a')}: {actividad.get('titulo', '')}",
        )
    return cambiado


def borrar_respuesta(entrega_id, salon_alcance=None):
    entrega, actividad = _de_actividad(entrega_id)
    if not actividad or not _en_alcance(actividad, salon_alcance):
        return 0
    return trabajos.borrar_entrega(entrega_id)


# ------------------------------------------------------------- lado familia
def para_familia(padre_id, hijos):
    """Un bloque por hijo aprobado, con las actividades de su salon y lo que la familia ya envio."""
    hijos = [h for h in hijos if h.get("estado") == "aprobado"]
    salones = list({h.get("salon") for h in hijos if h.get("salon")})
    docs = list(_col().find({"salon": {"$in": salones}}).sort("creada_en", -1).limit(LIMITE_LISTA)) if salones else []
    enviadas = {}
    for e in trabajos.listar_entregas(padre_id=padre_id, limite=300):
        if e["actividad_id"]:
            enviadas.setdefault((e["actividad_id"], e["alumno_id"]), []).append(e)
    bloques = []
    for h in hijos:
        nombre = trabajos._nombre_alumno(h)
        actividades = []
        for d in docs:
            if d["salon"] != h.get("salon"):
                continue
            p = _publica(d)
            p["puede_enviar"] = p["estado"] == "abierta"
            p["entregas"] = enviadas.get((p["id"], str(h["_id"])), [])
            actividades.append(p)
        bloques.append({
            "id": str(h["_id"]),
            "nombre": nombre,
            "inicial": (nombre[:1] or "?").upper(),
            "salon": h.get("salon", ""),
            "actividades": actividades,
            "abiertas": sum(1 for a in actividades if a["puede_enviar"] and not a["entregas"]),
        })
    return bloques


def guardar_respuesta(alumno, padre_id, padre_nombre, actividad_id, descripcion, archivos):
    """La familia responde una actividad. `alumno` ya fue comprobado como hijo aprobado de ese padre.
    `archivos` es una lista de (nombre, bytes)."""
    actividad = obtener(actividad_id)
    if not actividad:
        raise TrabajoError("Esa actividad ya no existe.")
    if alumno.get("estado") != "aprobado" or not alumno.get("salon") or alumno.get("salon") != actividad["salon"]:
        raise TrabajoError("Esa actividad no es del salón de tu hijo/a.")
    if not _abierta(actividad):
        raise TrabajoError("Esta actividad ya está cerrada, no se pueden enviar más respuestas.")
    descripcion = (descripcion or "").strip()
    if len(descripcion) > 1000:
        raise TrabajoError("El comentario es muy largo (máximo 1000 letras).")
    if not archivos:
        raise TrabajoError("Adjunta al menos una foto, un video o un PDF.")
    if len(archivos) > trabajos.MAX_ARCHIVOS:
        raise TrabajoError(f"Puedes adjuntar hasta {trabajos.MAX_ARCHIVOS} archivos por envío.")
    preparados = [trabajos.preparar_archivo(nombre, datos) for nombre, datos in archivos]  # valida todo antes de guardar
    guardados = trabajos.guardar_preparados(preparados)
    documento = {
        "alumno_id": alumno["_id"],
        "alumno_nombre": trabajos._nombre_alumno(alumno),
        "padre_id": _oid(padre_id),
        "padre_nombre": padre_nombre or "",
        "tipo": "actividad",
        "actividad_id": actividad["_id"],
        "titulo": actividad.get("titulo", "")[:120],
        "descripcion": descripcion,
        "archivos": guardados,
        "fecha": datetime.now(timezone.utc),
        "estado": "pendiente",
        "comentario": "",
    }
    documento["_id"] = trabajos._entregas().insert_one(documento).inserted_id
    return documento
