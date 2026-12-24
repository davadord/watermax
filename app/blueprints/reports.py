from flask import Blueprint, render_template, request, Response, abort, current_app
from flask_login import login_required
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from datetime import date, timedelta
from app.utils.fechas import hoy_ecuador
from app import db
from app.models.client import Zona, Cliente
from app.models.equipment import EquipoInstalado
from app.services.prediction_service import (
    calcular_vencimientos, get_equipos_criticos, get_resumen_global,
    URGENCIA_VENCIDO, URGENCIA_PROXIMO,
)
from app.services.pdf_cliente import build_reporte_cliente_pdf
from app.services.report_service import (
    get_reporte_zona, get_reporte_cliente, build_reporte_zona_pdf,
    get_reporte_componentes_cambiados, ESTADOS_POR_FILTRO,
)
from app.utils.decorators import role_required

reports_bp = Blueprint("reports", __name__)


def _fecha_arg(nombre, por_defecto=None):
    """Fecha AAAA-MM-DD de la URL; si falta o no es válida, `por_defecto`."""
    try:
        return date.fromisoformat(request.args.get(nombre) or "")
    except ValueError:
        return por_defecto


def _equipos_de_zona(zona_id, fecha_ref, estado):
    """Equipos de la zona, los más urgentes primero, y su conteo.

    `estado` filtra las filas; el conteo es siempre de la zona completa.
    """
    equipos = db.session.execute(
        select(EquipoInstalado).where(
            EquipoInstalado.zona_id == zona_id, EquipoInstalado.activo == True
        )
    ).scalars().all()
    urgencias = ESTADOS_POR_FILTRO.get(estado)
    filas = []
    con_vencidos = con_proximos = 0
    for equipo in equipos:
        vencimientos = calcular_vencimientos(equipo, fecha_ref=fecha_ref)
        n_vencidos = sum(v["urgencia"] == URGENCIA_VENCIDO for v in vencimientos)
        n_proximos = sum(v["urgencia"] == URGENCIA_PROXIMO for v in vencimientos)
        if n_vencidos:
            con_vencidos += 1
        elif n_proximos:
            con_proximos += 1

        if urgencias is not None:
            vencimientos = [v for v in vencimientos if v["urgencia"] in urgencias]
            if not vencimientos:
                continue
        filas.append(((-n_vencidos, -n_proximos), {"equipo": equipo, "vencimientos": vencimientos}))

    filas.sort(key=lambda fila: fila[0])
    resumen = {
        "vencidos": con_vencidos,
        "proximos": con_proximos,
        "total": con_vencidos + con_proximos,
    }
    return [fila for _, fila in filas], resumen


def _equipos_urgentes(resumen):
    """Equipos más urgentes del resumen en caché, con su cliente y zona al día."""
    filas = resumen.get("urgentes", [])
    if not filas:
        return []
    equipos = db.session.execute(
        select(EquipoInstalado)
        .where(
            EquipoInstalado.id.in_([f["equipo_id"] for f in filas]),
            EquipoInstalado.activo == True,
        )
        .options(
            joinedload(EquipoInstalado.cliente),
            joinedload(EquipoInstalado.zona),
            joinedload(EquipoInstalado.tipo_equipo),
        )
    ).scalars().all()
    por_id = {e.id: e for e in equipos}
    return [{**f, "equipo": por_id[f["equipo_id"]]} for f in filas if f["equipo_id"] in por_id]


@reports_bp.route("/dashboard")
@login_required
def dashboard():
    zona_id = request.args.get("zona_id", type=int)
    estado = request.args.get("estado", "")
    fecha_ref = _fecha_arg("fecha", hoy_ecuador())
    zonas = db.session.execute(select(Zona).order_by(Zona.nombre)).scalars().all()

    mantenimientos_hoy, resumen_zona = [], None
    if zona_id:
        mantenimientos_hoy, resumen_zona = _equipos_de_zona(zona_id, fecha_ref, estado)

    resumen_global = get_resumen_global()
    urgentes = [] if zona_id else _equipos_urgentes(resumen_global)

    return render_template(
        "reports/dashboard.html",
        zonas=zonas,
        zona_id=zona_id,
        estado=estado,
        fecha=fecha_ref.isoformat(),
        mantenimientos_hoy=mantenimientos_hoy,
        resumen_global=resumen_global,
        resumen_zona=resumen_zona,
        urgentes=urgentes,
        today=hoy_ecuador().isoformat(),
    )


