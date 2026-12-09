"""
Convivencia escolar: deteccion de posibles agresiones en una imagen o en
un video corto, usando la API de Gemini.

Usa la misma GEMINI_API_KEY y los mismos modelos que web/chatbot.py, y le
habla a Gemini directo por HTTP (sin la libreria google-genai).

Reglas de diseno:
- La IA solo ALERTA; nunca sanciona. Siempre decide una persona.
- No se guarda la imagen ni el video: solo el resultado (texto).
- Pensado para probar con escenas simuladas o imagenes sin menores reales.
"""
import base64
import io
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from bson.errors import InvalidId
from django.conf import settings

from .chatbot import MODELOS
from .mongo import get_collection

ZONA_PERU = timezone(timedelta(hours=-5))  # Peru no usa horario de verano

TIPOS_IMAGEN = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
TIPOS_VIDEO = {"video/mp4", "video/webm", "video/quicktime", "video/mpeg", "video/x-m4v"}
EXTENSIONES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
    ".mov": "video/quicktime", ".mpeg": "video/mpeg", ".mpg": "video/mpeg",
}

MAX_IMAGEN_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 14 * 1024 * 1024   # Gemini acepta ~20 MB por peticion (base64 pesa 33% mas)
UMBRAL_ALERTA = 0.6                  # confianza minima para marcar "posible agresion"
LIMITE_INTENTO = 40                  # segundos por modelo
PRESUPUESTO_SEGUNDOS = 75            # gunicorn corta a los 90 s (ver Procfile)

# Reintentos cuando Gemini responde saturado (503) o falla la red.
INTENTOS_POR_MODELO = 2
ESPERAS_REINTENTO = (3, 6)           # segundos entre un intento y el siguiente
CODIGOS_SATURADO = (500, 502, 503, 504)

MENSAJES_ERROR = {
    "archivo": "Gemini rechazo el archivo (formato o tamano). Prueba con uno mas liviano.",
    "clave": "La clave de Gemini no es valida o no tiene permiso.",
    "saturado": (
        "Gemini esta saturado en este momento (mucha demanda en los servidores de Google). "
        "No es un problema de tu cuenta: intenta de nuevo en uno o dos minutos."
    ),
    "formato": "Gemini respondio en un formato inesperado. Intenta de nuevo.",
    "cuota": "Se alcanzo el limite de uso de Gemini. Espera un minuto e intenta de nuevo.",
    "sin_cuota": (
        "Un modelo de Gemini no esta disponible con la clave gratuita actual (limite 0). "
        "Activa la facturacion en Google AI Studio si quieres usarlo."
    ),
}
# Si hubo varios errores, se muestra el mas util para quien usa la pantalla.
ORDEN_ERRORES = ("archivo", "clave", "saturado", "formato", "cuota", "sin_cuota")


# Modelos de Gemini para convivencia (imagen y video), en orden de preferencia.
# Si uno esta saturado (503), se pasa al siguiente. Se pueden cambiar sin tocar
# el codigo con la variable GEMINI_MODELOS_CONVIVENCIA en Render (nombres
# separados por coma). Los modelos "pro" no tienen cuota en el plan gratuito
# (limite 0), por eso no estan; se agregan al final solo con GEMINI_INCLUIR_PRO=1.
MODELOS_CONVIVENCIA = (
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-2.5-flash",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
    "gemini-2.5-flash-lite",
)


def _modelos_a_usar():
    texto = os.environ.get("GEMINI_MODELOS_CONVIVENCIA", "")
    lista = [m.strip() for m in texto.split(",") if m.strip()]
    if not lista:
        lista = list(MODELOS_CONVIVENCIA)
    if os.environ.get("GEMINI_INCLUIR_PRO", "") == "1":
        extra = [m for m in MODELOS if m not in lista]
        lista = extra + lista  # el "pro" va primero: con plan de pago da mas precision
    return lista


NIVELES = ("ninguna", "baja", "media", "alta")
REVISIONES = {"confirmada": "Confirmada", "falsa_alarma": "Falsa alarma"}

