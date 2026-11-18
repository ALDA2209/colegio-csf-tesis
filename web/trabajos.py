"""
Trabajos: entregas de tareas y evidencias de alumnos que no pueden asistir.

Flujo:
1. El personal (direccion o docente) AUTORIZA a un alumno: motivo,
   indicaciones y, si quiere, una fecha limite.
2. Solo mientras la autorizacion esta vigente, la familia puede subir
   trabajos y evidencias de ese alumno.
3. El personal revisa cada entrega y deja un comentario.

Los archivos (foto, PDF o video corto) se guardan en MongoDB con GridFS,
porque el disco de Render se borra en cada despliegue. Solo se pueden ver
con la sesion iniciada: el personal ve todo; cada familia, lo de sus hijos.

Colecciones: trabajos_autorizaciones, trabajos_entregas y el bucket
trabajos_archivos (trabajos_archivos.files / trabajos_archivos.chunks).
"""
import io
import os
import re
from datetime import datetime, timedelta, timezone

import gridfs
from bson import ObjectId
from bson.errors import InvalidId
from PIL import Image, ImageOps, UnidentifiedImageError

from .mongo import get_collection, get_db

ZONA_PERU = timezone(timedelta(hours=-5))  # Peru no usa horario de verano

TIPOS = {"trabajo": "Tarea", "evidencia": "Evidencia"}
# "actividad" lo crea web/actividades.py (respuesta a una actividad para casa del
# salon); no se puede elegir en el formulario de inasistencia, por eso no esta en TIPOS.
TIPOS_TEXTO = {**TIPOS, "actividad": "Actividad"}
MAX_ARCHIVOS = 3
MAX_IMAGEN_BYTES = 10 * 1024 * 1024
MAX_PDF_BYTES = 8 * 1024 * 1024
MAX_VIDEO_BYTES = 15 * 1024 * 1024
LADO_MAX_IMAGEN = 1600  # las fotos se reducen a este tamano para ahorrar espacio

MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
MARCAS_HEIC = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1", b"avif"}


class TrabajoError(Exception):
    """Error pensado para mostrarse tal cual a la persona."""


def _autorizaciones():
    return get_collection("trabajos_autorizaciones")


def _entregas():
    return get_collection("trabajos_entregas")


def _archivos():
    return gridfs.GridFS(get_db(), collection="trabajos_archivos")


def hoy_peru():
    return datetime.now(ZONA_PERU).date()


def _oid(valor):
    try:
        return ObjectId(str(valor))
    except (InvalidId, TypeError):
        return None


def _fecha_texto(momento):
    if not momento:
        return ""
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    local = momento.astimezone(ZONA_PERU)
    return f"{local.day} {MESES[local.month - 1]}, {local:%H:%M}"


def _dia_texto(texto_iso):
    try:
        d = datetime.strptime(texto_iso, "%Y-%m-%d")
    except (TypeError, ValueError):
        return ""
    return f"{d.day} {MESES[d.month - 1]}"


def _tamano_texto(n):
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB"
    return f"{max(1, round(n / 1024))} KB"


def _nombre_alumno(doc):
    return f"{doc.get('nombre', '')} {doc.get('apellidos', '')}".strip() or "Alumno"


# ------------------------------------------------------------ autorizaciones
def _vigente(doc):
    if not doc or not doc.get("activa"):
        return False
    hasta = doc.get("hasta")
    return not hasta or hasta >= hoy_peru().isoformat()


def _autorizacion_publica(doc):
    hasta = doc.get("hasta")
    return {
        "id": str(doc["_id"]),
        "alumno_id": str(doc["alumno_id"]),
        "alumno_nombre": doc.get("alumno_nombre", ""),
        "motivo": doc.get("motivo", ""),
        "indicaciones": doc.get("indicaciones", ""),
        "hasta": hasta or "",
        "hasta_texto": _dia_texto(hasta) if hasta else "",
        "por": doc.get("creada_por_nombre", ""),
        "fecha": _fecha_texto(doc.get("creada_en")),
    }


