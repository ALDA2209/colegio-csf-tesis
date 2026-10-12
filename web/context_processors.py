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
    hijos_menu, hijos_menu_mas = _hijos_menu(request, rol)
    return {
        "usuario_rol": rol,
        "es_director": es_director,
        "hijos_menu": hijos_menu,
        "hijos_menu_mas": hijos_menu_mas,
    }


def _hijos_menu(request, rol, maximo=4):
    """Lista corta de hijos para el menu lateral de Familia (solo dentro del panel)."""
    if rol != "familia" or not request.path.startswith("/panel"):
        return [], 0
    try:
        from .alumnos import alumnos_de_padre
        from .auth import usuario_id_actual

        hijos = alumnos_de_padre(usuario_id_actual(request))
    except Exception:
        return [], 0
    etiquetas = {"aprobado": ("Activo", "ok"), "pendiente": ("Pendiente", "pend")}
    filas = []
    for h in hijos:
        nombre = ((h.get("nombre") or "") + " " + (h.get("apellidos") or "")).strip() or "Sin nombre"
        texto, clase = etiquetas.get(h.get("estado"), ((h.get("estado") or "").capitalize(), "otro"))
        filas.append({"inicial": nombre[:1].upper(), "nombre": nombre, "estado": texto, "clase": clase})
    return filas[:maximo], max(len(filas) - maximo, 0)
