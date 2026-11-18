"""
Pruebas de Actividades para casa (web/actividades.py, web/actividades_ia.py y
web/panel_actividades.py). Usan una base de datos simulada (mongomock), que es solo
una herramienta de desarrollo y NO esta en requirements.txt: sin ella, se omiten.

    pip install mongomock
    python manage.py test web.test_actividades
"""
import io
import json
from datetime import timedelta
from unittest import mock, skipUnless

from bson import ObjectId
from django.conf import settings
from django.test import Client, SimpleTestCase, override_settings

try:
    import mongomock
    from mongomock import gridfs as gridfs_simulado
    HAY_MONGOMOCK = True
except ImportError:  # pragma: no cover
    HAY_MONGOMOCK = False

from . import actividades, actividades_ia, trabajos


def _jpeg(color=(200, 30, 30)):
    from PIL import Image
    salida = io.BytesIO()
    Image.new("RGB", (40, 40), color).save(salida, "JPEG")
    return salida.getvalue()


def _respuesta_gemini(**cambios):
    datos = {
        "titulo": "Buscamos cosas rojas",
        "indicaciones": "1. Busquen tres objetos rojos.\n2. Nómbrenlos juntos.",
        "materiales": "Objetos de casa",
        "duracion_min": 12,
        "que_enviar": "Una foto con los objetos",
    }
    datos.update(cambios)
    return "```json\n" + json.dumps(datos) + "\n```"


@skipUnless(HAY_MONGOMOCK, "falta mongomock (herramienta de desarrollo)")
class BaseActividades(SimpleTestCase):
    def setUp(self):
        gridfs_simulado.enable_gridfs_integration()
        cliente = mongomock.MongoClient()
        parche = mock.patch("web.mongo._client", cliente)
        parche.start()
        self.addCleanup(parche.stop)
        # Los push se mandan en segundo plano en produccion; aqui se llaman al instante.
        for destino in ("web.actividades.enviar_push_a_varios_usuarios", "web.actividades.enviar_push_a_usuario"):
            p = mock.patch(destino)
            setattr(self, destino.rsplit(".", 1)[1], p.start())
            self.addCleanup(p.stop)
        p = mock.patch("web.actividades._en_segundo_plano", lambda f, *a: f(*a))
        p.start()
        self.addCleanup(p.stop)
        self.db = cliente[settings.MONGODB_NAME]
        # Dos familias con hijos en salones distintos y una docente por salon.
        self.padre4 = self.db.usuarios.insert_one({"username": "p4", "nombre": "Mamá de Ana", "rol": "familia", "activo": True}).inserted_id
        self.padre5 = self.db.usuarios.insert_one({"username": "p5", "nombre": "Papá de Luis", "rol": "familia", "activo": True}).inserted_id
        self.ana = self.db.alumnos.insert_one({"padre_id": self.padre4, "nombre": "Ana", "apellidos": "Ruiz", "estado": "aprobado", "salon": "4 años"}).inserted_id
        self.luis = self.db.alumnos.insert_one({"padre_id": self.padre5, "nombre": "Luis", "apellidos": "Paz", "estado": "aprobado", "salon": "5 años"}).inserted_id
        self.docente4 = self.db.usuarios.insert_one({"username": "d4", "nombre": "Prof. Mariano", "rol": "personal", "salon": "4 años"}).inserted_id
        self.direccion = self.db.usuarios.insert_one({"username": "dir", "nombre": "Directora", "rol": "personal", "es_director": True}).inserted_id

    def publicar(self, salon="4 años", titulo="Buscamos cosas rojas", **extra):
        return actividades.crear(salon, titulo, "1. Busquen tres objetos rojos.", self.docente4, "Prof. Mariano", **extra)

    def hijo(self, alumno_id):
        return self.db.alumnos.find_one({"_id": alumno_id})


