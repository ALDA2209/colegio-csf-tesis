"""Historiales de consulta del panel (R.A.: docentes; C.E.: solo director), con los mismos nombres
que en la app movil:

- Historial de R.A.: como quedo el Registro de asistencia en cada dia.
- Historial de C.E.: todo lo que analizo la camara en vivo de Convivencia
  escolar, con y sin alerta (lo que no tuvo novedad se borra solo a los 7 dias).
"""
from datetime import date, datetime, timedelta, timezone

from django.http import HttpResponse
from django.shortcuts import render

from . import convivencia
from .alumnos import alumnos_aprobados
from .auth import requiere_personal, usuario_actual
from .demo import SALONES, alumnos_del_registro, puede_marcar_registro_web, salon_registro_web
from .registro_ml import (
    ESTADOS_LABELS,
    fecha_hoy_peru,
    listar_registro_fecha,
    obtener_registros_mes,
    resumen_por_fechas,
)
from .reporte_asistencia import generar_pdf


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
        **_contexto_pdf_mes(salon),
    }
    return render(request, "panel/historial_ra.html", contexto)


def _contexto_pdf_mes(salon):
    """Datos para el recuadro "Descargar PDF del mes" (mes de hoy por defecto;
    la direccion, que ve todos los salones, puede elegir uno)."""
    hoy = fecha_hoy_peru()
    return {
        "pdf_mes": f"{hoy.year}-{hoy.month:02d}",
        "pdf_salones": [] if salon else SALONES,
    }


def _mes_pedido(texto, hoy):
    """Lee "AAAA-MM"; si no es valido o es un mes futuro, usa el mes de hoy."""
    try:
        anio, mes = (int(x) for x in texto.split("-"))
        date(anio, mes, 1)
    except (ValueError, AttributeError):
        return hoy.year, hoy.month
    if (anio, mes) > (hoy.year, hoy.month):
        return hoy.year, hoy.month
    return anio, mes


@requiere_personal
def panel_asistencia_pdf(request):
    """PDF mensual de la lista de asistencia. El docente baja el de su aula; la
    direccion puede elegir un aula o bajar todas (una hoja por aula)."""
    hoy = fecha_hoy_peru()
    anio, mes = _mes_pedido(request.GET.get("mes", ""), hoy)
    salon = salon_registro_web(request)
    if not salon:
        pedido = request.GET.get("salon", "")
        salon = pedido if pedido in SALONES else None

    por_salon = {}
    for a in alumnos_aprobados():
        por_salon.setdefault(a.get("salon") or "Sin salón", []).append(a)
    orden = SALONES + ["Sin salón"]
    nombres = [salon] if salon else [s for s in orden if s in por_salon]
    if not nombres:
        nombres = [SALONES[0]]

    secciones = []
    for nombre in nombres:
        alumnos = sorted(
            por_salon.get(nombre, []),
            key=lambda a: (a.get("apellidos", "").lower(), a.get("nombre", "").lower()),
        )
        registros = obtener_registros_mes([a["_id"] for a in alumnos], anio, mes) if alumnos else {}
        secciones.append({"salon": nombre, "alumnos": alumnos, "registros": registros})

    zona = timezone(timedelta(hours=-5))
    generado = datetime.now(zona).strftime("%d/%m/%Y %H:%M")
    pdf = generar_pdf(secciones, anio, mes, hoy, generado)
    etiqueta = (salon or "todas-las-aulas").lower().replace(" ", "-").replace("ñ", "n")
    nombre_archivo = f"asistencia_{etiqueta}_{anio}-{mes:02d}.pdf"
    respuesta = HttpResponse(pdf, content_type="application/pdf")
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre_archivo}"'
    return respuesta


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