INSTRUCCION = """
Eres un asistente de apoyo para la convivencia escolar de un colegio de
educacion inicial. Analizas UNA imagen o UN video corto y dices si hay una
posible agresion fisica o intimidacion entre personas.

Como trabajar:
1. Primero describe con detalle lo que SE VE: cuantas personas hay, donde
   estan las manos de cada una, si hay contacto fisico (donde y con que
   fuerza), la postura del cuerpo y la expresion de la cara (miedo, dolor,
   enojo, grito, risa).
2. Despues decide. La decision debe ser coherente con tu descripcion: si
   describes contacto fisico hostil, no puedes decir que no hay agresion.

Nivel de alerta (gravedad):
- ninguna: no hay agresion ni conflicto.
- baja: discusion, gritos o gestos amenazantes SIN contacto fisico, o una
  escena dudosa donde no se puede distinguir entre juego y pelea.
- media: contacto fisico hostil: empujon, jalon, agarron, forcejeo,
  manotazo, arrojar algo a otra persona.
- alta: golpes con puno, patadas, ahorcar, varios contra uno, alguien
  caido siendo agredido, o alguien que muestra dolor o miedo evidente.

Confianza (0 a 1): que tan seguro estas de tu decision con lo que se ve.
Si la imagen esta borrosa, lejana o tapada, baja la confianza.

NO es agresion: juego brusco con risas, abrazos, correr, deporte con
contacto normal, bailes, cargar o ayudar a alguien.
No descartes una escena solo porque parezca posada o actuada: juzga lo que
se ve (contacto, gestos y expresiones).

Reglas estrictas:
- Describe solo lo que se VE. No adivines intenciones ni inventes contexto.
- No intentes identificar a nadie ni describas rasgos para reconocer a una
  persona; usa "una persona", "otra persona", "un grupo".
- Responde en espanol y SOLO con el JSON pedido.
""".strip()

PROMPT_USUARIO = (
    "Analiza este material y responde si hay una posible agresion o "
    "intimidacion fisica. Usa el esquema JSON indicado."
)

ESQUEMA = {
    "type": "OBJECT",
    "properties": {
        # propiedad_v2: el orden importa. Gemini escribe en este orden, asi que
        # primero describe la escena y despues decide (decide mejor).
        "descripcion": {"type": "STRING"},
        "personas_visibles": {"type": "INTEGER"},
        "tipo": {"type": "STRING"},
        "posible_agresion": {"type": "BOOLEAN"},
        "nivel_alerta": {"type": "STRING", "enum": list(NIVELES)},
        "confianza": {"type": "NUMBER"},
        "recomendacion": {"type": "STRING"},
    },
    "required": ["posible_agresion", "nivel_alerta", "confianza", "descripcion"],
}

# Para detectar violencia hay que bajar el filtro de estas dos categorias;
# si no, Gemini suele negarse a describir justo lo que queremos detectar.
AJUSTES_SEGURIDAD = [
    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_ONLY_HIGH"},
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_ONLY_HIGH"},
]


def _log(mensaje):
    print(f"[convivencia-debug] {mensaje}")


# ---------------------------------------------------------------- archivo

def tipo_archivo(nombre, content_type):
    """Devuelve ('imagen'|'video', mime) o None si no es un formato valido."""
    mime = (content_type or "").lower().split(";")[0].strip()
    if mime not in TIPOS_IMAGEN and mime not in TIPOS_VIDEO:
        nombre = (nombre or "").lower()
        mime = ""
        for extension, valor in EXTENSIONES.items():
            if nombre.endswith(extension):
                mime = valor
                break
    if mime in TIPOS_IMAGEN:
        return "imagen", mime
    if mime in TIPOS_VIDEO:
        return "video", mime
    return None