class LogicaActividades(BaseActividades):
    def test_crear_valida_los_campos(self):
        casos = [
            (dict(salon="3to"), "Elige el salón"),
            (dict(titulo="  "), "título"),
            (dict(indicaciones=""), "qué debe hacer"),
            (dict(area="Matemática", competencia="Inventada"), "competencia"),
            (dict(hasta="2020-01-01"), "ya pasó"),
            (dict(duracion_min="mucho"), "duración"),
        ]
        for cambios, texto in casos:
            args = dict(salon="4 años", titulo="Algo", indicaciones="Hacer algo")
            args.update(cambios)
            with self.assertRaises(trabajos.TrabajoError) as ctx:
                actividades.crear(args.pop("salon"), args.pop("titulo"), args.pop("indicaciones"), self.docente4, "Prof.", **args)
            self.assertIn(texto.lower(), str(ctx.exception).lower())
        self.assertEqual(self.db.actividades_casa.count_documents({}), 0)

    def test_publicar_avisa_solo_a_las_familias_del_salon(self):
        self.publicar("4 años")
        self.enviar_push_a_varios_usuarios.assert_called_once()
        ids = self.enviar_push_a_varios_usuarios.call_args[0][0]
        self.assertEqual(ids, [self.padre4])

    def test_la_familia_solo_ve_las_actividades_de_su_salon(self):
        self.publicar("4 años", "Para cuatro")
        self.publicar("5 años", "Para cinco")
        bloques = actividades.para_familia(self.padre4, [self.hijo(self.ana)])
        self.assertEqual([a["titulo"] for a in bloques[0]["actividades"]], ["Para cuatro"])

    def test_responder_guarda_y_cuenta(self):
        act = self.publicar("4 años")
        actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "Mamá de Ana", str(act["_id"]), "Mira", [("rojo.jpg", _jpeg())])
        lista = actividades.listar_del_personal("4 años")
        self.assertEqual(lista[0]["resumen"]["enviaron"], 1)
        self.assertEqual(lista[0]["resumen"]["total"], 1)
        self.assertEqual(lista[0]["resumen"]["por_revisar"], 1)
        self.assertEqual(lista[0]["resumen"]["faltan"], [])
        self.assertEqual(lista[0]["porcentaje"], 100)
        self.assertEqual(len(lista[0]["entregas"]), 1)

    def test_resumen_dice_quienes_faltan(self):
        otra = self.db.alumnos.insert_one({"padre_id": self.padre5, "nombre": "Beto", "apellidos": "Gil", "estado": "aprobado", "salon": "4 años"}).inserted_id
        act = self.publicar("4 años")
        actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.jpg", _jpeg())])
        r = actividades.listar_del_personal("4 años")[0]["resumen"]
        self.assertEqual((r["enviaron"], r["total"], r["faltan"]), (1, 2, ["Beto Gil"]))
        self.assertTrue(otra)

    def test_no_se_responde_en_otro_salon_ni_sin_archivos_ni_cerrada(self):
        act = self.publicar("4 años")
        hijo_de_5 = self.hijo(self.luis)
        with self.assertRaisesRegex(trabajos.TrabajoError, "salón"):
            actividades.guardar_respuesta(hijo_de_5, self.padre5, "P", str(act["_id"]), "", [("a.jpg", _jpeg())])
        with self.assertRaisesRegex(trabajos.TrabajoError, "Adjunta"):
            actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [])
        with self.assertRaisesRegex(trabajos.TrabajoError, "hasta 3"):
            actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.jpg", _jpeg())] * 4)
        with self.assertRaisesRegex(trabajos.TrabajoError, "no es un tipo permitido"):
            actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.exe", b"MZ....")])
        actividades.cerrar(str(act["_id"]))
        with self.assertRaisesRegex(trabajos.TrabajoError, "cerrada"):
            actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.jpg", _jpeg())])
        self.assertEqual(self.db.trabajos_entregas.count_documents({}), 0)

    def test_fecha_limite_vencida_no_recibe(self):
        act = self.publicar("4 años")
        ayer = (trabajos.hoy_peru() - timedelta(days=1)).isoformat()
        self.db.actividades_casa.update_one({"_id": act["_id"]}, {"$set": {"hasta": ayer}})
        self.assertEqual(actividades.listar_del_personal("4 años")[0]["estado"], "vencida")
        with self.assertRaisesRegex(trabajos.TrabajoError, "cerrada"):
            actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.jpg", _jpeg())])

    def test_un_docente_no_toca_otro_salon(self):
        act5 = self.publicar("5 años")
        self.assertEqual(actividades.cerrar(str(act5["_id"]), "4 años"), 0)
        self.assertEqual(actividades.borrar(str(act5["_id"]), "4 años"), 0)
        self.assertEqual(self.db.actividades_casa.count_documents({"activa": True}), 1)
        self.assertEqual(actividades.cerrar(str(act5["_id"]), "5 años"), 1)  # su propio salon si
        self.assertEqual(actividades.cerrar(str(act5["_id"]), None), 0)  # ya estaba cerrada

    def test_revisar_comenta_avisa_y_respeta_el_salon(self):
        act = self.publicar("4 años")
        entrega = actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.jpg", _jpeg())])
        eid = str(entrega["_id"])
        self.assertEqual(actividades.revisar(eid, self.docente4, "Prof.", "Muy bien", salon_alcance="5 años"), 0)
        self.assertEqual(actividades.revisar(eid, self.docente4, "Prof.", "Muy bien", salon_alcance="4 años"), 1)
        self.enviar_push_a_usuario.assert_called_once()
        self.assertEqual(self.db.trabajos_entregas.find_one({"_id": entrega["_id"]})["comentario"], "Muy bien")
        self.assertEqual(actividades.listar_del_personal("4 años")[0]["resumen"]["por_revisar"], 0)

    def test_recordar_solo_a_quienes_faltan_y_con_pausa(self):
        self.db.alumnos.insert_one({"padre_id": self.padre5, "nombre": "Beto", "apellidos": "Gil", "estado": "aprobado", "salon": "4 años"})
        act = self.publicar("4 años")
        self.enviar_push_a_varios_usuarios.reset_mock()
        actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.jpg", _jpeg())])
        self.assertEqual(actividades.recordar(str(act["_id"]), "4 años"), 1)
        self.assertEqual(self.enviar_push_a_varios_usuarios.call_args[0][0], [self.padre5])
        with self.assertRaisesRegex(trabajos.TrabajoError, "hace poco"):
            actividades.recordar(str(act["_id"]), "4 años")

    def test_borrar_quita_respuestas_y_archivos(self):
        act = self.publicar("4 años", adjunto=("ficha.jpg", _jpeg()))
        actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.jpg", _jpeg())])
        self.assertEqual(self.db["trabajos_archivos.files"].count_documents({}), 2)
        self.assertEqual(actividades.borrar(str(act["_id"]), "4 años"), 1)
        self.assertEqual(self.db.trabajos_entregas.count_documents({}), 0)
        self.assertEqual(self.db["trabajos_archivos.files"].count_documents({}), 0)

    def test_el_adjunto_no_puede_ser_video(self):
        video = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 20
        with self.assertRaisesRegex(trabajos.TrabajoError, "foto o un PDF"):
            self.publicar("4 años", adjunto=("v.mp4", video))
        self.assertEqual(self.db["trabajos_archivos.files"].count_documents({}), 0)

    def test_la_entrega_por_inasistencia_no_mezcla_actividades(self):
        act = self.publicar("4 años")
        actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.jpg", _jpeg())])
        self.assertEqual(trabajos.listar_entregas(sin_actividad=True), [])
        self.assertEqual(trabajos.contar_entregas(sin_actividad=True), (0, 0))
        self.assertEqual(len(trabajos.listar_entregas(actividad_id=str(act["_id"]))), 1)
        self.assertEqual(trabajos.contar_entregas(), (1, 0))


