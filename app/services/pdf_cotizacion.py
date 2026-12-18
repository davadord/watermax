"""
PDF de la cotización con reportlab (RF-12).

Sigue el orden de las cotizaciones en Word de Watermax (plan, «Formato del
PDF»): membrete, lugar y fecha con el número a la derecha, «Señores:», foto
opcional, título y subtítulo, tabla CANT. / DETALLE / V/UNIT. / V/TOTAL con
sublíneas, totales con la flecha, SON, términos de pago, nota y vigencia. El
pie va en cada página.

El encabezado y el pie son imágenes guardadas en la base
(ConfiguracionCotizador), nunca en el repositorio, porque llevan RUC,
dirección y teléfono.
"""
import io
from datetime import timedelta

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Flowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
    TableStyle,
)
from xml.sax.saxutils import escape

from app.services.calculo_cotizacion import formato_dinero

AZUL = colors.HexColor("#365F91")
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre")

MARGEN_X = 0.9 * inch
ANCHO_UTIL = letter[0] - 2 * MARGEN_X
ALTO_ENCABEZADO = 1.6 * inch
ALTO_PIE = 0.55 * inch

_base = dict(fontName="Helvetica", fontSize=10, leading=13)
E_NORMAL = ParagraphStyle("normal", **_base)
E_NEGRITA = ParagraphStyle("negrita", **(_base | {"fontName": "Helvetica-Bold"}))
E_TITULO = ParagraphStyle("titulo", fontName="Helvetica-Bold", fontSize=15, leading=19,
                          alignment=TA_CENTER, spaceBefore=6)
E_SUBTITULO = ParagraphStyle("subtitulo", fontName="Helvetica-Bold", fontSize=10.5,
                             leading=14, alignment=TA_CENTER)
E_CELDA = ParagraphStyle("celda", fontName="Helvetica", fontSize=9.5, leading=12)
E_CELDA_N = ParagraphStyle("celda_n", parent=E_CELDA, fontName="Helvetica-Bold")
E_PIE_TEXTO = ParagraphStyle("pie", fontName="Helvetica", fontSize=8.5, leading=11,
                             textColor=AZUL, alignment=TA_CENTER)


def fecha_larga(fecha, lugar="Guayaquil"):
    """«Guayaquil, 24 de Septiembre de 2026», como en las cotizaciones de Word."""
    return f"{lugar}, {fecha.day} de {MESES[fecha.month - 1].capitalize()} de {fecha.year}"


def _p(texto, estilo=E_NORMAL):
    return Paragraph(escape(texto or "").replace("\n", "<br/>"), estilo)


def _dinero(valor):
    return formato_dinero(valor).replace("$", "$ ")


def _cantidad(valor):
    return f"{valor.normalize():f}" if valor == valor.to_integral() else f"{valor:.2f}"


class Flecha(Flowable):
    """La flecha negra que señala los totales en las cotizaciones de Word."""

    def __init__(self, ancho=0.75 * inch, alto=0.18 * inch):
        super().__init__()
        self.width, self.height = ancho, alto

    def draw(self):
        c = self.canv
        h, w = self.height, self.width
        c.setFillColor(colors.black)
        c.rect(0, h * 0.3, w * 0.7, h * 0.4, stroke=0, fill=1)
        p = c.beginPath()
        p.moveTo(w * 0.65, 0)
        p.lineTo(w, h / 2)
        p.lineTo(w * 0.65, h)
        p.close()
        c.drawPath(p, stroke=0, fill=1)


def _imagen_ajustada(datos, ancho_max, alto_max):
    lector = ImageReader(io.BytesIO(datos))
    ancho, alto = lector.getSize()
    escala = min(ancho_max / ancho, alto_max / alto)
    return Image(io.BytesIO(datos), width=ancho * escala, height=alto * escala)


def _tabla_lineas(version):
    filas = [["CANT.", "DETALLE", "V/UNIT.", "V/TOTAL"]]
    estilos = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9.5),
        ("BOX", (0, 0), (-1, 0), 0.8, colors.black),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (1, 0), (1, 0), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 9.5),
        ("TOPPADDING", (0, 1), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 3),
    ]
    for linea in version.lineas:
        detalle = [_p(linea.descripcion.upper(), E_CELDA_N if linea.sublineas else E_CELDA)]
        if linea.sublineas:
            detalle.append(_p(linea.sublineas.upper(), E_CELDA))
        extra = " · ".join(
            f"{etiqueta}: {valor}" for etiqueta, valor in
            (("Medida", linea.medida), ("Marca", linea.marca), ("Modelo", linea.modelo)) if valor
        )
        if extra:
            detalle.append(_p(extra.upper(), E_CELDA))
        incluido = linea.precio_unitario == 0
        filas.append([
            _cantidad(linea.cantidad),
            detalle,
            "INCLUIDO" if incluido else _dinero(linea.precio_unitario),
            "INCLUIDO" if incluido else _dinero(linea.total),
        ])
    tabla = Table(filas, colWidths=[0.65 * inch, ANCHO_UTIL - 2.85 * inch, 1.1 * inch, 1.1 * inch],
                  repeatRows=1)
    tabla.setStyle(TableStyle(estilos))
    return tabla


