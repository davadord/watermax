"""Issue #52: ajustes de seguridad del login, cookies y contraseñas."""
import pytest

from app.blueprints.admin import _validar_usuario
from app.blueprints.auth import MENSAJE_LOGIN_FALLIDO


def _mensaje(app, email, password="incorrecta"):
    respuesta = app.test_client().post(
        "/auth/login", data={"email": email, "password": password}, follow_redirects=True
    )
    return respuesta.get_data(as_text=True)


def test_login_da_el_mismo_mensaje_exista_o_no_el_correo(app, factory):
    usuario = factory.usuario()

    con_cuenta = _mensaje(app, usuario.email)
    sin_cuenta = _mensaje(app, "nadie@test.com")

    assert MENSAJE_LOGIN_FALLIDO in con_cuenta
    assert MENSAJE_LOGIN_FALLIDO in sin_cuenta
    assert "Intento" not in con_cuenta


def test_login_bloqueado_no_se_distingue(app, factory):
    usuario = factory.usuario()
    for _ in range(5):
        _mensaje(app, usuario.email)

    html = _mensaje(app, usuario.email, password="secreta123")

    assert MENSAJE_LOGIN_FALLIDO in html
    assert "Demasiados intentos" not in html


@pytest.mark.parametrize("es_creacion", [True, False])
def test_clave_corta_se_rechaza_al_crear_o_editar_usuario(app, es_creacion):
    form = {"nombre": "Ana", "email": "ana@test.com", "rol": "tecnico",
            "password": "1234567", "confirmar": "1234567"}

    error = _validar_usuario(form, exclude_id=None, es_creacion=es_creacion)

    assert error and "8 caracteres" in error


def test_cookie_de_sesion_solo_https_en_produccion(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "x")
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    import importlib
    import config
    importlib.reload(config)

    assert config.ProductionConfig.SESSION_COOKIE_SECURE is True
    assert config.ProductionConfig.SESSION_COOKIE_SAMESITE == "Lax"
