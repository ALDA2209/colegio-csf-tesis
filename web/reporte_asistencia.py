"""PDF mensual de la lista de asistencia (seccion "Registro de asistencia").

Se puede descargar cualquier dia: trae lo marcado desde el dia 1 hasta hoy, y al
terminar el mes queda completo. Por cada salon sale una cuadricula con un alumno
por fila y un dia de clases por columna (A asistio, F no asistio, T tardanza,
J justifico) y los totales de cada alumno. Sirve de guia para registrar la
asistencia mensual en el SIAGIE.
"""
import calendar
import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "setiembre", "octubre", "noviembre", "diciembre",
]
INICIAL_DIA = ["L", "M", "M", "J", "V", "S", "D"]  # lunes=0 ... domingo=6
LETRAS = {"asistio": "A", "no_asistio": "F", "tardanza": "T", "justifico": "J"}

AZUL = colors.HexColor("#0D1B3E")
GRIS = colors.HexColor("#64748B")
LINEA = colors.HexColor("#CBD5E1")
FONDO = {
    "F": colors.HexColor("#FEE2E2"),
    "T": colors.HexColor("#FEF3C7"),
    "J": colors.HexColor("#DBEAFE"),
}
TEXTO = {
    "A": colors.HexColor("#15803D"),
    "F": colors.HexColor("#B91C1C"),
    "T": colors.HexColor("#B45309"),
    "J": colors.HexColor("#1D4ED8"),
}


def dias_del_reporte(anio, mes, hoy, fechas_con_marcas=()):
    """Dias del mes que salen como columnas: de lunes a viernes, desde el 1 hasta hoy
    (o hasta fin de mes si el mes ya paso). Un sabado o domingo solo sale si alguien
    marco ese dia. Los feriados salen en blanco."""
    ultimo = calendar.monthrange(anio, mes)[1]
    tope = min(ultimo, hoy.day) if (anio, mes) == (hoy.year, hoy.month) else ultimo
    marcadas = set(fechas_con_marcas)
    dias = []
    for n in range(1, tope + 1):
        f = date(anio, mes, n)
        if f.weekday() < 5 or f.isoformat() in marcadas:
            dias.append(f)
    return dias


def _nombre_corto(texto, ancho, fuente="Helvetica", tam=8):
    if stringWidth(texto, fuente, tam) <= ancho:
        return texto
    while texto and stringWidth(texto + ".", fuente, tam) > ancho:
        texto = texto[:-1]
    return texto.rstrip() + "."


def _tabla_salon(alumnos, registros, dias):
    """Arma la tabla de un salon: cabecera + una fila por alumno."""
    ancho_nombre = 62 * mm
    ancho_dia = 6.6 * mm
    ancho_n = 7 * mm
    ancho_tot = 9 * mm
    cab = ["N°", "Apellidos y nombres"] + [f"{d.day:02d}\n{INICIAL_DIA[d.weekday()]}" for d in dias] + ["A", "F", "T", "J"]
    datos = [cab]
    estilos = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7),
        ("BACKGROUND", (0, 0), (-1, 0), AZUL),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("ALIGN", (1, 1), (1, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, LINEA),
        ("TOPPADDING", (0, 1), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("LINEAFTER", (1 + len(dias), 1), (1 + len(dias), -1), 1.2, AZUL),
    ]
    for i, a in enumerate(alumnos, start=1):
        marcas = registros.get(a["_id"], {})
        nombre = f"{a.get('apellidos', '')} {a.get('nombre', '')}".strip()
        fila = [str(i), _nombre_corto(nombre, ancho_nombre - 6)]
        total = {"A": 0, "F": 0, "T": 0, "J": 0}
        for c, d in enumerate(dias, start=2):
            letra = LETRAS.get(marcas.get(d.isoformat()), "")
            fila.append(letra)
            if letra:
                total[letra] += 1
                estilos.append(("TEXTCOLOR", (c, i), (c, i), TEXTO[letra]))
                estilos.append(("FONT", (c, i), (c, i), "Helvetica-Bold", 8))
                if letra in FONDO:
                    estilos.append(("BACKGROUND", (c, i), (c, i), FONDO[letra]))
        fila += [total["A"], total["F"], total["T"], total["J"]]
        datos.append(fila)
    anchos = [ancho_n, ancho_nombre] + [ancho_dia] * len(dias) + [ancho_tot] * 4
    t = Table(datos, colWidths=anchos, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle(estilos))
    return t


def generar_pdf(secciones, anio, mes, hoy, generado_txt):
    """secciones: lista de {"salon": str, "alumnos": [docs de alumnos], "registros": {id: {fecha: estado}}}.
    Devuelve los bytes del PDF."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4),
        leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=14 * mm,
        title=f"Asistencia {MESES[mes - 1]} {anio}", author="IEI Carlos Showing Ferrari",
    )
    titulo = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=AZUL, alignment=TA_LEFT)
    sub = ParagraphStyle("s", fontName="Helvetica", fontSize=9, leading=12, textColor=GRIS)
    nota = ParagraphStyle("n", fontName="Helvetica", fontSize=7.5, leading=10, textColor=GRIS)
    contenido = []
    for k, sec in enumerate(secciones):
        if k:
            contenido.append(PageBreak())
        alumnos = sec["alumnos"]
        registros = sec["registros"]
        todas = {f for marcas in registros.values() for f in marcas}
        dias = dias_del_reporte(anio, mes, hoy, todas)
        con_lista = sum(1 for d in dias if d.isoformat() in todas)
        contenido.append(Paragraph("Asistencia mensual &mdash; Registro de asistencia", titulo))
        contenido.append(Paragraph(
            f"IEI Cuna Jard&iacute;n &ldquo;Carlos Showing Ferrari&rdquo; &middot; "
            f"<b>Aula: {sec['salon']}</b> &middot; <b>{MESES[mes - 1].capitalize()} de {anio}</b> &middot; "
            f"{len(alumnos)} alumno{'s' if len(alumnos) != 1 else ''}", sub))
        dias_txt = f"{con_lista} d&iacute;a{'s' if con_lista != 1 else ''} con lista"
        alcance = f"Mes completo ({dias_txt})" if (anio, mes) < (hoy.year, hoy.month) else f"Datos hasta el {hoy.strftime('%d/%m/%Y')} ({dias_txt})"
        contenido.append(Paragraph(f"{alcance}. Generado el {generado_txt}.", sub))
        contenido.append(Spacer(1, 4 * mm))
        if alumnos:
            contenido.append(_tabla_salon(alumnos, registros, dias))
        else:
            contenido.append(Paragraph("No hay alumnos inscritos en esta aula.", sub))
        contenido.append(Spacer(1, 3 * mm))
        contenido.append(Paragraph(
            "<b>A</b> = asisti&oacute; &nbsp; <b>F</b> = no asisti&oacute; (falta) &nbsp; <b>T</b> = tardanza &nbsp; "
            "<b>J</b> = justific&oacute; &nbsp; Casilla en blanco = sin marcar (por ejemplo, un feriado). "
            "Las cuatro &uacute;ltimas columnas son los totales de cada alumno. "
            "Esta hoja sirve de gu&iacute;a para registrar la asistencia mensual en el SIAGIE.", nota))

    def pie(canvas, documento):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GRIS)
        canvas.drawString(12 * mm, 8 * mm, "IEI Carlos Showing Ferrari - Registro de asistencia")
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, f"Pagina {documento.page}")
        canvas.restoreState()

    doc.build(contenido, onFirstPage=pie, onLaterPages=pie)
    return buffer.getvalue()
