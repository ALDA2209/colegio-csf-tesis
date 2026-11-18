"""
Sistema de timbre (IoT) — colecciones Mongo "horarios" y "eventos_timbre".
Estos endpoints son los que consulta/usa el ESP32 (Wokwi):
  GET  /api/timbre/horarios/   -> horarios configurados (entrada/recreo/salida)
  POST /api/timbre/eventos/    -> el ESP32 avisa que tocó el timbre
  GET  /api/timbre/eventos/    -> historial reciente (lo usa el panel de gestión)
No se usa DRF: son vistas planas de Django que devuelven JsonResponse,
consistente con el resto del proyecto (sin ORM, todo vía pymongo).
"""
import json
from datetime import datetime, timedelta, timezone
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from .mongo import get_collection
from .notificaciones import enviar_push_a_varios_usuarios, ids_de_usuarios_con_token
TIPOS_VALIDOS = {"entrada", "recreo", "salida"}
# Horarios por defecto si la colección todavía está vacía (primer arranque).
HORARIOS_POR_DEFECTO = {
    "entrada": "07:45",
    "recreo": "10:00",
    "salida": "12:00",
}
# Zona horaria de Perú (UTC-5, sin horario de verano) — la usamos para
# saber qué cuenta como "hoy" y para mostrar la hora local de cada evento.
_ZONA_PERU = timezone(timedelta(hours=-5))
TIPO_LABELS = {
    "entrada": "Entrada",
    "recreo": "Recreo",
    "salida": "Salida",
}
def _coleccion_horarios():
    return get_collection("horarios")
def _coleccion_eventos():
    return get_collection("eventos_timbre")
def _notificar_timbre(tipo):
    """Avisa por push (Firebase) a todas las familias con token guardado
    que sonó el timbre. Igual que el resto de notificaciones del proyecto,
    va protegido: si falla (Firebase caído, sin tokens, etc.) no debe
    afectar el registro del toque en sí."""
    try:
        etiqueta = TIPO_LABELS.get(tipo, tipo)
        ids = ids_de_usuarios_con_token(rol="familia")
        enviar_push_a_varios_usuarios(ids, "ColegioCSF", f"Sonó el timbre: {etiqueta}.")
    except Exception:
        pass
def obtener_horarios():
    """Horarios activos (entrada/recreo/salida), con los valores por defecto
    como respaldo. La usan tanto la API del ESP32 (api_horarios) como el
    panel de gestión (paneles de personal y de familia)."""
    documentos = list(_coleccion_horarios().find({"activo": {"$ne": False}}))
    if not documentos:
        return dict(HORARIOS_POR_DEFECTO)
    horarios = {d["nombre"]: d["hora"] for d in documentos if d.get("nombre") in TIPOS_VALIDOS}
    return {**HORARIOS_POR_DEFECTO, **horarios}
def obtener_eventos_hoy():
    """Toques del timbre (entrada/recreo/salida) que sonaron hoy (hora de
    Perú), del más reciente al más antiguo. La usan los paneles de
    personal y de familia para mostrar el historial del día."""
    ahora_local = datetime.now(_ZONA_PERU)
    inicio_dia_local = ahora_local.replace(hour=0, minute=0, second=0, microsecond=0)
    inicio_dia_utc = inicio_dia_local.astimezone(timezone.utc)
    documentos = list(
        _coleccion_eventos()
        .find({"timestamp": {"$gte": inicio_dia_utc}})
        .sort("timestamp", -1)
    )
    eventos = []
    for d in documentos:
        ts_utc = d["timestamp"]
        if ts_utc.tzinfo is None:
            # pymongo puede devolver la fecha "sin etiqueta" de zona horaria
            # (aunque el valor guardado sí es UTC) — se la ponemos a mano
            # para que la conversión a hora de Perú salga correcta.
            ts_utc = ts_utc.replace(tzinfo=timezone.utc)
        ts_local = ts_utc.astimezone(_ZONA_PERU)
        eventos.append({
            "tipo": d.get("tipo"),
            "tipo_label": TIPO_LABELS.get(d.get("tipo"), d.get("tipo")),
            "hora": ts_local.strftime("%H:%M"),
        })
    return eventos


def registrar_evento_manual(tipo, origen="panel"):
    """Registra un toque de timbre disparado manualmente desde el panel de
    gestion -- reemplaza el boton fisico que antes presionaba el ESP32/Wokwi,
    guardando en la misma coleccion que ya usan la API del ESP32 y la app
    Android, asi que queda sincronizado con todo automaticamente."""
    if tipo not in TIPOS_VALIDOS:
        raise ValueError(f"tipo invalido: {tipo!r}")
    evento = {
        "tipo": tipo,
        "timestamp": datetime.now(timezone.utc),
        "origen": origen,
    }
    _coleccion_eventos().insert_one(evento)
    _notificar_timbre(tipo)
    return evento


