from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from .alumnos import alumnos_aprobados, alumnos_de_padre, aprobar_alumno, eventos_hoy_de_alumno, rechazar_alumno
from .auth import (
    aprobar_registro,
    autenticar,
    cerrar_sesion,
    eliminar_historial_matricula,
    iniciar_sesion,
    limpiar_historial_matriculas,
    listar_historial_matriculas,
    listar_registros_pendientes,
    rechazar_registro,
    armar_motivo_rechazo,
    registrar_historial_matricula,
    requiere_login,
    usuario_actual,
    usuario_doc_actual,
    usuario_es_director,
    usuario_id_actual,
    usuario_rol,
)
from .captcha import captcha_activo, obtener_site_key, verificar_recaptcha
from .correo import cuerpo_bienvenida, cuerpo_respuesta_asunto, enviar_correo
from .demo import nombres_alumnos_del_salon, resumen_dashboard_salon, salon_demo, salon_registro_web
from .ml_asistencia import riesgo_inasistencia_alumnos
from .movil import resumen_dashboard
from .notificaciones import enviar_push_a_usuario
from .solicitudes import (
    ASUNTO_CHOICES,
    ASUNTO_LABELS,
    RESPUESTA_CHOICES,
    RESPUESTA_TEXTOS,
    buscar_usuario_familia_por_correo,
    crear_solicitud,
    eliminar_solicitud,
    eliminar_solicitudes,
    limpiar_solicitudes,
    listar_solicitudes,
    listar_solicitudes_de_usuario,
    marcar_atendida,
    obtener_solicitud,
)
from .timbre import (
    TIPO_LABELS,
    TIPOS_VALIDOS,
    obtener_eventos_hoy,
    obtener_horarios,
    registrar_evento_manual,
    serie_timbre_ultimos_7_dias,
)


def panel_login(request):
    error = None
    username = ""
    usa_captcha = captcha_activo()
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        if usa_captcha and not verificar_recaptcha(request.POST.get("g-recaptcha-response", "")):
            return render(request, "panel/login.html", {
                "error": "Marca la casilla «No soy un robot» para continuar.",
                "username": username,
                "recaptcha_site_key": obtener_site_key(),
            })
        resultado = autenticar(username, password)
        usuario = resultado if isinstance(resultado, dict) else None
        motivo = resultado if not isinstance(resultado, dict) else None
        if usuario:
            iniciar_sesion(request, usuario)
            return redirect("panel_inicio")
        if motivo == "rechazado":
            error = "Tu registro fue rechazado. Contacta a la institucion."
        elif motivo == "pendiente":
            error = "Tu registro aun no ha sido aprobado por la institucion."
        elif motivo == "correo_no_confirmado":
            error = "Debes confirmar tu correo electronico antes de iniciar sesion."
        else:
            error = "Usuario o contrasena incorrectos."
    return render(request, "panel/login.html", {
        "error": error,
        "username": username,
        "recaptcha_site_key": obtener_site_key() if usa_captcha else "",
    })


def panel_logout(request):
    cerrar_sesion(request)
    return redirect("panel_login")


@requiere_login
def panel_timbre(request):
    return render(
        request,
        "panel/timbre.html",
        {
            "usuario_nombre": usuario_actual(request),
            "tipos": TIPOS_VALIDOS,
            "tipo_labels": TIPO_LABELS,
            "eventos_hoy": obtener_eventos_hoy(),
            "horarios": obtener_horarios(),
        },
    )


@requiere_login
def panel_tocar_timbre(request, tipo):
    # Tocar el timbre es solo del personal: una cuenta de familia no debe poder llamarlo.
    if usuario_rol(request) != "personal":
        return redirect("panel_inicio")
    if request.method == "POST" and tipo in TIPOS_VALIDOS:
        registrar_evento_manual(tipo, usuario_actual(request))
        messages.success(request, "Timbre registrado: " + TIPO_LABELS.get(tipo, tipo))
    return redirect("panel_timbre")


@requiere_login
def panel_dashboard(request):
    # El dashboard muestra datos de todos los alumnos: solo para el personal.
    if usuario_rol(request) != "personal":
        return redirect("panel_inicio")
    return render(request, "panel/dashboard.html", {"usuario_nombre": usuario_actual(request)})