def preparar_imagen(datos):
    """Corrige la rotacion, la reduce a 1600 px y la pasa a JPEG: menos peso,
    menos tiempo de espera y menos riesgo de pasar el limite de la API."""
    from PIL import Image, ImageOps
    try:
        imagen = Image.open(io.BytesIO(datos))
        imagen = ImageOps.exif_transpose(imagen).convert("RGB")
        imagen.thumbnail((1600, 1600))
        salida = io.BytesIO()
        imagen.save(salida, format="JPEG", quality=85)
        return salida.getvalue(), "image/jpeg"
    except Exception as error:
        _log(f"preparar_imagen fallo: {type(error).__name__}: {error}")
        raise ValueError("No se pudo leer la imagen. Prueba con otra (JPG, PNG o WEBP).")


# ----------------------------------------------------------------- gemini

def _extraer_json(texto):
    texto = (texto or "").strip()
    if texto.startswith("```"):
        texto = texto.strip("`")
        if texto.lower().startswith("json"):
            texto = texto[4:]
    inicio, fin = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fin == -1:
        raise ValueError("la respuesta no trae JSON")
    return json.loads(texto[inicio:fin + 1])


def _normalizar(bruto):
    try:
        confianza = float(bruto.get("confianza", 0))
    except (TypeError, ValueError):
        confianza = 0.0
    if confianza > 1:          # a veces responde 85 en vez de 0.85
        confianza = confianza / 100.0
    confianza = max(0.0, min(1.0, confianza))

    nivel = str(bruto.get("nivel_alerta", "")).strip().lower()
    if nivel not in NIVELES:
        nivel = "ninguna"
    agresion = bool(bruto.get("posible_agresion"))
    if not agresion:
        nivel = "ninguna" if nivel in ("media", "alta") else nivel
    elif nivel == "ninguna":
        nivel = "baja"

    try:
        personas = int(bruto.get("personas_visibles", 0))
    except (TypeError, ValueError):
        personas = 0

    return {
        "posible_agresion": agresion,
        "alerta": agresion and confianza >= UMBRAL_ALERTA,
        "nivel": nivel,
        "confianza": round(confianza, 2),
        "confianza_pct": int(round(confianza * 100)),
        "tipo": str(bruto.get("tipo", "") or "").strip(),
        "personas_visibles": max(0, personas),
        "descripcion": str(bruto.get("descripcion", "") or "").strip(),
        "recomendacion": str(bruto.get("recomendacion", "") or "").strip(),
    }


