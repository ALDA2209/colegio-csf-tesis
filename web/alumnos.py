"""
Alumnos y su asistencia (entrada/salida) — colecciones Mongo "alumnos" y
"eventos_alumno".
A diferencia del timbre general (que solo dice "sonó la entrada" sin saber
de quién se trata), aquí sí sabemos qué alumno entró o salió, porque lo
marca el personal manualmente desde el celular.
Flujo:
    1. Al registrarse como "Padre/madre de familia" en /registro/, el padre
       también indica el nombre, apellidos y edad de su hijo/a. El alumno
       queda con estado "pendiente".
    2. El personal de la institución revisa esa lista desde el panel
       ("Alumnos") y lo aprueba (o rechaza) — así se evita que cualquiera
       registre un alumno que no está matriculado.
    3. Una vez aprobado, el personal puede marcar "Entrada" o "Salida" para
       ese alumno desde la app móvil.
    4. El padre ve, tanto en el panel como en la app móvil, los registros
       de entrada/salida de su(s) hijo(s) — no el timbre general. También
       puede agregar hijos adicionales desde "Mis hijos".
    5. Si el personal se equivoca al marcar desde el celular, o al escribir
       los datos del alumno, puede corregir o eliminar desde la web (ver
       editar_alumno / eliminar_alumno / editar_evento_alumno /
       eliminar_evento_alumno).
No se usa DRF ni ORM, igual que el resto del proyecto: todo vía pymongo.
"""
from datetime import datetime, timedelta, timezone
from bson import ObjectId
from .mongo import get_collection
from .notificaciones import enviar_push_a_usuario, enviar_push_a_varios_usuarios
TIPOS_VALIDOS = {"entrada", "salida"}
ESTADOS_VALIDOS = {"pendiente", "aprobado", "rechazado"}
_ZONA_PERU = timezone(timedelta(hours=-5))
TIPO_LABELS = {
    "entrada": "Entrada",
    "salida": "Salida",
}
# Lo que ve la familia: más específico, igual que el aviso push. El personal
# sigue viendo "Entrada"/"Salida" (la app del personal depende de esas
# palabras para saber si el alumno está en el aula).
TIPO_LABELS_FAMILIA = {
    "entrada": "Ingresó al aula",
    "salida": "Salió del aula",
}
def _coleccion_alumnos():
    return get_collection("alumnos")
def _coleccion_eventos():
    return get_collection("eventos_alumno")
def _alumno_publico(alumno):
    return {
        "id": str(alumno["_id"]),
        "nombre": alumno.get("nombre", ""),
        "apellidos": alumno.get("apellidos", ""),
        "edad": alumno.get("edad"),
        "estado": alumno.get("estado", "pendiente"),
    }
def crear_alumno(padre_id, nombre, apellidos, edad=None):
    """El padre agrega a su hijo/a. Queda pendiente de aprobación del personal."""
    documento = {
        "padre_id": ObjectId(padre_id),
        "nombre": (nombre or "").strip(),
        "apellidos": (apellidos or "").strip(),
        "edad": int(edad) if str(edad or "").strip().isdigit() else None,
        "estado": "pendiente",
        "fecha_registro": datetime.now(timezone.utc),
    }
    resultado = _coleccion_alumnos().insert_one(documento)
    documento["_id"] = resultado.inserted_id
    return documento
def alumnos_de_padre(padre_id):
    """Todos los hijos (en cualquier estado) de ese padre — para que los
    vea en su propio panel/app, con su estado de aprobación."""
    return list(
        _coleccion_alumnos()
        .find({"padre_id": ObjectId(padre_id)})
        .sort("fecha_registro", -1)
    )
def alumnos_aprobados_de_padre(padre_id):
    """Solo los hijos ya aprobados de ese padre — los que sí tienen
    registros de entrada/salida que mostrar."""
    return list(
        _coleccion_alumnos().find({"padre_id": ObjectId(padre_id), "estado": "aprobado"})
    )
def alumnos_pendientes():
    """Alumnos esperando aprobación del personal, con el nombre del padre
    incluido para mostrarlo en el panel."""
    pendientes = list(
        _coleccion_alumnos().find({"estado": "pendiente"}).sort("fecha_registro", -1)
    )
    if not pendientes:
        return []
    usuarios = get_collection("usuarios")
    padres_ids = {a["padre_id"] for a in pendientes}
    padres = {u["_id"]: u for u in usuarios.find({"_id": {"$in": list(padres_ids)}})}
    for a in pendientes:
        padre = padres.get(a["padre_id"])
        a["padre_nombre"] = padre.get("nombre", "") if padre else "(desconocido)"
    return pendientes
