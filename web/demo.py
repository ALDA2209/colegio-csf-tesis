"""Modo demostracion ("Ver como") del panel web.

Solo para la cuenta Admin (campo es_admin en Mongo). Permite mirar el panel
como Directora, como uno de tres docentes simulados (cada uno con su salon)
o como la familia de ejemplo, sin cerrar sesion ni recordar otras claves.

Es una SIMULACION DE VISTA: por dentro sigue siendo la misma cuenta. No
reemplaza a un control de permisos real por docente.
"""
import re

from bson import ObjectId
from django.contrib import messages
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods

from .auth import SESSION_KEY, requiere_login
from .mongo import get_collection

# clave -> (nombre mostrado, salon, etiqueta del selector)
DOCENTES_DEMO = {
    "mariano": ("Prof. Mariano", "4 años", "Rol: Docente · Mariano (4 años)"),
    "rosa": ("Profa. Rosa", "5 años", "Rol: Docente · Rosa (5 años)"),
    "carmen": ("Profa. Carmen", "Cuna", "Rol: Docente · Carmen (Cuna)"),
}

SALONES = ["Cuna", "4 años", "5 años"]


def opciones_selector():
    opciones = [("directora", "Rol: Directora")]
    opciones += [(k, v[2]) for k, v in DOCENTES_DEMO.items()]
    opciones.append(("familia", "Rol: Familia"))
    return opciones


def salon_por_edad(edad):
    """Salon de una edad: 3 años o menos -> Cuna, 4 -> 4 años, 5 o mas -> 5 años."""
    try:
        edad = int(edad)
    except (TypeError, ValueError):
        return None
    if edad <= 3:
        return "Cuna"
    if edad == 4:
        return "4 años"
    return "5 años"


def es_admin(request):
    return bool(request.session.get("usuario_es_admin")) and SESSION_KEY in request.session


def salon_demo(request):
    """Salon del docente simulado activo, o None si no hay docente simulado."""
    return request.session.get("demo_salon") or None


def puede_marcar_registro_web(request):
    """Marca el Registro de asistencia (ML) quien esta cerca de los ninos: el
    docente (real o simulado). La direccion solo consulta su historial."""
    if request.session.get("usuario_rol", "personal") != "personal":
        return False
    return bool(request.session.get("demo_salon")) or not request.session.get("usuario_es_director")


def puede_marcar_registro_movil(request):
    """Igual que puede_marcar_registro_web, para la API de la app movil."""
    usuario = request.usuario_movil
    if usuario.get("rol") != "personal":
        return False
    return bool(getattr(request, "demo_salon", "")) or not usuario.get("es_director")


def salon_registro_web(request):
    """Salon cuyos alumnos puede ver y marcar quien usa Registro de asistencia.

    - Docente simulado (modo demostracion): su salon.
    - Docente real: el salon asignado a su cuenta (campo "salon" en usuarios).
    - Direccion, o docente sin salon asignado: None (ve a todos los alumnos).
    """
    if request.session.get("demo_salon"):
        return request.session["demo_salon"]
    if request.session.get("usuario_es_director"):
        return None
    # Se lee de la base (no solo de la sesion) para que un cambio hecho en
    # "Docentes y salones" se aplique de inmediato, sin cerrar sesion.
    try:
        usuario = get_collection("usuarios").find_one(
            {"_id": ObjectId(request.session.get(SESSION_KEY))}, {"salon": 1}
        )
        if usuario is not None:
            return usuario.get("salon") or None
    except Exception:
        pass
    return request.session.get("usuario_salon") or None


def salon_registro_movil(request):
    """Igual que salon_registro_web, pero para la API de la app movil."""
    if getattr(request, "demo_salon", ""):
        return request.demo_salon
    usuario = request.usuario_movil
    if usuario.get("es_director"):
        return None
    return usuario.get("salon") or None


