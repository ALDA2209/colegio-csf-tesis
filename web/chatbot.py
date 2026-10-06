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

LIMITE_SEGUNDOS = 25
# Se prueban en orden: si el primero esta saturado (HTTP 503) se intenta
# con el siguiente, en vez de dejar al padre/apoderado sin respuesta.
MODELOS = ["gemini-3.8-flash", "gemini-3.7-flash"]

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


def responder_pregunta(pregunta: str) -> str:
    """Devuelve la respuesta del chatbot institucional a una pregunta de un padre."""
    pregunta = (pregunta or "").strip()
    if not pregunta:
        return "Escribe tu pregunta y con gusto te ayudo."

    api_key = settings.GEMINI_API_KEY
    if not api_key:
        return (
            "El asistente no esta disponible en este momento. "
            "Por favor comunicate directamente con el colegio."
        )

    prompt = PLANTILLA_PREGUNTA.format(contexto=CONTEXTO_COLEGIO, pregunta=pregunta)
    cuerpo = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
    }).encode("utf-8")

    import time
    for indice, modelo in enumerate(MODELOS):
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
                return texto or "No pude generar una respuesta, intenta reformular tu pregunta."
        except urllib.error.HTTPError as error:
            duracion = time.time() - inicio
            cuerpo_error = error.read().decode("utf-8", errors="replace")
            print(f"[chatbot-debug] Gemini ({modelo}) fallo tras {duracion:.2f}s: HTTP {error.code}: {cuerpo_error[:500]}")
            hay_otro_modelo = indice < len(MODELOS) - 1
            if error.code == 503 and hay_otro_modelo:
                continue
            return (
                "Ocurrio un problema al consultar al asistente. "
                "Intenta de nuevo en unos minutos."
            )
        except Exception as error:
            duracion = time.time() - inicio
            print(f"[chatbot-debug] Gemini ({modelo}) fallo tras {duracion:.2f}s: {type(error).__name__}: {error}")
            return (
                "El asistente esta tardando mas de lo normal. "
                "Intenta de nuevo en unos minutos."
            )

    return (
        "El asistente esta muy ocupado en este momento. "
        "Intenta de nuevo en unos minutos."
    )