class IaActividades(BaseActividades):
    def test_los_pasos_pegados_quedan_uno_por_linea(self):
        junto = "1. Busquen tres juguetes. 2. Escriban sus nombres en papel. 3. Pongan cada cartel junto a su juguete."
        r = actividades_ia._normalizar({"titulo": "Carteles", "indicaciones": junto, "duracion_min": 10})
        self.assertEqual(r["indicaciones"].split("\n"), [
            "1. Busquen tres juguetes.",
            "2. Escriban sus nombres en papel.",
            "3. Pongan cada cartel junto a su juguete.",
        ])

    def test_no_toca_los_pasos_que_ya_vienen_en_lineas_ni_los_textos_sin_numerar(self):
        en_lineas = "1. Primero.\n2. Segundo."
        sin_numerar = "Midan la sala con 2. pasos largos y cuenten en voz alta."
        r1 = actividades_ia._normalizar({"titulo": "A", "indicaciones": en_lineas})
        r2 = actividades_ia._normalizar({"titulo": "B", "indicaciones": sin_numerar})
        self.assertEqual(r1["indicaciones"], en_lineas)
        self.assertEqual(r2["indicaciones"], sin_numerar)

    @override_settings(GEMINI_API_KEY="clave-de-prueba")
    def test_propuesta_valida_con_cerco_de_codigo(self):
        with mock.patch.object(actividades_ia, "_llamar_gemini", return_value=_respuesta_gemini()) as llamada:
            r = actividades_ia.sugerir_actividad("4 años", "Matemática", "Resuelve problemas de cantidad", "los colores")
        self.assertTrue(r["ok"])
        self.assertEqual(r["actividad"]["titulo"], "Buscamos cosas rojas")
        self.assertEqual(r["actividad"]["duracion_min"], 12)
        prompt = llamada.call_args[0][0]
        self.assertIn("Resuelve problemas de cantidad", prompt)
        self.assertIn("4 años", prompt)
        self.assertIn("los colores", prompt)

    @override_settings(GEMINI_API_KEY="clave-de-prueba")
    def test_rechaza_competencia_inventada_sin_llamar_a_gemini(self):
        with mock.patch.object(actividades_ia, "_llamar_gemini") as llamada:
            r = actividades_ia.sugerir_actividad("4 años", "Matemática", "Domina el cálculo avanzado", "números")
            r2 = actividades_ia.sugerir_actividad("6to", "Matemática", "Resuelve problemas de cantidad", "números")
            r3 = actividades_ia.sugerir_actividad("4 años", "Matemática", "Resuelve problemas de cantidad", "  ")
        llamada.assert_not_called()
        self.assertFalse(r["ok"] or r2["ok"] or r3["ok"])

    @override_settings(GEMINI_API_KEY="clave-de-prueba")
    def test_si_un_modelo_falla_prueba_el_siguiente_y_normaliza(self):
        respuestas = [RuntimeError("saturado"), _respuesta_gemini(duracion_min="200", titulo="T" * 300)]

        def falso(prompt, modelo, segundos):
            r = respuestas.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        with mock.patch.object(actividades_ia, "_llamar_gemini", side_effect=falso):
            r = actividades_ia.sugerir_actividad("5 años", "Comunicación", "Se comunica oralmente en su lengua materna", "mi familia")
        self.assertTrue(r["ok"])
        self.assertEqual(r["modelo"], actividades_ia.MODELOS_ACTIVIDAD[1])
        self.assertEqual(len(r["actividad"]["titulo"]), 120)
        self.assertEqual(r["actividad"]["duracion_min"], 60)

    @override_settings(GEMINI_API_KEY="clave-de-prueba")
    def test_respuesta_que_no_es_json_da_un_error_amable(self):
        with mock.patch.object(actividades_ia, "_llamar_gemini", return_value="Claro, aquí tienes una idea"):
            r = actividades_ia.sugerir_actividad("4 años", "Matemática", "Resuelve problemas de cantidad", "colores")
        self.assertFalse(r["ok"])
        self.assertIn("escribe la actividad", r["error"])

    @override_settings(GEMINI_API_KEY="")
    def test_sin_clave_no_falla(self):
        r = actividades_ia.sugerir_actividad("4 años", "Matemática", "Resuelve problemas de cantidad", "colores")
        self.assertFalse(r["ok"])

    @override_settings(GEMINI_API_KEY="clave-de-prueba")
    def test_ideas_de_tema_limpia_repetidos_y_respeta_la_competencia(self):
        respuesta = json.dumps({"temas": ["Los colores.", "los COLORES", "Mi familia", '"Cuido mis manos"', "", "Frutas de casa", "El agua", "Mi ropa", "Sobra"]})
        with mock.patch.object(actividades_ia, "_llamar_gemini", return_value=respuesta) as llamada:
            r = actividades_ia.sugerir_temas("4 años", "Matemática", "Resuelve problemas de cantidad", evitar=["mi familia"])
        self.assertTrue(r["ok"])
        self.assertEqual(r["temas"], ["Los colores", "Cuido mis manos", "Frutas de casa", "El agua", "Mi ropa", "Sobra"][:actividades_ia.CANTIDAD_TEMAS])
        prompt = llamada.call_args[0][0]
        self.assertIn("Resuelve problemas de cantidad", prompt)
        self.assertIn("mi familia", prompt)  # le pide no repetir lo ya mostrado

    @override_settings(GEMINI_API_KEY="clave-de-prueba")
    def test_ideas_de_tema_rechaza_datos_invalidos_sin_llamar_a_gemini(self):
        with mock.patch.object(actividades_ia, "_llamar_gemini") as llamada:
            a = actividades_ia.sugerir_temas("4 años", "Matemática", "Inventada")
            b = actividades_ia.sugerir_temas("6to", "Matemática", "Resuelve problemas de cantidad")
        llamada.assert_not_called()
        self.assertFalse(a["ok"] or b["ok"])

    @override_settings(GEMINI_API_KEY="clave-de-prueba")
    def test_ideas_de_tema_con_respuesta_mala_da_error_amable(self):
        with mock.patch.object(actividades_ia, "_llamar_gemini", return_value='{"temas": []}'):
            r = actividades_ia.sugerir_temas("4 años", "Matemática", "Resuelve problemas de cantidad")
        self.assertFalse(r["ok"])
        self.assertIn("escribe el tema", r["error"])

    @override_settings(GEMINI_API_KEY="clave-de-prueba")
    def test_competencias_nuevas_son_validas_para_proponer(self):
        with mock.patch.object(actividades_ia, "_llamar_gemini", return_value=_respuesta_gemini()):
            r = actividades_ia.sugerir_actividad(
                "5 años", "Castellano como segunda lengua", "Se comunica oralmente en castellano como segunda lengua", "los animales")
        self.assertTrue(r["ok"])

    def test_el_curriculo_no_tiene_competencias_repetidas(self):
        todas = [c for lista in actividades_ia.CURRICULO.values() for c in lista]
        self.assertEqual(len(todas), len(set(todas)))
        self.assertEqual(len(todas), 14)  # las 14 del Programa Curricular de Inicial, ciclo II
        self.assertIn("Castellano como segunda lengua", actividades_ia.AREAS)
        self.assertEqual(len(actividades_ia.CURRICULO["Personal Social"]), 3)


