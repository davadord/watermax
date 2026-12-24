"""Issue #53: contacto desde Críticos, inicio útil y confirmación al crear cliente."""
from datetime import timedelta

import pytest

from app import db
from app.services.prediction_service import invalidar_cache_resumen_global
from app.utils.fechas import hoy_ecuador
from app.utils.telefonos import telefono_internacional, telefono_whatsapp


@pytest.mark.parametrize("texto, tel, wa", [
    ("0991234567", "593991234567", "593991234567"),
    ("099 123-4567", "593991234567", "593991234567"),
    ("+593 99 123 4567", "593991234567", "593991234567"),
    ("+593 (0)99 123 4567", "593991234567", "593991234567"),
    ("0991234567 / 042103880", "593991234567", "593991234567"),
    ("042103880", "59342103880", None),
    ("+1 305 555 0100", "13055550100", "13055550100"),
    ("12345", None, None),
    ("", None, None),
    (None, None, None),
])
def test_formato_de_telefono(texto, tel, wa):
    assert telefono_internacional(texto) == tel
    assert telefono_whatsapp(texto) == wa


@pytest.fixture
def web(app, factory):
    invalidar_cache_resumen_global()
    usuario = factory.usuario(rol="propietario")
    cliente = app.test_client()
    cliente.post("/auth/login", data={"email": usuario.email, "password": "secreta123"})
    yield cliente
    invalidar_cache_resumen_global()


def _equipo_vencido(factory, nombre, telefono):
    filtro = factory.componente("Filtro", intervalo_nominal_meses=6)
    dueño = factory.cliente(nombre)
    dueño.telefono = telefono
    db.session.commit()
    return factory.equipo(factory.tipo_equipo(componentes=[filtro]), cliente=dueño,
                          fecha_instalacion=hoy_ecuador() - timedelta(days=400))


@pytest.mark.parametrize("ruta", ["/reports/criticos", "/reports/dashboard"])
def test_llamar_y_whatsapp(web, factory, ruta):
    equipo = _equipo_vencido(factory, "Cevichería", "0991234567")
    invalidar_cache_resumen_global()

    html = web.get(ruta).get_data(as_text=True)

    assert 'href="tel:+593991234567"' in html
    assert "https://wa.me/593991234567?text=Hola" in html
    assert f"/maintenance/nuevo/{equipo.id}" in html


def test_sin_telefono_no_hay_botones(web, factory):
    _equipo_vencido(factory, "Sin teléfono", None)

    html = web.get("/reports/criticos").get_data(as_text=True)

    assert "Sin teléfono" in html
    assert "tel:" not in html and "wa.me" not in html


def test_inicio_sin_pendientes(web):
    assert "Todo al día" in web.get("/reports/dashboard").get_data(as_text=True)


def test_crear_cliente_pide_confirmacion(web):
    html = web.get("/cotizador/clientes/buscar?q=gua").get_data(as_text=True)

    assert 'hx-confirm="¿Crear un cliente nuevo llamado «gua»?"' in html
