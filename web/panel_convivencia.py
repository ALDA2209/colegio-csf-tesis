"""Vista del panel web para "Convivencia escolar": el director sube una
imagen o un video corto, Gemini lo analiza y devuelve una alerta con su
nivel de confianza. Solo para el director (igual que Registro de asistencia).
La IA solo alerta: la decision siempre es de una persona."""
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse

from . import convivencia
from .auth import requiere_director, usuario_actual, usuario_id_actual


def _volver(ver):
    destino = reverse("panel_convivencia")
    return redirect(destino + ("?ver=revisados" if ver == "revisados" else ""))


def _conteos():
    try:
        return convivencia.contar_analisis()
    except Exception as error:
        print(f"[convivencia-debug] contar_analisis fallo: {type(error).__name__}: {error}")
        return 0, 0


def _historial(ver):
    try:
        return convivencia.listar_analisis(ver=ver)
    except Exception as error:
        print(f"[convivencia-debug] listar_analisis fallo: {type(error).__name__}: {error}")
        return []


@requiere_director
def panel_convivencia(request):
    ver = "revisados" if request.GET.get("ver") == "revisados" else "pendientes"
    resultado = None
    error = None
    vista_previa = None

    if request.method == "POST":
        accion = request.POST.get("accion", "analizar")

        if accion == "revisar":
            ok = False
            try:
                ok = convivencia.marcar_revision(
                    request.POST.get("analisis_id", ""),
                    request.POST.get("revision", ""),
                    usuario_id_actual(request),
                )
            except Exception as exc:
                print(f"[convivencia-debug] marcar_revision fallo: {type(exc).__name__}: {exc}")
            if ok:
                messages.success(request, "Revision guardada.")
            else:
                messages.error(request, "No se pudo guardar la revision.")
            return _volver(ver)

        if accion in ("borrar", "limpiar"):
            borrados = 0
            try:
                if accion == "borrar":
                    borrados = convivencia.borrar_analisis(request.POST.get("analisis_id", ""))
                else:
                    borrados = convivencia.borrar_todos()
            except Exception as exc:
                print(f"[convivencia-debug] {accion} fallo: {type(exc).__name__}: {exc}")
            if borrados:
                messages.success(
                    request,
                    "Analisis borrado." if accion == "borrar" else f"Historial limpiado ({borrados} analisis).",
                )
            else:
                messages.error(request, "No se pudo borrar (o ya no habia nada que borrar).")
            return _volver(ver)

        archivo = request.FILES.get("archivo")
        if not archivo:
            error = "Elige una imagen o un video para analizar."
        else:
            clasificado = convivencia.tipo_archivo(archivo.name, archivo.content_type)
            if clasificado is None:
                error = "Formato no valido. Usa JPG, PNG o WEBP para imagenes, y MP4, WEBM o MOV para videos."
            else:
                tipo, mime = clasificado
                limite = convivencia.MAX_IMAGEN_BYTES if tipo == "imagen" else convivencia.MAX_VIDEO_BYTES
                if archivo.size > limite:
                    error = f"El archivo pesa demasiado (maximo {limite // (1024 * 1024)} MB para {tipo}s)."
                else:
                    try:
                        datos = archivo.read()
                        if tipo == "imagen":
                            datos, mime = convivencia.preparar_imagen(datos)
                        respuesta = convivencia.analizar(datos, mime)
                    except ValueError as exc:
                        respuesta = {"ok": False, "error": str(exc)}
                    except Exception as exc:
                        print(f"[convivencia-debug] analisis fallo: {type(exc).__name__}: {exc}")
                        respuesta = {"ok": False, "error": "Ocurrio un error al analizar el archivo."}

                    if respuesta["ok"]:
                        resultado = respuesta["resultado"]
                        resultado["archivo"] = archivo.name
                        resultado["tipo_archivo"] = tipo
                        resultado["modelo"] = respuesta["modelo"]
                        # Camara en vivo: se analiza un fotograma cada pocos segundos. Para no
                        # llenar el historial, solo se guarda el fotograma si la IA ve algo.
                        en_vivo = request.POST.get("en_vivo") == "1"
                        hay_novedad = bool(resultado.get("alerta") or resultado.get("posible_agresion"))
                        if en_vivo:
                            try:
                                convivencia.guardar_registro_vivo(
                                    usuario_id_actual(request), archivo.name, respuesta["modelo"], resultado,
                                )
                            except Exception as exc:
                                print(f"[convivencia-debug] registro vivo fallo: {type(exc).__name__}: {exc}")
                        if not en_vivo or hay_novedad:
                            try:
                                convivencia.guardar_analisis(
                                    usuario_id_actual(request), archivo.name, tipo,
                                    respuesta["modelo"], resultado,
                                )
                            except Exception as exc:
                                print(f"[convivencia-debug] guardar_analisis fallo: {type(exc).__name__}: {exc}")
                                messages.warning(request, "El analisis funciono, pero no se pudo guardar en el historial.")
                    else:
                        error = respuesta["error"]

    conteos = _conteos()
    contexto = {
        "usuario_nombre": usuario_actual(request),
        "resultado": resultado,
        "error": error,
        "historial": _historial(ver),
        "ver": ver,
        "n_pendientes": conteos[0],
        "n_revisados": conteos[1],
        "umbral_pct": int(convivencia.UMBRAL_ALERTA * 100),
        "max_imagen_mb": convivencia.MAX_IMAGEN_BYTES // (1024 * 1024),
        "max_video_mb": convivencia.MAX_VIDEO_BYTES // (1024 * 1024),
    }
    return render(request, "panel/convivencia.html", contexto)
