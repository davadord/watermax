"""Issue #51: administración de clientes, zonas, tipos, componentes y equipos."""
from datetime import date, timedelta

import pytest

from app import db
from app.models.client import Cliente, Zona
from app.models.equipment import Componente, EquipoInstalado, TipoEquipo
from app.models.user import Usuario
from app.utils.fechas import hoy_ecuador


@pytest.fixture
def web(app, factory):
    usuario = factory.usuario(rol="propietario")
    cliente = app.test_client()
    cliente.post("/auth/login", data={"email": usuario.email, "password": "secreta123"})
    cliente.usuario = usuario
    return cliente


def _enviar(web, ruta, **datos):
    respuesta = web.post(ruta, data=datos, follow_redirects=True)
    assert respuesta.status_code == 200
    return respuesta.get_data(as_text=True)


def _uno(modelo, **filtro):
    return db.session.query(modelo).filter_by(**filtro).one_or_none()


@pytest.mark.parametrize("ruta", [
    "/admin/clientes", "/admin/clientes/nuevo", "/admin/zonas", "/admin/zonas/nueva",
    "/admin/tipos-equipo", "/admin/tipos-equipo/nuevo", "/admin/componentes",
    "/admin/componentes/nuevo", "/admin/equipos", "/admin/equipos/nuevo",
    "/admin/usuarios", "/admin/usuarios/nuevo",
])
def test_pantallas_solo_para_administracion(app, web, factory, ruta):
    assert web.get(ruta).status_code == 200

    from flask import g
    g.pop("_login_user", None)
    tecnico = factory.usuario(rol="tecnico")
    otro = app.test_client()
    otro.post("/auth/login", data={"email": tecnico.email, "password": "secreta123"})
    assert otro.get(ruta).status_code in (302, 403)


# ── Clientes ───────────────────────────────────────────────────────────────

def test_cliente_crear_editar_desactivar_y_reactivar(web):
    _enviar(web, "/admin/clientes/nuevo", nombre="Hotel Sol", tipo_identificador="Cédula",
            identificador="0940477250", telefono="0991234567")
    hotel = _uno(Cliente, identificador="0940477250")
    assert hotel.nombre == "Hotel Sol"

    _enviar(web, f"/admin/clientes/{hotel.id}/editar", nombre="Hotel Luna",
            tipo_identificador="Cédula", identificador="0940477250")
    assert hotel.nombre == "Hotel Luna"

    _enviar(web, f"/admin/clientes/{hotel.id}/eliminar")
    assert hotel.activo is False
    _enviar(web, f"/admin/clientes/{hotel.id}/reactivar")
    assert hotel.activo is True


@pytest.mark.parametrize("tipo, numero, mensaje", [
    ("Cédula", "123", "10 dígitos"),
    ("RUC", "0940477250", "13 dígitos"),
    ("", "", "obligatorios"),
])
def test_cliente_con_identificacion_invalida(web, tipo, numero, mensaje):
    html = _enviar(web, "/admin/clientes/nuevo", nombre="X", tipo_identificador=tipo, identificador=numero)

    assert mensaje in html
    assert db.session.query(Cliente).count() == 0


def test_cliente_con_identificacion_repetida(web, factory):
    existente = factory.cliente()

    html = _enviar(web, "/admin/clientes/nuevo", nombre="Otro", tipo_identificador="Otro",
                   identificador=existente.identificador)

    assert "Ya existe un cliente" in html


def test_cliente_con_equipos_activos_no_se_elimina(web, factory):
    equipo = factory.equipo(factory.tipo_equipo(), fecha_instalacion=date(2026, 1, 1))

    html = _enviar(web, f"/admin/clientes/{equipo.cliente_id}/eliminar")

    assert "tiene equipos instalados activos" in html
    assert equipo.cliente.activo


def test_buscar_clientes(web, factory):
    factory.cliente("Panadería Su Pan")
    factory.cliente("Farmacia")

    assert [c["nombre"] for c in web.get("/admin/clientes/buscar?q=pan").json] == ["Panadería Su Pan"]
    assert web.get("/admin/clientes/buscar?q=").json == []


# ── Zonas, componentes y tipos ─────────────────────────────────────────────

def test_zona_crear_editar_y_eliminar(web):
    assert "obligatorio" in _enviar(web, "/admin/zonas/nueva", nombre=" ")
    _enviar(web, "/admin/zonas/nueva", nombre="Norte")
    zona = _uno(Zona, nombre="Norte")
    _enviar(web, f"/admin/zonas/{zona.id}/editar", nombre="Sur")
    assert zona.nombre == "Sur"
    _enviar(web, f"/admin/zonas/{zona.id}/eliminar")
    assert db.session.query(Zona).count() == 0


@pytest.mark.parametrize("activo", [True, False])
def test_zona_con_equipos_no_se_elimina(web, factory, activo):
    equipo = factory.equipo(factory.tipo_equipo(), fecha_instalacion=date(2026, 1, 1), activo=activo)

    html = _enviar(web, f"/admin/zonas/{equipo.zona_id}/eliminar")

    assert "No se puede eliminar" in html
    assert db.session.query(Zona).count() == 1


