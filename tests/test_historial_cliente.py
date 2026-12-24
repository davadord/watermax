"""
Issue #44: el historial del cliente marcaba como vencidos equipos con un
reemplazo reciente, porque tomaba la fecha más antigua de todo el historial.
Ahora usa el mismo cálculo que «Críticos».
"""
from datetime import date, timedelta

from app import db
from app.utils.fechas import hoy_ecuador
from app.models.maintenance import DetalleMantenimiento


def _entrar(app, factory):
    usuario = factory.usuario(rol="propietario")
    cliente = app.test_client()
    cliente.post("/auth/login", data={"email": usuario.email, "password": "secreta123"})
    return cliente


def _fijar_proximo(mant, fecha):
    for d in db.session.query(DetalleMantenimiento).filter_by(mantenimiento_id=mant.id):
        d.proximo_mantenimiento = fecha
    db.session.commit()


def test_equipo_con_reemplazo_reciente_no_sale_vencido(app, factory):
    hoy = hoy_ecuador()
    filtro = factory.componente("Filtro", intervalo_nominal_meses=6)
    tipo = factory.tipo_equipo("Purificador", componentes=[filtro])
    equipo = factory.equipo(tipo, fecha_instalacion=hoy - timedelta(days=400))
    viejo = factory.mantenimiento(equipo, hoy - timedelta(days=365), [(filtro, "reemplazo")])
    _fijar_proximo(viejo, hoy - timedelta(days=185))
    reciente = factory.mantenimiento(equipo, hoy - timedelta(days=10), [(filtro, "reemplazo")])
    _fijar_proximo(reciente, hoy + timedelta(days=170))

    html = _entrar(app, factory).get(f"/maintenance/cliente/{equipo.cliente_id}").get_data(as_text=True)

    assert "Vencido" not in html
    assert "Próximo" in html


def test_reemplazo_anulado_no_cuenta(app, factory):
    hoy = hoy_ecuador()
    filtro = factory.componente("Filtro", intervalo_nominal_meses=6)
    tipo = factory.tipo_equipo("Purificador", componentes=[filtro])
    equipo = factory.equipo(tipo, fecha_instalacion=hoy - timedelta(days=400))
    factory.mantenimiento(equipo, hoy - timedelta(days=5), [(filtro, "reemplazo")],
                          motivo_anulacion="Registro por error")

    html = _entrar(app, factory).get(f"/maintenance/cliente/{equipo.cliente_id}").get_data(as_text=True)

    # Sin reemplazos válidos, el filtro instalado hace 400 días sí está vencido.
    assert "Vencido" in html
