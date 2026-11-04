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


def _mes_pedido(texto, hoy):
    """Lee "AAAA-MM"; si no es valido o es un mes futuro, usa el mes de hoy."""
    try:
        anio, mes = (int(x) for x in texto.split("-"))
        date(anio, mes, 1)
    except (ValueError, AttributeError):
        return hoy.year, hoy.month
    if (anio, mes) > (hoy.year, hoy.month):
        return hoy.year, hoy.month
    return anio, mes


def _secciones_del_mes(salon_fijo, mes_txt, salon_pedido):
    """Junta, por aula, los alumnos y lo marcado en el mes pedido ("AAAA-MM"; si no es
    valido, el mes de hoy).

    salon_fijo es el aula del docente. Si es None (direccion), se usa salon_pedido
    (un aula) o, si tampoco viene, todas las aulas, una hoja por aula.
    Devuelve (secciones, anio, mes, hoy, generado, salon)."""
    from datetime import datetime, timedelta, timezone

    from .alumnos import alumnos_aprobados
    from .demo import SALONES
    from .registro_ml import fecha_hoy_peru, obtener_registros_mes

    hoy = fecha_hoy_peru()
    anio, mes = _mes_pedido(mes_txt or "", hoy)
    salon = salon_fijo or (salon_pedido if salon_pedido in SALONES else None)

    por_salon = {}
    for a in alumnos_aprobados():
        por_salon.setdefault(a.get("salon") or "Sin salón", []).append(a)
    orden = SALONES + ["Sin salón"]
    nombres = [salon] if salon else [s for s in orden if s in por_salon]
    if not nombres:
        nombres = [SALONES[0]]

    secciones = []
    for nombre in nombres:
        alumnos = sorted(
            por_salon.get(nombre, []),
            key=lambda a: (a.get("apellidos", "").lower(), a.get("nombre", "").lower()),
        )
        registros = obtener_registros_mes([a["_id"] for a in alumnos], anio, mes) if alumnos else {}
        secciones.append({"salon": nombre, "alumnos": alumnos, "registros": registros})

    generado = datetime.now(timezone(timedelta(hours=-5))).strftime("%d/%m/%Y %H:%M")
    return secciones, anio, mes, hoy, generado, salon


def _nombre_archivo(salon, anio, mes):
    etiqueta = (salon or "todas-las-aulas").lower().replace(" ", "-").replace("ñ", "n")
    return f"asistencia_{etiqueta}_{anio}-{mes:02d}"


def armar_pdf(salon_fijo, mes_txt, salon_pedido):
    """Devuelve (bytes del PDF, nombre del archivo) del mes pedido."""
    secciones, anio, mes, hoy, generado, salon = _secciones_del_mes(salon_fijo, mes_txt, salon_pedido)
    return generar_pdf(secciones, anio, mes, hoy, generado), _nombre_archivo(salon, anio, mes) + ".pdf"


# Colores del Excel (iguales a los del PDF)
_XL_AZUL = "0D1B3E"
_XL_CABECERA = "DCE6F7"  # azul claro: la letra oscura se lee aunque el visor no pinte el fondo
_XL_LINEA = "CBD5E1"
_XL_GRIS = "64748B"
_XL_FONDO = {"F": "FEE2E2", "T": "FEF3C7", "J": "DBEAFE"}
_XL_TEXTO = {"A": "15803D", "F": "B91C1C", "T": "B45309", "J": "1D4ED8"}
TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _nombre_hoja(salon, usados):
    """Nombre valido y no repetido para una hoja de Excel (maximo 31 letras, sin []:*?/\\)."""
    limpio = "".join(c for c in salon if c not in "[]:*?/\\").strip() or "Aula"
    limpio = limpio[:31]
    base, n = limpio, 2
    while limpio.lower() in usados:
        limpio = f"{base[:28]} {n}"
        n += 1
    usados.add(limpio.lower())
    return limpio


