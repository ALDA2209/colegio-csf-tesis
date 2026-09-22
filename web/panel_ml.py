"""Vistas del panel web para el registro manual de asistencia dedicado
al modelo de Machine Learning (mismo proposito que la pantalla
"Registro ML" del celular, pero para usarla desde una computadora)."""
from bson import ObjectId
from bson.errors import InvalidId
from django.contrib import messages
from django.shortcuts import redirect, render

from .alumnos import alumnos_aprobados
from .auth import requiere_director, usuario_actual, usuario_id_actual
from .registro_ml import (
    ESTADOS_LABELS,
    ESTADOS_VALIDOS,
    fecha_hoy_peru,
    listar_registro_fecha,
    marcar_estado_alumno,
)


@requiere_director
def panel_registro_ml(request):
    if request.method == "POST":
        alumno_id_str = request.POST.get("alumno_id", "").strip()
        estado = request.POST.get("estado", "").strip()
        if not alumno_id_str or estado not in ESTADOS_VALIDOS:
            messages.error(request, "Alumno o estado invalido.")
            return redirect("panel_registro_ml")
        try:
            alumno_id = ObjectId(alumno_id_str)
        except (InvalidId, TypeError):
            messages.error(request, "Alumno invalido.")
            return redirect("panel_registro_ml")

        marcado_por_str = usuario_id_actual(request)
        marcado_por_id = ObjectId(marcado_por_str) if marcado_por_str else None
        marcar_estado_alumno(alumno_id, fecha_hoy_peru(), estado, marcado_por_id=marcado_por_id)
        messages.success(request, "Registro guardado.")
        return redirect("panel_registro_ml")

    alumnos = alumnos_aprobados()
    alumnos_ids = [a["_id"] for a in alumnos]
    fecha = fecha_hoy_peru()
    registros = listar_registro_fecha(fecha, alumnos_ids)

    filas = []
    for a in alumnos:
        reg = registros.get(a["_id"])
        filas.append({
            "id": str(a["_id"]),
            "nombre": f"{a.get('nombre', '')} {a.get('apellidos', '')}".strip(),
            "estado": reg["estado"] if reg else None,
        })

    contexto = {
        "usuario_nombre": usuario_actual(request),
        "fecha": fecha,
        "alumnos": filas,
        "estados_labels": ESTADOS_LABELS,
    }
    return render(request, "panel/registro_ml.html", contexto)
