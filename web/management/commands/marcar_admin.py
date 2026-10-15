from django.core.management.base import BaseCommand, CommandError

from web.mongo import get_collection


class Command(BaseCommand):
    help = (
        "Marca una cuenta como Admin (puede usar el selector 'Ver como' del modo "
        "demostracion). Tambien le da la marca de directora. Opcional: --nombre."
    )

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--nombre", default="")
        parser.add_argument("--quitar", action="store_true", help="Quita la marca de Admin.")

    def handle(self, *args, **options):
        usuarios = get_collection("usuarios")
        usuario = usuarios.find_one({"username": options["username"]})
        if not usuario:
            raise CommandError(f"No existe el usuario '{options['username']}'.")
        cambios = {"es_admin": not options["quitar"]}
        if not options["quitar"]:
            cambios["es_director"] = True
        if options["nombre"]:
            cambios["nombre"] = options["nombre"]
        usuarios.update_one({"_id": usuario["_id"]}, {"$set": cambios})
        accion = "ya NO es Admin" if options["quitar"] else "ahora es Admin"
        self.stdout.write(self.style.SUCCESS(f"'{options['username']}' {accion}."))
