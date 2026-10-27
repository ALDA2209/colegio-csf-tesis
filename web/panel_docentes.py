"""Pantalla "Docentes y salones" del panel web (solo director/admin): asigna a cada
docente el salon que le corresponde, sin usar comandos. Un docente con salon
asignado ve solo a los alumnos y la convivencia de ese salon; sin salon ve todos."""
from bson import ObjectId
from bson.errors import InvalidId
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .auth import requiere_director, usuario_actual
from .demo import SALONES
from .mongo import get_collection


def _es_docente(u):
    """Personal activo que no es direccion ni admin. Se compara con la verdad
    de Python (no con $ne de Mongo) para aceptar la marca guardada como true, 1, etc."""
    return (
        u.get("rol") == "personal"
        and u.get("activo", True) is not False
        and not u.get("es_director")
        and not u.get("es_admin")
    )


def _docentes():
    """Cuentas de personal activas que no son director ni admin (los docentes)."""
    filas = [u for u in get_collection("usuarios").find({"rol": "personal"}) if _es_docente(u)]
    docentes = [
        {
            "id": str(u["_id"]),
            "nombre": u.get("nombre") or u.get("username", ""),
            "username": u.get("username", ""),
            "salon": u.get("salon") or "",
        }
        for u in filas
    ]
    return sorted(docentes, key=lambda d: d["nombre"].lower())


@requiere_director
@require_http_methods(["GET", "POST"])
def panel_docentes_salones(request):
    if request.method == "POST":
        salon = request.POST.get("salon", "")
        if salon and salon not in SALONES:
            messages.error(request, "Salon no valido.")
            return redirect("panel_docentes_salones")
        try:
            oid = ObjectId(request.POST.get("usuario_id", ""))
        except (InvalidId, TypeError):
            messages.error(request, "Docente no valido.")
            return redirect("panel_docentes_salones")
        usuarios = get_collection("usuarios")
        docente = usuarios.find_one({"_id": oid})
        if not docente or not _es_docente(docente):
            messages.error(request, "No se encontro al docente.")
            return redirect("panel_docentes_salones")
        if salon:
            usuarios.update_one({"_id": oid}, {"$set": {"salon": salon}})
            messages.success(request, f"{docente.get('nombre') or docente.get('username')}: salon {salon}.")
        else:
            usuarios.update_one({"_id": oid}, {"$unset": {"salon": ""}})
            messages.success(
                request, f"{docente.get('nombre') or docente.get('username')}: sin salon (ve todos los alumnos)."
            )
        return redirect("panel_docentes_salones")

    return render(request, "panel/docentes_salones.html", {
        "usuario_nombre": usuario_actual(request),
        "docentes": _docentes(),
        "salones": SALONES,
    })