def _tabla_totales(version):
    filas = []
    if version.descuento_monto:
        filas.append(["DESCUENTO (-)", "", _dinero(version.descuento_monto)])
    iva = f"{version.iva_porcentaje.normalize():f}"
    filas += [
        ["SUB-TOTAL", "", _dinero(version.subtotal)],
        [f"IVA {iva}%", "", _dinero(version.iva_monto)],
        ["TOTAL", "", "US " + _dinero(version.total)],
    ]
    filas[-2][1] = Flecha()  # a la altura del IVA, como en el Word
    tabla = Table(filas, colWidths=[1.9 * inch, 1.3 * inch, 1.6 * inch], hAlign="RIGHT")
    tabla.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 10),
        ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 10),
        ("ALIGN", (2, 0), (2, -1), "RIGHT"),
        ("ALIGN", (1, 0), (1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
    ]))
    return tabla


def _vinetas(texto):
    renglones = [r.strip(" •-\t") for r in (texto or "").splitlines() if r.strip(" •-\t")]
    return [Paragraph("•&nbsp;&nbsp;" + escape(r), E_NORMAL) for r in renglones]


def generar_pdf(cotizacion, version, configuracion):
    """Devuelve los bytes del PDF de una versión."""
    salida = io.BytesIO()
    encabezado = configuracion.encabezado
    pie = configuracion.pie

    def dibujar_membrete(canvas, doc):
        canvas.saveState()
        ancho_pag, alto_pag = letter
        if encabezado:
            lector = ImageReader(io.BytesIO(encabezado))
            iw, ih = lector.getSize()
            escala = min(ANCHO_UTIL / iw, (ALTO_ENCABEZADO - 0.25 * inch) / ih)
            canvas.drawImage(lector, MARGEN_X - 0.3 * inch, alto_pag - 0.3 * inch - ih * escala,
                             iw * escala, ih * escala, mask="auto")
        if pie:
            lector = ImageReader(io.BytesIO(pie))
            iw, ih = lector.getSize()
            escala = min((ANCHO_UTIL + 0.4 * inch) / iw, (ALTO_PIE - 0.1 * inch) / ih)
            canvas.drawImage(lector, (ancho_pag - iw * escala) / 2, 0.35 * inch,
                             iw * escala, ih * escala, mask="auto")
        if doc.page > 1:
            canvas.setFont("Helvetica", 8)
            canvas.setFillColor(AZUL)
            canvas.drawRightString(ancho_pag - MARGEN_X, ALTO_PIE + 0.35 * inch,
                                   f"#{cotizacion.numero} · página {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        salida, pagesize=letter,
        leftMargin=MARGEN_X, rightMargin=MARGEN_X,
        topMargin=ALTO_ENCABEZADO if encabezado else 0.8 * inch,
        bottomMargin=ALTO_PIE + 0.4 * inch,
        title=f"Cotización {cotizacion.numero}",
        author=version.elaborada_por.nombre if version.elaborada_por else "",
    )

    cliente = cotizacion.cliente
    historia = [
        Table([[_p(fecha_larga(version.fecha, configuracion.lugar)), _p(f"#{cotizacion.numero}", E_NEGRITA)]],
              colWidths=[ANCHO_UTIL - 1.6 * inch, 1.6 * inch],
              style=[("ALIGN", (1, 0), (1, 0), "RIGHT"), ("LEFTPADDING", (0, 0), (0, 0), 0),
                     ("RIGHTPADDING", (1, 0), (1, 0), 0)]),
        Spacer(1, 6),
        _p("Señores:"),
        _p(cliente.nombre.upper(), E_NEGRITA),
    ]
    if version.att:
        historia.append(_p(f"Att: {version.att}", E_NEGRITA))
    historia += [_p("Ciudad.-"), Spacer(1, 4)]

    if version.foto is not None:
        historia += [_imagen_ajustada(version.foto.contenido, 2.8 * inch, 1.9 * inch), Spacer(1, 4)]

    historia.append(_p("COTIZACION", E_TITULO))
    if version.subtitulo:
        historia.append(_p(version.subtitulo.upper(), E_SUBTITULO))
    historia += [Spacer(1, 6), _tabla_lineas(version), Spacer(1, 8)]

    historia.append(KeepTogether([
        _tabla_totales(version),
        Spacer(1, 8),
        Paragraph(f"<u><b>SON:</b></u> {escape(version.son or '')}", E_NORMAL),
    ]))

    if version.terminos_pago:
        historia.append(KeepTogether(
            [Spacer(1, 8), _p("Términos de pago:", E_NEGRITA), Spacer(1, 3)] + _vinetas(version.terminos_pago)
        ))
    if version.nota:
        historia += [Spacer(1, 10), _p(version.nota)]

    vence = version.fecha + timedelta(days=version.vigencia_dias)
    historia += [
        Spacer(1, 8),
        _p(f"Validez de la oferta: {version.vigencia_dias} días (hasta el "
           f"{vence.day} de {MESES[vence.month - 1]} de {vence.year})."),
    ]
    if version.elaborada_por:
        historia.append(_p(f"Elaborado por: {version.elaborada_por.nombre}"))

    doc.build(historia, onFirstPage=dibujar_membrete, onLaterPages=dibujar_membrete)
    return salida.getvalue()