def alumnos_aprobados():
    """Todos los alumnos ya aprobados — para la lista de asistencia que
    usa el personal (celular para marcar, web para gestionar/corregir)."""
    return list(
        _coleccion_alumnos().find({"estado": "aprobado"}).sort("nombre", 1)
    )
def aprobar_alumno(alumno_id):
    coleccion = _coleccion_alumnos()
    # salon-editable: al aprobar se sugiere el salon segun la edad (la directora
    # lo puede cambiar despues desde Alumnos -> Datos del alumno).
    from .demo import salon_por_edad
    actual = coleccion.find_one({"_id": ObjectId(alumno_id)}) or {}
    cambios = {"estado": "aprobado"}
    if not actual.get("salon"):
        salon = salon_por_edad(actual.get("edad"))
        if salon:
            cambios["salon"] = salon
    coleccion.update_one({"_id": ObjectId(alumno_id)}, {"$set": cambios})
    return coleccion.find_one({"_id": ObjectId(alumno_id)})
def rechazar_alumno(alumno_id):
    coleccion = _coleccion_alumnos()
    coleccion.update_one({"_id": ObjectId(alumno_id)}, {"$set": {"estado": "rechazado"}})
    return coleccion.find_one({"_id": ObjectId(alumno_id)})
def editar_alumno(alumno_id, nombre, apellidos, edad=None, salon=None):
    """Corrige los datos de un alumno ya matriculado (nombre, apellidos,
    edad) — por ejemplo si el padre se equivocó al escribirlos al
    registrarse, o el personal detecta un error."""
    coleccion = _coleccion_alumnos()
    actualizacion = {
        "nombre": (nombre or "").strip(),
        "apellidos": (apellidos or "").strip(),
        "edad": int(edad) if str(edad or "").strip().isdigit() else None,
    }
    operacion = {"$set": actualizacion}
    if salon is not None:
        # salon-editable: "" = sin salon; None = no tocar el salon actual
        if salon:
            actualizacion["salon"] = salon
        else:
            operacion["$unset"] = {"salon": ""}
    coleccion.update_one({"_id": ObjectId(alumno_id)}, operacion)
    return coleccion.find_one({"_id": ObjectId(alumno_id)})
def eliminar_alumno(alumno_id):
    """Elimina por completo a un alumno (y todos sus registros de
    entrada/salida) — para cuando se matriculó por error o se necesita
    quitarlo del sistema."""
    oid = ObjectId(alumno_id)
    _coleccion_eventos().delete_many({"alumno_id": oid})
    resultado = _coleccion_alumnos().delete_one({"_id": oid})
    return resultado.deleted_count > 0
def marcar_evento_alumno(alumno_id, tipo, marcado_por_id=None, tardanza=False):
    if tipo not in TIPOS_VALIDOS:
        raise ValueError(f"tipo inválido, debe ser uno de {sorted(TIPOS_VALIDOS)}")
    evento = {
        "alumno_id": ObjectId(alumno_id),
        "tipo": tipo,
        "timestamp": datetime.now(timezone.utc),
        "marcado_por": ObjectId(marcado_por_id) if marcado_por_id else None,
    }
    if tipo == "entrada":
        evento["tardanza"] = bool(tardanza)
    _coleccion_eventos().insert_one(evento)
    _notificar_evento_alumno(alumno_id, tipo)
    return evento


def _coleccion_faltas_justificadas():
    return get_collection("faltas_justificadas")


def _con_nombres_justificacion(documentos):
    if not documentos:
        return []
    alumnos_ids = {d["alumno_id"] for d in documentos}
    alumnos = {a["_id"]: a for a in _coleccion_alumnos().find({"_id": {"$in": list(alumnos_ids)}})}
    personas_ids = {d["marcado_por"] for d in documentos if d.get("marcado_por")}
    personas_ids |= {d["solicitado_por"] for d in documentos if d.get("solicitado_por")}
    usuarios = {}
    if personas_ids:
        usuarios = {u["_id"]: u for u in get_collection("usuarios").find({"_id": {"$in": list(personas_ids)}})}
    resultado = []
    for d in documentos:
        alumno = alumnos.get(d["alumno_id"])
        marcado_por = usuarios.get(d.get("marcado_por")) if d.get("marcado_por") else None
        solicitado_por = usuarios.get(d.get("solicitado_por")) if d.get("solicitado_por") else None
        fecha_utc = d["fecha"]
        if fecha_utc.tzinfo is None:
            fecha_utc = fecha_utc.replace(tzinfo=timezone.utc)
        fecha_local = fecha_utc.astimezone(_ZONA_PERU)
        resultado.append({
            "id": str(d["_id"]),
            "alumno_nombre": f"{alumno.get('nombre', '')} {alumno.get('apellidos', '')}".strip() if alumno else "(alumno eliminado)",
            "fecha": fecha_local.date(),
            "motivo": d.get("motivo", ""),
            "estado": d.get("estado", "aprobado"),
            "motivo_rechazo": d.get("motivo_rechazo", ""),
            "marcado_por_nombre": marcado_por.get("nombre", "") if marcado_por else "",
            "solicitado_por_nombre": solicitado_por.get("nombre", "") if solicitado_por else "",
        })
    return resultado