def resumen_por_salon(alumnos, riesgo_completo):
    """Para la direccion: un resumen por salon (alumnos, asistencias de hoy y
    riesgo alto/medio), para ver cada aula por separado ademas del total."""
    from . import alumnos as al

    inicio, fin = al._rango_dia_utc(0)
    entradas_hoy = {
        str(i) for i in al._coleccion_eventos().distinct(
            "alumno_id", {"tipo": "entrada", "timestamp": {"$gte": inicio, "$lt": fin}}
        )
    }
    nombre_a_salon = {}
    por_salon = {}
    for a in alumnos:
        salon = a.get("salon") or "Sin salón"
        nombre = f"{a.get('nombre', '')} {a.get('apellidos', '')}".strip()
        nombre_a_salon[nombre] = salon
        fila = por_salon.setdefault(salon, {"salon": salon, "total_alumnos": 0, "asistencias_hoy": 0,
                                            "riesgo_alto": 0, "riesgo_medio": 0})
        fila["total_alumnos"] += 1
        if str(a["_id"]) in entradas_hoy:
            fila["asistencias_hoy"] += 1
    for r in riesgo_completo:
        fila = por_salon.get(nombre_a_salon.get(r.get("alumno")))
        if fila is None:
            continue
        if r.get("riesgo") == "Alto":
            fila["riesgo_alto"] += 1
        elif r.get("riesgo") == "Medio":
            fila["riesgo_medio"] += 1
    try:
        from .convivencia import contar_alertas_por_salon
        conv = contar_alertas_por_salon()
    except Exception as exc:
        print(f"[dashboard-debug] convivencia por salon fallo: {type(exc).__name__}: {exc}")
        conv = {}
    for fila in por_salon.values():
        con, sin = conv.get(fila["salon"], (0, 0))
        fila["convivencia_alerta"] = con
        fila["convivencia_sin_alerta"] = sin
    orden = SALONES + ["Sin salón"]
    return sorted(por_salon.values(), key=lambda f: orden.index(f["salon"]) if f["salon"] in orden else len(orden))


def salon_para_guardar(salon_alcance, salon_elegido=""):
    """Salon con el que se etiqueta un analisis de Convivencia: el del docente
    (no puede elegir otro) o, para la direccion, el que elija en el formulario
    (solo si es un salon valido). Devuelve None si no hay ninguno."""
    if salon_alcance:
        return salon_alcance
    return salon_elegido if salon_elegido in SALONES else None


def alumnos_del_registro(alumnos, salon):
    """Deja solo los alumnos de ese salon (o todos si salon es None)."""
    if not salon:
        return alumnos
    return [a for a in alumnos if a.get("salon") == salon]


def nombres_alumnos_del_salon(salon):
    """Conjunto de 'nombre apellidos' de los alumnos aprobados de ese salon."""
    filas = get_collection("alumnos").find({"estado": "aprobado", "salon": salon})
    return {f"{a.get('nombre', '')} {a.get('apellidos', '')}".strip() for a in filas}


def _familia_demo():
    """Cuenta de familia de ejemplo (Aldahir Silva, padre de Alda Silva)."""
    usuarios = get_collection("usuarios")
    padre = usuarios.find_one({"rol": "familia", "nombre": re.compile(r"^\s*aldahir\s+silva\s*$", re.I)})
    if padre:
        return padre
    alumno = get_collection("alumnos").find_one(
        {"nombre": re.compile(r"^\s*alda\s*$", re.I), "apellidos": re.compile(r"silva", re.I)}
    )
    if alumno and alumno.get("padre_id"):
        return usuarios.find_one({"_id": alumno["padre_id"], "rol": "familia"})
    return None


def _guardar_real(request):
    if "demo_real" not in request.session:
        request.session["demo_real"] = {
            "id": request.session.get(SESSION_KEY),
            "nombre": request.session.get("usuario_nombre"),
            "rol": request.session.get("usuario_rol", "personal"),
            "es_director": bool(request.session.get("usuario_es_director")),
        }


def _restaurar_real(request):
    real = request.session.get("demo_real")
    if real:
        request.session[SESSION_KEY] = real["id"]
        request.session["usuario_nombre"] = real["nombre"]
        request.session["usuario_rol"] = real["rol"]
        request.session["usuario_es_director"] = real["es_director"]


@requiere_login
@require_http_methods(["POST"])
def panel_ver_como(request):
    if not es_admin(request):
        messages.error(request, "Esta opcion es solo para el administrador.")
        return redirect("panel_inicio")

    vista = request.POST.get("vista", "directora")
    _guardar_real(request)

    if vista == "familia":
        familia = _familia_demo()
        if not familia:
            messages.error(request, "No se encontro la familia de ejemplo (Aldahir Silva).")
            return redirect("panel_inicio")
        request.session[SESSION_KEY] = str(familia["_id"])
        request.session["usuario_nombre"] = familia.get("nombre", "Familia")
        request.session["usuario_rol"] = "familia"
        request.session["usuario_es_director"] = False
        request.session["demo_salon"] = ""
    elif vista in DOCENTES_DEMO:
        nombre, salon, _etiqueta = DOCENTES_DEMO[vista]
        _restaurar_real(request)
        request.session["usuario_nombre"] = nombre
        request.session["usuario_rol"] = "personal"
        request.session["usuario_es_director"] = False
        request.session["demo_salon"] = salon
    else:
        vista = "directora"
        _restaurar_real(request)
        request.session["demo_salon"] = ""

    request.session["demo_vista"] = vista
    return redirect("panel_inicio")


