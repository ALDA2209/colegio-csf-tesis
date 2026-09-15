import os
import sys

from django.apps import AppConfig


class WebConfig(AppConfig):
    name = 'web'

    def ready(self):
        argv0 = sys.argv[0] if sys.argv else ''
        es_manage_py = argv0.endswith('manage.py')

        if es_manage_py:
            comando = sys.argv[1] if len(sys.argv) > 1 else ''
            if comando != 'runserver':
                print(f"[mqtt-debug] comando '{comando}' no es runserver -> no arranco el hilo")
                return

            run_main = os.environ.get('RUN_MAIN')
            print(f"[mqtt-debug] runserver detectado, RUN_MAIN={run_main!r}")
            if run_main != 'true':
                print("[mqtt-debug] RUN_MAIN != 'true' -> no arranco el hilo en este proceso")
                return
        else:
            print("[mqtt-debug] ejecutando via gunicorn -> arranco el hilo")

        from django.conf import settings

        mqtt_host = getattr(settings, 'MQTT_HOST', '')
        print(f"[mqtt-debug] settings.MQTT_HOST={mqtt_host!r}")
        if not mqtt_host:
            print("[mqtt-debug] MQTT_HOST vacío -> no arranco el hilo")
            return

        from .mqtt_bridge import iniciar_hilo_mqtt

        iniciar_hilo_mqtt()