def _notificar_nueva_solicitud_justificacion(alumno_id):
    """Avisa por push a la dirección y al/la docente del salón del alumno
    que llegó una nueva solicitud de justificación pendiente de revisar.
    Protegido: un fallo aquí no debe afectar el registro de la solicitud
    (igual que _notificar_evento_alumno)."""
    try:
        alumno = _coleccion_alumnos().find_one({"_id": ObjectId(alumno_id)})
        if not alumno:
            return
        nombre = f"{alumno.get('nombre', '')} {alumno.get('apellidos', '')}".strip()
        salon = alumno.get("salon")
        filtro = {"rol": "personal", "token_fcm": {"$exists": True, "$ne": ""}}
        if salon:
            filtro["$or"] = [{"es_director": True}, {"salon": salon}]
        ids = [u["_id"] for u in get_collection("usuarios").find(filtro, {"_id": 1})]
        enviar_push_a_varios_usuarios(
            ids,
            "Nueva solicitud de justificación",
            f"{nombre} tiene una falta por justificar.",
        )
    except Exception:
        pass
def solicitar_justificacion_falta(alumno_id, fecha_local, motivo="", padre_id=None):
    """El padre solicita que se justifique la falta de su hijo en una
    fecha especifica. Queda pendiente hasta que el personal la apruebe o
    rechace desde el panel."""
    momento_local = datetime.combine(fecha_local, datetime.min.time(), tzinfo=_ZONA_PERU)
    documento = {
        "alumno_id": ObjectId(alumno_id),
        "fecha": momento_local.astimezone(timezone.utc),
        "motivo": (motivo or "").strip(),
        "estado": "pendiente",
        "solicitado_por": ObjectId(padre_id) if padre_id else None,
        "marcado_por": None,
        "creado": datetime.now(timezone.utc),
    }
    _coleccion_faltas_justificadas().insert_one(documento)
    _notificar_nueva_solicitud_justificacion(alumno_id)
    return documento
def aprobar_justificacion(justificacion_id, personal_id=None):
    """El personal aprueba una solicitud de justificacion pendiente."""
    _coleccion_faltas_justificadas().update_one(
        {"_id": ObjectId(justificacion_id)},
        {"$set": {
            "estado": "aprobado",
            "marcado_por": ObjectId(personal_id) if personal_id else None,
            "fecha_revision": datetime.now(timezone.utc),
        }},
    )
def rechazar_justificacion(justificacion_id, personal_id=None, motivo_rechazo=""):
    """El personal rechaza una solicitud de justificacion pendiente."""
    _coleccion_faltas_justificadas().update_one(
        {"_id": ObjectId(justificacion_id)},
        {"$set": {
            "estado": "rechazado",
            "marcado_por": ObjectId(personal_id) if personal_id else None,
            "motivo_rechazo": (motivo_rechazo or "").strip(),
            "fecha_revision": datetime.now(timezone.utc),
        }},
    )
def listar_solicitudes_pendientes():
    """Solicitudes de justificacion hechas por el padre que aun no han
    sido revisadas por el personal, de la mas antigua a la mas reciente
    (para atenderlas en orden)."""
    documentos = list(
        _coleccion_faltas_justificadas().find({"estado": "pendiente"}).sort("creado", 1)
    )
    return _con_nombres_justificacion(documentos)
def listar_justificaciones_de_padre(padre_id, limite=100):
    """Todas las solicitudes de justificacion hechas por este padre
    (pendientes, aprobadas o rechazadas), de la mas reciente a la mas
    antigua."""
    from bson.errors import InvalidId
    try:
        padre_oid = ObjectId(padre_id) if padre_id else None
    except (InvalidId, ValueError, TypeError):
        return []
    if not padre_oid:
        return []
    documentos = list(
        _coleccion_faltas_justificadas()
        .find({"solicitado_por": padre_oid})
        .sort("creado", -1)
        .limit(limite)
    )
    return _con_nombres_justificacion(documentos)
