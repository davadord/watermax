"""PDF del reporte individual de cliente (reportlab, ver docs/decisions.md D18)."""
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    CondPageBreak, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from app.services.report_service import (
    AZUL, GRIS, TINTE_POR_URGENCIA, esc, fecha_larga, lienzo_numerado,
)

_ROJO = "#c0392b"
_CLARO = "#f8f9fa"
_AZUL_CLARO = "#eaf2ff"
_BORDE = "#dee2e6"
_LINEA = "#f0f0f0"

_ESTADOS = {
    "vencido": ("Vencido", _ROJO),
    "proximo": ("Próximo", "#9a6a1f"),
    "en_plazo": ("En plazo", "#2f7d5a"),
}
# acción: (nombre, fondo, color del texto)
_ACCIONES = {
    "reemplazo": ("Reemplazo", "#fbeeec", _ROJO),
    "limpieza": ("Limpieza", _AZUL_CLARO, AZUL),
    "revision": ("Revisión", "#f1f3f5", GRIS),
}


def _estilo(nombre, tam, color="#212529", negrita=False, cursiva=False, **extra):
    fuente = "Helvetica-Bold" if negrita else "Helvetica-Oblique" if cursiva else "Helvetica"
    return ParagraphStyle(
        nombre, fontName=fuente, fontSize=tam, leading=extra.pop("leading", tam * 1.35),
        textColor=colors.HexColor(color), **extra,
    )


MARCA = _estilo("marca", 16, AZUL, negrita=True, leading=18)
NORMAL = _estilo("normal", 8.5)
FUERTE = _estilo("fuerte", 9.5, negrita=True)
CHICO = _estilo("chico", 7.5, GRIS)
CHICO_FUERTE = _estilo("chico_fuerte", 7.5, GRIS, negrita=True)
DERECHA = _estilo("derecha", 8, GRIS, alignment=TA_RIGHT)
TITULO = _estilo("titulo", 11, negrita=True, alignment=TA_RIGHT)
NOTA = _estilo("nota", 7.5, GRIS, cursiva=True)
VACIO = _estilo("vacio", 8.5, GRIS, cursiva=True, spaceAfter=6)
PILDORAS = _estilo("pildoras", 7.5, leading=12)


def _tabla(filas, anchos, estilos, **opciones):
    tabla = Table(filas, colWidths=anchos, **opciones)
    tabla.setStyle(TableStyle(estilos))
    return tabla


def _relleno(horizontal, vertical):
    return [
        ("LEFTPADDING", (0, 0), (-1, -1), horizontal),
        ("RIGHTPADDING", (0, 0), (-1, -1), horizontal),
        ("TOPPADDING", (0, 0), (-1, -1), vertical),
        ("BOTTOMPADDING", (0, 0), (-1, -1), vertical),
    ]


def _dias(n):
    if n < 0:
        return f"hace {-n} d"
    return "hoy" if n == 0 else f"en {n} d"


def _encabezado(datos, ancho):
    derecha = [
        Paragraph("Reporte individual de cliente", TITULO),
        Paragraph(f"Generado: {fecha_larga(datos['fecha_generacion'])}", DERECHA),
    ]
    desde, hasta = datos["desde"], datos["hasta"]
    if desde or hasta:
        inicio = desde.strftime("%d/%m/%Y") if desde else "inicio"
        fin = hasta.strftime("%d/%m/%Y") if hasta else "hoy"
        derecha.append(Paragraph(f"Historial: {inicio} – {fin}", DERECHA))
    izquierda = [
        Paragraph("Watermax", MARCA),
        Paragraph("Sistema de gestión de mantenimiento preventivo", CHICO),
    ]
    return _tabla([[izquierda, derecha]], [ancho * 0.55, ancho * 0.45], _relleno(0, 0) + [
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, -1), 2, colors.HexColor(AZUL)),
    ])


def _ficha(cliente, ancho):
    def campo(etiqueta, valor):
        return [Paragraph(esc(etiqueta).upper(), CHICO), Paragraph(esc(valor or "—"), FUERTE)]

    filas = [
        [campo("Cliente", cliente.nombre), campo("Teléfono", cliente.telefono)],
        [campo(cliente.tipo_identificador, cliente.identificador),
         campo("Dirección", cliente.direccion)],
    ]
    if cliente.email:
        filas.append([campo("Correo", cliente.email), ""])
    return _tabla(filas, [ancho / 2] * 2, _relleno(10, 4) + [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor(_BORDE)),
    ], cornerRadii=[5] * 4)


def _cabecera_equipo(equipo, ancho):
    partes = [f"Zona: {esc(equipo.zona.nombre)}"]
    if equipo.numero_serie:
        partes.append(f"S/N {esc(equipo.numero_serie)}")
    partes.append(f"Instalado: {equipo.fecha_instalacion.strftime('%d/%m/%Y')}")
    if equipo.fecha_reactivacion:
        partes.append(f"Reactivado: {equipo.fecha_reactivacion.strftime('%d/%m/%Y')}")
    contenido = [Paragraph(esc(equipo.tipo_equipo.nombre), FUERTE),
                 Paragraph(" · ".join(partes), CHICO)]
    return _tabla([[contenido]], [ancho], _relleno(10, 5) + [
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(_AZUL_CLARO)),
        ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor(AZUL)),
    ])


def _titulo_seccion(texto, ancho):
    return _tabla([[Paragraph(texto.upper(), CHICO_FUERTE)]], [ancho], _relleno(0, 2) + [
        ("LINEBELOW", (0, 0), (-1, -1), 0.75, colors.HexColor(_BORDE)),
    ])