@reports_bp.route("/criticos")
@login_required
def criticos():
    zona_id = request.args.get("zona_id", type=int)
    urgencia = request.args.get("urgencia")
    cliente_id = request.args.get("cliente_id", type=int)
    zonas = db.session.execute(select(Zona).order_by(Zona.nombre)).scalars().all()
    clientes = db.session.execute(
        select(Cliente).where(Cliente.activo == True).order_by(Cliente.nombre)
    ).scalars().all()
    equipos_criticos = get_equipos_criticos(zona_id=zona_id, urgencia=urgencia, cliente_id=cliente_id)

    return render_template(
        "reports/criticos.html",
        equipos_criticos=equipos_criticos,
        zonas=zonas,
        zona_id=zona_id,
        urgencia=urgencia,
        clientes=clientes,
        cliente_id=cliente_id,
    )


@reports_bp.route("/componentes-cambiados")
@login_required
@role_required("propietario", "administrativo")
def componentes_cambiados():
    hasta = _fecha_arg("hasta", hoy_ecuador())
    desde = _fecha_arg("desde", hasta - timedelta(days=90))

    zona_id = request.args.get("zona_id", type=int)
    cliente_id = request.args.get("cliente_id", type=int)

    zonas = db.session.execute(select(Zona).order_by(Zona.nombre)).scalars().all()
    clientes = db.session.execute(
        select(Cliente).where(Cliente.activo == True).order_by(Cliente.nombre)
    ).scalars().all()

    datos = get_reporte_componentes_cambiados(
        desde, hasta, zona_id=zona_id, cliente_id=cliente_id
    )

    return render_template(
        "reports/componentes_cambiados.html",
        **datos,
        zonas=zonas,
        clientes=clientes,
    )


@reports_bp.route("/zona/<int:zona_id>/pdf")
@login_required
def pdf_zona(zona_id):
    fecha = _fecha_arg("fecha")
    estado = request.args.get("estado") or None
    datos = get_reporte_zona(zona_id, fecha=fecha, estado=estado)
    if not datos["zona"]:
        abort(404)
    try:
        pdf = build_reporte_zona_pdf(datos)
    except Exception:
        current_app.logger.exception("Falló el PDF de la zona %s", zona_id)
        abort(503)
    slug = datos["zona"].nombre.lower().replace(" ", "-")
    fecha_nombre = datos["fecha_ref"].strftime("%Y-%m-%d")
    return Response(
        pdf,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=reporte-zona-{slug}-{fecha_nombre}.pdf",
            "Cache-Control": "no-store",
        },
    )


@reports_bp.route("/cliente/<int:cliente_id>")
@login_required
def configurar_reporte_cliente(cliente_id):
    cliente = db.session.get(Cliente, cliente_id)
    if not cliente:
        abort(404)
    equipos = db.session.execute(
        select(EquipoInstalado)
        .where(EquipoInstalado.cliente_id == cliente_id, EquipoInstalado.activo == True)
        .order_by(EquipoInstalado.id)
    ).scalars().all()
    return render_template(
        "reports/configurar_cliente.html",
        cliente=cliente, equipos=equipos, hoy=hoy_ecuador().isoformat(),
    )


@reports_bp.route("/cliente/<int:cliente_id>/pdf")
@login_required
def pdf_cliente(cliente_id):
    equipo_id = request.args.get("equipo_id", type=int)
    desde, hasta = _fecha_arg("desde"), _fecha_arg("hasta")

    datos = get_reporte_cliente(cliente_id, equipo_id=equipo_id, desde=desde, hasta=hasta)
    if not datos["cliente"]:
        abort(404)
    try:
        pdf = build_reporte_cliente_pdf(datos)
    except Exception:
        current_app.logger.exception("Falló el PDF del cliente %s", cliente_id)
        abort(503)
    slug = datos["cliente"].nombre.lower().replace(" ", "-")
    return Response(
        pdf,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=reporte-cliente-{slug}.pdf",
            "Cache-Control": "no-store",
        },
    )