def listar_faltas_justificadas(limite=200):
    """Faltas ya resueltas (aprobadas o rechazadas), de la mas reciente a
    la mas antigua -- para el historial del panel. Los documentos
    antiguos sin campo 'estado' (del flujo anterior, donde el personal
    marcaba directo) se cuentan como aprobados."""
    documentos = list(
        _coleccion_faltas_justificadas()
        .find({"estado": {"$ne": "pendiente"}})
        .sort("creado", -1)
        .limit(limite)
    )
    return _con_nombres_justificacion(documentos)
def _notificar_evento_alumno(alumno_id, tipo):
    """Le avisa al padre/madre del alumno, por push, que su hijo/a ingreso al
    aula o salio de ella. La marca la registra el personal desde la app al
    iniciar o terminar la clase; no es el paso por la puerta del colegio.
    Si algo falla (padre sin token, Firebase caido, etc.) no debe afectar el
    marcado en si -- por eso va protegido."""
    try:
        alumno = _coleccion_alumnos().find_one({"_id": ObjectId(alumno_id)})
        if not alumno or not alumno.get("padre_id"):
            return
        nombre = f"{alumno.get('nombre', '')} {alumno.get('apellidos', '')}".strip()
        accion = "salió del aula" if tipo == "salida" else "ingresó al aula"
        enviar_push_a_usuario(
            alumno["padre_id"],
            "ColegioCSF",
            f"{nombre} {accion}.",
        )
    except Exception:
        pass
def editar_evento_alumno(evento_id, tipo, hora):
    """Corrige un registro de entrada/salida ya marcado — para cuando el
    personal se equivoca al marcar desde el celular (tipo incorrecto, hora
    incorrecta). `hora` es un texto "HH:MM" en hora de Perú, para el mismo
    día en que se marcó originalmente el evento (no permite cambiar el
    día, solo el tipo y la hora)."""
    if tipo not in TIPOS_VALIDOS:
        raise ValueError(f"tipo inválido, debe ser uno de {sorted(TIPOS_VALIDOS)}")
    try:
        horas, minutos = [int(x) for x in (hora or "").split(":")]
    except (ValueError, AttributeError):
        raise ValueError("hora inválida, debe tener formato HH:MM")
    coleccion = _coleccion_eventos()
    evento = coleccion.find_one({"_id": ObjectId(evento_id)})
    if not evento:
        return None
    ts_original_utc = evento["timestamp"]
    if ts_original_utc.tzinfo is None:
        ts_original_utc = ts_original_utc.replace(tzinfo=timezone.utc)
    ts_original_local = ts_original_utc.astimezone(_ZONA_PERU)
    nuevo_local = ts_original_local.replace(
        hour=horas, minute=minutos, second=0, microsecond=0
    )
    nuevo_utc = nuevo_local.astimezone(timezone.utc)
    coleccion.update_one(
        {"_id": ObjectId(evento_id)},
        {"$set": {"tipo": tipo, "timestamp": nuevo_utc}},
    )
    return coleccion.find_one({"_id": ObjectId(evento_id)})
def eliminar_evento_alumno(evento_id):
    """Borra un registro de entrada/salida — para cuando el personal se
    equivocó y el registro no debe existir (por ejemplo, lo marcó dos
    veces sin querer)."""
    resultado = _coleccion_eventos().delete_one({"_id": ObjectId(evento_id)})
    return resultado.deleted_count > 0
def _inicio_dia_utc():
    ahora_local = datetime.now(_ZONA_PERU)
    inicio_dia_local = ahora_local.replace(hour=0, minute=0, second=0, microsecond=0)
    return inicio_dia_local.astimezone(timezone.utc)
