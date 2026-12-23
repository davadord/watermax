"""
Issue #45: un usuario desactivado o con la contraseña cambiada no debe
conservar sesiones abiertas (ni la cookie «Recordarme»).
"""
from flask import g

from app import db
from app.models.user import load_user


def _get(cliente, url):
    # Las pruebas comparten un solo app context, así que Flask-Login dejaría
    # el usuario de la petición anterior en g. En producción cada petición
    # tiene su propio contexto; aquí se limpia a mano.
    g.pop("_login_user", None)
    return cliente.get(url)


def _entrar(app, usuario, recordar=False):
    cliente = app.test_client()
    datos = {"email": usuario.email, "password": "secreta123"}
    if recordar:
        datos["recordar"] = "1"
    cliente.post("/auth/login", data=datos)
    return cliente


def test_sesion_activa_funciona(app, factory):
    propietario = factory.usuario(rol="propietario")
    cliente = _entrar(app, propietario)

    assert _get(cliente, "/admin/usuarios").status_code == 200


def test_usuario_desactivado_pierde_la_sesion_abierta(app, factory):
    propietario = factory.usuario(rol="propietario")
    cliente = _entrar(app, propietario)

    propietario.activo = False
    db.session.commit()

    respuesta = _get(cliente, "/admin/usuarios")
    assert respuesta.status_code == 302
    assert "/auth/login" in respuesta.headers["Location"]


def test_usuario_desactivado_pierde_la_cookie_recordarme(app, factory):
    propietario = factory.usuario(rol="propietario")
    cliente = _entrar(app, propietario, recordar=True)
    # Simula cerrar el navegador: se pierde la sesión y queda solo la cookie.
    with cliente.session_transaction() as sesion:
        sesion.clear()

    assert _get(cliente, "/admin/usuarios").status_code == 200

    with cliente.session_transaction() as sesion:
        sesion.clear()
    propietario.activo = False
    db.session.commit()

    assert _get(cliente, "/admin/usuarios").status_code == 302


def test_cambio_de_contrasena_cierra_las_otras_sesiones(app, factory):
    propietario = factory.usuario(rol="propietario")
    otro_equipo = _entrar(app, propietario)

    propietario.set_password("nuevaClave99")
    db.session.commit()

    assert _get(otro_equipo, "/admin/usuarios").status_code == 302


def test_cambiar_mi_contrasena_mantiene_abierta_esta_sesion(app, factory):
    propietario = factory.usuario(rol="propietario")
    este_equipo = _entrar(app, propietario)
    otro_equipo = _entrar(app, propietario)

    este_equipo.post("/auth/perfil", data={
        "password_actual": "secreta123",
        "password_nueva": "nuevaClave99",
        "password_confirmar": "nuevaClave99",
    })

    assert _get(este_equipo, "/admin/usuarios").status_code == 200
    assert _get(otro_equipo, "/admin/usuarios").status_code == 302


def test_load_user_rechaza_el_formato_antiguo_y_sellos_falsos(app, factory):
    usuario = factory.usuario()

    assert load_user(usuario.get_id()) == usuario
    assert load_user(str(usuario.id)) is None
    assert load_user(f"{usuario.id}:0000000000000000") is None
    assert load_user("abc:123") is None


def test_usuario_inactivo_no_cuenta_como_activo(app, factory):
    assert factory.usuario(activo=False).is_active is False
    assert factory.usuario().is_active is True