def autorizar(alumno_id, personal_id, personal_nombre, motivo="", indicaciones="", hasta=""):
    """Autoriza a un alumno aprobado a recibir entregas. Reemplaza la autorizacion anterior."""
    oid = _oid(alumno_id)
    alumno = get_collection("alumnos").find_one({"_id": oid}) if oid else None
    if not alumno or alumno.get("estado") != "aprobado":
        raise TrabajoError("Elige un alumno matriculado.")
    hasta = (hasta or "").strip()
    if hasta:
        try:
            limite = datetime.strptime(hasta, "%Y-%m-%d").date()
        except ValueError:
            raise TrabajoError("La fecha límite no es válida.")
        if limite < hoy_peru():
            raise TrabajoError("La fecha límite ya pasó.")
    ahora = datetime.now(timezone.utc)
    _autorizaciones().update_many(
        {"alumno_id": oid, "activa": True},
        {"$set": {"activa": False, "revocada_en": ahora}},
    )
    documento = {
        "alumno_id": oid,
        "alumno_nombre": _nombre_alumno(alumno),
        "motivo": (motivo or "").strip()[:200],
        "indicaciones": (indicaciones or "").strip()[:1000],
        "hasta": hasta or None,
        "activa": True,
        "creada_por": _oid(personal_id),
        "creada_por_nombre": personal_nombre or "",
        "creada_en": ahora,
    }
    documento["_id"] = _autorizaciones().insert_one(documento).inserted_id
    return documento


def revocar(autorizacion_id):
    oid = _oid(autorizacion_id)
    if not oid:
        return 0
    return _autorizaciones().update_one(
        {"_id": oid, "activa": True},
        {"$set": {"activa": False, "revocada_en": datetime.now(timezone.utc)}},
    ).modified_count


def listar_autorizaciones_vigentes():
    docs = [d for d in _autorizaciones().find({"activa": True}).sort("creada_en", -1) if _vigente(d)]
    return [_autorizacion_publica(d) for d in docs]


def autorizaciones_de_alumnos(alumno_ids):
    """{alumno_id (texto): autorizacion publica vigente} para esos alumnos."""
    oids = [o for o in (_oid(i) for i in alumno_ids) if o]
    resultado = {}
    if not oids:
        return resultado
    for d in _autorizaciones().find({"alumno_id": {"$in": oids}, "activa": True}).sort("creada_en", 1):
        if _vigente(d):
            resultado[str(d["alumno_id"])] = _autorizacion_publica(d)
    return resultado


