"""
Página pública de la cotización (RF-14). Sin login: el código aleatorio del
enlace (secrets.token_urlsafe(16), ~22 caracteres) es la protección.

Decisiones (etapas, 2.7 y 18-dic-2026): muestra siempre la versión vigente,
caduca con la vigencia (fecha de la versión + vigencia_dias), al vencer no
muestra precios, y si la cotización se editó muestra «Actualizada el…».
"""
from datetime import timedelta

from flask import Blueprint, Response, abort, render_template
from sqlalchemy import select

from app import db
from app.models.cotizacion import ConfiguracionCotizador, Cotizacion
from app.services.borrador_service import hoy_ecuador
from app.services.pdf_cotizacion import fecha_larga, generar_pdf, MESES

enlace_bp = Blueprint("enlace", __name__)


def _por_codigo(codigo):
    if not codigo or len(codigo) > 32:
        abort(404)
    cotizacion = db.session.execute(
        select(Cotizacion).where(Cotizacion.codigo_enlace == codigo)
    ).scalars().first()
    if cotizacion is None or cotizacion.version_vigente is None:
        abort(404)
    return cotizacion


def vence_el(version):
    return version.fecha + timedelta(days=version.vigencia_dias)


def esta_vencida(version):
    return hoy_ecuador() > vence_el(version)


def _cabeceras_privadas(respuesta):
    respuesta.headers["Cache-Control"] = "private, no-store"
    respuesta.headers["X-Robots-Tag"] = "noindex, nofollow"
    respuesta.headers["Referrer-Policy"] = "no-referrer"
    return respuesta


@enlace_bp.route("/<codigo>")
def ver(codigo):
    cotizacion = _por_codigo(codigo)
    version = cotizacion.version_vigente
    conf = ConfiguracionCotizador.actual()
    vence = vence_el(version)
    html = render_template(
        "cotizador/publica.html",
        cotizacion=cotizacion, version=version, conf=conf,
        vencida=esta_vencida(version), vence=vence,
        fecha_texto=fecha_larga(version.fecha, conf.lugar),
        vence_texto=f"{vence.day} de {MESES[vence.month - 1]} de {vence.year}",
        actualizada=version.numero_version > 1,
    )
    return _cabeceras_privadas(Response(html))


@enlace_bp.route("/<codigo>/pdf")
def pdf(codigo):
    cotizacion = _por_codigo(codigo)
    if esta_vencida(cotizacion.version_vigente):
        abort(410)
    contenido = generar_pdf(cotizacion, cotizacion.version_vigente, ConfiguracionCotizador.actual())
    return _cabeceras_privadas(Response(contenido, mimetype="application/pdf", headers={
        "Content-Disposition": f'inline; filename="COT-{cotizacion.numero}.pdf"',
    }))


@enlace_bp.route("/<codigo>/membrete.png")
def membrete(codigo):
    _por_codigo(codigo)
    datos = ConfiguracionCotizador.actual().encabezado
    if not datos:
        abort(404)
    return _cabeceras_privadas(Response(datos, mimetype="image/png"))