@requiere_login
def panel_dashboard_datos(request):
    # Incluye nombres de alumnos en riesgo: una cuenta de familia no debe leerlos.
    if usuario_rol(request) != "personal":
        return JsonResponse({"error": "Sin acceso"}, status=403)
    salon = salon_registro_web(request)
    if salon:
        return JsonResponse(resumen_dashboard_salon(salon))
    return JsonResponse(resumen_dashboard())


@requiere_login
def panel_riesgo_inasistencia(request):
    if usuario_rol(request) != "personal":
        return redirect("panel_inicio")

    riesgo_alumnos = riesgo_inasistencia_alumnos(limite=None)
    salon = salon_registro_web(request)
    if salon:
        propios = nombres_alumnos_del_salon(salon)
        riesgo_alumnos = [r for r in riesgo_alumnos if r.get("alumno") in propios]
    total_alto = sum(1 for r in riesgo_alumnos if r["riesgo"] == "Alto")
    total_medio = sum(1 for r in riesgo_alumnos if r["riesgo"] == "Medio")

    contexto = {
        "usuario_nombre": usuario_actual(request),
        "riesgo_alumnos": riesgo_alumnos,
        "total_alto": total_alto,
        "total_medio": total_medio,
    }
    return render(request, "panel/riesgo_inasistencia.html", contexto)


@requiere_login
def panel_inicio(request):
    if usuario_rol(request) == "familia":
        hijos = alumnos_de_padre(usuario_id_actual(request))
        # Cada cuenta de familia es de un apoderado y su hijo/a; si hubiera mas de
        # uno (cuentas antiguas) se muestran los demas debajo.
        hijo = hijos[0] if hijos else None
        eventos_hijo = []
        if hijo and hijo.get("estado") == "aprobado":
            eventos_hijo = eventos_hoy_de_alumno(hijo["_id"], para_familia=True)
        return render(request, "panel/inicio_familia.html", {
            "usuario_nombre": usuario_actual(request),
            "hijo": hijo,
            "hijos_extra": hijos[1:],
            "eventos_hijo": eventos_hijo,
            "hijos": hijos,
            "total_hijos": len(hijos),
            "total_aprobados": sum(1 for h in hijos if h.get("estado") == "aprobado"),
            "total_pendientes": sum(1 for h in hijos if h.get("estado") == "pendiente"),
            "horarios": obtener_horarios(),
            "serie_timbre": serie_timbre_ultimos_7_dias(),
        })

    solicitudes = listar_solicitudes()
    pendientes_registro = listar_registros_pendientes()
    riesgo_alumnos = riesgo_inasistencia_alumnos(limite=None)
    # Igual que en la pagina de Clasificacion ML: el docente con salon ve solo
    # a los alumnos de su salon, asi el numero de Inicio coincide con la lista.
    salon = salon_registro_web(request)
    if salon:
        propios = nombres_alumnos_del_salon(salon)
        riesgo_alumnos = [r for r in riesgo_alumnos if r.get("alumno") in propios]
    en_riesgo_ml = sum(1 for r in riesgo_alumnos if r["riesgo"] in ("Alto", "Medio"))

    contexto = {
        "usuario_nombre": usuario_actual(request),
        "pendientes": sum(1 for s in solicitudes if not s.get("atendida")),
        "total": len(solicitudes),
        "total_pendientes_registro": len(pendientes_registro),
        "eventos_hoy": obtener_eventos_hoy(),
        "en_riesgo_ml": en_riesgo_ml,
        "riesgo_alto": sum(1 for r in riesgo_alumnos if r["riesgo"] == "Alto"),
        "riesgo_medio": sum(1 for r in riesgo_alumnos if r["riesgo"] == "Medio"),
        "riesgo_top": [_fila_riesgo_inicio(r) for r in riesgo_alumnos[:3]],
    }
    return render(request, "panel/inicio.html", contexto)


def _fila_riesgo_inicio(r):
    """Datos de un alumno para la lista corta de Inicio. Todo sale del mismo
    calculo de la pagina Clasificacion ML; aqui solo se redacta el motivo."""
    partes = []
    if r.get("racha_faltas", 0) >= 2:
        partes.append(f"{r['racha_faltas']} faltas seguidas")
    if r.get("dias_no_asistio", 0):
        n = r["dias_no_asistio"]
        partes.append(f"{n} inasistencia{'s' if n != 1 else ''} en {r['dias_con_dato']} días registrados")
    if r.get("dias_tardanza", 0) >= 2:
        partes.append(f"{r['dias_tardanza']} tardanzas")
    motivo = " · ".join(partes) or f"Asistencia baja en {r['dias_con_dato']} días registrados"
    palabras = [p for p in r["alumno"].split() if p]
    return {
        "alumno": r["alumno"],
        "iniciales": "".join(p[0] for p in palabras[:2]).upper() or "?",
        "riesgo": r["riesgo"],
        "motivo": motivo[:1].upper() + motivo[1:],
        "asistencia": int(round(r.get("tasa_asistencia", 0))),
    }


