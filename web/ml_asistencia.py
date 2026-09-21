"""
Modelo de Machine Learning para estimar el riesgo de inasistencia de cada
alumno, a partir de su propio historial de entradas registrado en Mongo.

Enfoque: se calculan caracteristicas de comportamiento por alumno sobre
una ventana de los ultimos VENTANA_DIAS dias habiles (tasa de asistencia,
racha de faltas reciente, tasa de tardanzas, tendencia), se les asigna una
etiqueta inicial de riesgo con reglas simples -- supervision debil, tipica
en sistemas de alerta temprana cuando todavia no existe un historial real
de "abandono" con el que entrenar -- y se entrena un RandomForestClassifier
de scikit-learn sobre esas caracteristicas. El modelo se reentrena en cada
llamada (el dataset es chico, entrena en milisegundos), asi que siempre
refleja los datos mas recientes sin necesitar guardarlo en disco.
"""
from datetime import datetime, timedelta, timezone

from .alumnos import alumnos_aprobados
from .mongo import get_collection

_ZONA_PERU = timezone(timedelta(hours=-5))

VENTANA_DIAS = 30
HORA_ENTRADA_ESPERADA = (7, 45)
TOLERANCIA_TARDANZA_MIN = 10
MINIMO_ALUMNOS_PARA_MODELO = 4

RIESGO_LABELS = {"bajo": "Bajo", "medio": "Medio", "alto": "Alto"}
ORDEN_RIESGO = {"Alto": 0, "Medio": 1, "Bajo": 2}


def _coleccion_eventos():
    return get_collection("eventos_alumno")


def _dias_habiles_ventana(dias=VENTANA_DIAS):
    """Lista de dias habiles (lunes a viernes) de los ultimos `dias` dias,
    del mas antiguo al mas reciente, en hora de Peru."""
    hoy_local = datetime.now(_ZONA_PERU).replace(hour=0, minute=0, second=0, microsecond=0)
    return [
        hoy_local - timedelta(days=atras)
        for atras in range(dias, -1, -1)  # incluye 0 = hoy
        if (hoy_local - timedelta(days=atras)).weekday() < 5
    ]


def _etiquetar_riesgo(tasa_asistencia, racha_faltas, tasa_tardanza):
    """Etiqueta inicial de riesgo por reglas simples -- sirve como
    'supervision debil' para entrenar el clasificador cuando todavia no
    existe una etiqueta real de abandono con la que entrenar."""
    if tasa_asistencia < 0.70 or racha_faltas >= 3:
        return "alto"
    if tasa_asistencia < 0.85 or tasa_tardanza > 0.30:
        return "medio"
    return "bajo"


