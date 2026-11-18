"""
Actividades para casa: catalogo del curriculo y ayuda de IA (Gemini).

La docente elige el area y la competencia del Curriculo Nacional (Programa
Curricular de Educacion Inicial, ciclo II, 3 a 5 anios) y un tema. Gemini solo
REDACTA una propuesta de actividad; la docente la revisa, la corrige si quiere y
recien ahi la publica. Igual que en Convivencia: la IA propone, una persona decide.

Gemini no "se sabe" el curriculo: la lista de competencias va fija en este
archivo y el servidor rechaza cualquier area o competencia que no este en ella.
A Gemini nunca se le envian datos de ningun alumno, solo el salon (edad), la
competencia y el tema que escribio la docente.

Le habla a Gemini directo por HTTP, igual que web/chatbot.py.
"""
import json
import re
import time
import urllib.error
import urllib.request

from django.conf import settings

# Area -> competencias (nombres del Programa Curricular de Educacion Inicial, ciclo II).
# La direccion puede ajustar esta lista si su programacion anual usa otra redaccion.
CURRICULO = {
    "Personal Social": [
        "Construye su identidad",
        "Convive y participa democráticamente en la búsqueda del bien común",
    ],
    "Psicomotriz": [
        "Se desenvuelve de manera autónoma a través de su motricidad",
    ],
    "Comunicación": [
        "Se comunica oralmente en su lengua materna",
        "Lee diversos tipos de texto en su lengua materna",
        "Escribe diversos tipos de texto en su lengua materna",
        "Crea proyectos desde los lenguajes del arte",
    ],
    "Matemática": [
        "Resuelve problemas de cantidad",
        "Resuelve problemas de forma, movimiento y localización",
    ],
    "Ciencia y Tecnología": [
        "Indaga mediante métodos científicos para construir sus conocimientos",
    ],
}

AREAS = list(CURRICULO)

# Edad que se le dice a Gemini segun el salon (en el colegio, "Cuna" agrupa a los de 3 anios o menos).
EDAD_POR_SALON = {
    "Cuna": "0 a 3 años (cuna): actividades de juego muy simples, siempre con un adulto al lado",
    "4 años": "4 años",
    "5 años": "5 años",
}

MAX_TEMA = 120
LIMITE_TOTAL_SEGUNDOS = 24  # el servidor corta peticiones largas; se reparte entre los modelos
LIMITE_POR_MODELO = 12
# Modelos de texto, en orden (los mismos "flash/lite" que el chatbot: el "pro" no tiene cuota gratuita).
MODELOS_ACTIVIDAD = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
]

PLANTILLA = """Eres una asistente pedagógica para docentes de educación inicial en Perú (una IEI cuna-jardín pública).
La docente del salón de {edad} necesita UNA "actividad para casa" breve que la familia hace junto al niño o la niña.

Competencia del Currículo Nacional (Programa Curricular de Educación Inicial) que debe trabajar:
- Área: {area}
- Competencia: {competencia}
Tema elegido por la docente: "{tema}"

Reglas:
- Español sencillo, pensando en una mamá o un papá, sin términos técnicos.
- Una sola actividad, de 10 a 20 minutos como máximo, hecha por el niño o la niña con un adulto acompañando.
- Solo materiales que hay en casa o que casi no cuestan; no pidas comprar nada ni usar pantallas.
- Por seguridad: nada de fuego, objetos filosos, líquidos calientes ni piezas pequeñas que se puedan tragar.
- Adecuada para la edad indicada y centrada en el tema.
- Indica una foto o un video corto que la familia puede enviar como evidencia (sin pedir que se vea el rostro de otros niños).
- No inventes normas, estadísticas ni datos de ningún niño. No uses nombres de personas.

Responde SOLO con un objeto JSON, sin texto antes ni después, con estas claves:
{{"titulo": "título corto de la actividad (máximo 8 palabras)",
 "indicaciones": "pasos numerados 1., 2., 3. con lo que hace la familia (máximo 900 caracteres)",
 "materiales": "lista corta de materiales de casa (máximo 200 caracteres)",
 "duracion_min": número entero de minutos entre 5 y 20,
 "que_enviar": "qué foto o video corto puede enviar la familia (máximo 150 caracteres)"}}"""