def resumen_dashboard_salon(salon):
    """Igual que movil.resumen_dashboard(), pero con alumnos, asistencias,
    actividad de alumnos y riesgo solo del salon indicado. El timbre sigue
    siendo general porque suena para toda la institucion."""
    from datetime import datetime, timedelta

    from . import alumnos as al
    from . import timbre as tb
    from .convivencia import contar_alertas
    from .ml_asistencia import riesgo_inasistencia_alumnos

    ids = [a["_id"] for a in get_collection("alumnos").find({"estado": "aprobado", "salon": salon})]
    eventos = al._coleccion_eventos()

    inicio, fin = al._rango_dia_utc(0)
    asistencias_hoy = len(eventos.distinct(
        "alumno_id",
        {"tipo": "entrada", "alumno_id": {"$in": ids}, "timestamp": {"$gte": inicio, "$lt": fin}},
    ))

    serie_asistencias = []
    for dias_atras in range(6, -1, -1):
        i, f = al._rango_dia_utc(dias_atras)
        fecha = (datetime.now(al._ZONA_PERU) - timedelta(days=dias_atras)).strftime("%Y-%m-%d")
        total = eventos.count_documents(
            {"tipo": "entrada", "alumno_id": {"$in": ids}, "timestamp": {"$gte": i, "$lt": f}}
        )
        serie_asistencias.append({"fecha": fecha, "total": total})

    propios = {str(i) for i in ids}
    recientes = [
        r for r in al.eventos_recientes_alumnos(200)
        if r.get("_alumno_id") in propios
    ][:20]
    # Actividad en vivo del docente: solo los toques de los alumnos de su salon
    # (el timbre es de toda la institucion y lo ve la direccion).
    registros = recientes
    registros.sort(key=lambda r: r["_timestamp_orden"], reverse=True)
    registros = registros[:20]
    for r in registros:
        r.pop("_timestamp_orden", None)
        r.pop("_alumno_id", None)

    nombres = nombres_alumnos_del_salon(salon)
    riesgo = [r for r in riesgo_inasistencia_alumnos(limite=None) if r.get("alumno") in nombres]

    try:
        con_alerta, sin_alerta = contar_alertas(salon)
    except Exception as exc:
        print(f"[dashboard-debug] contar_alertas fallo: {type(exc).__name__}: {exc}")
        con_alerta, sin_alerta = 0, 0

    return {
        "total_alumnos": len(ids),
        "asistencias_hoy": asistencias_hoy,
        "eventos_timbre_hoy": tb.eventos_timbre_hoy_total(),
        "serie_asistencias": serie_asistencias,
        "serie_timbre": tb.serie_timbre_ultimos_7_dias(),
        "registros": registros,
        "riesgo_alumnos": riesgo[:10],
        "riesgo_resumen": {
            "alto": sum(1 for r in riesgo if r["riesgo"] == "Alto"),
            "medio": sum(1 for r in riesgo if r["riesgo"] == "Medio"),
        },
        # Convivencia es independiente por salon; el timbre sigue siendo general
        # porque suena para toda la institucion.
        "convivencia_resumen": {
            "alerta": con_alerta,
            "sin_alerta": sin_alerta,
        },
    }


def vista_efectiva_movil(usuario):
    """Modo demostracion para la app movil.

    Devuelve (usuario_efectivo, salon, vista). Solo cambia algo si la cuenta es
    admin y tiene una vista guardada (campo demo_vista en Mongo). Igual que en
    la web, es una simulacion de vista: por dentro sigue siendo la misma cuenta.
    """
    vista = (usuario.get("demo_vista") or "") if usuario.get("es_admin") else ""
    if not vista or vista == "directora":
        return usuario, "", vista
    if vista == "familia":
        familia = _familia_demo()
        if not familia:
            return usuario, "", ""
        efectivo = dict(familia)
        efectivo["es_admin"] = True  # para que la app siga mostrando el selector
        return efectivo, "", "familia"
    if vista in DOCENTES_DEMO:
        nombre, salon, _etiqueta = DOCENTES_DEMO[vista]
        efectivo = dict(usuario)
        efectivo.update({"nombre": nombre, "rol": "personal", "es_director": False})
        return efectivo, salon, vista
    return usuario, "", ""


def hay_familia_demo():
    return _familia_demo() is not None
