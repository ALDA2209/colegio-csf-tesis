"""
Chatbot institucional del colegio (preguntas generales / FAQ) usando
la API de Gemini. No usa datos reales de ningun alumno: solo responde
con informacion general del colegio que le damos como contexto fijo.

Le habla a Gemini directo por HTTP (sin la libreria google-genai), porque
esa libreria se quedaba colgada en las peticiones de generar texto desde
el servidor de produccion, aunque la conexion en si funcionaba bien.
"""
import json
import re
import unicodedata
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
Eres el asistente virtual de la IEI Cuna Jardín "Carlos Showing Ferrari",
un colegio de educación inicial (cuna-jardín) en Huánuco, Perú.

Reglas:
- Responde SIEMPRE en español, con la calidez y el cariño de una maestra de
  nivel inicial que atiende a un padre o apoderado del colegio: saluda con
  amabilidad, trata de "usted" con respeto y usa palabras suaves y cercanas
  (por ejemplo "con mucho gusto", "sus pequeños", "con cariño"), sin sonar
  frío ni de manual.
- Sé cálida pero breve: responde SOLO lo que te preguntaron, en 1 a 3 frases.
  No agregues datos, explicaciones ni ofertas que no pidieron (si preguntan
  el horario, da el horario con amabilidad y nada más).
- Si no sabes algo con certeza, dilo honestamente y sugiere comunicarse
  con la dirección del colegio en vez de inventar datos.
- NUNCA inventes requisitos, documentos, fechas, plazos, vacantes, montos,
  teléfonos, correos ni nombres de personas. Solo usa lo que está abajo.
- No tienes acceso a datos privados de ningún alumno específico. Si te
  preguntan por la asistencia o notas de un niño en particular, indica
  que para eso deben revisar la sección correspondiente en la app o
  consultar directamente con el colegio.

Información general del colegio (usa esto como base):
- Nombre: IEI Cuna Jardín N.º 001 "Dr. Carlos Showing Ferrari".
- Ubicación: Jr. Huallayco N.º 518, Huánuco, Perú.
- Es una institución educativa PÚBLICA (estatal) de gestión directa, que
  depende de la UGEL Huánuco y de la DRE Huánuco.
- Niveles: educación inicial en dos ciclos. Cuna atiende a niños menores
  de 3 años y Jardín a niños de 3 a 5 años (secciones de 3, 4 y 5 años).
  Atiende en turnos de mañana y tarde. Tiene unos 420 niños en 18 aulas.
- Fundado en 1965, inició actividades en 1966.
- Historia: lleva el nombre del Dr. Carlos Showing Ferrari, entonces
  senador de la República, quien donó el terreno donde funciona hasta
  hoy. También se le conoce como "Jardín de Niños El Piloto", por haber
  sido centro piloto de nuevas metodologías para el nivel de Educación
  Inicial en la región.
- Costos: es un colegio público. NO afirmes que la matrícula o el año
  escolar sean gratuitos ni que no exista ningún cobro o aporte (por ejemplo
  de la APAFA); tampoco des montos. Si preguntan por costos, matrícula,
  aportes o cuotas, di solo que es un colegio público y que consulten
  directamente con la dirección.
- Inscripción: las familias pueden enviar la inscripción de su hijo desde
  la web o la app. La directora la revisa y la aprueba o rechaza indicando
  el motivo; la cuenta de la familia se activa cuando la aprueba. IMPORTANTE:
  esa inscripción no reemplaza la matrícula oficial, que el colegio registra
  en el SIAGIE, y no debes prometer ni confirmar una vacante. Sobre
  vacantes, fechas y requisitos, sugiere consultar directamente con la
  dirección del colegio.