def _rango_dia_utc(dias_atras=0):
    """Rango [inicio, fin) en UTC de un día concreto, contado en hora de
    Perú. dias_atras=0 es hoy, 1 es ayer, etc. Se usa para poder contar,
    en tiempo real, cuántos eventos hubo cada uno de los últimos días."""
    ahora_local = datetime.now(_ZONA_PERU)
    dia_local = (ahora_local - timedelta(days=dias_atras)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    inicio_utc = dia_local.astimezone(timezone.utc)
    fin_utc = (dia_local + timedelta(days=1)).astimezone(timezone.utc)
    return inicio_utc, fin_utc
def eventos_hoy_de_alumno(alumno_id, para_familia=False):
    """Entradas/salidas de hoy de un alumno, de la más reciente a la más
    antigua. Incluye el id de cada evento para poder editarlo o
    eliminarlo desde el panel. Con para_familia=True la etiqueta dice
    "Ingresó al aula" / "Salió del aula" en vez de "Entrada" / "Salida"."""
    etiquetas = TIPO_LABELS_FAMILIA if para_familia else TIPO_LABELS
    documentos = list(
        _coleccion_eventos()
        .find({"alumno_id": ObjectId(alumno_id), "timestamp": {"$gte": _inicio_dia_utc()}})
        .sort("timestamp", -1)
    )
    eventos = []
    for d in documentos:
        ts_utc = d["timestamp"]
        if ts_utc.tzinfo is None:
            ts_utc = ts_utc.replace(tzinfo=timezone.utc)
        ts_local = ts_utc.astimezone(_ZONA_PERU)
        eventos.append({
            "id": str(d["_id"]),
            "tipo": d.get("tipo"),
            "tipo_label": etiquetas.get(d.get("tipo"), d.get("tipo")),
            "hora": ts_local.strftime("%H:%M"),
        })
    return eventos
def hijos_con_eventos_de_hoy(padre_id):
    """Para el dashboard del padre (panel y app): cada hijo aprobado, con
    sus toques de entrada/salida de hoy ya incluidos."""
    hijos = alumnos_aprobados_de_padre(padre_id)
    resultado = []
    for hijo in hijos:
        resultado.append({
            **_alumno_publico(hijo),
            "eventos_hoy": eventos_hoy_de_alumno(hijo["_id"], para_familia=True),
        })
    return resultado
def alumnos_que_marcaron_entrada_hoy():
    """Cuántos alumnos distintos ya marcaron 'entrada' hoy — se consulta a
    Mongo en tiempo real cada vez que se llama (nada guardado en caché)."""
    inicio_utc, fin_utc = _rango_dia_utc(0)
    ids = _coleccion_eventos().distinct(
        "alumno_id",
        {"tipo": "entrada", "timestamp": {"$gte": inicio_utc, "$lt": fin_utc}},
    )
    return len(ids)
def serie_asistencias_ultimos_7_dias():
    """Cuántos alumnos marcaron 'entrada' cada día, de los últimos 7 días
    (incluye hoy), del más antiguo al más reciente. Cada punto se calcula
    en el momento contra Mongo, para la gráfica de barras de la app
    móvil. Formato: [{"fecha": "2026-09-08", "total": 3}, ...]."""
    coleccion = _coleccion_eventos()
    serie = []
    for dias_atras in range(6, -1, -1):
        inicio_utc, fin_utc = _rango_dia_utc(dias_atras)
        fecha_local = (datetime.now(_ZONA_PERU) - timedelta(days=dias_atras)).strftime("%Y-%m-%d")
        total = coleccion.count_documents({
            "tipo": "entrada",
            "timestamp": {"$gte": inicio_utc, "$lt": fin_utc},
        })
        serie.append({"fecha": fecha_local, "total": total})
    return serie
def eventos_recientes_alumnos(limite=20):
    """Últimos toques de entrada/salida de cualquier alumno (con su
    nombre ya resuelto) — para el feed de 'Actividad en vivo' de la app
    móvil. Se consulta a Mongo en tiempo real."""
    documentos = list(_coleccion_eventos().find().sort("timestamp", -1).limit(limite))
    if not documentos:
        return []
    alumnos_ids = {d["alumno_id"] for d in documentos}
    alumnos = {
        a["_id"]: a
        for a in _coleccion_alumnos().find({"_id": {"$in": list(alumnos_ids)}})
    }
    resultado = []
    for d in documentos:
        alumno = alumnos.get(d["alumno_id"])
        nombre = (
            f"{alumno.get('nombre', '')} {alumno.get('apellidos', '')}".strip()
            if alumno
            else "Alumno"
        )
        ts_utc = d["timestamp"]
        if ts_utc.tzinfo is None:
            ts_utc = ts_utc.replace(tzinfo=timezone.utc)
        ts_local = ts_utc.astimezone(_ZONA_PERU)
        etiqueta = TIPO_LABELS.get(d.get("tipo"), d.get("tipo"))
        resultado.append({
            "origen": "alumno",
            "descripcion": f"{nombre} — {etiqueta}",
            "hora": ts_local.strftime("%H:%M"),
            "fecha": ts_local.strftime("%d/%m"),
            "_timestamp_orden": ts_utc,
            "_alumno_id": str(d["alumno_id"]),
        })
    return resultado
