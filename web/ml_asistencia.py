"""
Modelo de Machine Learning para estimar el riesgo de inasistencia de cada
alumno.

Se alimenta de un registro manual y dedicado (registro_ml.py), donde el
director marca dia a dia el estado real de cada alumno: asistio,
no_asistio, tardanza o justifico. Esto separa por completo la fuente de
datos del modelo de la fuente de datos operativa (el marcado individual
con aviso push a los padres), que sigue funcionando igual pero ya no
alimenta al modelo.

Enfoque: se calculan caracteristicas de comportamiento por alumno sobre
una ventana de los ultimos VENTANA_DIAS dias habiles (tasa de asistencia,
racha de faltas reciente, tasa de tardanzas, tendencia), se les asigna una
etiqueta inicial de riesgo con reglas simples -- supervision debil,
tipica en sistemas de alerta temprana cuando todavia no existe un
historial real de "abandono" con el que entrenar -- y se entrena un
RandomForestClassifier de scikit-learn sobre esas caracteristicas. El
modelo se reentrena en cada llamada (el dataset es chico, entrena en
milisegundos), asi que siempre refleja los datos mas recientes sin
necesitar guardarlo en disco. Los alumnos sin ningun dia marcado todavia
en el registro se excluyen del resultado (no hay nada que evaluar).
"""
from datetime import datetime, timedelta, timezone

from .alumnos import alumnos_aprobados
from .registro_ml import obtener_registros_ventana

_ZONA_PERU = timezone(timedelta(hours=-5))

VENTANA_DIAS = 30
MINIMO_ALUMNOS_PARA_MODELO = 4
MINIMO_TARDANZAS_PARA_RIESGO = 2

RIESGO_LABELS = {"bajo": "Bajo", "medio": "Medio", "alto": "Alto"}
ORDEN_RIESGO = {"Alto": 0, "Medio": 1, "Bajo": 2}


def _dias_habiles_ventana(dias=VENTANA_DIAS):
    """Lista de dias habiles (lunes a viernes) de los ultimos `dias` dias,
    del mas antiguo al mas reciente, en hora de Peru."""
    hoy_local = datetime.now(_ZONA_PERU).replace(hour=0, minute=0, second=0, microsecond=0)
    return [
        hoy_local - timedelta(days=atras)
        for atras in range(dias, -1, -1)
        if (hoy_local - timedelta(days=atras)).weekday() < 5
    ]


def _etiquetar_riesgo(tasa_asistencia, racha_faltas, tasa_tardanza, dias_tardanza):
    if tasa_asistencia < 0.70 or racha_faltas >= 3:
        return "alto"
    # La tardanza solo cuenta para el riesgo si ya se repitió al menos
    # MINIMO_TARDANZAS_PARA_RIESGO veces -- una sola tardanza aislada (con
    # pocos dias de dato) no es evidencia real de riesgo de inasistencia,
    # y antes bastaba una sola para marcar "medio" (tasa_tardanza=100% con
    # un solo dia registrado).
    if tasa_asistencia < 0.85 or (tasa_tardanza > 0.30 and dias_tardanza >= MINIMO_TARDANZAS_PARA_RIESGO):
        return "medio"
    return "bajo"