def analizar(datos, mime):
    """Manda el archivo a Gemini. Devuelve:
       {"ok": True, "resultado": {...}, "modelo": "..."}  o
       {"ok": False, "error": "mensaje para el usuario"}"""
    api_key = settings.GEMINI_API_KEY
    if not api_key:
        return {"ok": False, "error": "Falta configurar GEMINI_API_KEY en el servidor."}

    cuerpo = json.dumps({
        "systemInstruction": {"parts": [{"text": INSTRUCCION}]},
        "contents": [{
            "role": "user",
            "parts": [
                {"inlineData": {"mimeType": mime, "data": base64.b64encode(datos).decode("ascii")}},
                {"text": PROMPT_USUARIO},
            ],
        }],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
            "responseSchema": ESQUEMA,
        },
        "safetySettings": AJUSTES_SEGURIDAD,
    }).encode("utf-8")

    inicio_total = time.time()
    errores = {}

    for modelo in _modelos_a_usar():
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
        respuesta = None
        for intento in range(INTENTOS_POR_MODELO):
            restante = PRESUPUESTO_SEGUNDOS - (time.time() - inicio_total)
            if restante < 8:
                break
            peticion = urllib.request.Request(
                url, data=cuerpo, method="POST",
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            )
            inicio = time.time()
            reintentar = False
            try:
                with urllib.request.urlopen(peticion, timeout=min(LIMITE_INTENTO, restante)) as resp:
                    respuesta = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as error:
                detalle = error.read().decode("utf-8", errors="replace")
                _log(f"{modelo} fallo tras {time.time() - inicio:.1f}s: HTTP {error.code}: {detalle[:400]}")
                if error.code in CODIGOS_SATURADO:
                    errores["saturado"] = True
                    reintentar = True
                elif error.code == 429:
                    errores["sin_cuota" if "limit: 0" in detalle else "cuota"] = True
                elif error.code in (400, 413):
                    errores["archivo"] = True
                elif error.code in (401, 403):
                    errores["clave"] = True
            except Exception as error:
                _log(f"{modelo} fallo tras {time.time() - inicio:.1f}s: {type(error).__name__}: {error}")
                reintentar = True
            if respuesta is not None or not reintentar or intento == INTENTOS_POR_MODELO - 1:
                break
            espera = ESPERAS_REINTENTO[min(intento, len(ESPERAS_REINTENTO) - 1)]
            if PRESUPUESTO_SEGUNDOS - (time.time() - inicio_total) < espera + 8:
                break
            _log(f"{modelo}: reintento {intento + 2}/{INTENTOS_POR_MODELO} en {espera}s")
            time.sleep(espera)
        if respuesta is None:
            continue

        bloqueo = (respuesta.get("promptFeedback") or {}).get("blockReason")
        if bloqueo:
            _log(f"{modelo} bloqueo el contenido: {bloqueo}")
            return {"ok": False, "error": (
                "Gemini bloqueo este contenido por sus filtros de seguridad "
                f"({bloqueo}). Prueba con una escena menos explicita."
            )}

        candidatos = respuesta.get("candidates") or []
        if not candidatos:
            _log(f"{modelo} no devolvio candidatos: {json.dumps(respuesta)[:300]}")
            continue
        candidato = candidatos[0]
        partes = (candidato.get("content") or {}).get("parts") or []
        texto = "".join(p.get("text", "") for p in partes if not p.get("thought")).strip()
        motivo = candidato.get("finishReason", "")
        if not texto:
            _log(f"{modelo} sin texto, finishReason={motivo}")
            if motivo in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "IMAGE_SAFETY"):
                return {"ok": False, "error": (
                    "Gemini no quiso analizar este contenido por sus filtros de "
                    "seguridad. Prueba con otra escena."
                )}
            continue
        try:
            resultado = _normalizar(_extraer_json(texto))
        except Exception as error:
            _log(f"{modelo} devolvio JSON invalido ({type(error).__name__}): {texto[:300]}")
            errores["formato"] = True
            continue

        _log(f"{modelo} OK en {time.time() - inicio:.1f}s -> alerta={resultado['alerta']} nivel={resultado['nivel']}")
        return {"ok": True, "resultado": resultado, "modelo": modelo}

    for clave in ORDEN_ERRORES:
        if clave in errores:
            return {"ok": False, "error": MENSAJES_ERROR[clave]}
    return {"ok": False, "error": "Gemini no respondio. Intenta de nuevo en unos minutos."}


# ------------------------------------------------------------- historial

def _coleccion():
    return get_collection("convivencia_analisis")


SIN_SALON = "Sin salón"


def _salones():
    from .demo import SALONES
    return list(SALONES)


def salones_con_orden():
    """Salones en orden (Cuna, 4 años, 5 años) y al final 'Sin salón'."""
    return _salones() + [SIN_SALON]


def _filtro_salon(salon):
    """Filtro de Mongo por aula. None = todas; 'Sin salón' = lo que no tiene aula."""
    if not salon:
        return {}
    if salon == SIN_SALON:
        return {"salon": {"$nin": _salones()}}
    return {"salon": salon}


def guardar_analisis(usuario_id, archivo, tipo, modelo, resultado, salon=None):
    """Guarda SOLO el resultado (nunca la imagen ni el video). Cada analisis queda
    asociado al salon de la camara, para que cada aula tenga su propio historial."""
    documento = {
        "salon": salon or None,
        "fecha": datetime.now(timezone.utc),
        "usuario_id": usuario_id,
        "archivo": (archivo or "")[:120],
        "tipo": tipo,
        "modelo": modelo,
        "resultado": resultado,
        "revision": None,
    }
    return str(_coleccion().insert_one(documento).inserted_id)


