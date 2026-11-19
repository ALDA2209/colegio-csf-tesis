"""
Pruebas del aviso por push cuando suena el timbre (web/timbre.py y web/notificaciones.py).
Usan una base de datos simulada (mongomock), que es solo una herramienta de desarrollo y NO
esta en requirements.txt: sin ella, se omiten.

    pip install mongomock
    python manage.py test web.test_timbre_push
"""
import json
from datetime import datetime, timezone
from unittest import mock, skipUnless

from bson import ObjectId
from django.test import Client, SimpleTestCase, override_settings

try:
    import mongomock
    HAY_MONGOMOCK = True
except ImportError:  # pragma: no cover
    HAY_MONGOMOCK = False

from . import notificaciones, timbre


@skipUnless(HAY_MONGOMOCK, "falta mongomock (herramienta de desarrollo)")
class AvisoDeTimbre(SimpleTestCase):
    def setUp(self):
        cliente = mongomock.MongoClient()
        parche = mock.patch("web.mongo._client", cliente)
        parche.start()
        self.addCleanup(parche.stop)
        self.db = cliente["test"]
        parche = mock.patch("web.mongo.get_db", lambda: cliente["test"])
        parche.start()
        self.addCleanup(parche.stop)

        # En produccion el push se manda en segundo plano; aqui se llama al instante.
        p = mock.patch("web.timbre._en_segundo_plano", lambda f, *a: f(*a))
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch("web.timbre.enviar_push_masivo")
        self.masivo = p.start()
        self.addCleanup(p.stop)

        usuarios = self.db["usuarios"]
        self.familia_con_hijo = usuarios.insert_one({"rol": "familia", "token_fcm": "tok-1"}).inserted_id
        self.familia_sin_app = usuarios.insert_one({"rol": "familia"}).inserted_id
        self.familia_hijo_pendiente = usuarios.insert_one({"rol": "familia", "token_fcm": "tok-3"}).inserted_id
        self.personal = usuarios.insert_one({"rol": "personal", "token_fcm": "tok-4"}).inserted_id
        alumnos = self.db["alumnos"]
        alumnos.insert_one({"padre_id": self.familia_con_hijo, "estado": "aprobado", "salon": "4 años"})
        alumnos.insert_one({"padre_id": self.familia_sin_app, "estado": "aprobado", "salon": "5 años"})
        alumnos.insert_one({"padre_id": self.familia_hijo_pendiente, "estado": "pendiente", "salon": "5 años"})

    def _ids_avisados(self):
        return set(self.masivo.call_args[0][0])

    def test_toque_manual_avisa_solo_a_familias_con_hijo_aprobado_y_app(self):
        timbre.registrar_evento_manual("salida", origen="panel")
        self.masivo.assert_called_once()
        self.assertEqual(self._ids_avisados(), {self.familia_con_hijo})

    def test_el_aviso_dice_el_tipo_y_la_hora_de_peru(self):
        # 17:05 UTC = 12:05 en Peru
        momento = datetime(2026, 11, 18, 17, 5, tzinfo=timezone.utc)
        timbre.avisar_toque_a_familias("salida", momento)
        titulo, cuerpo = self.masivo.call_args[0][1:]
        self.assertEqual(titulo, "Timbre de salida")
        self.assertEqual(cuerpo, "Sonó a las 12:05.")

    def test_el_toque_queda_guardado_con_su_hora(self):
        timbre.registrar_evento_manual("entrada", origen="panel")
        guardado = self.db["eventos_timbre"].find_one({"tipo": "entrada"})
        self.assertIsNotNone(guardado)
        self.assertEqual(guardado["origen"], "panel")

    def test_si_un_tipo_no_se_avisa_no_se_manda_nada(self):
        with mock.patch.object(timbre, "TIPOS_CON_PUSH", {"entrada", "salida"}):
            timbre.registrar_evento_manual("recreo")
        self.masivo.assert_not_called()
        self.assertEqual(self.db["eventos_timbre"].count_documents({"tipo": "recreo"}), 1)

    def test_tipo_invalido_no_guarda_ni_avisa(self):
        with self.assertRaises(ValueError):
            timbre.registrar_evento_manual("fiesta")
        self.masivo.assert_not_called()

    def test_toque_desde_el_esp32_por_http_tambien_avisa(self):
        respuesta = Client().post(
            "/api/timbre/eventos/", data=json.dumps({"tipo": "entrada"}), content_type="application/json"
        )
        self.assertEqual(respuesta.status_code, 200)
        self.masivo.assert_called_once()
        self.assertEqual(self.masivo.call_args[0][1], "Timbre de entrada")

    def test_esp32_con_clave_incorrecta_no_avisa(self):
        with override_settings(TIMBRE_API_KEY="secreta"):
            respuesta = Client().post(
                "/api/timbre/eventos/", data=json.dumps({"tipo": "entrada"}), content_type="application/json"
            )
        self.assertEqual(respuesta.status_code, 401)
        self.masivo.assert_not_called()

    def test_toque_por_mqtt_tambien_avisa(self):
        from . import mqtt_bridge
        mqtt_bridge._guardar_evento({"tipo": "recreo", "origen": "esp32"})
        self.masivo.assert_called_once()
        self.assertEqual(self.masivo.call_args[0][1], "Timbre de recreo")

    def test_mqtt_con_tipo_invalido_no_avisa(self):
        from . import mqtt_bridge
        mqtt_bridge._guardar_evento({"tipo": "otro"})
        self.masivo.assert_not_called()

    def test_si_el_aviso_falla_el_toque_ya_esta_guardado(self):
        self.masivo.side_effect = RuntimeError("Firebase caido")
        with mock.patch("web.timbre._en_segundo_plano", self._segundo_plano_con_captura):
            timbre.registrar_evento_manual("salida")
        self.assertEqual(self.db["eventos_timbre"].count_documents({"tipo": "salida"}), 1)

    @staticmethod
    def _segundo_plano_con_captura(funcion, *args):
        # igual que el real: el error se atrapa y no llega a quien registro el toque
        try:
            funcion(*args)
        except Exception:
            pass


