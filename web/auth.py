from django.contrib import messages
"""
Login del personal — colección Mongo "usuarios".

No usa django.contrib.auth (que depende del ORM relacional). La sesión
se guarda en una cookie firmada (SESSION_ENGINE = signed_cookies, ver
settings.py), así que tampoco toca ninguna base de datos relacional.

Documento de usuario en Mongo:
{
    "_id": ObjectId(...),
    "username": "director",
    "password_hash": "pbkdf2_sha256$...",   # nunca se guarda en texto plano
    "nombre": "Nombre completo",
    "telefono": "Numero de celular",
    "rol": "personal" | "familia",
    "activo": True,             # aprobado por un administrador desde el panel
    "rechazado": False,         # el administrador lo rechazó explícitamente
    "email_confirmado": True,
    "token_confirmacion": None,
}
"""

import secrets
from datetime import datetime, timezone
from functools import wraps

from bson import ObjectId
from django.contrib.auth.hashers import check_password, make_password
from django.shortcuts import redirect
from django.urls import reverse

from .mongo import get_collection

SESSION_KEY = "usuario_id"

ROLES_PUBLICOS = ["personal", "familia"]


def _coleccion():
    return get_collection("usuarios")


def crear_usuario(username, password, nombre="", rol="personal"):
    coleccion = _coleccion()
    documento = {
        "username": username,
        "password_hash": make_password(password),
        "nombre": nombre or username,
        "rol": rol,
        "activo": True,
        "rechazado": False,
        "email_confirmado": True,
    }
    coleccion.update_one({"username": username}, {"$set": documento}, upsert=True)
    return documento


def registrar_usuario_publico(datos):
    username = (datos.get("username") or "").strip()
    rol = datos.get("rol") if datos.get("rol") in ROLES_PUBLICOS else "familia"

    coleccion = _coleccion()
    if not username or coleccion.find_one({"username": username}):
        return None

    documento = {
        "username": username,
        "password_hash": make_password(datos.get("password", "")),
        "nombre": (datos.get("nombre") or username).strip(),
        "dni": (datos.get("dni") or "").strip(),
        "email": (datos.get("email") or "").strip(),
        "telefono": (datos.get("telefono") or "").strip(),
        "rol": rol,
        "activo": False,
        "rechazado": False,
        "fecha_registro": datetime.now(timezone.utc),
        "email_confirmado": False,
        "token_confirmacion": secrets.token_urlsafe(32),
    }
    resultado = coleccion.insert_one(documento)
    documento["_id"] = resultado.inserted_id
    return documento


def confirmar_correo(token):
    coleccion = _coleccion()
    usuario = coleccion.find_one({"token_confirmacion": token, "email_confirmado": False})
    if not usuario:
        return None
    coleccion.update_one({"_id": usuario["_id"]}, {"$set": {"email_confirmado": True}})
    return coleccion.find_one({"_id": usuario["_id"]})


def listar_registros_pendientes():
    return list(
        _coleccion()
        .find({"activo": False, "rechazado": {"$ne": True}})
        .sort("fecha_registro", -1)
    )


def _coleccion_historial_matriculas():
    return get_collection("historial_matriculas")


def registrar_historial_matricula(usuario, decision, motivo="", hijos=None):
    documento = {
        "usuario_id": usuario["_id"],
        "nombre": usuario.get("nombre", ""),
        "username": usuario.get("username", ""),
        "email": usuario.get("email", ""),
        "rol": usuario.get("rol", ""),
        "decision": decision,
        "motivo": motivo,
        "hijos": hijos or [],
        "fecha": datetime.now(timezone.utc),
    }
    _coleccion_historial_matriculas().insert_one(documento)
    return documento


def armar_motivo_rechazo(motivo_base, detalle=""):
    """Motivo final del rechazo de una matricula: el motivo elegido en la lista
    y, si la persona escribio algo, su detalle a continuacion (max. 200
    caracteres)."""
    detalle = " ".join((detalle or "").split())[:200].rstrip(" .")
    if not detalle:
        return motivo_base
    return motivo_base.rstrip(" .") + ". " + detalle


def listar_historial_matriculas():
    return list(_coleccion_historial_matriculas().find().sort("fecha", -1))


def eliminar_historial_matricula(historial_id):
    """Elimina UNA fila del historial de inscripciones. Devuelve True si borro algo."""
    resultado = _coleccion_historial_matriculas().delete_one({"_id": ObjectId(historial_id)})
    return resultado.deleted_count > 0


