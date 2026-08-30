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
    "rol": "personal",
    "activo": True,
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

# Roles que se pueden elegir desde el formulario público de registro (/registro/).
ROLES_PUBLICOS = ["personal", "familia"]


def _coleccion():
    return get_collection("usuarios")


def crear_usuario(username, password, nombre="", rol="personal"):
    """Crea (o reemplaza la contraseña de) un usuario del panel. Uso interno /
    por comando de administración: siempre queda activo de inmediato y con
    el correo marcado como confirmado (no pasa por el flujo de /registro/)."""
    coleccion = _coleccion()
    documento = {
        "username": username,
        "password_hash": make_password(password),
        "nombre": nombre or username,
        "rol": rol,
        "activo": True,
        "email_confirmado": True,
    }
    coleccion.update_one({"username": username}, {"$set": documento}, upsert=True)
    return documento


def registrar_usuario_publico(datos):
    """Registro público desde /registro/ (personal de la institución o familia/usuario).

    `datos` es un dict con: username, password, nombre, dni, email, rol.

    - La cuenta se crea con "email_confirmado": False y un token único; no
      puede iniciar sesión hasta que confirme su correo (ver confirmar_correo).
    - rol "familia" (padres / usuarios en general): una vez confirmado el
      correo, la cuenta ya puede iniciar sesión.
    - rol "personal" (personal de la institución): la cuenta se crea
      inactiva ("activo": False); aunque confirme el correo, sigue
      pendiente de aprobación desde el panel (ver aprobar_personal) hasta
      que un administrador la active.

    El DNI se guarda tal cual, como dato adicional; no se valida contra
    ninguna fuente externa.

    Devuelve el documento creado, o None si ya existe un usuario con ese
    username.
    """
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
        "rol": rol,
        "activo": rol != "personal",
        "fecha_registro": datetime.now(timezone.utc),
        "email_confirmado": False,
        "token_confirmacion": secrets.token_urlsafe(32),
    }
    resultado = coleccion.insert_one(documento)
    documento["_id"] = resultado.inserted_id
    return documento


def confirmar_correo(token):
    """Marca como confirmado el correo del usuario dueño de `token`.

    Devuelve el documento del usuario ya actualizado, o None si el token
    no corresponde a ningún registro pendiente de confirmación."""
    coleccion = _coleccion()
    usuario = coleccion.find_one({"token_confirmacion": token, "email_confirmado": False})
    if not usuario:
        return None
    coleccion.update_one({"_id": usuario["_id"]}, {"$set": {"email_confirmado": True}})
    return coleccion.find_one({"_id": usuario["_id"]})


def listar_pendientes_personal():
    """Cuentas de personal registradas desde /registro/ que ya confirmaron
    su correo pero todavía no fueron aprobadas por un administrador desde
    el panel."""
    return list(
        _coleccion()
        .find({"rol": "personal", "activo": False, "email_confirmado": True})
        .sort("fecha_registro", -1)
    )


def aprobar_personal(usuario_id):
    """Aprueba (activa) una cuenta de personal pendiente. Devuelve el
    documento ya actualizado, o None si no existe ese id."""
    coleccion = _coleccion()
    coleccion.update_one({"_id": ObjectId(usuario_id)}, {"$set": {"activo": True}})
    return coleccion.find_one({"_id": ObjectId(usuario_id)})


def autenticar(username, password):
    """Verifica credenciales contra la colección "usuarios".

    Devuelve:
    - el documento del usuario, si el usuario/contraseña son correctos y
      la cuenta ya está activa y con el correo confirmado;
    - la cadena "correo_no_confirmado", si las credenciales son correctas
      pero todavía no confirmó su correo (link del email de registro);
    - la cadena "pendiente", si el correo ya está confirmado pero la
      cuenta (personal de la institución) todavía no fue aprobada;
    - None, si el usuario no existe o la contraseña es incorrecta.
    """
    usuario = _coleccion().find_one({"username": username})
    if not usuario or not check_password(password, usuario.get("password_hash", "")):
        return None
    if not usuario.get("email_confirmado", True):
        return "correo_no_confirmado"
    if not usuario.get("activo", True):
        return "pendiente"
    return usuario


def iniciar_sesion(request, usuario):
    request.session[SESSION_KEY] = str(usuario["_id"])
    request.session["usuario_nombre"] = usuario.get("nombre", usuario["username"])
    request.session["usuario_rol"] = usuario.get("rol", "personal")


def cerrar_sesion(request):
    request.session.flush()


def usuario_actual(request):
    """Devuelve el nombre del usuario logueado, o None si no hay sesión."""
    if SESSION_KEY not in request.session:
        return None
    return request.session.get("usuario_nombre")


def usuario_rol(request):
    """Devuelve el rol del usuario logueado ("personal" o "familia"), o None."""
    if SESSION_KEY not in request.session:
        return None
    return request.session.get("usuario_rol", "personal")


def requiere_login(vista):
    """Decorador: protege una vista del panel, redirige a /panel/login/ si no hay sesión."""

    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if SESSION_KEY not in request.session:
            return redirect(f"{reverse('panel_login')}?siguiente={request.path}")
        return vista(request, *args, **kwargs)

    return envoltura
