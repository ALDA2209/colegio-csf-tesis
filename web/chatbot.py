"""
Chatbot institucional del colegio (preguntas generales / FAQ) usando
la API de Gemini. No usa datos reales de ningun alumno: solo responde
con informacion general del colegio que le damos como contexto fijo.

Le habla a Gemini directo por HTTP (sin la libreria google-genai), porque
esa libreria se quedaba colgada en las peticiones de generar texto desde
el servidor de produccion, aunque la conexion en si funcionaba bien.
"""
import json
import urllib.request
import urllib.error

from django.conf import settings

LIMITE_SEGUNDOS = 7
# Se prueban en orden: si uno falla se intenta con el siguiente, en vez
# de dejar al padre/apoderado sin respuesta. El ultimo es un modelo "pro"
# (capacidad separada de los "flash") por si estos estan saturados.
MODELOS = ["gemini-3.7-flash", "gemini-3.8-flash", "gemini-3.1-pro-preview"]  # usado por convivencia.py (vision)

# Modelos del chatbot de texto. Se prueba primero el "pro" (con plan de pago
# ya hay cuota para ese) porque da respuestas mas precisas; si esta saturado
# o tarda, cae a los "flash"/"lite" (se evita gemini-3.7-flash porque
# redirige a 3.8, seria el mismo servidor saturado).
MODELOS_CHATBOT = [
    "gemini-3.1-pro-preview",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
]
SEGUNDOS_CACHE = 3600  # una misma pregunta se responde desde memoria por 1 hora

CONTEXTO_COLEGIO = """
Eres el asistente virtual de la IEI Cuna Jardin "Carlos Showing Ferrari",
un colegio de educacion inicial (cuna-jardin) en Huanuco, Peru.

Reglas:
- Responde SIEMPRE en espanol, de forma breve, calida y clara, pensando
  en que quien pregunta es un padre o apoderado del colegio.
- Si no sabes algo con certeza, dilo honestamente y sugiere comunicarse
  con la direccion del colegio en vez de inventar datos.
- No tienes acceso a datos privados de ningun alumno especifico. Si te
  preguntan por la asistencia o notas de un nino en particular, indica
  que para eso deben revisar la seccion correspondiente en la app o
  consultar directamente con el colegio.

Informacion general del colegio (usa esto como base):
- Nombre: IEI Cuna Jardin N. 001 "Dr. Carlos Showing Ferrari".
- Ubicacion: Jr. Huallayco N. 518, Huanuco, Peru.
- Niveles: Cuna y Jardin (educacion inicial), fundado en 1965, inicio
  actividades en 1966.
- Historia: lleva el nombre del Dr. Carlos Showing Ferrari, entonces
  senador de la Republica, quien dono el terreno donde funciona hasta
  hoy. Tambien se le conoce como "Jardin de Ninos El Piloto", por haber
  sido centro piloto de nuevas metodologias para el nivel de Educacion
  Inicial en la region.
- Es una institucion educativa PUBLICA (estatal, financiada por el Estado/UGEL):
  la educacion inicial que brinda es gratuita, no tiene costo de matricula
  ni pension. Si preguntan por costos, aclara esto primero, y si quieren el
  detalle del proceso de inscripcion, sugiere comunicarse con la direccion.
- Horario: entrada 07:45 am, recreo 10:00 am, salida 12:00 pm.
- Cuenta con una app movil (ColegioCSF) donde los padres ven el
  registro de entrada/salida de sus hijos, notificaciones y
  estadisticas.
- El colegio usa un sistema de timbre automatizado para marcar los
  horarios de entrada y salida.
""".strip()

PLANTILLA_PREGUNTA = """{contexto}

Pregunta del padre/apoderado:
{pregunta}"""

def _respuesta_horario():
    """Horario real (desde Mongo si hay datos, si no los valores por
    defecto de web/timbre.py) -- para no dar una respuesta generica
    cuando preguntan por el horario."""
    try:
        from .timbre import obtener_horarios
        horarios = obtener_horarios()
    except Exception as error:
        print(f"[chatbot-debug] obtener_horarios fallo: {type(error).__name__}: {error}")
        horarios = {"entrada": "07:45", "recreo": "10:00", "salida": "12:00"}
    return (
        f"El horario es: entrada {horarios.get('entrada', '07:45')} am, "
        f"recreo {horarios.get('recreo', '10:00')} am y "
        f"salida {horarios.get('salida', '12:00')} pm."
    )