def test_componente_crear_editar_y_eliminar(web):
    _enviar(web, "/admin/componentes/nuevo", nombre="Filtro", intervalo_nominal="6")
    filtro = _uno(Componente, nombre="Filtro")
    _enviar(web, f"/admin/componentes/{filtro.id}/editar", nombre="Filtro T33", intervalo_nominal="8")
    assert (filtro.nombre, filtro.intervalo_nominal) == ("Filtro T33", 8)
    _enviar(web, f"/admin/componentes/{filtro.id}/eliminar")
    assert db.session.query(Componente).count() == 0


@pytest.mark.parametrize("intervalo", ["", "abc", "0", "-3"])
def test_componente_con_intervalo_invalido(web, factory, intervalo):
    filtro = factory.componente("Filtro", intervalo_nominal_meses=6)

    assert "intervalo" in _enviar(web, "/admin/componentes/nuevo", nombre="Otro", intervalo_nominal=intervalo)
    _enviar(web, f"/admin/componentes/{filtro.id}/editar", nombre="Filtro", intervalo_nominal=intervalo)

    assert db.session.query(Componente).count() == 1
    assert filtro.intervalo_nominal == 6


def test_tipo_de_equipo_guarda_sus_componentes(web, factory):
    filtro, lampara = factory.componente("Filtro"), factory.componente("Lámpara")

    _enviar(web, "/admin/tipos-equipo/nuevo", nombre="W13", componente_ids=[filtro.id, lampara.id])
    tipo = _uno(TipoEquipo, nombre="W13")
    assert {tc.componente_id for tc in tipo.componentes} == {filtro.id, lampara.id}

    _enviar(web, f"/admin/tipos-equipo/{tipo.id}/editar", nombre="W14", componente_ids=[filtro.id])
    db.session.expire_all()
    assert tipo.nombre == "W14"
    assert [tc.componente_id for tc in tipo.componentes] == [filtro.id]


def test_tipo_y_componente_en_uso_no_se_eliminan(web, factory):
    filtro = factory.componente("Filtro")
    equipo = factory.equipo(factory.tipo_equipo(componentes=[filtro]), fecha_instalacion=date(2026, 1, 1))

    assert "No se puede eliminar" in _enviar(web, f"/admin/tipos-equipo/{equipo.tipo_equipo_id}/eliminar")
    assert "No se puede eliminar" in _enviar(web, f"/admin/componentes/{filtro.id}/eliminar")


# ── Equipos ────────────────────────────────────────────────────────────────

def _datos_equipo(factory, fecha):
    return {"cliente_id": factory.cliente().id, "tipo_equipo_id": factory.tipo_equipo().id,
            "zona_id": factory.zona().id, "numero_serie": "WM-1", "fecha_instalacion": fecha}


def test_equipo_crear_y_editar(web, factory):
    datos = _datos_equipo(factory, "2026-01-10")
    _enviar(web, "/admin/equipos/nuevo", **datos)
    equipo = _uno(EquipoInstalado, numero_serie="WM-1")

    _enviar(web, f"/admin/equipos/{equipo.id}/editar", **{**datos, "numero_serie": "WM-2"})

    assert equipo.numero_serie == "WM-2"
    assert equipo.fecha_instalacion == date(2026, 1, 10)


@pytest.mark.parametrize("fecha, mensaje", [
    ("", "obligatorios"),
    ("no-es-fecha", "Fecha"),
    ((hoy_ecuador() + timedelta(days=5)).isoformat(), "no puede ser futura"),
])
def test_equipo_con_fecha_invalida(web, factory, fecha, mensaje):
    html = _enviar(web, "/admin/equipos/nuevo", **_datos_equipo(factory, fecha))

    assert mensaje in html
    assert db.session.query(EquipoInstalado).count() == 0


def test_equipo_con_historial_se_desactiva_y_se_reactiva(web, factory):
    filtro = factory.componente("Filtro")
    equipo = factory.equipo(factory.tipo_equipo(componentes=[filtro]), fecha_instalacion=date(2026, 1, 1))
    factory.mantenimiento(equipo, date(2026, 6, 1), [(filtro, "reemplazo")])

    _enviar(web, f"/admin/equipos/{equipo.id}/eliminar")
    assert equipo.activo is False
    _enviar(web, f"/admin/equipos/{equipo.id}/reactivar")
    assert equipo.activo is True
    assert equipo.fecha_reactivacion == hoy_ecuador()


def test_equipo_sin_historial_se_elimina(web, factory):
    equipo = factory.equipo(factory.tipo_equipo(), fecha_instalacion=date(2026, 1, 1))

    _enviar(web, f"/admin/equipos/{equipo.id}/eliminar")

    assert db.session.query(EquipoInstalado).count() == 0


# ── Usuarios ───────────────────────────────────────────────────────────────

def test_usuario_crear_editar_y_desactivar(web):
    _enviar(web, "/admin/usuarios/nuevo", nombre="Ana", email="ana@test.com", rol="tecnico",
            password="clave1234", confirmar="clave1234")
    ana = _uno(Usuario, email="ana@test.com")
    _enviar(web, f"/admin/usuarios/{ana.id}/editar", nombre="Ana María", email="ana@test.com", rol="administrativo")
    assert (ana.nombre, ana.rol) == ("Ana María", "administrativo")
    assert ana.check_password("clave1234")

    _enviar(web, f"/admin/usuarios/{ana.id}/eliminar")
    assert ana.activo is False


def test_no_puedo_desactivar_mi_propia_cuenta(web):
    html = _enviar(web, f"/admin/usuarios/{web.usuario.id}/eliminar")

    assert "tu propia cuenta" in html
    assert web.usuario.activo