@skipUnless(HAY_MONGOMOCK, "falta mongomock (herramienta de desarrollo)")
class EnvioMasivo(SimpleTestCase):
    def setUp(self):
        cliente = mongomock.MongoClient()
        parche = mock.patch("web.mongo._client", cliente)
        parche.start()
        self.addCleanup(parche.stop)
        parche = mock.patch("web.mongo.get_db", lambda: cliente["test"])
        parche.start()
        self.addCleanup(parche.stop)
        self.usuarios = cliente["test"]["usuarios"]

    def _crear(self, cantidad, con_token=True):
        ids = []
        for i in range(cantidad):
            doc = {"rol": "familia"}
            if con_token:
                doc["token_fcm"] = f"tok-{ObjectId()}"
            ids.append(self.usuarios.insert_one(doc).inserted_id)
        return ids

    def test_manda_en_tandas_de_500(self):
        ids = self._crear(1100)
        with mock.patch("web.notificaciones._obtener_app_firebase", return_value=object()), \
                mock.patch("web.notificaciones.messaging.send_each_for_multicast") as envio:
            envio.side_effect = lambda m, app=None: mock.Mock(success_count=len(m.tokens))
            enviados = notificaciones.enviar_push_masivo(ids, "Timbre de salida", "Sonó a las 12:00.")
        self.assertEqual(enviados, 1100)
        tamanos = [len(c.args[0].tokens) for c in envio.call_args_list]
        self.assertEqual(tamanos, [500, 500, 100])

    def test_ignora_a_quien_no_tiene_token(self):
        con = self._crear(3)
        sin = self._crear(2, con_token=False)
        with mock.patch("web.notificaciones._obtener_app_firebase", return_value=object()), \
                mock.patch("web.notificaciones.messaging.send_each_for_multicast") as envio:
            envio.side_effect = lambda m, app=None: mock.Mock(success_count=len(m.tokens))
            enviados = notificaciones.enviar_push_masivo(con + sin, "t", "c")
        self.assertEqual(enviados, 3)

    def test_sin_firebase_o_sin_destinatarios_no_hace_nada(self):
        ids = self._crear(2)
        with mock.patch("web.notificaciones._obtener_app_firebase", return_value=None):
            self.assertEqual(notificaciones.enviar_push_masivo(ids, "t", "c"), 0)
        self.assertEqual(notificaciones.enviar_push_masivo([], "t", "c"), 0)

    def test_una_tanda_que_falla_no_tumba_a_las_demas(self):
        ids = self._crear(600)
        llamadas = []

        def enviar(mensaje, app=None):
            llamadas.append(len(mensaje.tokens))
            if len(llamadas) == 1:
                raise RuntimeError("Firebase caido")
            return mock.Mock(success_count=len(mensaje.tokens))

        with mock.patch("web.notificaciones._obtener_app_firebase", return_value=object()), \
                mock.patch("web.notificaciones.messaging.send_each_for_multicast") as envio:
            envio.side_effect = enviar
            enviados = notificaciones.enviar_push_masivo(ids, "t", "c")
        self.assertEqual(llamadas, [500, 100])
        self.assertEqual(enviados, 100)