# Respuestas basicas sin IA, por si Gemini no esta disponible -- red de
# seguridad para que el chat nunca se vea totalmente roto (por ejemplo,
# durante una presentacion en vivo).
RESPALDO_LOCAL = [
    (("hola", "buenas", "buenos dias", "buenas tardes", "buenas noches"),
     "Hola, soy el asistente del colegio. Puedes preguntarme por el horario, "
     "la ubicacion, los niveles, la historia del colegio o la app."),
    (("que colegio", "que es este", "quienes son", "quienes somos", "de que trata",
      "informacion", "que ofrece", "que hacen"),
     "Somos la IEI Cuna Jardin \"Carlos Showing Ferrari\" de Huanuco, un colegio de "
     "educacion inicial (Cuna y Jardin) fundado en 1965. Contamos con una app movil "
     "para que los padres vean la entrada y salida de sus hijos."),
    (("matricula", "inscripcion", "vacante", "costo", "pension", "cuanto cuesta"),
     "Somos una institucion educativa publica: la matricula y la ensenanza son "
     "gratuitas, no hay pension. Para el proceso de inscripcion y vacantes, "
     "comunicate con la direccion del colegio."),
    (("nombre", "como se llama", "cual es el nombre"),
     "El colegio se llama IEI Cuna Jardin \"Carlos Showing Ferrari\"."),
    (("historia", "carlos showing", "quien fue", "fundo", "fundacion",
      "fundado", "desde cuando", "aniversario", "piloto"),
     "El colegio fue fundado en 1965 e inicio actividades en 1966. Lleva "
     "el nombre del Dr. Carlos Showing Ferrari, quien en ese entonces era "
     "senador de la Republica y dono el terreno donde funciona hasta hoy. "
     "Tambien se le conoce como 'Jardin de Ninos El Piloto', por haber "
     "sido centro piloto de nuevas metodologias para el nivel de "
     "Educacion Inicial en la region."),
    (("donde", "ubicacion", "direccion", "queda"),
     "Estamos en Huanuco, Peru."),
    (("nivel", "edad", "edades", "cuna", "jardin"),
     "Atendemos los niveles de Cuna y Jardin (educacion inicial)."),
    (("app", "aplicacion", "celular", "movil"),
     "Contamos con la app movil ColegioCSF, donde los padres ven el "
     "registro de entrada/salida de sus hijos, notificaciones y estadisticas."),
    (("horario", "entrada", "salida", "recreo", "a que hora"),
     _respuesta_horario),
    (("timbre",),
     "El colegio usa un sistema de timbre automatizado para marcar los "
     "horarios de entrada y salida."),
]


def _respuesta_local(pregunta):
    texto_p = pregunta.lower()
    for palabras_clave, respuesta in RESPALDO_LOCAL:
        if any(palabra in texto_p for palabra in palabras_clave):
            if callable(respuesta):
                try:
                    return respuesta()
                except Exception as error:
                    print(f"[chatbot-debug] respaldo local dinamico fallo: {type(error).__name__}: {error}")
                    return ("El horario de entrada es 07:45 am, el recreo "
                            "10:00 am y la salida 12:00 pm.")
            return respuesta
    return None


def responder_pregunta(pregunta: str) -> str:
    """Devuelve la respuesta del chatbot institucional a una pregunta de un padre."""
    pregunta = (pregunta or "").strip()
    if not pregunta:
        return "Escribe tu pregunta y con gusto te ayudo."

    api_key = settings.GEMINI_API_KEY
    if not api_key:
        respaldo = _respuesta_local(pregunta)
        if respaldo:
            return respaldo
        return (
            "El asistente no esta disponible en este momento. "
            "Por favor comunicate directamente con el colegio."
        )

    from django.core.cache import cache
    clave_cache = "chatbot_resp_" + " ".join(pregunta.lower().split())[:200]
    en_cache = cache.get(clave_cache)
    if en_cache:
        return en_cache

    prompt = PLANTILLA_PREGUNTA.format(contexto=CONTEXTO_COLEGIO, pregunta=pregunta)
    cuerpo = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3},
    }).encode("utf-8")

    import time
    for modelo in MODELOS_CHATBOT:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={api_key}"
        peticion = urllib.request.Request(
            url,
            data=cuerpo,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        inicio = time.time()
        try:
            with urllib.request.urlopen(peticion, timeout=LIMITE_SEGUNDOS) as resp:
                duracion = time.time() - inicio
                datos = json.loads(resp.read().decode("utf-8"))
                print(f"[chatbot-debug] Gemini ({modelo}) respondio OK en {duracion:.2f}s")
                texto = (
                    datos.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                ).strip()
                if texto:
                    cache.set(clave_cache, texto, SEGUNDOS_CACHE)
                    return texto
        except urllib.error.HTTPError as error:
            duracion = time.time() - inicio
            cuerpo_error = error.read().decode("utf-8", errors="replace")
            print(f"[chatbot-debug] Gemini ({modelo}) fallo tras {duracion:.2f}s: HTTP {error.code}: {cuerpo_error[:300]}")
        except Exception as error:
            duracion = time.time() - inicio
            print(f"[chatbot-debug] Gemini ({modelo}) fallo tras {duracion:.2f}s: {type(error).__name__}: {error}")

    respaldo = _respuesta_local(pregunta)
    if respaldo:
        return respaldo
    return (
        "El asistente esta ocupado en este momento. "
        "Intenta de nuevo en unos minutos."
    )
