"""Historiales de consulta del panel (R.A.: docentes; C.E.: solo director), con los mismos nombres
que en la app movil:

- Historial de R.A.: como quedo el Registro de asistencia en cada dia.
- Historial de C.E.: todo lo que analizo la camara en vivo de Convivencia
  escolar, con y sin alerta (lo que no tuvo novedad se borra solo a los 7 dias).
"""
from datetime import datetime

from django.shortcuts import render

from . import convivencia
from .alumnos import alumnos_aprobados
from .auth import requiere_personal, usuario_actual
from .demo import SALONES, alumnos_del_registro, puede_marcar_registro_web, salon_registro_web
from .registro_ml import ESTADOS_LABELS, listar_registro_fecha, resumen_por_fechas


def _fecha_txt(fecha_iso):
    y, m, d = fecha_iso.split("-")
    return f"{d}/{m}/{y}"


@requiere_personal
def panel_historial_ra(request):
    salon = salon_registro_web(request)
    alumnos = alumnos_del_registro(alumnos_aprobados(), salon)
    fechas = resumen_por_fechas(alumnos_ids=[a["_id"] for a in alumnos])
    elegida = request.GET.get("fecha", "")
    validas = {f["fecha"] for f in fechas}
    if elegida not in validas:
        elegida = fechas[0]["fecha"] if fechas else ""

    filas = []
    if elegida:
        fecha = datetime.strptime(elegida, "%Y-%m-%d").date()
        registros = listar_registro_fecha(fecha, [a["_id"] for a in alumnos])
        def _orden_salon(a):
            s = a.get("salon") or ""
            return (SALONES.index(s) if s in SALONES else len(SALONES), a.get("nombre", ""))

        for a in sorted(alumnos, key=_orden_salon):
            reg = registros.get(a["_id"])
            estado = reg["estado"] if reg else None
            filas.append({
                "salon": a.get("salon") or "Sin salón",
                "nombre": f"{a.get('nombre', '')} {a.get('apellidos', '')}".strip(),
                "estado": estado or "sin_marcar",
                "etiqueta": ESTADOS_LABELS.get(estado, "Sin marcar"),
            })

    contexto = {
        "usuario_nombre": usuario_actual(request),
        "salon": salon,
        "puede_marcar": puede_marcar_registro_web(request),
        "fechas": [{**f, "fecha_txt": _fecha_txt(f["fecha"])} for f in fechas],
        "elegida": elegida,
        "elegida_txt": _fecha_txt(elegida) if elegida else "",
        "resumen": next((f for f in fechas if f["fecha"] == elegida), None),
        "filas": filas,
    }
    return render(request, "panel/historial_ra.html", contexto)


@requiere_personal
def panel_historial_ce(request):
    """Docente: solo el de su aula. Direccion: todos, con el salon de cada registro
    y un filtro para ver un salon a la vez (?salon=)."""
    salon = salon_registro_web(request)
    salon_filtro = salon
    if not salon:
        pedido = request.GET.get("salon", "")
        salon_filtro = pedido if pedido in convivencia.salones_con_orden() else None
    filtro = request.GET.get("filtro", "todos")
    if filtro not in convivencia.FILTROS_COMPLETO:
        filtro = "todos"
    try:
        registros = convivencia.listar_registro_vivo(filtro, salon=salon_filtro)
        total, con_novedad, sin_novedad = convivencia.contar_registro_vivo(salon_filtro)
    except Exception as error:
        print(f"[convivencia-debug] historial C.E. fallo: {type(error).__name__}: {error}")
        registros, total, con_novedad, sin_novedad = [], 0, 0, 0
    contexto = {
        "usuario_nombre": usuario_actual(request),
        "filtro": filtro,
        "salon": salon,
        "salon_filtro": salon_filtro or "",
        "salones_filtro": convivencia.salones_con_orden(),
        "registros": registros,
        "total": total,
        "n_alertas": con_novedad,
        "n_sin_novedad": sin_novedad,
        "dias": convivencia.DIAS_SIN_NOVEDAD,
    }
    return render(request, "panel/historial_ce.html", contexto)