def _features_alumno(estados_por_fecha, dias_habiles):
    """estados_por_fecha: dict {fecha (date): estado str}, solo con los
    dias que el director ya marco manualmente en el registro dedicado al
    ML. Los dias sin marcar se excluyen del calculo -- no se sabe que
    paso, y no se debe asumir ni asistencia ni falta. Los dias marcados
    como 'justifico' tambien se excluyen (no cuentan a favor ni en
    contra)."""
    dias_evaluables = [
        d for d in dias_habiles
        if d.date() in estados_por_fecha and estados_por_fecha[d.date()] != "justifico"
    ]
    total_dias = len(dias_evaluables)
    if total_dias == 0:
        return {
            "tasa_asistencia": 0.0,
            "racha_faltas": 0,
            "tasa_tardanza": 0.0,
            "tendencia": 0.0,
            "dias_con_dato": 0,
            "dias_asistio": 0,
            "dias_no_asistio": 0,
            "dias_tardanza": 0,
            "dias_justifico": 0,
        }

    dias_asistio = sum(1 for d in dias_evaluables if estados_por_fecha[d.date()] in ("asistio", "tardanza"))
    dias_tardanza = sum(1 for d in dias_evaluables if estados_por_fecha[d.date()] == "tardanza")
    dias_asistio_normal = sum(1 for d in dias_evaluables if estados_por_fecha[d.date()] == "asistio")
    dias_no_asistio = sum(1 for d in dias_evaluables if estados_por_fecha[d.date()] == "no_asistio")
    dias_justifico = sum(
        1 for d in dias_habiles
        if d.date() in estados_por_fecha and estados_por_fecha[d.date()] == "justifico"
    )

    tasa_asistencia = dias_asistio / total_dias
    tasa_tardanza = (dias_tardanza / dias_asistio) if dias_asistio else 0.0

    racha_faltas = 0
    for d in reversed(dias_evaluables):
        if estados_por_fecha[d.date()] == "no_asistio":
            racha_faltas += 1
        else:
            break

    mitad = max(total_dias // 2, 1)
    primera_mitad = dias_evaluables[:mitad]
    segunda_mitad = dias_evaluables[mitad:] or dias_evaluables
    tasa_primera = sum(1 for d in primera_mitad if estados_por_fecha[d.date()] in ("asistio", "tardanza")) / len(primera_mitad)
    tasa_segunda = sum(1 for d in segunda_mitad if estados_por_fecha[d.date()] in ("asistio", "tardanza")) / len(segunda_mitad)
    tendencia = tasa_segunda - tasa_primera

    return {
        "tasa_asistencia": tasa_asistencia,
        "racha_faltas": racha_faltas,
        "tasa_tardanza": tasa_tardanza,
        "tendencia": tendencia,
        "dias_con_dato": total_dias,
        "dias_asistio": dias_asistio_normal,
        "dias_no_asistio": dias_no_asistio,
        "dias_tardanza": dias_tardanza,
        "dias_justifico": dias_justifico,
    }


def riesgo_inasistencia_alumnos(limite=10):
    """Devuelve los alumnos aprobados con su nivel de riesgo de
    inasistencia (Bajo/Medio/Alto), calculado con un RandomForestClassifier
    entrenado al vuelo con el registro manual de asistencia
    (registro_ml), ordenados de mayor a menor riesgo. Se excluyen los
    alumnos sin ningun dia marcado todavia. Devuelve una lista vacia si
    hay muy pocos alumnos evaluables para entrenar algo confiable."""
    alumnos = alumnos_aprobados()
    if not alumnos:
        return []

    dias_habiles = _dias_habiles_ventana()
    if not dias_habiles:
        return []

    alumnos_ids = [a["_id"] for a in alumnos]
    desde = dias_habiles[0].date()
    registros_por_alumno = obtener_registros_ventana(alumnos_ids, desde)

    filas = []
    for alumno in alumnos:
        estados_por_fecha = registros_por_alumno.get(alumno["_id"], {})
        feats = _features_alumno(estados_por_fecha, dias_habiles)
        if feats["dias_con_dato"] == 0:
            continue
        etiqueta = _etiquetar_riesgo(
            feats["tasa_asistencia"], feats["racha_faltas"], feats["tasa_tardanza"], feats["dias_tardanza"],
        )
        filas.append((alumno, feats, etiqueta))

    if len(filas) < MINIMO_ALUMNOS_PARA_MODELO:
        return []

    etiquetas_presentes = {f[2] for f in filas}
    resultado = []

    if len(etiquetas_presentes) < 2:
        for alumno, feats, etiqueta in filas:
            resultado.append({
                "alumno": f"{alumno.get('nombre', '')} {alumno.get('apellidos', '')}".strip(),
                "riesgo": RIESGO_LABELS[etiqueta],
                "probabilidad": 1.0,
                "prob_alto": 1.0 if etiqueta == "alto" else 0.0,
                "tasa_asistencia": round(feats["tasa_asistencia"] * 100, 1),
                "racha_faltas": feats["racha_faltas"],
                "tasa_tardanza": round(feats["tasa_tardanza"] * 100, 1),
                "dias_con_dato": feats["dias_con_dato"],
                "dias_asistio": feats["dias_asistio"],
                "dias_no_asistio": feats["dias_no_asistio"],
                "dias_tardanza": feats["dias_tardanza"],
                "dias_justifico": feats["dias_justifico"],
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
                "tasa_tardanza": round(feats["tasa_tardanza"] * 100, 1),
                "dias_con_dato": feats["dias_con_dato"],
                "dias_asistio": feats["dias_asistio"],
                "dias_no_asistio": feats["dias_no_asistio"],
                "dias_tardanza": feats["dias_tardanza"],
                "dias_justifico": feats["dias_justifico"],
            })

    resultado.sort(key=lambda r: (ORDEN_RIESGO[r["riesgo"]], -r["prob_alto"]))
    resultado = [r for r in resultado if r["riesgo"].strip().lower() != "bajo"]
    return resultado[:limite]
