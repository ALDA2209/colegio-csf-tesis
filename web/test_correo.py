from django.test import SimpleTestCase

from .correo import (
    _texto_a_html,
    cuerpo_registro_aprobado,
    cuerpo_respuesta_asunto,
    fecha_legible,
)


class CorreoAmigableTests(SimpleTestCase):
    def test_fecha_legible(self):
        self.assertEqual(fecha_legible("2026-11-04"), "miércoles 4 de noviembre de 2026")
        self.assertEqual(fecha_legible("no es fecha"), "no es fecha")

    def test_respuesta_aprobada_con_fecha_y_nombre(self):
        t = cuerpo_respuesta_asunto("pablo silva", "aprobada", "2026-11-04")
        self.assertIn("¡Hola, Pablo!", t)
        self.assertIn("miércoles 4 de noviembre de 2026", t)

    def test_respuesta_sin_clave_conocida(self):
        t = cuerpo_respuesta_asunto("", "", "")
        self.assertTrue(t.startswith("¡Hola!"))
        self.assertIn("ya fue atendida", t)

    def test_registro_aprobado_lleva_el_link_solo_en_su_linea(self):
        t = cuerpo_registro_aprobado("Ana Ruiz", ["Luis"], "https://sitio.pe/confirmar/x")
        self.assertIn("\nhttps://sitio.pe/confirmar/x\n", t)
        self.assertIn("La inscripción de Luis", t)

    def test_html_escapa_texto_externo(self):
        h = _texto_a_html('Nombre: <b>x</b>\n<script>alert(1)</script>', firma=False)
        self.assertNotIn("<script>", h)
        self.assertIn("&lt;script&gt;", h)

    def test_link_es_enlace_solo_con_firma(self):
        con = _texto_a_html("¡Hola, X!\nhttps://sitio.pe/t?a=1&b=2")
        self.assertIn("Activar mi cuenta", con)
        self.assertIn("a=1&amp;b=2", con)
        sin = _texto_a_html("https://sitio.pe/t", firma=False)
        self.assertNotIn("Activar mi cuenta", sin)
        self.assertNotIn("Con cariño", sin)