# ----------------------------------------------------------------- archivos
def _detectar(datos):
    """Tipo real del archivo segun sus primeros bytes (no se confia en la extension)."""
    if datos[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if datos[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "image/webp"
    if datos[:5] == b"%PDF-":
        return "application/pdf"
    if datos[:4] == b"\x1a\x45\xdf\xa3":
        return "video/webm"
    if datos[4:8] == b"ftyp":
        marca = datos[8:12]
        if marca in MARCAS_HEIC:
            return "image/heic"
        return "video/quicktime" if marca == b"qt  " else "video/mp4"
    return None


def _nombre_limpio(nombre, extension):
    base = os.path.splitext(os.path.basename(nombre or ""))[0]
    base = re.sub(r"[^\w\- ]", "", base, flags=re.UNICODE).strip()[:60] or "archivo"
    return base + extension


def _preparar_imagen(datos, nombre):
    try:
        imagen = Image.open(io.BytesIO(datos))
        imagen.load()
    except (UnidentifiedImageError, OSError, ValueError):
        raise TrabajoError(f"'{nombre}' no es una imagen válida.")
    imagen = ImageOps.exif_transpose(imagen)
    if imagen.mode in ("RGBA", "LA", "P"):
        imagen = imagen.convert("RGBA")
        fondo = Image.new("RGB", imagen.size, (255, 255, 255))
        fondo.paste(imagen, mask=imagen.split()[-1])
        imagen = fondo
    else:
        imagen = imagen.convert("RGB")
    imagen.thumbnail((LADO_MAX_IMAGEN, LADO_MAX_IMAGEN))
    salida = io.BytesIO()
    imagen.save(salida, "JPEG", quality=85, optimize=True)
    return salida.getvalue()


def preparar_archivo(nombre, datos):
    """Valida un archivo subido. Devuelve (nombre_final, mime, bytes). Lanza TrabajoError."""
    if not datos:
        raise TrabajoError(f"'{nombre}' está vacío.")
    mime = _detectar(datos)
    if mime == "image/heic":
        raise TrabajoError(
            f"'{nombre}' está en formato HEIC (fotos de iPhone). "
            "Cambia la cámara a 'Más compatible' o envía la foto como JPG."
        )
    if mime in ("image/jpeg", "image/png", "image/webp"):
        if len(datos) > MAX_IMAGEN_BYTES:
            raise TrabajoError(f"'{nombre}' pesa más de {MAX_IMAGEN_BYTES // (1024 * 1024)} MB.")
        return _nombre_limpio(nombre, ".jpg"), "image/jpeg", _preparar_imagen(datos, nombre)
    if mime == "application/pdf":
        if len(datos) > MAX_PDF_BYTES:
            raise TrabajoError(f"'{nombre}' pesa más de {MAX_PDF_BYTES // (1024 * 1024)} MB.")
        return _nombre_limpio(nombre, ".pdf"), mime, datos
    if mime in ("video/mp4", "video/quicktime", "video/webm"):
        if len(datos) > MAX_VIDEO_BYTES:
            raise TrabajoError(f"'{nombre}' pesa más de {MAX_VIDEO_BYTES // (1024 * 1024)} MB.")
        extension = {"video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm"}[mime]
        return _nombre_limpio(nombre, extension), mime, datos
    raise TrabajoError(
        f"'{nombre}' no es un tipo permitido. Usa foto (JPG, PNG, WEBP), PDF o video corto (MP4, MOV, WEBM)."
    )


# ----------------------------------------------------------------- entregas
def _entrega_publica(doc):
    archivos = []
    for i, a in enumerate(doc.get("archivos", [])):
        mime = a.get("mime", "")
        archivos.append({
            "indice": i,
            "nombre": a.get("nombre", "archivo"),
            "mime": mime,
            "es_imagen": mime.startswith("image/"),
            "es_video": mime.startswith("video/"),
            "es_pdf": mime == "application/pdf",
            "tamano": _tamano_texto(a.get("size", 0)),
        })
    return {
        "id": str(doc["_id"]),
        "alumno_id": str(doc.get("alumno_id", "")),
        "alumno_nombre": doc.get("alumno_nombre", ""),
        "padre_nombre": doc.get("padre_nombre", ""),
        "tipo": doc.get("tipo", "trabajo"),
        "tipo_texto": TIPOS_TEXTO.get(doc.get("tipo"), "Tarea"),
        "actividad_id": str(doc["actividad_id"]) if doc.get("actividad_id") else "",
        "titulo": doc.get("titulo", ""),
        "descripcion": doc.get("descripcion", ""),
        "fecha": _fecha_texto(doc.get("fecha")),
        "estado": doc.get("estado", "pendiente"),
        "comentario": doc.get("comentario", ""),
        "revisado_por": doc.get("revisado_por_nombre", ""),
        "revisado_en": _fecha_texto(doc.get("revisado_en")),
        "archivos": archivos,
    }


def guardar_preparados(preparados):
    """Guarda en GridFS archivos ya validados con preparar_archivo: [(nombre, mime, bytes)].
    Si uno falla, borra los que ya subio. Devuelve los datos para guardar en el documento."""
    bucket = _archivos()
    guardados = []
    try:
        for nombre, mime, datos in preparados:
            file_id = bucket.put(datos, filename=nombre, content_type=mime)
            guardados.append({"file_id": file_id, "nombre": nombre, "mime": mime, "size": len(datos)})
    except Exception:
        for g in guardados:
            bucket.delete(g["file_id"])
        raise TrabajoError("No se pudo guardar el archivo. Intenta de nuevo.")
    return guardados


def guardar_entrega(alumno, padre_id, padre_nombre, tipo, titulo, descripcion, archivos):
    """
    Guarda un trabajo o evidencia. `alumno` es el documento del alumno; quien llama
    ya comprobo que es hijo aprobado de ese padre. `archivos` es una lista de
    (nombre, bytes). Lanza TrabajoError si algo no cumple.
    """
    if not autorizaciones_de_alumnos([alumno["_id"]]):
        raise TrabajoError("El colegio todavía no autorizó entregas para este alumno.")
    if tipo not in TIPOS:
        raise TrabajoError("Elige si es una tarea o una evidencia.")
    es_evidencia = tipo == "evidencia"
    titulo = (titulo or "").strip()
    if es_evidencia:
        titulo = ""  # la evidencia no lleva titulo: ya esta en la tarea
    elif not titulo:
        raise TrabajoError("Escribe un título corto (por ejemplo: Ficha de colores).")
    descripcion = (descripcion or "").strip()
    if len(descripcion) > 1000:
        raise TrabajoError("La descripción es muy larga (máximo 1000 letras).")
    if not archivos:
        raise TrabajoError(
            "Adjunta al menos una foto o un video." if es_evidencia
            else "Adjunta al menos un archivo (foto, PDF o video)."
        )
    if len(archivos) > MAX_ARCHIVOS:
        raise TrabajoError(f"Puedes adjuntar hasta {MAX_ARCHIVOS} archivos por envío.")

    preparados = [preparar_archivo(nombre, datos) for nombre, datos in archivos]  # valida todo antes de guardar
    if es_evidencia and any(mime == "application/pdf" for _n, mime, _d in preparados):
        raise TrabajoError("En la evidencia sube solo fotos o videos. Los PDF van en la tarea.")

    bucket = _archivos()
    guardados = []
    try:
        for nombre, mime, datos in preparados:
            file_id = bucket.put(datos, filename=nombre, content_type=mime)
            guardados.append({"file_id": file_id, "nombre": nombre, "mime": mime, "size": len(datos)})
    except Exception:
        for g in guardados:
            bucket.delete(g["file_id"])
        raise TrabajoError("No se pudo guardar el archivo. Intenta de nuevo.")

    documento = {
        "alumno_id": alumno["_id"],
        "alumno_nombre": _nombre_alumno(alumno),
        "padre_id": _oid(padre_id),
        "padre_nombre": padre_nombre or "",
        "tipo": tipo,
        "titulo": titulo[:120],
        "descripcion": descripcion,
        "archivos": guardados,
        "fecha": datetime.now(timezone.utc),
        "estado": "pendiente",
        "comentario": "",
    }
    documento["_id"] = _entregas().insert_one(documento).inserted_id
    return documento


def contar_entregas(sin_actividad=False):
    """(pendientes, revisadas). Con sin_actividad=True no cuenta las respuestas a
    actividades para casa (esas se cuentan en web/actividades.py)."""
    base = {"actividad_id": {"$exists": False}} if sin_actividad else {}
    revisadas = _entregas().count_documents({**base, "estado": "revisado"})
    return _entregas().count_documents(base) - revisadas, revisadas


def listar_entregas(estado=None, padre_id=None, limite=100, actividad_id=None, sin_actividad=False):
    filtro = {}
    if estado == "revisado":
        filtro["estado"] = "revisado"
    elif estado == "pendiente":
        filtro["estado"] = {"$ne": "revisado"}
    if padre_id is not None:
        filtro["padre_id"] = _oid(padre_id)
    if actividad_id is not None:
        filtro["actividad_id"] = _oid(actividad_id)
    elif sin_actividad:
        filtro["actividad_id"] = {"$exists": False}
    return [_entrega_publica(d) for d in _entregas().find(filtro).sort("fecha", -1).limit(limite)]


def obtener_entrega(entrega_id):
    oid = _oid(entrega_id)
    return _entregas().find_one({"_id": oid}) if oid else None


def marcar_revisado(entrega_id, personal_id, personal_nombre, comentario=""):
    oid = _oid(entrega_id)
    if not oid:
        return 0
    return _entregas().update_one(
        {"_id": oid},
        {"$set": {
            "estado": "revisado",
            "comentario": (comentario or "").strip()[:1000],
            "revisado_por": _oid(personal_id),
            "revisado_por_nombre": personal_nombre or "",
            "revisado_en": datetime.now(timezone.utc),
        }},
    ).modified_count


def borrar_entrega(entrega_id, padre_id=None):
    """
    Borra una entrega y sus archivos. Con padre_id (familia) solo borra una entrega
    propia que todavia no fue revisada. Devuelve cuantas borro (0 o 1).
    """
    entrega = obtener_entrega(entrega_id)
    if not entrega:
        return 0
    if padre_id is not None:
        if entrega.get("padre_id") != _oid(padre_id) or entrega.get("estado") == "revisado":
            return 0
    bucket = _archivos()
    for a in entrega.get("archivos", []):
        try:
            bucket.delete(a["file_id"])
        except Exception:
            pass
    return _entregas().delete_one({"_id": entrega["_id"]}).deleted_count


def leer_archivo(entrega, indice):
    """(bytes, nombre, mime) del archivo `indice` de la entrega, o None."""
    archivos = entrega.get("archivos", [])
    if not (0 <= indice < len(archivos)):
        return None
    a = archivos[indice]
    try:
        datos = _archivos().get(a["file_id"]).read()
    except Exception:
        return None
    return datos, a.get("nombre", "archivo"), a.get("mime", "application/octet-stream")
