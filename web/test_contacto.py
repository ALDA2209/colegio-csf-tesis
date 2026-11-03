from unittest import mock

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

ESTATICOS_SIMPLES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(DEBUG=False, STORAGES=ESTATICOS_SIMPLES)
class ContactoTests(SimpleTestCase):
    def test_formulario_sin_nombre_del_nino_y_edad_opcional(self):
        r = self.client.get(reverse("contacto"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'name="nombre_nino"')
        self.assertContains(r, "Edad de tu hijo/a (opcional)")

    def test_enviar_sin_nombre_del_nino(self):
        datos = {"nombre": "Ana", "apellido": "Ruiz", "email": "a@b.com", "telefono": "",
                 "edad": "4", "asunto": "programas", "mensaje": "Hola"}
        with mock.patch("web.views.crear_solicitud") as crear, mock.patch("web.views.enviar_correo") as correo:
            r = self.client.post(reverse("contacto"), datos)
        self.assertEqual(r.status_code, 200)
        guardado = crear.call_args[0][0]
        self.assertNotIn("nombre_nino", guardado)
        self.assertEqual(guardado["edad"], "4")
        cuerpo = correo.call_args[0][2]
        self.assertIn("Edad del nino: 4", cuerpo)
        self.assertNotIn("Nino:", cuerpo)