# En produccion los estaticos llevan un manifiesto (collectstatic); en las pruebas no hace falta.
ALMACENAMIENTO_SIMPLE = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=ALMACENAMIENTO_SIMPLE)
class VistasActividades(BaseActividades):
    def entrar(self, usuario_id, rol, salon="", director=False):
        cliente = Client()
        sesion = cliente.session
        sesion.update({
            "usuario_id": str(usuario_id), "usuario_nombre": "Prueba", "usuario_rol": rol,
            "usuario_es_director": director, "usuario_salon": salon,
        })
        sesion.save()
        cliente.cookies[settings.SESSION_COOKIE_NAME] = sesion.session_key
        return cliente

    def test_familia_ve_la_actividad_de_su_salon_y_responde(self):
        self.publicar("4 años", "Buscamos cosas rojas")
        self.publicar("5 años", "Solo para cinco")
        cliente = self.entrar(self.padre4, "familia")
        pagina = cliente.get("/panel/actividades/")
        self.assertEqual(pagina.status_code, 200)
        html = pagina.content.decode()
        self.assertIn("Buscamos cosas rojas", html)
        self.assertNotIn("Solo para cinco", html)
        act_id = str(self.db.actividades_casa.find_one({"titulo": "Buscamos cosas rojas"})["_id"])
        r = cliente.post("/panel/actividades/", {
            "accion": "responder", "alumno_id": str(self.ana), "actividad_id": act_id, "descripcion": "Listo",
            "archivos": io.BytesIO(_jpeg()),
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.db.trabajos_entregas.count_documents({"tipo": "actividad"}), 1)
        self.assertIn("Ya enviaste", cliente.get("/panel/actividades/").content.decode())

    def test_etiqueta_ia_solo_donde_hay_ia_y_solo_para_el_personal(self):
        docente = self.entrar(self.docente4, "personal", salon="4 años")
        actividades = docente.get("/panel/actividades/").content.decode()
        # Menu lateral, titulo y pestana de Actividades para casa llevan IA.
        self.assertIn('Tareas<span class="panel-tag panel-tag-ia">IA</span>', actividades)
        self.assertIn("ac-titulo-fila", actividades)
        self.assertIn('Actividades para casa<span class="tt-ia">IA</span>', actividades)
        # La pestana de inasistencia no usa IA: no lleva etiqueta.
        self.assertIn("Entrega por inasistencia</a>", actividades)
        inasistencia = docente.get("/panel/trabajos/").content.decode()
        self.assertNotIn("ac-titulo-fila", inasistencia)
        self.assertIn("Entrega por inasistencia</a>", inasistencia)
        # La familia no usa la IA: no ve la etiqueta.
        familia = self.entrar(self.padre4, "familia").get("/panel/actividades/").content.decode()
        self.assertNotIn('Tareas<span class="panel-tag panel-tag-ia">IA</span>', familia)
        self.assertNotIn('class="tt-ia"', familia)

    def test_familia_no_puede_responder_por_un_alumno_ajeno(self):
        act = self.publicar("5 años")
        cliente = self.entrar(self.padre4, "familia")
        cliente.post("/panel/actividades/", {
            "accion": "responder", "alumno_id": str(self.luis), "actividad_id": str(act["_id"]),
            "archivos": io.BytesIO(_jpeg()),
        })
        self.assertEqual(self.db.trabajos_entregas.count_documents({}), 0)

    def test_docente_ve_solo_su_salon_y_publica_en_su_salon(self):
        self.publicar("4 años", "De cuatro")
        self.publicar("5 años", "De cinco")
        cliente = self.entrar(self.docente4, "personal", salon="4 años")
        html = cliente.get("/panel/actividades/").content.decode()
        self.assertIn("De cuatro", html)
        self.assertNotIn("De cinco", html)
        # Aunque mande otro salon en el formulario, se publica en el suyo.
        cliente.post("/panel/actividades/", {
            "accion": "publicar", "salon": "5 años", "titulo": "Nueva", "indicaciones": "Hacer algo",
            "area": "Matemática", "competencia": "Resuelve problemas de cantidad", "origen_ia": "1",
        })
        nueva = self.db.actividades_casa.find_one({"titulo": "Nueva"})
        self.assertEqual(nueva["salon"], "4 años")
        self.assertTrue(nueva["origen_ia"])

    def test_direccion_ve_todos_los_salones(self):
        self.publicar("4 años", "De cuatro")
        self.publicar("5 años", "De cinco")
        cliente = self.entrar(self.direccion, "personal", director=True)
        html = cliente.get("/panel/actividades/").content.decode()
        self.assertIn("De cuatro", html)
        self.assertIn("De cinco", html)

    def test_sugerir_es_solo_para_el_personal(self):
        familia = self.entrar(self.padre4, "familia")
        self.assertEqual(familia.post("/panel/actividades/sugerir/", {"salon": "4 años"}).status_code, 403)
        docente = self.entrar(self.docente4, "personal", salon="4 años")
        with override_settings(GEMINI_API_KEY="x"), mock.patch.object(actividades_ia, "_llamar_gemini", return_value=_respuesta_gemini()):
            r = docente.post("/panel/actividades/sugerir/", {
                "area": "Matemática", "competencia": "Resuelve problemas de cantidad", "tema": "colores",
            })
        self.assertTrue(r.json()["ok"])
        self.assertEqual(self.db.actividades_casa.count_documents({}), 0)  # solo propone, no guarda

    def test_temas_es_solo_para_el_personal_y_no_guarda_nada(self):
        familia = self.entrar(self.padre4, "familia")
        self.assertEqual(familia.post("/panel/actividades/temas/", {"salon": "4 años"}).status_code, 403)
        docente = self.entrar(self.docente4, "personal", salon="4 años")
        respuesta = json.dumps({"temas": ["Los colores", "Mi familia"]})
        with override_settings(GEMINI_API_KEY="x"), mock.patch.object(actividades_ia, "_llamar_gemini", return_value=respuesta):
            r = docente.post("/panel/actividades/temas/", {
                "area": "Matemática", "competencia": "Resuelve problemas de cantidad", "evitar": json.dumps(["Mi familia"]),
            })
            malo = docente.post("/panel/actividades/temas/", {
                "area": "Matemática", "competencia": "Resuelve problemas de cantidad", "evitar": "esto no es json",
            })
        self.assertEqual(r.json()["temas"], ["Los colores"])
        self.assertTrue(malo.json()["ok"])  # un "evitar" roto no tumba la peticion
        self.assertEqual(self.db.actividades_casa.count_documents({}), 0)

    def test_formulario_muestra_las_competencias_completas(self):
        docente = self.entrar(self.docente4, "personal", salon="4 años")
        html = docente.get("/panel/actividades/").content.decode()
        self.assertIn("amada por Dios", html)
        self.assertIn("Castellano como segunda lengua", html)
        self.assertIn("Se desenvuelve en entornos virtuales generados por las TIC", html)
        self.assertIn('id="acBtnTemas"', html)

    def test_adjunto_solo_para_el_salon_correcto(self):
        act = self.publicar("4 años", adjunto=("ficha.jpg", _jpeg()))
        url = f"/panel/actividades/{act['_id']}/adjunto/"
        self.assertEqual(self.entrar(self.padre4, "familia").get(url).status_code, 200)
        self.assertEqual(self.entrar(self.padre5, "familia").get(url).status_code, 404)
        self.assertEqual(self.entrar(self.docente4, "personal", salon="4 años").get(url).status_code, 200)
        self.assertEqual(self.entrar(self.docente4, "personal", salon="5 años").get(url).status_code, 404)

    def test_las_pantallas_viejas_de_inasistencia_siguen_funcionando(self):
        for usuario, rol, extra in ((self.direccion, "personal", {"director": True}), (self.padre4, "familia", {})):
            r = self.entrar(usuario, rol, **extra).get("/panel/trabajos/")
            self.assertEqual(r.status_code, 200)
            self.assertIn("Entrega por inasistencia", r.content.decode())
            self.assertIn("Actividades para casa", r.content.decode())  # pestaña

    def test_el_historial_de_la_familia_tambien_muestra_las_actividades(self):
        act = self.publicar("4 años", "Buscamos cosas rojas")
        actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "Mira", [("a.jpg", _jpeg())])
        r = self.entrar(self.padre4, "familia").get("/panel/trabajos/historial/")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("Buscamos cosas rojas", html)
        self.assertIn("Actividad", html)


