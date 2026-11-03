from unittest import mock

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

URL = "panel_login"

# En las pruebas no hay "collectstatic": se usa el almacenamiento simple de estaticos.
ESTATICOS_SIMPLES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(DEBUG=False, STORAGES=ESTATICOS_SIMPLES)
class LoginCaptchaTests(SimpleTestCase):
    """Sin claves en el servidor, el login queda como siempre (sin casilla)."""

    def test_sin_claves_no_hay_casilla(self):
        with mock.patch.dict("os.environ", {}, clear=False) as env:
            env.pop("RECAPTCHA_SITE_KEY", None)
            env.pop("RECAPTCHA_SECRET_KEY", None)
            r = self.client.get(reverse(URL))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "data-sitekey")
        self.assertNotContains(r, "recaptcha/api.js")

    def test_sin_claves_el_login_no_pide_casilla(self):
        with mock.patch.dict("os.environ", {}, clear=False) as env:
            env.pop("RECAPTCHA_SITE_KEY", None)
            env.pop("RECAPTCHA_SECRET_KEY", None)
            with mock.patch("web.panel.autenticar", return_value=None) as aut:
                r = self.client.post(reverse(URL), {"username": "u", "password": "p"})
        aut.assert_called_once()
        self.assertContains(r, "Usuario o contrasena incorrectos.")


@override_settings(DEBUG=False, STORAGES=ESTATICOS_SIMPLES)
@mock.patch.dict("os.environ", {"RECAPTCHA_SITE_KEY": "site123", "RECAPTCHA_SECRET_KEY": "sec123"})
class LoginConCaptchaTests(SimpleTestCase):
    def test_con_claves_aparece_la_casilla(self):
        r = self.client.get(reverse(URL))
        self.assertContains(r, 'class="g-recaptcha" data-sitekey="site123"')
        self.assertContains(r, "recaptcha/api.js")

    def test_sin_marcar_la_casilla_no_inicia_sesion(self):
        with mock.patch("web.panel.autenticar") as aut:
            r = self.client.post(reverse(URL), {"username": "ana", "password": "x"})
        aut.assert_not_called()
        self.assertContains(r, "No soy un robot")
        self.assertContains(r, 'value="ana"')  # no pierde el usuario escrito

    def test_google_dice_que_no_es_valido(self):
        with mock.patch("web.panel.verificar_recaptcha", return_value=False), \
                mock.patch("web.panel.autenticar") as aut:
            r = self.client.post(reverse(URL), {"username": "ana", "password": "x", "g-recaptcha-response": "t"})
        aut.assert_not_called()
        self.assertContains(r, "No soy un robot")

    def test_casilla_valida_deja_autenticar(self):
        with mock.patch("web.panel.verificar_recaptcha", return_value=True), \
                mock.patch("web.panel.autenticar", return_value=None) as aut:
            r = self.client.post(reverse(URL), {"username": "ana", "password": "x", "g-recaptcha-response": "t"})
        aut.assert_called_once()
        self.assertContains(r, "Usuario o contrasena incorrectos.")
