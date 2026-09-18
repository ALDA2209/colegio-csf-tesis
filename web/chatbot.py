"""
Chatbot institucional del colegio (preguntas generales / FAQ) usando
la API de Gemini. No usa datos reales de ningun alumno: solo responde
con informacion general del colegio que le damos como contexto fijo.
"""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturoTimeoutError

from django.conf import settings

_cliente_gemini = None
_pool = ThreadPoolExecutor(max_workers=4)

LIMITE_SEGUNDOS = 25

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
- Nombre: IEI Cuna Jardin "Carlos Showing Ferrari".
- Ubicacion: Huanuco, Peru.
- Niveles: Cuna y Jardin (educacion inicial).
- Cuenta con una app movil (ColegioCSF) donde los padres ven el
  registro de entrada/salida de sus hijos, notificaciones y
  estadisticas.
- El colegio usa un sistema de timbre automatizado para marcar los
  horarios de entrada y salida.
""".strip()

PLANTILLA_PREGUNTA = """{contexto}

Pregunta del padre/apoderado:
{pregunta}"""


def diagnostico_red():
    """Prueba real (GET liviano) a la API de Gemini, sin generar texto."""
    import time
    import urllib.request
    inicio = time.time()
    api_key = settings.GEMINI_API_KEY
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}&pageSize=1"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            duracion = time.time() - inicio
            return f"GET liviano a Gemini OK ({resp.status}) en {duracion:.2f}s"
    except Exception as error:
        duracion = time.time() - inicio
        return f"GET liviano a Gemini FALLO tras {duracion:.2f}s: {type(error).__name__}: {error}"


def _obtener_cliente():
    global _cliente_gemini
    if _cliente_gemini is not None:
        return _cliente_gemini
    from google import genai
    api_key = settings.GEMINI_API_KEY
    if not api_key:
        return None
    _cliente_gemini = genai.Client(api_key=api_key)
    return _cliente_gemini


def _llamar_gemini(prompt):
    cliente = _obtener_cliente()
    respuesta = cliente.models.generate_content(
        model="gemini-flash-latest",
        contents=prompt,
    )
    return (respuesta.text or "").strip()


def responder_pregunta(pregunta: str) -> str:
    """Devuelve la respuesta del chatbot institucional a una pregunta de un padre."""
    pregunta = (pregunta or "").strip()
    if not pregunta:
        return "Escribe tu pregunta y con gusto te ayudo."

    cliente = _obtener_cliente()
    if cliente is None:
        return (
            "El asistente no esta disponible en este momento. "
            "Por favor comunicate directamente con el colegio."
        )

    prompt = PLANTILLA_PREGUNTA.format(contexto=CONTEXTO_COLEGIO, pregunta=pregunta)

    # Le ponemos NOSOTROS un limite duro con un hilo aparte, porque el
    # timeout propio de la libreria de Gemini no es confiable: asi el
    # servidor Django nunca se queda colgado esperando, pase lo que pase.
    futuro = _pool.submit(_llamar_gemini, prompt)
    try:
        texto = futuro.result(timeout=LIMITE_SEGUNDOS)
        return texto or "No pude generar una respuesta, intenta reformular tu pregunta."
    except FuturoTimeoutError:
        print(f"[chatbot-debug] Gemini no respondio en {LIMITE_SEGUNDOS}s, se corto la espera.")
        print(f"[chatbot-debug] {diagnostico_red()}")
        return (
            "El asistente esta tardando mas de lo normal. "
            "Intenta de nuevo en unos minutos."
        )
    except Exception as error:
        print(f"[chatbot-debug] fallo al llamar a Gemini: {type(error).__name__}: {error}")
        print(f"[chatbot-debug] {diagnostico_red()}")
        return (
            "Ocurrio un problema al consultar al asistente. "
            "Intenta de nuevo en unos minutos."
        )
