"""Issue #47: componentes con botones grandes (radios) en registrar y editar."""
from datetime import date

from app.utils.fechas import hoy_ecuador


def _entrar(app, factory):
    tecnico = factory.usuario(rol="propietario")
    cliente = app.test_client()
    cliente.post("/auth/login", data={"email": tecnico.email, "password": "secreta123"})
    return cliente


def test_registrar_muestra_un_boton_por_accion(app, factory):
    filtro = factory.componente("Filtro")
    equipo = factory.equipo(factory.tipo_equipo(componentes=[filtro]), fecha_instalacion=date(2026, 1, 1))

    html = _entrar(app, factory).get(f"/maintenance/nuevo/{equipo.id}").get_data(as_text=True)

    for valor in ("reemplazo", "limpieza", "revision"):
        assert f'name="accion_{filtro.id}" id="accion_{filtro.id}_{valor}"' in html
    assert f'id="accion_{filtro.id}_nada"' in html


def test_editar_deja_marcada_la_accion_guardada(app, factory):
    filtro = factory.componente("Filtro")
    equipo = factory.equipo(factory.tipo_equipo(componentes=[filtro]), fecha_instalacion=date(2026, 1, 1))
    mant = factory.mantenimiento(equipo, hoy_ecuador(), [(filtro, "limpieza")])

    html = _entrar(app, factory).get(f"/maintenance/{mant.id}/editar").get_data(as_text=True)

    marcado = html.split(f'id="accion_{filtro.id}_limpieza"')[1].split(">")[0]
    assert "checked" in marcado