def _clave_api_valida(request):
    """
    Verifica el header X-API-Key contra TIMBRE_API_KEY (variable de entorno).
    Si no se configuró ninguna clave, no se exige (útil mientras se prueba
    en Wokwi), pero se recomienda configurarla antes de exponer la API.
    """
    clave_esperada = getattr(settings, "TIMBRE_API_KEY", "")
    if not clave_esperada:
        return True
    return request.headers.get("X-API-Key") == clave_esperada
@require_http_methods(["GET"])
def api_horarios(request):
    """Devuelve los horarios activos. El ESP32 los consulta al arrancar / cada cierto tiempo."""
    return JsonResponse(obtener_horarios())
@csrf_exempt
@require_http_methods(["GET", "POST"])
def api_eventos(request):
    if request.method == "POST":
        if not _clave_api_valida(request):
            return JsonResponse({"error": "clave de API inválida"}, status=401)
        try:
            datos = json.loads(request.body or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido"}, status=400)
        tipo = datos.get("tipo")
        if tipo not in TIPOS_VALIDOS:
            return JsonResponse(
                {"error": f"tipo inválido, debe ser uno de {sorted(TIPOS_VALIDOS)}"}, status=400
            )
        evento = {
            "tipo": tipo,
            "timestamp": datetime.now(timezone.utc),
            "origen": datos.get("origen", "esp32"),
        }
        _coleccion_eventos().insert_one(evento)
        _notificar_timbre(tipo)
        return JsonResponse({"ok": True})
    # GET: historial reciente (para el panel de gestión)
    eventos = list(_coleccion_eventos().find().sort("timestamp", -1).limit(50))
    for e in eventos:
        e["id"] = str(e.pop("_id"))
        e["timestamp"] = e["timestamp"].isoformat()
    return JsonResponse({"eventos": eventos})
def _rango_dia_utc(dias_atras=0):
    """Rango [inicio, fin) en UTC de un día concreto, contado en hora de
    Perú. dias_atras=0 es hoy, 1 es ayer, etc."""
    ahora_local = datetime.now(_ZONA_PERU)
    dia_local = (ahora_local - timedelta(days=dias_atras)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    inicio_utc = dia_local.astimezone(timezone.utc)
    fin_utc = (dia_local + timedelta(days=1)).astimezone(timezone.utc)
    return inicio_utc, fin_utc
def eventos_timbre_hoy_total():
    """Cuántas veces sonó el timbre hoy (cualquier tipo) — consulta a
    Mongo en tiempo real, nada guardado en caché."""
    inicio_utc, fin_utc = _rango_dia_utc(0)
    return _coleccion_eventos().count_documents({"timestamp": {"$gte": inicio_utc, "$lt": fin_utc}})
def serie_timbre_ultimos_7_dias():
    """Cuántas veces sonó el timbre cada día, de los últimos 7 días
    (incluye hoy), del más antiguo al más reciente. Formato:
    [{"fecha": "2026-09-08", "total": 9}, ...]."""
    coleccion = _coleccion_eventos()
    serie = []
    for dias_atras in range(6, -1, -1):
        inicio_utc, fin_utc = _rango_dia_utc(dias_atras)
        fecha_local = (datetime.now(_ZONA_PERU) - timedelta(days=dias_atras)).strftime("%Y-%m-%d")
        total = coleccion.count_documents({"timestamp": {"$gte": inicio_utc, "$lt": fin_utc}})
        serie.append({"fecha": fecha_local, "total": total})
    return serie
def eventos_timbre_recientes(limite=20):
    """Últimos toques de timbre (cualquier tipo) — para el feed de
    'Actividad en vivo' de la app móvil."""
    documentos = list(_coleccion_eventos().find().sort("timestamp", -1).limit(limite))
    resultado = []
    for d in documentos:
        ts_utc = d["timestamp"]
        if ts_utc.tzinfo is None:
            ts_utc = ts_utc.replace(tzinfo=timezone.utc)
        ts_local = ts_utc.astimezone(_ZONA_PERU)
        etiqueta = TIPO_LABELS.get(d.get("tipo"), d.get("tipo"))
        resultado.append({
            "origen": "timbre",
            "descripcion": f"Timbre — {etiqueta}",
            "hora": ts_local.strftime("%H:%M"),
            "fecha": ts_local.strftime("%d/%m"),
            "_timestamp_orden": ts_utc,
        })
    return resultado