def contar_analisis(salon=None):
    """Devuelve (pendientes, revisados). Con salon, solo de esa aula."""
    base = _filtro_salon(salon)
    revisados = _coleccion().count_documents({**base, "revision": {"$in": list(REVISIONES)}})
    total = _coleccion().count_documents(base)
    return total - revisados, revisados


def contar_alertas(salon=None):
    """Devuelve (con_alerta, sin_alerta) del historial de analisis de convivencia
    (de un salon, o de todos). Para la dona del Dashboard."""
    base = _filtro_salon(salon)
    con_alerta = _coleccion().count_documents({**base, "resultado.alerta": True})
    total = _coleccion().count_documents(base)
    return con_alerta, total - con_alerta


def contar_alertas_por_salon():
    """{salon: (con_alerta, sin_alerta)} para cada aula (Dashboard de la direccion)."""
    return {s: contar_alertas(s) for s in salones_con_orden()}


def listar_analisis(limite=30, ver="pendientes", salon=None):
    """ver="pendientes": sin revisar. ver="revisados": ya marcados (confirmada / falsa alarma).
    Con salon, solo los de esa aula."""
    if ver == "revisados":
        filtro = {"revision": {"$in": list(REVISIONES)}}
    else:
        filtro = {"revision": {"$nin": list(REVISIONES)}}
    filtro.update(_filtro_salon(salon))
    filas = []
    for doc in _coleccion().find(filtro).sort("fecha", -1).limit(limite):
        res = doc.get("resultado") or {}
        fecha = doc.get("fecha")
        if fecha is not None:
            if fecha.tzinfo is None:
                fecha = fecha.replace(tzinfo=timezone.utc)
            fecha_txt = fecha.astimezone(ZONA_PERU).strftime("%d/%m/%Y %H:%M")
        else:
            fecha_txt = ""
        revision = doc.get("revision")
        filas.append({
            "id": str(doc["_id"]),
            "salon": doc.get("salon") or SIN_SALON,
            "fecha": fecha_txt,
            "archivo": doc.get("archivo", ""),
            "tipo": doc.get("tipo", ""),
            "modelo": doc.get("modelo") or res.get("modelo") or "",
            "nivel": res.get("nivel", "ninguna"),
            "alerta": bool(res.get("alerta")),
            "confianza_pct": res.get("confianza_pct", 0),
            "descripcion": res.get("descripcion", ""),
            "revision": revision,
            "revision_label": REVISIONES.get(revision, ""),
        })
    return filas


def listar_analisis_por_salon(ver="pendientes", limite=30):
    """Para la direccion: [{'salon', 'filas'}] con cada aula separada (solo las que tienen algo)."""
    grupos = []
    for salon in salones_con_orden():
        filas = listar_analisis(limite=limite, ver=ver, salon=salon)
        if filas:
            grupos.append({"salon": salon, "filas": filas})
    return grupos


def marcar_revision(analisis_id, revision, usuario_id=None, salon=None):
    """El director confirma la alerta o la descarta como falsa alarma.
    Sirve para medir los aciertos del sistema en la tesis."""
    if revision not in REVISIONES:
        return False
    try:
        oid = ObjectId(analisis_id)
    except (InvalidId, TypeError):
        return False
    resultado = _coleccion().update_one(
        {"_id": oid, **_filtro_salon(salon)},
        {"$set": {
            "revision": revision,
            "revisado_por": usuario_id,
            "revisado_en": datetime.now(timezone.utc),
        }},
    )
    return resultado.matched_count == 1


def borrar_analisis(analisis_id, salon=None):
    """Borra UN analisis del historial (solo de ese salon, si se indica). Devuelve cuantos borro (0 o 1)."""
    try:
        oid = ObjectId(analisis_id)
    except (InvalidId, TypeError):
        return 0
    return _coleccion().delete_one({"_id": oid, **_filtro_salon(salon)}).deleted_count


def borrar_todos(salon=None):
    """Vacia el historial (solo el de ese salon, si se indica). Devuelve cuantos analisis borro."""
    return _coleccion().delete_many(_filtro_salon(salon)).deleted_count