@override_settings(STORAGES=ALMACENAMIENTO_SIMPLE)
class ApiMovilActividades(BaseActividades):
    def token(self, usuario_id):
        from .movil import generar_token
        return generar_token(usuario_id)

    def api(self, usuario_id, metodo, url, datos=None, json_cuerpo=None):
        cliente = Client()
        extra = {"HTTP_AUTHORIZATION": f"Bearer {self.token(usuario_id)}"}
        if json_cuerpo is not None:
            return getattr(cliente, metodo)(url, json.dumps(json_cuerpo), content_type="application/json", **extra)
        return getattr(cliente, metodo)(url, datos or {}, **extra)

    def test_sin_token_no_entra(self):
        self.assertEqual(Client().get("/api/movil/actividades/familia/").status_code, 401)
        self.assertEqual(Client().get("/api/movil/actividades/personal/").status_code, 401)

    def test_cada_rol_usa_solo_lo_suyo(self):
        self.assertEqual(self.api(self.docente4, "get", "/api/movil/actividades/familia/").status_code, 403)
        self.assertEqual(self.api(self.padre4, "get", "/api/movil/actividades/personal/").status_code, 403)
        self.assertEqual(self.api(self.padre4, "post", "/api/movil/actividades/personal/crear/", json_cuerpo={}).status_code, 403)
        self.assertEqual(self.api(self.padre4, "post", "/api/movil/actividades/personal/sugerir/", json_cuerpo={}).status_code, 403)

    def test_familia_lista_y_responde(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        act = self.publicar("4 años", "De cuatro")
        self.publicar("5 años", "De cinco")
        r = self.api(self.padre4, "get", "/api/movil/actividades/familia/")
        self.assertEqual(r.status_code, 200)
        hijos = r.json()["hijos"]
        self.assertEqual([a["titulo"] for a in hijos[0]["actividades"]], ["De cuatro"])
        self.assertEqual(hijos[0]["abiertas"], 1)
        r = self.api(self.padre4, "post", "/api/movil/actividades/familia/responder/", {
            "alumno_id": str(self.ana), "actividad_id": str(act["_id"]), "descripcion": "Hecho",
            "archivos": SimpleUploadedFile("rojo.jpg", _jpeg(), "image/jpeg"),
        })
        self.assertEqual(r.status_code, 200, r.content)
        hijos = self.api(self.padre4, "get", "/api/movil/actividades/familia/").json()["hijos"]
        self.assertEqual(len(hijos[0]["actividades"][0]["entregas"]), 1)
        self.assertEqual(hijos[0]["abiertas"], 0)

    def test_familia_no_responde_por_hijo_ajeno_ni_actividad_de_otro_salon(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        act5 = self.publicar("5 años")
        archivo = lambda: SimpleUploadedFile("a.jpg", _jpeg(), "image/jpeg")
        r = self.api(self.padre4, "post", "/api/movil/actividades/familia/responder/", {
            "alumno_id": str(self.luis), "actividad_id": str(act5["_id"]), "archivos": archivo()})
        self.assertEqual(r.status_code, 400)
        r = self.api(self.padre4, "post", "/api/movil/actividades/familia/responder/", {
            "alumno_id": str(self.ana), "actividad_id": str(act5["_id"]), "archivos": archivo()})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.db.trabajos_entregas.count_documents({}), 0)

    def test_docente_publica_en_su_salon_y_ve_solo_el_suyo(self):
        self.publicar("5 años", "De cinco")
        r = self.api(self.docente4, "post", "/api/movil/actividades/personal/crear/", json_cuerpo={
            "salon": "5 años", "titulo": "Desde el celular", "indicaciones": "Hacer algo",
            "area": "Comunicación", "competencia": "Se comunica oralmente en su lengua materna",
        })
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.db.actividades_casa.find_one({"titulo": "Desde el celular"})["salon"], "4 años")
        datos = self.api(self.docente4, "get", "/api/movil/actividades/personal/").json()
        self.assertEqual([a["titulo"] for a in datos["actividades"]], ["Desde el celular"])
        self.assertEqual(datos["salones"], ["4 años"])
        self.assertEqual(self.api(self.direccion, "get", "/api/movil/actividades/personal/").json()["salones"], ["Cuna", "4 años", "5 años"])

    def test_docente_no_toca_actividades_de_otro_salon(self):
        act5 = self.publicar("5 años")
        for accion in ("cerrar", "borrar", "recordar"):
            r = self.api(self.docente4, "post", f"/api/movil/actividades/personal/{act5['_id']}/{accion}/")
            self.assertGreaterEqual(r.status_code, 400, accion)
        self.assertEqual(self.db.actividades_casa.count_documents({"activa": True}), 1)

    def test_revisar_respuestas_respeta_el_salon(self):
        act = self.publicar("4 años")
        e = actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.jpg", _jpeg())])
        url = f"/api/movil/actividades/personal/respuestas/{e['_id']}/revisar/"
        docente5 = self.db.usuarios.insert_one({"username": "d5", "nombre": "Profa. Rosa", "rol": "personal", "salon": "5 años"}).inserted_id
        self.assertEqual(self.api(docente5, "post", url, json_cuerpo={"comentario": "x"}).status_code, 404)
        self.assertEqual(self.api(self.docente4, "post", url, json_cuerpo={"comentario": "Muy bien"}).status_code, 200)
        self.assertEqual(self.db.trabajos_entregas.find_one({"_id": e["_id"]})["estado"], "revisado")

    def test_sugerir_devuelve_propuesta_o_error(self):
        cuerpo = {"area": "Matemática", "competencia": "Resuelve problemas de cantidad", "tema": "colores"}
        with override_settings(GEMINI_API_KEY="x"), mock.patch.object(actividades_ia, "_llamar_gemini", return_value=_respuesta_gemini()):
            r = self.api(self.docente4, "post", "/api/movil/actividades/personal/sugerir/", json_cuerpo=cuerpo)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["actividad"]["titulo"], "Buscamos cosas rojas")
        r = self.api(self.docente4, "post", "/api/movil/actividades/personal/sugerir/", json_cuerpo={**cuerpo, "competencia": "Inventada"})
        self.assertEqual(r.status_code, 502)
        self.assertEqual(self.db.actividades_casa.count_documents({}), 0)

    def test_temas_por_api_devuelve_ideas_o_error(self):
        url = "/api/movil/actividades/personal/temas/"
        cuerpo = {"area": "Comunicación", "competencia": "Lee diversos tipos de texto en su lengua materna"}
        self.assertEqual(self.api(self.padre4, "post", url, json_cuerpo=cuerpo).status_code, 403)
        respuesta = json.dumps({"temas": ["Mi cuento favorito", "Las figuras del libro"]})
        with override_settings(GEMINI_API_KEY="x"), mock.patch.object(actividades_ia, "_llamar_gemini", return_value=respuesta):
            r = self.api(self.docente4, "post", url, json_cuerpo={**cuerpo, "evitar": ["Mi cuento favorito"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["temas"], ["Las figuras del libro"])
        r = self.api(self.docente4, "post", url, json_cuerpo={**cuerpo, "competencia": "Inventada"})
        self.assertEqual(r.status_code, 502)

    def test_adjunto_por_api_respeta_el_salon(self):
        act = self.publicar("4 años", adjunto=("ficha.jpg", _jpeg()))
        url = f"/api/movil/actividades/{act['_id']}/adjunto/"
        self.assertEqual(self.api(self.padre4, "get", url).status_code, 200)
        self.assertEqual(self.api(self.padre5, "get", url).status_code, 404)

    def test_los_archivos_de_las_respuestas_siguen_protegidos(self):
        act = self.publicar("4 años")
        e = actividades.guardar_respuesta(self.hijo(self.ana), self.padre4, "M", str(act["_id"]), "", [("a.jpg", _jpeg())])
        url = f"/api/movil/tareas/archivo/{e['_id']}/0/"
        self.assertEqual(self.api(self.padre4, "get", url).status_code, 200)
        self.assertEqual(self.api(self.padre5, "get", url).status_code, 404)
        self.assertEqual(self.api(self.docente4, "get", url).status_code, 200)
