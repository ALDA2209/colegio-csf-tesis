from django.core.management.base import BaseCommand, CommandError

from web.demo import SALONES
from web.mongo import get_collection


class Command(BaseCommand):
    help = (
        "Asigna un salon (Cuna, '4 años' o '5 años') a la cuenta de un docente. "
        "Ese docente vera y marcara en Registro de asistencia solo a los alumnos "
        "de su aula. Con --quitar la cuenta vuelve a ver a todos."
    )

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("salon", nargs="?", default="")
        parser.add_argument("--quitar", action="store_true", help="Quita el salon asignado.")

    def handle(self, *args, **options):
        usuarios = get_collection("usuarios")
        usuario = usuarios.find_one({"username": options["username"]})
        if not usuario:
            raise CommandError(f"No existe el usuario '{options['username']}'.")
        if options["quitar"]:
            usuarios.update_one({"_id": usuario["_id"]}, {"$unset": {"salon": ""}})
            self.stdout.write(self.style.SUCCESS(f"'{options['username']}' ya no tiene salon asignado."))
            return
        salon = options["salon"].strip()
        if salon not in SALONES:
            raise CommandError(f"Salon invalido. Usa uno de: {', '.join(SALONES)}.")
        usuarios.update_one({"_id": usuario["_id"]}, {"$set": {"salon": salon}})
        self.stdout.write(self.style.SUCCESS(f"'{options['username']}' ahora es docente de {salon}."))