def _proyeccion(vencimientos, ancho):
    if not vencimientos:
        return Paragraph("Sin componentes configurados para este tipo de equipo.", VACIO)
    filas = [[Paragraph(t, CHICO_FUERTE)
              for t in ("COMPONENTE", "PRÓXIMO VENCIMIENTO", "DÍAS", "ESTADO")]]
    estilos = _relleno(6, 4) + [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_CLARO)),
        ("LINEBELOW", (0, 0), (-1, 0), 1.5, colors.HexColor(_BORDE)),
        ("LINEBELOW", (0, 1), (-1, -1), 0.5, colors.HexColor(_LINEA)),
    ]
    for i, v in enumerate(vencimientos, start=1):
        estado, color = _ESTADOS[v["urgencia"]]
        filas.append([
            Paragraph(esc(v["componente"].nombre), NORMAL),
            Paragraph(v["fecha_proyectada"].strftime("%d/%m/%Y"), NORMAL),
            Paragraph(f'<font color="{GRIS}">{_dias(v["dias_restantes"])}</font>', NORMAL),
            Paragraph(f'<font color="{color}"><b>{estado}</b></font>', NORMAL),
        ])
        estilos.append(
            ("BACKGROUND", (0, i), (-1, i), colors.HexColor(TINTE_POR_URGENCIA[v["urgencia"]]))
        )
    return _tabla(filas, [ancho * p for p in (0.4, 0.25, 0.17, 0.18)], estilos, repeatRows=1)


def _pildora(texto, accion):
    _, fondo, color = _ACCIONES.get(accion, _ACCIONES["revision"])
    # Espacios duros: una píldora no se parte entre dos renglones.
    texto = esc(texto).replace(" ", "\u00a0")
    return f'<font backColor="{fondo}" color="{color}">\u00a0•\u00a0{texto}\u00a0</font>'


def _visita(mantenimiento, ancho):
    tecnico = mantenimiento.tecnico.nombre if mantenimiento.tecnico else "—"
    if mantenimiento.detalles:
        detalle = Paragraph(
            "\u00a0 ".join(_pildora(d.componente.nombre, d.accion) for d in mantenimiento.detalles),
            PILDORAS,
        )
    else:
        detalle = Paragraph("Sin detalles", NOTA)
    filas = [
        [Paragraph(f"<b>{mantenimiento.fecha.strftime('%d/%m/%Y')}</b>", NORMAL),
         Paragraph(esc(tecnico), DERECHA)],
        [detalle, ""],
    ]
    if mantenimiento.observaciones:
        filas.append([Paragraph(esc(mantenimiento.observaciones), NOTA), ""])
    estilos = _relleno(10, 4) + [
        ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_CLARO)),
        ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor(_BORDE)),
    ] + [("SPAN", (0, i), (-1, i)) for i in range(1, len(filas))]
    # splitInRow: una observación más larga que la página continúa en la siguiente.
    return _tabla(filas, [ancho / 2] * 2, estilos, splitInRow=1)


def _seccion_equipo(item, ancho):
    flow = [
        CondPageBreak(4 * cm),  # la cabecera no queda sola al final de la página
        _cabecera_equipo(item["equipo"], ancho), Spacer(1, 6),
        _titulo_seccion("Proyección de vencimientos", ancho),
        _proyeccion(item["proyeccion"], ancho), Spacer(1, 10),
        CondPageBreak(3 * cm),
        _titulo_seccion("Historial de mantenimientos completados", ancho), Spacer(1, 4),
    ]
    if item["historial"]:
        for mantenimiento in item["historial"]:
            flow += [KeepTogether(_visita(mantenimiento, ancho)), Spacer(1, 6)]
        leyenda = "\u00a0\u00a0\u00a0 ".join(
            f'<font color="{color}">•</font> {nombre}' for nombre, _, color in _ACCIONES.values()
        )
        flow.append(Paragraph(leyenda, CHICO))
    else:
        flow.append(Paragraph(
            "No hay mantenimientos completados registrados para este equipo.", VACIO))
    flow.append(Spacer(1, 18))
    return flow


def _pie(datos, ancho):
    cliente = datos["cliente"]
    texto = (
        "Watermax · Reporte generado automáticamente el "
        f"{datos['fecha_generacion'].strftime('%d/%m/%Y')} · Cliente: {esc(cliente.nombre)} · "
        f"{esc(cliente.tipo_identificador)}: {esc(cliente.identificador)}"
    )
    return _tabla([[Paragraph(texto, CHICO)]], [ancho], _relleno(0, 6) + [
        ("LINEABOVE", (0, 0), (-1, -1), 0.5, colors.HexColor(_BORDE)),
    ])


def build_reporte_cliente_pdf(datos):
    """Devuelve los bytes del PDF. `datos` es la salida de get_reporte_cliente()."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, topMargin=1.8 * cm, bottomMargin=1.8 * cm,
        leftMargin=2 * cm, rightMargin=2 * cm, title=f"Reporte {datos['cliente'].nombre}",
    )
    ancho = doc.width - 12  # el marco de la página deja 6 pt libres por lado
    flow = [_encabezado(datos, ancho), Spacer(1, 12), _ficha(datos["cliente"], ancho),
            Spacer(1, 16)]
    if not datos["items"]:
        flow.append(Paragraph("Este cliente no tiene equipos activos registrados.", VACIO))
    for item in datos["items"]:
        flow += _seccion_equipo(item, ancho)
    flow.append(_pie(datos, ancho))
    doc.build(flow, canvasmaker=lienzo_numerado(A4[0]))
    return buf.getvalue()