@requiere_login
def panel_matriculas(request):
    if usuario_rol(request) != "personal":
        return redirect("panel_inicio")
    if salon_demo(request) or not usuario_es_director(request):
        # Docente (real o simulado): solo consulta quienes se inscribieron en su
        # salon (solo los ya aprobados, no los pendientes). Aprobar o rechazar es solo de la
        # direccion, y no ve datos de los apoderados.
        salon = salon_registro_web(request)
        inscritos = alumnos_aprobados()
        if salon:
            inscritos = [a for a in inscritos if a.get("salon") == salon]
        return render(request, "panel/matriculas.html", {
            "usuario_nombre": usuario_actual(request),
            "solo_lectura": True,
            "salon_docente": salon,
            "inscritos": inscritos,
        })

    pendientes_registro = listar_registros_pendientes()
    for p in pendientes_registro:
        p["id"] = str(p["_id"])
        if p.get("rol") == "familia":
            p["hijos"] = alumnos_de_padre(p["_id"])

    historial = listar_historial_matriculas()
    for h in historial:
        h["id"] = str(h["_id"])

    contexto = {
        "usuario_nombre": usuario_actual(request),
        "pendientes_registro": pendientes_registro,
        "historial": historial,
        "motivo_rechazo_choices": MOTIVO_RECHAZO_CHOICES,
        # La direccion tambien ve el roster completo de inscritos (todos los
        # salones), igual que el docente lo ve ya filtrado al suyo.
        "inscritos": alumnos_aprobados(),
    }
    return render(request, "panel/matriculas.html", contexto)


@requiere_login
def panel_asuntos(request):
    rol = usuario_rol(request)
    if rol == "familia":
        return _panel_asuntos_familia(request)
    if rol != "personal":
        return redirect("panel_inicio")

    solicitudes = listar_solicitudes()
    for s in solicitudes:
        s["asunto_label"] = ASUNTO_LABELS.get(s.get("asunto"), s.get("asunto"))
        s["id"] = str(s["_id"])

    contexto = {
        "usuario_nombre": usuario_actual(request),
        "solicitudes": solicitudes,
        "pendientes": sum(1 for s in solicitudes if not s.get("atendida")),
        "total": len(solicitudes),
        "respuesta_choices": RESPUESTA_CHOICES,
    }
    return render(request, "panel/asuntos.html", contexto)


def _panel_asuntos_familia(request):
    """Un asunto lo crea ahora la propia cuenta de familia desde el panel
    (ya no hay formulario publico). Ve solo sus propias solicitudes."""
    usuario_id = usuario_id_actual(request)

    if request.method == "POST":
        asunto = request.POST.get("asunto", "").strip()
        mensaje = request.POST.get("mensaje", "").strip()
        if not mensaje:
            messages.error(request, "Escribe un mensaje antes de enviar.")
            return redirect("panel_asuntos")

        usuario = usuario_doc_actual(request)
        nombre_completo = (usuario.get("nombre") if usuario else "") or ""
        partes = nombre_completo.split(" ", 1)
        nombre = partes[0] if partes else ""
        apellido = partes[1] if len(partes) > 1 else ""

        crear_solicitud({
            "nombre": nombre,
            "apellido": apellido,
            "email": (usuario.get("email") if usuario else "") or "",
            "telefono": (usuario.get("telefono") if usuario else "") or "",
            "asunto": asunto,
            "mensaje": mensaje,
            "usuario_id": usuario_id,
        })
        messages.success(request, "Tu mensaje fue enviado. El colegio te respondera pronto.")
        return redirect("panel_asuntos")

    return render(request, "panel/asuntos_familia.html", {
        "usuario_nombre": usuario_actual(request),
        "asunto_choices": ASUNTO_CHOICES,
    })


