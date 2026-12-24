"""Issues #55 (validaciones de mantenimientos) y #58 (seguridad menor)."""
from datetime import date, timedelta

from app import db
from app.models.maintenance import Mantenimiento
from app.utils.fechas import hoy_ecuador


def _entrar(app, factory, rol="propietario"):
    usuario = factory.usuario(rol=rol)
    cliente = app.test_client()
    cliente.post("/auth/login", data={"email": usuario.email, "password": "secreta123"})
    return cliente, usuario


def _equipo(factory, activo=True):
    filtro = factory.componente("Filtro")
    equipo = factory.equipo(factory.tipo_equipo(componentes=[filtro]),
                            fecha_instalacion=date(2026, 1, 1), activo=activo)
    return equipo, filtro


def _contar(equipo):
    return db.session.query(Mantenimiento).filter_by(equipo_id=equipo.id).count()


def test_no_acepta_fecha_futura(app, factory):
    cliente, _ = _entrar(app, factory)
    equipo, filtro = _equipo(factory)
    manana = (hoy_ecuador() + timedelta(days=1)).isoformat()

    html = cliente.post(f"/maintenance/nuevo/{equipo.id}",
                        data={"fecha": manana, f"accion_{filtro.id}": "reemplazo"}).get_data(as_text=True)

    assert "posterior a hoy" in html
    assert _contar(equipo) == 0


def test_no_acepta_accion_desconocida(app, factory):
    cliente, _ = _entrar(app, factory)
    equipo, filtro = _equipo(factory)

    html = cliente.post(f"/maintenance/nuevo/{equipo.id}",
                        data={"fecha": hoy_ecuador().isoformat(), f"accion_{filtro.id}": "otra"}).get_data(as_text=True)

    assert "Acción no válida" in html
    assert _contar(equipo) == 0


def test_equipo_desactivado_no_admite_mantenimiento(app, factory):
    cliente, _ = _entrar(app, factory)
    equipo, filtro = _equipo(factory, activo=False)

    respuesta = cliente.post(f"/maintenance/nuevo/{equipo.id}",
                             data={"fecha": hoy_ecuador().isoformat(), f"accion_{filtro.id}": "reemplazo"})

    assert respuesta.status_code == 302
    assert _contar(equipo) == 0


def test_editar_rechaza_tecnico_desactivado(app, factory):
    cliente, _ = _entrar(app, factory)
    equipo, filtro = _equipo(factory)
    mant = factory.mantenimiento(equipo, hoy_ecuador(), [(filtro, "limpieza")])
    inactivo = factory.usuario(activo=False)
    tecnico_original = mant.tecnico_id

    html = cliente.post(f"/maintenance/{mant.id}/editar", data={
        "fecha": hoy_ecuador().isoformat(), "tecnico_id": inactivo.id,
        f"accion_{filtro.id}": "limpieza",
    }).get_data(as_text=True)

    assert "técnico elegido" in html
    db.session.refresh(mant)
    assert mant.tecnico_id == tecnico_original


def test_salir_solo_con_post(app, factory):
    cliente, _ = _entrar(app, factory)

    assert cliente.get("/auth/logout").status_code == 405
    assert cliente.post("/auth/logout").status_code == 302


def test_cabeceras_de_seguridad(app, factory):
    respuesta = app.test_client().get("/auth/login")

    assert respuesta.headers["X-Content-Type-Options"] == "nosniff"
    assert respuesta.headers["X-Frame-Options"] == "DENY"


def test_limite_general_de_subida(app):
    assert app.config["MAX_CONTENT_LENGTH"] == 20 * 1024 * 1024