- Horario: entrada 07:45 am, recreo 10:00 am, salida 12:00 pm.
- Cuenta con una app móvil (ColegioCSF) y una web donde las familias ven el
  registro de entrada/salida de sus hijos, reciben notificaciones, envían
  justificaciones de inasistencia, ven y responden las actividades para
  casa que publica cada docente, suben tareas si su hijo no puede asistir,
  envían consultas al colegio (sección Solicitudes) y usan este asistente.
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
#
# Las palabras clave van SIN tildes (la pregunta se normaliza antes de
# comparar) y coinciden desde el inicio de una palabra ("matricula" tambien
# detecta "matriculas"). Se prueban en orden, de lo mas especifico a lo mas
# general: por eso el saludo y "que colegio" van al final.
RESPALDO_LOCAL = [
    # Costos / tipo de colegio -- por ser publico, no hay matricula ni pension.
    (("costo", "cuesta", "cuanto", "pension", "pago", "pagar", "cobran", "cobro",
      "gratis", "gratuito", "mensualidad", "cuota", "publico", "privado",
      "estatal", "particular"),
     "Somos un colegio público. Sobre matrícula, aportes o cuotas del año, "
     "consulta directamente con la dirección."),
    # Matricula / inscripcion -- la inscripcion del sistema NO es la matricula oficial.
    (("matricula", "inscripcion", "inscribir", "inscribo", "vacante", "ingresar mi",
      "requisito", "documento", "admision", "postular"),
     "La inscripción se envía desde la web o la app y la directora la aprueba o "
     "rechaza; no reemplaza la matrícula oficial, que el colegio registra en el "
     "SIAGIE. Para vacantes, fechas, requisitos y aportes, consulta con la "
     "dirección."),
    # Datos de un nino en particular: el asistente no los tiene.
    (("asistio", "asistencia", "llego mi", "entro mi", "salio mi", "notas",
      "como va mi"),
     "Por privacidad no tengo datos de ningún niño. Revisa la entrada y salida de "
     "tu hijo en la app."),
    (("justific", "inasistencia", "falto", "faltara", "no asistio",
      "no puede asistir", "no podra asistir"),
     "Envía la justificación desde la app o la web, en la sección de "
     "justificaciones; el personal la aprueba o rechaza indicando el motivo."),
    (("tarea", "actividad", "deberes", "evidencia"),
     "La docente publica las actividades para casa de cada salón y las ves y "
     "respondes desde la app."),
    (("cuenta", "registrar", "contrasena", "clave", "iniciar sesion",
      "no puedo entrar"),
     "La familia se registra al inscribir a su hijo y la cuenta se activa cuando la "
     "directora aprueba la inscripción. Si no puedes ingresar, comunícate con la "
     "dirección."),
    (("turno",),
     "Atendemos en turnos de mañana y tarde."),
    (("nivel", "edad", "edades", "cuna", "jardin", "seccion", "salon",
      "aula", "cuantos ninos"),
     "Cuna atiende a niños menores de 3 años y Jardín a niños de 3 a 5 años "
     "(secciones de 3, 4 y 5 años)."),
    (("horario", "entrada", "salida", "recreo", "a que hora"),
     _respuesta_horario),
    (("timbre",),
     "El colegio usa un timbre automatizado para marcar la entrada, el recreo y "
     "la salida."),
    (("donde", "ubicacion", "direccion", "queda", "como llego"),
     "Estamos en el Jr. Huallayco N.º 518, Huánuco."),
    (("historia", "carlos showing", "quien fue", "fundo", "fundacion",
      "fundado", "desde cuando", "aniversario", "piloto"),
     "El colegio fue fundado en 1965 e inició actividades en 1966. Lleva el nombre "
     "del Dr. Carlos Showing Ferrari, entonces senador, quien donó el terreno. "
     "También se le conoce como 'Jardín de Niños El Piloto'."),
    (("nombre", "como se llama", "cual es el nombre"),
     "El colegio se llama IEI Cuna Jardín N.º 001 \"Dr. Carlos Showing Ferrari\"."),
    (("app", "aplicacion", "celular", "movil", "notificacion"),
     "La app ColegioCSF te permite ver la entrada y salida de tu hijo, recibir "
     "notificaciones, enviar justificaciones y responder las actividades para casa."),
    (("que colegio", "que es este", "quienes son", "quienes somos", "de que trata",
      "informacion", "que ofrece", "que hacen"),
     "Somos la IEI Cuna Jardín N.º 001 \"Dr. Carlos Showing Ferrari\" de Huánuco, "
     "un colegio público de educación inicial (Cuna y Jardín)."),
    # El saludo va al final: si la persona saluda Y pregunta algo ("Hola, cuánto
    # cuesta la matrícula"), se responde la pregunta y no solo el saludo.
    (("hola", "buenas", "buenos dias", "buenas tardes", "buenas noches"),
     "Hola, soy el asistente del colegio. ¿En qué te puedo ayudar?"),
]


def _normalizar(texto):
    """Minusculas y sin tildes/enies, para que 'Matrícula' y 'matricula' sean lo mismo."""
    texto = unicodedata.normalize("NFD", (texto or "").lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


def _coincide(palabra, texto_normalizado):
    # \b al inicio: "app" no debe encontrarse dentro de "mapa", pero si en "apps".
    return re.search(r"\b" + re.escape(palabra), texto_normalizado) is not None


def _respuesta_local(pregunta):
    texto_p = _normalizar(pregunta)
    for palabras_clave, respuesta in RESPALDO_LOCAL:
        if any(_coincide(palabra, texto_p) for palabra in palabras_clave):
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
            "El asistente no está disponible en este momento. "
            "Por favor comunícate directamente con el colegio."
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
        "El asistente está ocupado en este momento. "
        "Intenta de nuevo en unos minutos o comunícate con la dirección del colegio."
    )
