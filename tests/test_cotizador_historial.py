"""
Pruebas del sprint 4: enlace público, historial, duplicar, editar y estados.
"""
from datetime import timedelta
from decimal import Decimal

import pytest

from app import db
from app.models.cotizacion import BorradorCotizacion, Cotizacion
from app.services import borrador_service as bs
from app.services import cotizacion_service as cs

D = Decimal


def _generar(usuario, cliente, lineas, **extra):
    borrador = bs.borrador_de(usuario.id)
    datos = bs.leer(borrador)
    datos["cliente_id"] = cliente.id
    for descripcion, cantidad, precio in lineas:
        bs.agregar_libre(datos, descripcion, precio)
        datos["lineas"][-1]["cantidad"] = str(cantidad)
    bs.cambiar_datos(datos, extra)
    bs.guardar(borrador, datos)
    return cs.generar(borrador, usuario.id)


@pytest.fixture
def web(app, factory):
    usuario = factory.usuario(rol="propietario", nombre="Carlos")
    client = app.test_client()
    client.post("/auth/login", data={"email": usuario.email, "password": "secreta123"})
    client.usuario = usuario
    return client


# ── Enlace público ─────────────────────────────────────────────────────────

def test_enlace_publico_sin_login_muestra_la_cotizacion(app, factory, web):
    cot = _generar(web.usuario, factory.cliente("Edhesa"), [("Filtro de 10\"", 6, "20"), ("Bombilla UV", 1, "60")],
                   terminos_pago="Pago al momento de la instalación.")
    anonimo = app.test_client()
    r = anonimo.get(f"/c/{cot.codigo_enlace}")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "EDHESA" in html.upper() and "$207.00" in html and "DOSCIENTOS SIETE" in html
    assert "Pago al momento de la instalación." in html
    assert "noindex" in r.headers["X-Robots-Tag"]
    assert "Actualizada" not in html
    pdf = anonimo.get(f"/c/{cot.codigo_enlace}/pdf")
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")


def test_enlace_inexistente_da_404(app):
    assert app.test_client().get("/c/no-existe-este-codigo").status_code == 404


def test_enlace_vencido_no_muestra_precios(app, factory, web):
    cot = _generar(web.usuario, factory.cliente(), [("Purificador", 1, "300")], vigencia_dias="15")
    cot.version_vigente.fecha = bs.hoy_ecuador() - timedelta(days=16)
    db.session.commit()
    anonimo = app.test_client()
    html = anonimo.get(f"/c/{cot.codigo_enlace}").get_data(as_text=True)
    assert "venció" in html and "$345.00" not in html
    assert anonimo.get(f"/c/{cot.codigo_enlace}/pdf").status_code == 410


def test_ultimo_dia_de_vigencia_sigue_valida(app, factory, web):
    cot = _generar(web.usuario, factory.cliente(), [("Purificador", 1, "300")], vigencia_dias="15")
    cot.version_vigente.fecha = bs.hoy_ecuador() - timedelta(days=15)
    db.session.commit()
    assert "$345.00" in app.test_client().get(f"/c/{cot.codigo_enlace}").get_data(as_text=True)


def test_la_pantalla_de_lista_trae_el_enlace(app, factory, web):
    cot = _generar(web.usuario, factory.cliente(), [("A", 1, "10")])
    html = web.get(f"/cotizador/{cot.id}").get_data(as_text=True)
    assert f"/c/{cot.codigo_enlace}" in html


# ── Editar: versión nueva con el mismo número ─────────────────────────────

def test_editar_crea_version_nueva_y_el_enlace_dice_actualizada(app, factory, web):
    cot = _generar(web.usuario, factory.cliente("Covipen"), [("Purificador W14", 1, "300")])
    numero = cot.numero

    pantalla = web.get(f"/cotizador/{cot.id}/editar").get_data(as_text=True)
    assert f"Editando la {numero}" in pantalla and "Guardar versión 2" in pantalla
    web.post("/cotizador/borrador/lineas", data={"descripcion": "Bebedero", "precio": "580"})
    r = web.post("/cotizador/generar", headers={"HX-Request": "true"})
    assert r.headers["HX-Redirect"].endswith(f"/cotizador/{cot.id}")

    db.session.expire_all()
    cot = db.session.get(Cotizacion, cot.id)
    assert cot.numero == numero
    assert [v.numero_version for v in cot.versiones] == [1, 2]
    assert cot.version_vigente.numero_version == 2
    assert cot.version_vigente.total == D("1012.00")
    assert cot.versiones[0].total == D("345.00")  # la versión 1 no cambia
    assert db.session.query(Cotizacion).count() == 1
    assert "Actualizada el" in app.test_client().get(f"/c/{cot.codigo_enlace}").get_data(as_text=True)
    # El borrador de edición se borró.
    assert db.session.query(BorradorCotizacion).filter_by(cotizacion_id=cot.id).count() == 0


