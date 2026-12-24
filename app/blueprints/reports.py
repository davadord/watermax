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
    fecha_str = request.args.get("fecha")
    try:
        fecha_ref = date.fromisoformat(fecha_str) if fecha_str else hoy_ecuador()
    except ValueError:
        fecha_ref = hoy_ecuador()
    zonas = db.session.execute(select(Zona).order_by(Zona.nombre)).scalars().all()

    mantenimientos_hoy = []
    resumen_zona = None
    if zona_id:
        equipos = db.session.execute(
            select(EquipoInstalado).where(
                EquipoInstalado.zona_id == zona_id, EquipoInstalado.activo == True
            )
        ).scalars().all()
        urgencias_filtro = ESTADOS_POR_FILTRO.get(estado)
        equipos_vencidos = equipos_proximos = 0
        for equipo in equipos:
            vencimientos_equipo = calcular_vencimientos(equipo, fecha_ref=fecha_ref)
            n_vencidos = sum(1 for v in vencimientos_equipo if v["urgencia"] == URGENCIA_VENCIDO)
            n_proximos = sum(1 for v in vencimientos_equipo if v["urgencia"] == URGENCIA_PROXIMO)
            if n_vencidos:
                equipos_vencidos += 1
            elif n_proximos:
                equipos_proximos += 1

            vencimientos = vencimientos_equipo
            if urgencias_filtro is not None:
                vencimientos = [v for v in vencimientos if v["urgencia"] in urgencias_filtro]
                if not vencimientos:
                    continue
            mantenimientos_hoy.append({
                "equipo": equipo,
                "vencimientos": vencimientos,
                "_sort": (-n_vencidos, -n_proximos),
            })
        mantenimientos_hoy.sort(key=lambda x: x["_sort"])
        resumen_zona = {
            "vencidos": equipos_vencidos,
            "proximos": equipos_proximos,
            "total": equipos_vencidos + equipos_proximos,
        }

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
    hasta_str = request.args.get("hasta")
    desde_str = request.args.get("desde")
    try:
        hasta = date.fromisoformat(hasta_str) if hasta_str else hoy_ecuador()
    except ValueError:
        hasta = hoy_ecuador()
    try:
        desde = date.fromisoformat(desde_str) if desde_str else hasta - timedelta(days=90)
    except ValueError:
        desde = hasta - timedelta(days=90)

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
    from datetime import date as date_type
    fecha_str = request.args.get("fecha")
    try:
        fecha = date_type.fromisoformat(fecha_str) if fecha_str else None
    except ValueError:
        fecha = None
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
    desde_str = request.args.get("desde")
    hasta_str = request.args.get("hasta")
    try:
        desde = date.fromisoformat(desde_str) if desde_str else None
    except ValueError:
        desde = None
    try:
        hasta = date.fromisoformat(hasta_str) if hasta_str else None
    except ValueError:
        hasta = None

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