def _panel_historial_asuntos_familia(request):
    """Submenu de Asuntos (familia): el historial de sus propias
    solicitudes, separado del formulario para escribir una nueva."""
    usuario_id = usuario_id_actual(request)
    mis_solicitudes = listar_solicitudes_de_usuario(usuario_id)
    for s in mis_solicitudes:
        s["asunto_label"] = ASUNTO_LABELS.get(s.get("asunto"), s.get("asunto"))

    return render(request, "panel/historial_asuntos_familia.html", {
        "usuario_nombre": usuario_actual(request),
        "mis_solicitudes": mis_solicitudes,
    })


@requiere_login
def panel_historial_asuntos(request):
    if usuario_rol(request) != "familia":
        return redirect("panel_asuntos")
    return _panel_historial_asuntos_familia(request)


@requiere_login
def panel_marcar_atendida(request, solicitud_id):
    # Responder solicitudes envía correos y avisos a otras personas: solo el personal.
    if usuario_rol(request) != "personal":
        return redirect("panel_inicio")
    if request.method == "POST":
        respuesta_clave = request.POST.get("respuesta_clave", "").strip()
        respuesta = RESPUESTA_TEXTOS.get(respuesta_clave, "")
        fecha_visita = request.POST.get("fecha_visita", "").strip()
        solicitud = obtener_solicitud(solicitud_id)

        marcar_atendida(solicitud_id, atendida=True, respuesta=respuesta, fecha_visita=fecha_visita)

        if solicitud and solicitud.get("email"):
            cuerpo = respuesta or "Tu solicitud fue atendida por la institucion."
            if fecha_visita:
                cuerpo += "\n\nFecha propuesta: " + fecha_visita

            usuario_familia = buscar_usuario_familia_por_correo(solicitud["email"])
            if usuario_familia:
                enviar_push_a_usuario(usuario_familia["_id"], "Respuesta a tu solicitud", cuerpo)

            enviar_correo(solicitud["email"], "Respuesta a tu solicitud - IEI Cuna Jardin Carlos Showing Ferrari",
                           cuerpo_respuesta_asunto(solicitud.get("nombre", ""), respuesta_clave, fecha_visita))
        messages.success(request, "Solicitud marcada como atendida. Se notifico a la persona.")
    return redirect("panel_asuntos")


@requiere_login
def panel_eliminar_solicitud(request, solicitud_id):
    # Borra una solicitud: solo el personal, y solo con POST (accion irreversible).
    if usuario_rol(request) != "personal":
        return redirect("panel_inicio")
    if request.method == "POST":
        if eliminar_solicitud(solicitud_id):
            messages.success(request, "Solicitud eliminada.")
        else:
            messages.error(request, "No se encontro esa solicitud.")
    return redirect("panel_asuntos")


@requiere_login
@require_http_methods(["POST"])
def panel_eliminar_solicitudes_seleccionadas(request):
    # Borra solo las solicitudes marcadas con checkbox: solo el personal.
    if usuario_rol(request) != "personal":
        return redirect("panel_inicio")
    ids = request.POST.getlist("ids")
    if not ids:
        messages.error(request, "No seleccionaste ninguna solicitud.")
        return redirect("panel_asuntos")
    borrados = eliminar_solicitudes(ids)
    messages.success(request, f"Se eliminaron {borrados} solicitud{'es' if borrados != 1 else ''}.")
    return redirect("panel_asuntos")


@requiere_login
@require_http_methods(["POST"])
def panel_limpiar_solicitudes(request):
    # Borra solicitudes: solo la directora, como el resto de "limpiar todo".
    # estado=None/"todas" -> borra todo; "atendidas"/"pendientes" -> borra solo ese filtro.
    if salon_demo(request) or not usuario_es_director(request):
        return redirect("panel_inicio")
    estado = request.POST.get("estado") or None
    borrados = limpiar_solicitudes(estado)
    etiqueta = {"atendidas": "atendidas", "pendientes": "pendientes"}.get(estado, "")
    if borrados:
        messages.success(request, f"Se eliminaron {borrados} solicitud{'es' if borrados != 1 else ''} {etiqueta}.".replace("  ", " "))
    else:
        messages.error(request, "No había nada que borrar.")
    return redirect("panel_asuntos")


def _hijos_pendientes_texto(usuario):
    if usuario.get("rol") != "familia":
        return [], []
    hijos = alumnos_de_padre(usuario["_id"])
    pendientes = [h for h in hijos if h.get("estado") == "pendiente"]
    nombres = [f"{h.get('nombre', '')} {h.get('apellidos', '')}".strip() for h in pendientes]
    return nombres, pendientes