def test_cancelar_edicion_deja_la_cotizacion_igual(app, factory, web):
    cot = _generar(web.usuario, factory.cliente(), [("A", 1, "10")])
    web.get(f"/cotizador/{cot.id}/editar")
    web.post("/cotizador/borrador/lineas", data={"descripcion": "B", "precio": "99"})
    r = web.post("/cotizador/borrador/descartar", headers={"HX-Request": "true"})
    assert r.headers["HX-Redirect"].endswith(f"/cotizador/{cot.id}")
    db.session.expire_all()
    assert len(db.session.get(Cotizacion, cot.id).versiones) == 1
    # Y la pantalla nueva vuelve a su propio borrador.
    assert "Nueva cotización" in web.get("/cotizador/").get_data(as_text=True)


def test_editar_no_toca_el_borrador_de_la_nueva(app, factory, web):
    cot = _generar(web.usuario, factory.cliente(), [("A", 1, "10")])
    web.get("/cotizador/")
    web.post("/cotizador/borrador/lineas", data={"descripcion": "A medio armar", "precio": "5"})
    web.get(f"/cotizador/{cot.id}/editar")
    web.post("/cotizador/borrador/lineas", data={"descripcion": "Solo en la edición", "precio": "1"})
    html = web.get("/cotizador/").get_data(as_text=True)
    assert "A medio armar" in html and "Solo en la edición" not in html


# ── Duplicar ───────────────────────────────────────────────────────────────

def test_duplicar_carga_la_copia_y_genera_numero_nuevo(app, factory, web):
    cot = _generar(web.usuario, factory.cliente("Vipresa"), [("Surtidores", 3, "180")],
                   att="Sr. Álvaro Vega")
    r = web.post(f"/cotizador/{cot.id}/duplicar")
    assert r.status_code == 302
    html = web.get(r.headers["Location"]).get_data(as_text=True)
    assert "Vipresa" in html and "Surtidores" in html and "Sr. Álvaro Vega" in html
    web.post("/cotizador/generar")
    numeros = sorted(c.numero for c in db.session.query(Cotizacion).all())
    assert len(numeros) == 2 and numeros[0] != numeros[1]


# ── Estados e historial ────────────────────────────────────────────────────

def test_cambiar_estado(app, factory, web):
    cot = _generar(web.usuario, factory.cliente(), [("A", 1, "10")])
    r = web.post(f"/cotizador/{cot.id}/estado", data={"estado": "aceptada"}, headers={"HX-Request": "true"})
    assert r.status_code == 200 and 'aria-pressed="true"' in r.get_data(as_text=True)
    db.session.refresh(cot)
    assert cot.estado == "aceptada"
    assert web.post(f"/cotizador/{cot.id}/estado", data={"estado": "inventado"}).status_code == 400


def test_historial_busca_por_cliente_estado_y_fecha(app, factory, web):
    a = _generar(web.usuario, factory.cliente("Frigolandia"), [("A", 1, "360")])
    b = _generar(web.usuario, factory.cliente("Portrans S.A."), [("B", 1, "3060")])
    cs.cambiar_estado(b, "pagada")
    hoy = bs.hoy_ecuador()

    html = web.get("/cotizador/historial").get_data(as_text=True)
    assert "Frigolandia" in html and "Portrans" in html
    html = web.get("/cotizador/historial?q=frigo").get_data(as_text=True)
    assert "Frigolandia" in html and "Portrans" not in html
    html = web.get(f"/cotizador/historial?q={b.numero}").get_data(as_text=True)
    assert "Portrans" in html and "Frigolandia" not in html
    html = web.get("/cotizador/historial?estado=pagada").get_data(as_text=True)
    assert "Portrans" in html and "Frigolandia" not in html
    manana = (hoy + timedelta(days=1)).isoformat()
    html = web.get(f"/cotizador/historial?desde={manana}").get_data(as_text=True)
    assert "Ninguna cotización coincide" in html
    assert a.numero in web.get(f"/cotizador/historial?desde={hoy.isoformat()}&hasta={hoy.isoformat()}").get_data(as_text=True)


def test_tecnico_no_ve_historial(app, factory):
    tecnico = factory.usuario(rol="tecnico")
    client = app.test_client()
    client.post("/auth/login", data={"email": tecnico.email, "password": "secreta123"})
    assert client.get("/cotizador/historial").status_code in (302, 403)