def limpiar_historial_matriculas():
    """Vacia todo el historial de inscripciones. Devuelve cuantas filas borro."""
    return _coleccion_historial_matriculas().delete_many({}).deleted_count


def aprobar_registro(usuario_id):
    coleccion = _coleccion()
    coleccion.update_one({"_id": ObjectId(usuario_id)}, {"$set": {"activo": True, "email_confirmado": True}})
    return coleccion.find_one({"_id": ObjectId(usuario_id)})


def rechazar_registro(usuario_id):
    coleccion = _coleccion()
    coleccion.update_one({"_id": ObjectId(usuario_id)}, {"$set": {"rechazado": True}})
    return coleccion.find_one({"_id": ObjectId(usuario_id)})


def autenticar(username, password):
    usuario = _coleccion().find_one({"username": username})
    if not usuario or not check_password(password, usuario.get("password_hash", "")):
        return None
    if usuario.get("rechazado"):
        return "rechazado"
    if not usuario.get("activo", True):
        return "pendiente"
    if not usuario.get("email_confirmado", True):
        return "correo_no_confirmado"
    return usuario


def iniciar_sesion(request, usuario):
    request.session[SESSION_KEY] = str(usuario["_id"])
    request.session["usuario_nombre"] = usuario.get("nombre", usuario["username"])
    request.session["usuario_rol"] = usuario.get("rol", "personal")
    request.session["usuario_es_director"] = bool(usuario.get("es_director"))
    request.session["usuario_es_admin"] = bool(usuario.get("es_admin"))
    # Salon asignado al docente (campo opcional "salon" en usuarios). Sirve para
    # que en Registro de asistencia vea y marque solo a los ninos de su aula.
    request.session["usuario_salon"] = usuario.get("salon") or ""
    # Modo demostracion: al iniciar sesion siempre se parte de la vista real.
    for clave in ("demo_vista", "demo_salon", "demo_real"):
        request.session.pop(clave, None)


def cerrar_sesion(request):
    request.session.flush()


def usuario_actual(request):
    if SESSION_KEY not in request.session:
        return None
    return request.session.get("usuario_nombre")


def usuario_id_actual(request):
    if SESSION_KEY not in request.session:
        return None
    return request.session.get(SESSION_KEY)


def usuario_doc_actual(request):
    """El documento completo (Mongo) del usuario logueado, o None. Sirve
    para leer campos que no estan en la sesion (p. ej. el email), sin
    tener que guardarlos todos ahi."""
    usuario_id = usuario_id_actual(request)
    if not usuario_id:
        return None
    try:
        return _coleccion().find_one({"_id": ObjectId(usuario_id)})
    except Exception:
        return None


def usuario_rol(request):
    if SESSION_KEY not in request.session:
        return None
    return request.session.get("usuario_rol", "personal")


def requiere_login(vista):
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if SESSION_KEY not in request.session:
            return redirect(f"{reverse('panel_login')}?siguiente={request.path}")
        return vista(request, *args, **kwargs)
    return envoltura


def usuario_es_director(request):
    if SESSION_KEY not in request.session:
        return False
    return bool(request.session.get("usuario_es_director"))


def requiere_personal(vista):
    """Como requiere_login, pero ademas exige rol "personal" (docentes y
    direccion; no familias). Protege Registro de asistencia en el panel web,
    igual que requiere_personal_movil lo hace en el celular."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if SESSION_KEY not in request.session:
            return redirect(f"{reverse('panel_login')}?siguiente={request.path}")
        if request.session.get("usuario_rol", "personal") != "personal":
            messages.error(request, "Esta seccion es solo para el personal del colegio.")
            return redirect("panel_inicio")
        return vista(request, *args, **kwargs)

    return envoltura


def requiere_director(vista):
    """Como requiere_login, pero ademas exige es_director=True. Protege
    Convivencia escolar en el panel web, igual que requiere_director_movil
    lo hace en el celular."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if SESSION_KEY not in request.session:
            return redirect(f"{reverse('panel_login')}?siguiente={request.path}")
        if not request.session.get("usuario_es_director"):
            messages.error(request, "Esta seccion es solo para el director.")
            return redirect("panel_inicio")
        return vista(request, *args, **kwargs)

    return envoltura
