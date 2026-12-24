"""
Issue #50: un doble toque o reenvío del formulario no debe registrar el
mismo mantenimiento dos veces.
"""
from datetime import date

from app.utils.fechas import hoy_ecuador

from app import db
from app.models.maintenance import Mantenimiento


def _preparar(app, factory):
    tecnico = factory.usuario(rol="tecnico")
    filtro = factory.componente("Filtro")
    tipo = factory.tipo_equipo("Purificador", componentes=[filtro])
    equipo = factory.equipo(tipo, fecha_instalacion=date(2026, 1, 1))
    cliente = app.test_client()
    cliente.post("/auth/login", data={"email": tecnico.email, "password": "secreta123"})
    return cliente, equipo, filtro


def _contar(equipo):
    return db.session.query(Mantenimiento).filter_by(equipo_id=equipo.id).count()


def test_doble_envio_identico_guarda_un_solo_mantenimiento(app, factory):
    cliente, equipo, filtro = _preparar(app, factory)
    datos = {"fecha": hoy_ecuador().isoformat(), f"accion_{filtro.id}": "reemplazo"}

    primera = cliente.post(f"/maintenance/nuevo/{equipo.id}", data=datos)
    segunda = cliente.post(f"/maintenance/nuevo/{equipo.id}", data=datos, follow_redirects=True)

    assert primera.status_code == 302
    assert _contar(equipo) == 1
    assert "ya estaba guardado" in segunda.get_data(as_text=True)


def test_envio_con_otras_acciones_si_se_guarda(app, factory):
    cliente, equipo, filtro = _preparar(app, factory)
    hoy = hoy_ecuador().isoformat()

    cliente.post(f"/maintenance/nuevo/{equipo.id}", data={"fecha": hoy, f"accion_{filtro.id}": "reemplazo"})
    cliente.post(f"/maintenance/nuevo/{equipo.id}", data={"fecha": hoy, f"accion_{filtro.id}": "limpieza"})

    assert _contar(equipo) == 2
