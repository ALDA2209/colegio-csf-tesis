from django.core.management.base import BaseCommand

from web.demo import SALONES, salon_por_edad
from web.mongo import get_collection


class Command(BaseCommand):
    help = (
        "Modo demostracion: asigna un salon (Cuna, 4 anos o 5 anos) a los alumnos "
        "aprobados que aun no lo tienen, segun su edad. No crea ni borra alumnos. "
        "Se puede repetir sin problema. Usa --simular para ver el resultado sin guardar."
    )

    def add_arguments(self, parser):
        parser.add_argument("--simular", action="store_true", help="Solo muestra, no guarda.")

    def handle(self, *args, **options):
        alumnos = get_collection("alumnos")
        conteo = {s: 0 for s in SALONES}
        sin_edad = 0
        asignados = 0
        for a in alumnos.find({"estado": "aprobado"}):
            salon = a.get("salon")
            if not salon:
                salon = salon_por_edad(a.get("edad"))
                if not salon:
                    sin_edad += 1
                    continue
                if not options["simular"]:
                    alumnos.update_one({"_id": a["_id"]}, {"$set": {"salon": salon}})
                asignados += 1
            conteo[salon] = conteo.get(salon, 0) + 1
        modo = "(simulacion, no se guardo nada) " if options["simular"] else ""
        self.stdout.write(self.style.SUCCESS(f"{modo}Salones asignados a {asignados} alumnos."))
        for s in SALONES:
            self.stdout.write(f"  {s}: {conteo.get(s, 0)} alumnos")
        if sin_edad:
            self.stdout.write(self.style.WARNING(f"  {sin_edad} alumnos sin edad: quedaron sin salon."))