def generar_xlsx(secciones, anio, mes, hoy, generado_txt):
    """Mismo reporte que el PDF, en Excel: una hoja por aula, un alumno por fila y un
    dia de clases por columna (A, F, T, J), con los totales de cada alumno al final.
    Quedan fijas la cabecera y la columna de nombres para no perderse al desplazarse.
    Devuelve los bytes del archivo."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.properties import PageSetupProperties

    libro = Workbook()
    libro.remove(libro.active)
    libro.properties.title = f"Asistencia {MESES[mes - 1]} {anio}"
    libro.properties.creator = "IEI Carlos Showing Ferrari"

    lado = Side(style="thin", color=_XL_LINEA)
    separador = Side(style="medium", color=_XL_AZUL)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    nota = Font(name="Calibri", size=9, color=_XL_GRIS)
    usados = set()

    for sec in secciones:
        ws = libro.create_sheet(_nombre_hoja(sec["salon"], usados))
        alumnos = sec["alumnos"]
        registros = sec["registros"]
        todas = {f for marcas in registros.values() for f in marcas}
        dias = dias_del_reporte(anio, mes, hoy, todas)
        con_lista = sum(1 for d in dias if d.isoformat() in todas)
        dias_txt = f"{con_lista} día{'s' if con_lista != 1 else ''} con lista"
        alcance = (
            f"Mes completo ({dias_txt})"
            if (anio, mes) < (hoy.year, hoy.month)
            else f"Datos hasta el {hoy.strftime('%d/%m/%Y')} ({dias_txt})"
        )

        ws["A1"] = "Asistencia mensual — Registro de asistencia"
        ws["A1"].font = Font(name="Calibri", size=14, bold=True, color=_XL_AZUL)
        ws["A2"] = (
            f"Aula: {sec['salon']} · {MESES[mes - 1].capitalize()} de {anio} · "
            f"{len(alumnos)} alumno{'s' if len(alumnos) != 1 else ''} · {alcance}"
        )
        ws["A2"].font = Font(name="Calibri", size=10, color=_XL_GRIS)
        ws["A2"].alignment = Alignment(vertical="center")
        ws.row_dimensions[1].height = 22
        ws.row_dimensions[2].height = 22

        fila_cab = 3
        if not alumnos:
            ws.cell(row=fila_cab, column=1, value="No hay alumnos inscritos en esta aula.").font = nota
            ws.column_dimensions["A"].width = 12
            continue

        cabecera = ["N°", "Apellidos y nombres"] + [f"{d.day:02d}\n{INICIAL_DIA[d.weekday()]}" for d in dias] + ["A", "F", "T", "J"]
        ultima = len(cabecera)
        primera_total = ultima - 3
        for c, texto in enumerate(cabecera, start=1):
            x = ws.cell(row=fila_cab, column=c, value=texto)
            x.font = Font(name="Calibri", size=10, bold=True, color=_XL_AZUL)
            x.fill = PatternFill("solid", fgColor=_XL_CABECERA)
            x.alignment = centro
            x.border = Border(left=lado, right=lado, top=lado, bottom=Side(style="medium", color=_XL_AZUL))
        ws.row_dimensions[fila_cab].height = 32

        for i, a in enumerate(alumnos, start=1):
            fila = fila_cab + i
            marcas = registros.get(a["_id"], {})
            nombre = f"{a.get('apellidos', '')} {a.get('nombre', '')}".strip()
            total = {"A": 0, "F": 0, "T": 0, "J": 0}
            ws.cell(row=fila, column=1, value=i).alignment = centro
            ws.cell(row=fila, column=2, value=nombre).alignment = Alignment(horizontal="left", vertical="center", indent=1)
            for c, d in enumerate(dias, start=3):
                letra = LETRAS.get(marcas.get(d.isoformat()), "")
                x = ws.cell(row=fila, column=c, value=letra or None)
                x.alignment = centro
                if letra:
                    total[letra] += 1
                    x.font = Font(name="Calibri", size=10, bold=True, color=_XL_TEXTO[letra])
                    if letra in _XL_FONDO:
                        x.fill = PatternFill("solid", fgColor=_XL_FONDO[letra])
            for k, letra in enumerate(("A", "F", "T", "J")):
                x = ws.cell(row=fila, column=primera_total + k, value=total[letra])
                x.alignment = centro
                x.font = Font(name="Calibri", size=10, bold=True, color=_XL_TEXTO[letra])
            for c in range(1, ultima + 1):
                ws.cell(row=fila, column=c).border = Border(
                    left=separador if c == primera_total else lado, right=lado, top=lado, bottom=lado
                )
            ws.row_dimensions[fila].height = 18

        ultima_fila = fila_cab + len(alumnos)
        notas = (
            "A = asistió   ·   F = no asistió (falta)   ·   T = tardanza   ·   J = justificó",
            "Casilla en blanco = sin marcar (por ejemplo, un feriado).",
            "Las cuatro últimas columnas son los totales de cada alumno.",
            "Esta hoja sirve de guía para registrar la asistencia mensual en el SIAGIE.",
            f"IEI Cuna Jardín “Carlos Showing Ferrari” · Generado el {generado_txt}.",
        )
        for k, texto in enumerate(notas):
            ws.cell(row=ultima_fila + 2 + k, column=1, value=texto).font = nota

        ws.column_dimensions["A"].width = 6
        ws.column_dimensions["B"].width = 38
        for c in range(3, ultima + 1):
            ws.column_dimensions[get_column_letter(c)].width = 5.4
        ws.freeze_panes = ws.cell(row=fila_cab + 1, column=3)
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        ws.print_title_rows = f"{fila_cab}:{fila_cab}"

    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def armar_reporte(salon_fijo, mes_txt, salon_pedido, formato="pdf"):
    """Devuelve (contenido, nombre del archivo, tipo) del reporte del mes, en PDF o,
    si formato es "excel", en Excel. Cualquier otro formato da PDF."""
    secciones, anio, mes, hoy, generado, salon = _secciones_del_mes(salon_fijo, mes_txt, salon_pedido)
    nombre = _nombre_archivo(salon, anio, mes)
    if (formato or "").lower() == "excel":
        return generar_xlsx(secciones, anio, mes, hoy, generado), nombre + ".xlsx", TIPO_XLSX
    return generar_pdf(secciones, anio, mes, hoy, generado), nombre + ".pdf", "application/pdf"
