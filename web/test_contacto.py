from unittest import mock

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

ESTATICOS_SIMPLES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

DATOS = {"nombre": "Ana", "apellido": "Ruiz", "email": "a@b.com", "telefono": "",
         "edad": "4", "asunto": "programas", "mensaje": "Hola"}

SIN_CLAVES = {"RECAPTCHA_SITE_KEY": "", "RECAPTCHA_SECRET_KEY": ""}
CON_CLAVES = {"RECAPTCHA_SITE_KEY": "site123", "RECAPTCHA_SECRET_KEY": "sec123"}


@override_settings(DEBUG=False, STORAGES=ESTATICOS_SIMPLES)
@mock.patch.dict("os.environ", SIN_CLAVES)
class ContactoTests(SimpleTestCase):
    """Formulario de contacto sin claves de reCAPTCHA: funciona como siempre."""

    def test_formulario_sin_nombre_del_nino_y_edad_opcional(self):
        r = self.client.get(reverse("contacto"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'name="nombre_nino"')
        self.assertContains(r, "Edad de tu hijo/a (opcional)")
        self.assertNotContains(r, "data-sitekey")

    def test_enviar_sin_nombre_del_nino(self):
        with mock.patch("web.views.crear_solicitud") as crear, mock.patch("web.views.enviar_correo") as correo:
            r = self.client.post(reverse("contacto"), DATOS)
        self.assertEqual(r.status_code, 200)
        guardado = crear.call_args[0][0]
        self.assertNotIn("nombre_nino", guardado)
        self.assertEqual(guardado["edad"], "4")
        cuerpo = correo.call_args[0][2]
        self.assertIn("Edad del nino: 4", cuerpo)
        self.assertNotIn("Nino:", cuerpo)


@override_settings(DEBUG=False, STORAGES=ESTATICOS_SIMPLES)
@mock.patch.dict("os.environ", CON_CLAVES)
class ContactoConCaptchaTests(SimpleTestCase):
    def test_aparece_la_casilla(self):
        r = self.client.get(reverse("contacto"))
        self.assertContains(r, 'class="g-recaptcha" data-sitekey="site123"')
        self.assertContains(r, "recaptcha/api.js")

    def test_sin_marcar_la_casilla_no_se_envia(self):
        with mock.patch("web.views.crear_solicitud") as crear, mock.patch("web.views.enviar_correo") as correo:
            r = self.client.post(reverse("contacto"), DATOS)
        crear.assert_not_called()
        correo.assert_not_called()
        self.assertContains(r, "No soy un robot")
        self.assertNotIn("modal-exito').style.display='flex'", r.content.decode())

    def test_casilla_valida_envia_el_mensaje(self):
        with mock.patch("web.views.verificar_recaptcha", return_value=True), \
                mock.patch("web.views.crear_solicitud") as crear, mock.patch("web.views.enviar_correo"):
            r = self.client.post(reverse("contacto"), {**DATOS, "g-recaptcha-response": "token"})
        crear.assert_called_once()
        self.assertIn("modal-exito').style.display='flex'", r.content.decode())

    def test_google_rechaza_el_token(self):
        with mock.patch("web.views.verificar_recaptcha", return_value=False), \
                mock.patch("web.views.crear_solicitud") as crear:
            self.client.post(reverse("contacto"), {**DATOS, "g-recaptcha-response": "malo"})
        crear.assert_not_called()