def _features_alumno(eventos, dias_habiles, fechas_justificadas=None):
    fechas_justificadas = fechas_justificadas or set()
    dias_habiles = [d for d in dias_habiles if d.date() not in fechas_justificadas]

    fechas_entrada = {}
    for ev in eventos:
        if ev.get("tipo") != "entrada":
            continue
        ts = ev["timestamp"]
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ts_local = ts.astimezone(_ZONA_PERU)
        fechas_entrada[ts_local.date()] = (ts_local, ev.get("tardanza"))

    total_dias = len(dias_habiles)
    dias_asistio = sum(1 for d in dias_habiles if d.date() in fechas_entrada)
    tasa_asistencia = (dias_asistio / total_dias) if total_dias else 0.0

    hora_e, min_e = HORA_ENTRADA_ESPERADA
    tardanzas = 0
    for ts_local, tardanza_explicita in fechas_entrada.values():
        if tardanza_explicita is not None:
            if tardanza_explicita:
                tardanzas += 1
        else:
            limite = ts_local.replace(hour=hora_e, minute=min_e) + timedelta(minutes=TOLERANCIA_TARDANZA_MIN)
            if ts_local > limite:
                tardanzas += 1
    tasa_tardanza = (tardanzas / dias_asistio) if dias_asistio else 0.0

    racha_faltas = 0
    for d in reversed(dias_habiles):
        if d.date() in fechas_entrada:
            break
        racha_faltas += 1

    mitad = max(total_dias // 2, 1)
    primera_mitad = dias_habiles[:mitad]
    segunda_mitad = dias_habiles[mitad:] or dias_habiles
    tasa_primera = sum(1 for d in primera_mitad if d.date() in fechas_entrada) / len(primera_mitad)
    tasa_segunda = sum(1 for d in segunda_mitad if d.date() in fechas_entrada) / len(segunda_mitad)
    tendencia = tasa_segunda - tasa_primera

    return {
        "tasa_asistencia": tasa_asistencia,
        "racha_faltas": racha_faltas,
        "tasa_tardanza": tasa_tardanza,
        "tendencia": tendencia,
    }


def riesgo_inasistencia_alumnos(limite=10):
    """Devuelve los alumnos aprobados con su nivel de riesgo de
    inasistencia (Bajo/Medio/Alto), calculado con un RandomForestClassifier
    de scikit-learn entrenado al vuelo con el historial de asistencia de
    todos ellos (los ultimos VENTANA_DIAS dias habiles), ordenados de mayor
    a menor riesgo. Devuelve una lista vacia si hay muy pocos alumnos
    aprobados todavia para entrenar algo confiable."""
    alumnos = alumnos_aprobados()
    if len(alumnos) < MINIMO_ALUMNOS_PARA_MODELO:
        return []

    dias_habiles = _dias_habiles_ventana()
    if not dias_habiles:
        return []

    alumnos_ids = [a["_id"] for a in alumnos]
    desde_utc = dias_habiles[0].astimezone(timezone.utc)
    eventos_por_alumno = {}
    for ev in _coleccion_eventos().find({
        "alumno_id": {"$in": alumnos_ids},
        "timestamp": {"$gte": desde_utc},
    }):
        eventos_por_alumno.setdefault(ev["alumno_id"], []).append(ev)

    faltas_justificadas_por_alumno = {}
    for fj in get_collection("faltas_justificadas").find({
        "alumno_id": {"$in": alumnos_ids},
        "fecha": {"$gte": desde_utc},
    }):
        ts_fj = fj["fecha"]
        if ts_fj.tzinfo is None:
            ts_fj = ts_fj.replace(tzinfo=timezone.utc)
        fecha_local_fj = ts_fj.astimezone(_ZONA_PERU).date()
        faltas_justificadas_por_alumno.setdefault(fj["alumno_id"], set()).add(fecha_local_fj)

    filas = []
    for alumno in alumnos:
        # Un alumno recien registrado no tiene historial antes de su fecha
        # de registro -- si se le midiera con la ventana completa de
        # VENTANA_DIAS, saldria con asistencia casi en 0% solo por falta de
        # antiguedad, no por faltar de verdad. Se recorta la ventana a los
        # dias habiles desde que se registro.
        dias_habiles_alumno = dias_habiles
        fecha_registro = alumno.get("fecha_registro")
        if fecha_registro:
            if fecha_registro.tzinfo is None:
                fecha_registro = fecha_registro.replace(tzinfo=timezone.utc)
            fecha_registro_local = fecha_registro.astimezone(_ZONA_PERU).date()
            dias_habiles_alumno = [d for d in dias_habiles if d.date() >= fecha_registro_local]
        if not dias_habiles_alumno:
            dias_habiles_alumno = dias_habiles[-1:]

        feats = _features_alumno(
            eventos_por_alumno.get(alumno["_id"], []),
            dias_habiles_alumno,
            fechas_justificadas=faltas_justificadas_por_alumno.get(alumno["_id"]),
        )
        etiqueta = _etiquetar_riesgo(feats["tasa_asistencia"], feats["racha_faltas"], feats["tasa_tardanza"])
        filas.append((alumno, feats, etiqueta))

    etiquetas_presentes = {f[2] for f in filas}
    resultado = []

    if len(etiquetas_presentes) < 2:
        # Sin variedad de riesgo no hay nada que un clasificador pueda
        # aprender de verdad todavia; se muestra la etiqueta por reglas.
        for alumno, feats, etiqueta in filas:
            resultado.append({
                "alumno": f"{alumno.get('nombre', '')} {alumno.get('apellidos', '')}".strip(),
                "riesgo": RIESGO_LABELS[etiqueta],
                "probabilidad": 1.0,
                "prob_alto": 1.0 if etiqueta == "alto" else 0.0,
                "tasa_asistencia": round(feats["tasa_asistencia"] * 100, 1),
                "racha_faltas": feats["racha_faltas"],
            })
    else:
        from sklearn.ensemble import RandomForestClassifier

        X = [[f["tasa_asistencia"], f["racha_faltas"], f["tasa_tardanza"], f["tendencia"]] for _, f, _ in filas]
        y = [etiqueta for _, _, etiqueta in filas]

        modelo = RandomForestClassifier(n_estimators=100, max_depth=4, random_state=42)
        modelo.fit(X, y)
        probabilidades = modelo.predict_proba(X)
        clases = list(modelo.classes_)
        idx_alto = clases.index("alto") if "alto" in clases else None

        for (alumno, feats, _etiqueta_regla), probas in zip(filas, probabilidades):
            prediccion = clases[probas.argmax()]
            prob_alto = float(probas[idx_alto]) if idx_alto is not None else 0.0
            resultado.append({
                "alumno": f"{alumno.get('nombre', '')} {alumno.get('apellidos', '')}".strip(),
                "riesgo": RIESGO_LABELS[prediccion],
                "probabilidad": round(float(probas.max()), 2),
                "prob_alto": round(prob_alto, 2),
                "tasa_asistencia": round(feats["tasa_asistencia"] * 100, 1),
                "racha_faltas": feats["racha_faltas"],
            })

    resultado.sort(key=lambda r: (ORDEN_RIESGO[r["riesgo"]], -r["prob_alto"]))
    return resultado[:limite]
