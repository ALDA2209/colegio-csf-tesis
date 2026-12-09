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

# Area -> competencias (nombres del Programa Curricular de Educacion Inicial, ciclo II:
# las 14 competencias de su tabla de areas curriculares, 12 de area + 2 transversales).
# La direccion puede ajustar esta lista si su programacion anual usa otra redaccion.
CURRICULO = {
    "Personal Social": [
        "Construye su identidad",
        "Convive y participa democráticamente en la búsqueda del bien común",
        "Construye su identidad, como persona humana, amada por Dios, digna, libre y trascendente, "
        "comprendiendo la doctrina de su propia religión, abierto al diálogo con las que le son cercanas",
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
    "Castellano como segunda lengua": [
        "Se comunica oralmente en castellano como segunda lengua",
    ],
    "Competencias transversales": [
        "Se desenvuelve en entornos virtuales generados por las TIC",
        "Gestiona su aprendizaje de manera autónoma",
    ],
}

AREAS = list(CURRICULO)

# Edad que se le dice a Gemini segun el salon (en el colegio, "Cuna" agrupa a los de 3 anios o menos).
EDAD_POR_SALON = {
    "Cuna": "0 a 3 años (cuna)",
    "4 años": "4 años",
    "5 años": "5 años",
}

# Como son los ninos de cada salon, para que Gemini ajuste la dificultad y no solo repita la edad.
# Son descripciones generales y prudentes; la docente siempre revisa la propuesta antes de publicarla.
PERFIL_POR_SALON = {
    "Cuna": "juegan con movimientos, sonidos, canciones y objetos grandes y seguros; entienden 1 o 2 pasos cortos y necesitan al adulto cerca",
    "4 años": "siguen 2 o 3 pasos sencillos, disfrutan jugar, cantar, dibujar y moverse, y les gusta ayudar en casa",
    "5 años": "siguen 3 o 4 pasos seguidos, conversan con frases más largas, disfrutan los retos pequeños y pueden contar, comparar y explicar lo que hicieron",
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
Cómo son los niños de este salón: {perfil}.

Competencia del Currículo Nacional (Programa Curricular de Educación Inicial) que debe trabajar:
- Área: {area}
- Competencia: {competencia}
Tema elegido por la docente: "{tema}"

Reglas:
- Español sencillo y cálido, como le hablaría una docente querida a una mamá o un papá; sin términos técnicos.
- Una sola actividad, de 10 a 20 minutos como máximo, hecha por el niño o la niña con un adulto acompañando.
- Que sea un juego o una experiencia divertida, no una ficha ni un ejercicio de colegio.
- Solo materiales que hay en casa o que casi no cuestan; no pidas comprar nada ni usar pantallas.
- Por seguridad: nada de fuego, objetos filosos, líquidos calientes ni piezas pequeñas que se puedan tragar.
- Adecuada para la edad y el perfil indicados, y centrada en el tema.
- Cada paso es una frase corta (hasta 15 palabras) que empieza con un verbo en plural (por ejemplo: "Busquen", "Pongan", "Pregunten").
- El último paso es una pregunta sencilla para conversar con el niño o la niña sobre lo que hizo (por ejemplo: "¿Qué fue lo que más te gustó?").
- Invita a celebrar el intento del niño o la niña, no solo el resultado.
- Indica una foto o un video corto que la familia puede enviar como evidencia (sin pedir que se vea el rostro de otros niños).
- No inventes normas, estadísticas ni datos de ningún niño. No uses nombres de personas.

Responde SOLO con un objeto JSON, sin texto antes ni después, con estas claves:
{{"titulo": "título corto de la actividad (máximo 8 palabras)",
 "indicaciones": "pasos numerados 1., 2., 3. con lo que hace la familia; el último es la pregunta para conversar (máximo 900 caracteres)",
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


def _pasos_en_lineas(texto):
    """Si los pasos numerados (1., 2., 3.) vienen seguidos en un solo renglon, pone cada
    paso en su propia linea para que la familia los lea con claridad."""
    if "\n" in texto or not re.match(r"\s*1[.)]\s", texto):
        return texto
    return re.sub(r"\s+(?=\d{1,2}[.)]\s)", "\n", texto)


def _normalizar(datos):
    """Deja la propuesta lista para mostrarse: textos recortados y duracion valida."""
    if not isinstance(datos, dict):
        raise ValueError("La respuesta de la IA no tiene el formato esperado.")

    def texto(clave, maximo):
        return str(datos.get(clave) or "").strip()[:maximo]

    titulo = texto("titulo", 120)
    indicaciones = _pasos_en_lineas(texto("indicaciones", 1500))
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


def _consultar_modelos(prompt, procesar):
    """Prueba los modelos en orden hasta que uno responda algo que `procesar` acepte.
    Devuelve (resultado, modelo) o (None, None) si todos fallan. Nunca lanza excepciones."""
    inicio = time.time()
    for modelo in MODELOS_ACTIVIDAD:
        restante = LIMITE_TOTAL_SEGUNDOS - (time.time() - inicio)
        if restante < 3:
            break
        try:
            texto = _llamar_gemini(prompt, modelo, min(LIMITE_POR_MODELO, restante))
            return procesar(_limpiar_json(texto)), modelo
        except urllib.error.HTTPError as error:
            print(f"[actividades-debug] Gemini ({modelo}) HTTP {error.code}")
        except Exception as error:
            print(f"[actividades-debug] Gemini ({modelo}) fallo: {type(error).__name__}: {error}")
    return None, None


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

    prompt = PLANTILLA.format(
        edad=EDAD_POR_SALON[salon], perfil=PERFIL_POR_SALON[salon],
        area=area, competencia=competencia, tema=tema,
    )
    actividad, modelo = _consultar_modelos(prompt, _normalizar)
    if actividad is None:
        return {"ok": False, "error": "La IA está ocupada. Intenta de nuevo en un momento o escribe la actividad tú misma."}
    return {"ok": True, "actividad": actividad, "modelo": modelo}


# ---------------------------------------------------------------- ideas de tema
CANTIDAD_TEMAS = 8
MAX_LARGO_TEMA = 60
MAX_EVITAR = 24

PLANTILLA_TEMAS = """Eres una asistente pedagógica para docentes de educación inicial en Perú (una IEI cuna-jardín pública).
La docente del salón de {edad} busca ideas de TEMA para una "actividad para casa" que la familia hace junto al niño o la niña.
Cómo son los niños de este salón: {perfil}.

Competencia del Currículo Nacional (Programa Curricular de Educación Inicial) que debe trabajar:
- Área: {area}
- Competencia: {competencia}
{evitar}
Reglas:
- Propón exactamente {cantidad} temas distintos entre sí, concretos y cotidianos, de 2 a 6 palabras cada uno (por ejemplo: "Los colores de mi casa", "Cuido mis manos").
- Que sean de tipos variados: juego, canción o rima, arte con materiales de casa, movimiento, naturaleza o ayuda en casa; no pongas más de 2 del mismo tipo.
- Que se puedan trabajar en casa con lo que hay a mano, sin comprar nada ni usar pantallas.
- Si la competencia trata de tecnología, los temas son de conocer y cuidar los aparatos de casa, sin pedir que el niño los use.
- Adecuados para la edad indicada y seguros. Nada con fuego, objetos filosos ni piezas pequeñas.
- No uses nombres de personas ni marcas.

Responde SOLO con un objeto JSON, sin texto antes ni después, con esta forma:
{{"temas": ["tema 1", "tema 2"]}}"""


def _limpiar_tema(texto):
    texto = " ".join(str(texto or "").split()).strip(" .;,\"'")
    return texto[:MAX_LARGO_TEMA].strip()


def _normalizar_temas(datos, evitar=()):
    """Deja la lista de temas lista para mostrarse: sin vacios, sin repetidos y sin los ya mostrados."""
    lista = datos.get("temas") if isinstance(datos, dict) else None
    if not isinstance(lista, list):
        raise ValueError("La respuesta de la IA no tiene el formato esperado.")
    vistos = {_limpiar_tema(t).lower() for t in evitar}
    temas = []
    for crudo in lista:
        tema = _limpiar_tema(crudo)
        if tema and tema.lower() not in vistos:
            vistos.add(tema.lower())
            temas.append(tema)
    if not temas:
        raise ValueError("La IA no devolvió temas nuevos.")
    return temas[:CANTIDAD_TEMAS]


def sugerir_temas(salon, area, competencia, evitar=None):
    """Ideas de tema que concuerdan con la competencia elegida. `evitar` son los temas que ya se
    mostraron (para el boton "Otras ideas"). Devuelve {"ok": True, "temas": [...], "modelo": ...}
    o {"ok": False, "error": "..."}. Nunca lanza excepciones."""
    if salon not in EDAD_POR_SALON:
        return {"ok": False, "error": "Elige el salón."}
    if not competencia_valida(area, competencia):
        return {"ok": False, "error": "Primero elige el área y la competencia."}
    if not settings.GEMINI_API_KEY:
        return {"ok": False, "error": "La ayuda de IA no está disponible ahora. Puedes escribir el tema tú misma."}

    previos = []
    for t in (evitar if isinstance(evitar, (list, tuple)) else [])[:MAX_EVITAR]:
        t = _limpiar_tema(t)
        if t:
            previos.append(t)
    texto_evitar = ("Ya se mostraron estos temas; no los repitas ni propongas algo casi igual: "
                    + "; ".join(previos) + ".\n") if previos else ""
    prompt = PLANTILLA_TEMAS.format(
        edad=EDAD_POR_SALON[salon], perfil=PERFIL_POR_SALON[salon], area=area,
        competencia=competencia, evitar=texto_evitar, cantidad=CANTIDAD_TEMAS,
    )
    temas, modelo = _consultar_modelos(prompt, lambda datos: _normalizar_temas(datos, previos))
    if temas is None:
        return {"ok": False, "error": "La IA está ocupada. Intenta de nuevo en un momento o escribe el tema tú misma."}
    return {"ok": True, "temas": temas, "modelo": modelo}
