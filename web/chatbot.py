"""
Chatbot institucional del colegio (preguntas generales / FAQ) usando
la API de Gemini. No usa datos reales de ningun alumno: solo responde
con informacion general del colegio que le damos como contexto fijo.
"""
from django.conf import settings


def diagnostico_red():
    """Prueba cruda de conexion a Google, sin la libreria de Gemini de por medio."""
    import socket
    import time
    inicio = time.time()
    try:
        with socket.create_connection(("generativelanguage.googleapis.com", 443), timeout=8) as s:
            duracion = time.time() - inicio
            return f"conexion TCP cruda OK en {duracion:.2f}s"
    except Exception as error:
        duracion = time.time() - inicio
        return f"conexion TCP cruda FALLO tras {duracion:.2f}s: {type(error).__name__}: {error}"

_cliente_gemini = None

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

    from google.genai import types

    try:
        respuesta = cliente.models.generate_content(
            model="gemini-flash-latest",
            contents=prompt,
            config=types.GenerateContentConfig(
                http_options=types.HttpOptions(timeout=50000),
            ),
        )
        texto = (respuesta.text or "").strip()
        return texto or "No pude generar una respuesta, intenta reformular tu pregunta."
    except Exception as error:
        print(f"[chatbot-debug] fallo al llamar a Gemini: {type(error).__name__}: {error}")
        print(f"[chatbot-debug] {diagnostico_red()}")
        return (
            "Ocurrio un problema al consultar al asistente. "
            "Intenta de nuevo en unos minutos."
        )
