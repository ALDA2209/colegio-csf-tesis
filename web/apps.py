import os

from django.apps import AppConfig


class WebConfig(AppConfig):
    name = 'web'

    def ready(self):
        # `runserver` (con recarga automática, la opción por defecto)
        # arranca dos procesos: uno "vigilante" y otro que sirve las
        # peticiones de verdad. Solo el segundo tiene RUN_MAIN=true.
        # Si no arrancamos el puente MQTT ahí, se conectaría dos veces.
        run_main = os.environ.get('RUN_MAIN')
        print(f"[mqtt-debug] apps.ready() ejecutado, RUN_MAIN={run_main!r}")
        if run_main != 'true':
            print("[mqtt-debug] RUN_MAIN != 'true' -> no arranco el hilo en este proceso")
            return

        from django.conf import settings

        mqtt_host = getattr(settings, 'MQTT_HOST', '')
        print(f"[mqtt-debug] settings.MQTT_HOST={mqtt_host!r}")
        if not mqtt_host:
            print("[mqtt-debug] MQTT_HOST vacío -> no arranco el hilo")
            return

        from .mqtt_bridge import iniciar_hilo_mqtt

        iniciar_hilo_mqtt()