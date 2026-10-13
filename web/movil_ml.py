"""
API de la app movil para dos secciones del panel web:

- Clasificacion ML (riesgo de inasistencia): lista completa de alumnos con
  riesgo Alto o Medio segun el modelo de Machine Learning.
- Justificaciones: el personal ve las solicitudes de las familias, las
  aprueba o rechaza, y ve el historial.

Usa la misma logica que el panel web (web/ml_asistencia.py y web/alumnos.py);
aqui solo se traduce a JSON y se valida el token Bearer.
"""
import json

from bson.errors import InvalidId
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .alumnos import (
    alumnos_aprobados,
    aprobar_justificacion,
    listar_faltas_justificadas,
    listar_solicitudes_pendientes,
    rechazar_justificacion,
)
from .ml_asistencia import riesgo_inasistencia_alumnos
from .movil import requiere_personal_movil, requiere_token_movil


def _justificacion_json(j):
    return {
        "id": j["id"],
        "alumno_nombre": j["alumno_nombre"],
        "fecha": j["fecha"].strftime("%d/%m/%Y"),
        "fecha_iso": j["fecha"].isoformat(),
        "motivo": j.get("motivo", ""),
        "estado": j.get("estado", "aprobado"),
        "motivo_rechazo": j.get("motivo_rechazo", ""),
        "marcado_por_nombre": j.get("marcado_por_nombre", ""),
        "solicitado_por_nombre": j.get("solicitado_por_nombre", ""),
    }


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_riesgo_inasistencia(request):
    """Clasificacion ML: alumnos con riesgo Alto o Medio, de mayor a menor."""
    alumnos = riesgo_inasistencia_alumnos(limite=None)
    return JsonResponse({
        "total_alto": sum(1 for r in alumnos if r["riesgo"] == "Alto"),
        "total_medio": sum(1 for r in alumnos if r["riesgo"] == "Medio"),
        "alumnos": alumnos,
    })


@require_http_methods(["GET"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_justificaciones(request):
    """Solicitudes pendientes, historial y alumnos aprobados (para justificar directo)."""
    alumnos = [
        {"id": str(a["_id"]), "nombre": f"{a.get('nombre', '')} {a.get('apellidos', '')}".strip()}
        for a in alumnos_aprobados()
    ]
    pendientes = [_justificacion_json(j) for j in listar_solicitudes_pendientes()]
    historial = [_justificacion_json(j) for j in listar_faltas_justificadas()]
    return JsonResponse({
        "alumnos": alumnos,
        "pendientes": pendientes,
        "historial": historial,
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_justificacion_aprobar(request, justificacion_id):
    try:
        aprobar_justificacion(justificacion_id, request.usuario_movil["_id"])
    except (InvalidId, TypeError, ValueError):
        return JsonResponse({"error": "no se pudo aprobar la solicitud"}, status=400)
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_token_movil
@requiere_personal_movil
def api_movil_justificacion_rechazar(request, justificacion_id):
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        datos = {}
    motivo = datos.get("motivo_rechazo", "") if isinstance(datos, dict) else ""
    try:
        rechazar_justificacion(justificacion_id, request.usuario_movil["_id"], motivo_rechazo=motivo)
    except (InvalidId, TypeError, ValueError):
        return JsonResponse({"error": "no se pudo rechazar la solicitud"}, status=400)
    return JsonResponse({"ok": True})
