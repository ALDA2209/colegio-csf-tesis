"""
Puente MQTT <-> MongoDB, integrado en el proceso de Django.

Se arranca solo, en un hilo de fondo, cuando corres:

    python manage.py runserver

No hace falta correr ningún script aparte ni abrir una segunda terminal:
en cuanto Django arranca (si hay MQTT_HOST configurado en .env), este
hilo se conecta a HiveMQ, publica los horarios (mensaje retained) y
queda escuchando eventos del timbre para guardarlos en MongoDB.

A diferencia de bridge_mqtt.py (que habla por HTTP con la API de
Django), este hilo corre dentro del mismo proceso y guarda directamente
en Mongo usando las mismas funciones que usa la API (web/timbre.py) —
más simple, y ya no hace falta bridge_mqtt.py ni una segunda terminal.
"""

import json
import threading
import time
from datetime import datetime, timezone

from django.conf import settings

import paho.mqtt.client as mqtt

_hilo_iniciado = False
_lock = threading.Lock()
_estado = {"client": None}

INTERVALO_REFRESCO_HORARIOS = 300  # segundos


def _topic_horarios():
    prefix = getattr(settings, "MQTT_TOPIC_PREFIX", "colegio_csf/timbre")
    return f"{prefix}/horarios"


def _topic_eventos():
    prefix = getattr(settings, "MQTT_TOPIC_PREFIX", "colegio_csf/timbre")
    return f"{prefix}/eventos"


def _obtener_horarios():
    from .timbre import HORARIOS_POR_DEFECTO, TIPOS_VALIDOS, _coleccion_horarios

    documentos = list(_coleccion_horarios().find({"activo": {"$ne": False}}))
    if not documentos:
        return dict(HORARIOS_POR_DEFECTO)
    horarios = {d["nombre"]: d["hora"] for d in documentos if d.get("nombre") in TIPOS_VALIDOS}
    return {**HORARIOS_POR_DEFECTO, **horarios}


def _guardar_evento(payload):
    from .timbre import TIPOS_VALIDOS, _coleccion_eventos, avisar_toque_a_familias

    tipo = payload.get("tipo")
    if tipo not in TIPOS_VALIDOS:
        print(f"[mqtt] evento con tipo inválido, se ignora: {payload!r}")
        return
    evento = {
        "tipo": tipo,
        "timestamp": datetime.now(timezone.utc),
        "origen": payload.get("origen", "esp32"),
    }
    _coleccion_eventos().insert_one(evento)
    print(f"[mqtt] evento guardado en Mongo: {evento}")
    avisar_toque_a_familias(tipo, evento["timestamp"])


def _publicar_horarios(client):
    horarios = _obtener_horarios()
    client.publish(_topic_horarios(), json.dumps(horarios), qos=1, retain=True)
    print(f"[mqtt] horarios publicados (retained): {horarios}")


def _on_connect(client, userdata, flags, reason_code, properties=None):
    print(f"[mqtt] conectado a HiveMQ (reason_code={reason_code})")
    client.subscribe(_topic_eventos(), qos=1)
    _publicar_horarios(client)


def _on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        print(f"[mqtt] payload inválido, se ignora: {msg.payload!r}")
        return
    _guardar_evento(payload)


def _on_disconnect(client, userdata, flags, reason_code, properties=None):
    print(f"[mqtt] DESCONECTADO de HiveMQ, reason_code={reason_code}")


def _loop_bridge():
    # Pequeña espera antes de conectar: evita competir por memoria/CPU con
    # el resto de imports pesados justo en el arranque en frio del proceso,
    # que es cuando mas riesgo hay de que el worker se quede sin memoria.
    time.sleep(8)
    print(f"[mqtt-debug] creando cliente MQTT...")
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"colegio-csf-django-{__import__('os').getpid()}",
    )
    client.username_pw_set(settings.MQTT_USER, settings.MQTT_PASSWORD)
    client.tls_set()
    client._connect_timeout = 15  # evita que connect() se quede colgado indefinidamente
    client.on_connect = _on_connect
    client.on_disconnect = _on_disconnect
    client.on_message = _on_message
    _estado["client"] = client

    import socket as _socket
    print(f"[mqtt-debug] probando TCP crudo a {settings.MQTT_HOST}:{settings.MQTT_PORT} (timeout 10s)...")
    try:
        with _socket.create_connection((settings.MQTT_HOST, int(settings.MQTT_PORT)), timeout=10) as _s:
            print("[mqtt-debug] TCP crudo EXITOSO")
    except Exception as _exc:
        print(f"[mqtt-debug] TCP crudo FALLO: {_exc!r}")

    print(f"[mqtt-debug] llamando a connect() hacia {settings.MQTT_HOST}:{settings.MQTT_PORT} ...")
    try:
        client.connect(settings.MQTT_HOST, int(settings.MQTT_PORT), keepalive=60)
        print("[mqtt-debug] connect() retorno SIN excepcion, entrando al loop...")
    except Exception as exc:
        print(f"[mqtt] no se pudo conectar a HiveMQ; el timbre no funcionará: {exc}")
        return

    client.loop_forever(retry_first_connection=True)
    print("[mqtt-debug] loop_forever() TERMINO (esto no deberia pasar normalmente)")


def _loop_refresco_horarios():
    while True:
        time.sleep(INTERVALO_REFRESCO_HORARIOS)
        client = _estado.get("client")
        if client is not None and client.is_connected():
            _publicar_horarios(client)


def iniciar_hilo_mqtt():
    """Arranca el puente MQTT en hilos de fondo (solo una vez por proceso)."""
    global _hilo_iniciado
    with _lock:
        if _hilo_iniciado:
            return
        _hilo_iniciado = True

    threading.Thread(target=_loop_bridge, name="mqtt-bridge", daemon=True).start()
    threading.Thread(
        target=_loop_refresco_horarios, name="mqtt-bridge-refresh", daemon=True
    ).start()
    print("[mqtt] hilo del puente MQTT iniciado")
