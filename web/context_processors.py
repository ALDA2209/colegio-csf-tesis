"""Context processor que agrega el rol del usuario logueado a todas las
plantillas del panel, para que base_panel.html sepa que menu lateral
mostrar sin que cada vista tenga que pasarlo a mano."""
from .auth import usuario_es_director, usuario_rol


def panel_rol(request):
    try:
        rol = usuario_rol(request)
    except Exception:
        rol = None
    try:
        es_director = usuario_es_director(request)
    except Exception:
        es_director = False
    return {"usuario_rol": rol, "es_director": es_director}