# ------------------------------------------------- historial completo (camara en vivo)
# La camara en vivo manda un fotograma cada pocos segundos. Todos se guardan aqui
# (solo texto, nunca la imagen). Los que NO tienen novedad se borran solos a los
# DIAS_SIN_NOVEDAD dias (indice TTL de Mongo sobre "expira_en"); los que tienen
# alerta o posible agresion no llevan "expira_en" y se quedan hasta que alguien
# los borre. El historial de siempre (convivencia_analisis) no cambia.

DIAS_SIN_NOVEDAD = 7
FILTROS_COMPLETO = ("todos", "alertas", "sin_novedad")
_indice_vivo_listo = False


def _coleccion_vivo():
    return get_collection("convivencia_vivo")


def _asegurar_indice_vivo():
    global _indice_vivo_listo
    if _indice_vivo_listo:
        return
    try:
        _coleccion_vivo().create_index("expira_en", expireAfterSeconds=0)
        _coleccion_vivo().create_index([("fecha", -1)])
        _indice_vivo_listo = True
    except Exception as exc:
        print(f"[convivencia-debug] indice vivo fallo: {type(exc).__name__}: {exc}")


def guardar_registro_vivo(usuario_id, archivo, modelo, resultado, salon=None):
    """Guarda un fotograma de la camara en vivo (con o sin novedad). Solo texto."""
    _asegurar_indice_vivo()
    ahora = datetime.now(timezone.utc)
    alerta = bool(resultado.get("alerta"))
    con_novedad = alerta or bool(resultado.get("posible_agresion"))
    documento = {
        "salon": salon or None,
        "fecha": ahora,
        "usuario_id": usuario_id,
        "archivo": (archivo or "")[:120],
        "modelo": modelo,
        "alerta": alerta,
        "con_novedad": con_novedad,
        "nivel": resultado.get("nivel", "ninguna"),
        "confianza_pct": resultado.get("confianza_pct", 0),
        "descripcion": resultado.get("descripcion", ""),
    }
    if not con_novedad:
        documento["expira_en"] = ahora + timedelta(days=DIAS_SIN_NOVEDAD)
    return str(_coleccion_vivo().insert_one(documento).inserted_id)


def _filtro_completo(filtro):
    if filtro == "alertas":
        return {"con_novedad": True}
    if filtro == "sin_novedad":
        return {"con_novedad": {"$ne": True}}
    return {}


def contar_registro_vivo(salon=None):
    """Devuelve (total, con_novedad, sin_novedad) del historial completo (de un salon, o de todos)."""
    base = _filtro_salon(salon)
    total = _coleccion_vivo().count_documents(base)
    con = _coleccion_vivo().count_documents({**base, "con_novedad": True})
    return total, con, total - con


def listar_registro_vivo(filtro="todos", limite=100, salon=None):
    """Del mas reciente al mas antiguo. filtro: todos | alertas | sin_novedad.
    Con salon, solo ese salon."""
    if filtro not in FILTROS_COMPLETO:
        filtro = "todos"
    filas = []
    consulta = {**_filtro_completo(filtro), **_filtro_salon(salon)}
    for doc in _coleccion_vivo().find(consulta).sort("fecha", -1).limit(limite):
        fecha = doc.get("fecha")
        if fecha is not None:
            if fecha.tzinfo is None:
                fecha = fecha.replace(tzinfo=timezone.utc)
            fecha_txt = fecha.astimezone(ZONA_PERU).strftime("%d/%m/%Y %H:%M:%S")
        else:
            fecha_txt = ""
        filas.append({
            "id": str(doc["_id"]),
            "salon": doc.get("salon") or SIN_SALON,
            "fecha": fecha_txt,
            "nivel": doc.get("nivel", "ninguna"),
            "alerta": bool(doc.get("alerta")),
            "con_novedad": bool(doc.get("con_novedad")),
            "confianza_pct": doc.get("confianza_pct", 0),
            "descripcion": doc.get("descripcion", ""),
            "modelo": doc.get("modelo", ""),
            "se_borra_solo": "expira_en" in doc,
        })
    return filas
