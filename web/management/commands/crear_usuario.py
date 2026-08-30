import getpass

from django.core.management.base import BaseCommand

from web.auth import crear_usuario


class Command(BaseCommand):
    help = "Crea o actualiza un usuario del panel de gestión (guardado en MongoDB)."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("password", nargs="?", default=None)
        parser.add_argument("--nombre", default="")
        parser.add_argument("--rol", default="personal")

    def handle(self, *args, **options):
        password = options["password"] or getpass.getpass("Contraseña: ")
        crear_usuario(
            options["username"], password, nombre=options["nombre"], rol=options["rol"]
        )
        self.stdout.write(self.style.SUCCESS(f"Usuario '{options['username']}' listo."))