@requiere_login
def panel_aprobar_registro(request, usuario_id):
    if salon_demo(request) or not usuario_es_director(request):
        return redirect("panel_inicio")
    if request.method == "POST":
        usuario = aprobar_registro(usuario_id)
        if usuario:
            nombres_hijos, hijos_pendientes = _hijos_pendientes_texto(usuario)
            for hijo in hijos_pendientes:
                aprobar_alumno(hijo["_id"])

            registrar_historial_matricula(usuario, "aprobado", hijos=nombres_hijos)

            if usuario.get("email"):
                cuerpo = cuerpo_bienvenida(usuario.get("nombre", ""), nombres_hijos)
                enviar_correo(usuario["email"], "¡Bienvenido/a al colegio! Tu registro fue aprobado", cuerpo)
        messages.success(request, "Registro aprobado (junto con su hijo/a, si aplica). Se le envió un correo de bienvenida y su cuenta ya está lista.")
    return redirect("panel_matriculas")


MOTIVO_RECHAZO_CHOICES = [
    ("documentacion", "La documentacion enviada esta incompleta o no es valida"),
    ("edad", "La edad del nino/a no corresponde a los programas que ofrecemos"),
    ("otro", "Tu registro no pudo ser aprobado con los datos enviados"),
]
MOTIVO_RECHAZO_TEXTOS = dict(MOTIVO_RECHAZO_CHOICES)


@requiere_login
def panel_rechazar_registro(request, usuario_id):
    if salon_demo(request) or not usuario_es_director(request):
        return redirect("panel_inicio")
    if request.method == "POST":
        motivo_clave = request.POST.get("motivo_clave", "").strip()
        motivo_texto = armar_motivo_rechazo(
            MOTIVO_RECHAZO_TEXTOS.get(motivo_clave, MOTIVO_RECHAZO_TEXTOS["otro"]),
            request.POST.get("motivo_detalle", ""),
        )
        usuario = rechazar_registro(usuario_id)
        if usuario:
            nombres_hijos, hijos_pendientes = _hijos_pendientes_texto(usuario)
            for hijo in hijos_pendientes:
                rechazar_alumno(hijo["_id"])

            registrar_historial_matricula(usuario, "rechazado", motivo=motivo_texto, hijos=nombres_hijos)

            if usuario.get("email"):
                cuerpo = ("Hola " + usuario.get("nombre", "") + ",\n\nLamentamos informarte que tu registro en el sistema no pudo ser aprobado: " + motivo_texto)
                if nombres_hijos:
                    cuerpo += " (incluyendo el de " + ", ".join(nombres_hijos) + ")"
                cuerpo += (".\n\nPor favor acércate a la institución (o escríbenos desde la sección de Contacto de nuestra página web) para resolverlo.")
                enviar_correo(usuario["email"], "Sobre tu registro - IEI Cuna Jardín Carlos Showing Ferrari", cuerpo)
        messages.success(request, "Registro rechazado (junto con su hijo/a, si aplica) y se notificó por correo.")
    return redirect("panel_matriculas")


@requiere_login
@require_http_methods(["POST"])
def panel_eliminar_historial_matricula(request, historial_id):
    if salon_demo(request) or not usuario_es_director(request):
        return redirect("panel_inicio")
    if eliminar_historial_matricula(historial_id):
        messages.success(request, "Registro del historial eliminado.")
    else:
        messages.error(request, "No se pudo eliminar (o ya no existía).")
    return redirect("panel_matriculas")


@requiere_login
@require_http_methods(["POST"])
def panel_limpiar_historial_matriculas(request):
    if salon_demo(request) or not usuario_es_director(request):
        return redirect("panel_inicio")
    borrados = limpiar_historial_matriculas()
    if borrados:
        messages.success(request, f"Historial de inscripciones vaciado ({borrados} registro{'s' if borrados != 1 else ''}).")
    else:
        messages.error(request, "No había nada que borrar.")
    return redirect("panel_matriculas")


@requiere_login
@require_http_methods(["POST"])
def panel_chatbot(request):
    # Asistente institucional (FAQ) para el panel web.
    # Usa la misma logica que ya usa el app movil (ver movil.api_movil_chatbot).
    import json
    try:
        datos = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON invalido"}, status=400)
    pregunta = (datos.get("mensaje") or "").strip()
    if not pregunta:
        return JsonResponse({"error": "mensaje requerido"}, status=400)
    from .chatbot import responder_pregunta
    respuesta = responder_pregunta(pregunta)
    return JsonResponse({"respuesta": respuesta})