def competencia_valida(area, competencia):
    return competencia in CURRICULO.get(area, [])


def _limpiar_json(texto):
    texto = (texto or "").strip()
    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto, flags=re.IGNORECASE).strip()
    inicio, fin = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fin == -1 or fin <= inicio:
        raise ValueError("La respuesta de la IA no tiene el formato esperado.")
    return json.loads(texto[inicio:fin + 1])


def _normalizar(datos):
    """Deja la propuesta lista para mostrarse: textos recortados y duracion valida."""
    if not isinstance(datos, dict):
        raise ValueError("La respuesta de la IA no tiene el formato esperado.")

    def texto(clave, maximo):
        return str(datos.get(clave) or "").strip()[:maximo]

    titulo = texto("titulo", 120)
    indicaciones = texto("indicaciones", 1500)
    if not titulo or not indicaciones:
        raise ValueError("La IA no devolvió una actividad completa.")
    try:
        duracion = int(datos.get("duracion_min"))
    except (TypeError, ValueError):
        duracion = 15
    return {
        "titulo": titulo,
        "indicaciones": indicaciones,
        "materiales": texto("materiales", 300),
        "duracion_min": min(max(duracion, 5), 60),
        "que_enviar": texto("que_enviar", 200),
    }


def _llamar_gemini(prompt, modelo, segundos):
    """Una peticion a Gemini. Devuelve el texto de la respuesta. Se separa en su propia
    funcion para poder probar el resto sin red."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={settings.GEMINI_API_KEY}"
    cuerpo = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7},
    }).encode("utf-8")
    peticion = urllib.request.Request(url, data=cuerpo, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(peticion, timeout=segundos) as resp:
        datos = json.loads(resp.read().decode("utf-8"))
    return (
        datos.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "")
    )


def sugerir_actividad(salon, area, competencia, tema):
    """Propuesta de actividad para casa. Devuelve {"ok": True, "actividad": {...}, "modelo": ...}
    o {"ok": False, "error": "mensaje para mostrar"}. Nunca lanza excepciones."""
    tema = " ".join((tema or "").split())[:MAX_TEMA].replace('"', "'")
    if salon not in EDAD_POR_SALON:
        return {"ok": False, "error": "Elige el salón."}
    if not competencia_valida(area, competencia):
        return {"ok": False, "error": "Elige un área y una competencia de la lista."}
    if not tema:
        return {"ok": False, "error": "Escribe el tema de la actividad (por ejemplo: los colores)."}
    if not settings.GEMINI_API_KEY:
        return {"ok": False, "error": "La ayuda de IA no está disponible ahora. Puedes escribir la actividad tú misma."}

    prompt = PLANTILLA.format(edad=EDAD_POR_SALON[salon], area=area, competencia=competencia, tema=tema)
    inicio = time.time()
    for modelo in MODELOS_ACTIVIDAD:
        restante = LIMITE_TOTAL_SEGUNDOS - (time.time() - inicio)
        if restante < 3:
            break
        try:
            texto = _llamar_gemini(prompt, modelo, min(LIMITE_POR_MODELO, restante))
            return {"ok": True, "actividad": _normalizar(_limpiar_json(texto)), "modelo": modelo}
        except urllib.error.HTTPError as error:
            print(f"[actividades-debug] Gemini ({modelo}) HTTP {error.code}")
        except Exception as error:
            print(f"[actividades-debug] Gemini ({modelo}) fallo: {type(error).__name__}: {error}")
    return {"ok": False, "error": "La IA está ocupada. Intenta de nuevo en un momento o escribe la actividad tú misma."}
