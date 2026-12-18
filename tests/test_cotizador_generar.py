"""
Pruebas del sprint 3: número DDMMAA-n, SON, versión guardada, PDF y configuración.
"""
import io
from datetime import date
from decimal import Decimal

import pytest
from PIL import Image

from app import db
from app.models.cotizacion import (
    ConfiguracionCotizador, Cotizacion, FotoProducto, Producto, VersionCotizacion,
)
from app.services import borrador_service as bs
from app.services import cotizacion_service as cs
from app.services.calculo_cotizacion import texto_son
from app.services.pdf_cotizacion import fecha_larga

D = Decimal


# ── SON (etapas, 2.8) ──────────────────────────────────────────────────────

@pytest.mark.parametrize("total,esperado", [
    ("1552.50", "MIL QUINIENTOS CINCUENTA Y DOS CON 50/100 DÓLARES"),
    ("310.50", "TRESCIENTOS DIEZ CON 50/100 DÓLARES"),
    ("1449", "MIL CUATROCIENTOS CUARENTA Y NUEVE CON 00/100 DÓLARES"),
    ("3519", "TRES MIL QUINIENTOS DIECINUEVE CON 00/100 DÓLARES"),
    ("21000", "VEINTIÚN MIL CON 00/100 DÓLARES"),
    ("31000", "TREINTA Y UN MIL CON 00/100 DÓLARES"),
    ("41500", "CUARENTA Y UN MIL QUINIENTOS CON 00/100 DÓLARES"),
    ("121000", "CIENTO VEINTIÚN MIL CON 00/100 DÓLARES"),
    ("201000", "DOSCIENTOS UN MIL CON 00/100 DÓLARES"),
    ("1000000", "UN MILLÓN CON 00/100 DÓLARES"),
    ("92.05", "NOVENTA Y DOS CON 05/100 DÓLARES"),
])
def test_son(total, esperado):
    assert texto_son(D(total)) == esperado


def test_fecha_larga_como_en_word():
    assert fecha_larga(date(2026, 9, 24)) == "Guayaquil, 24 de Septiembre de 2026"


# ── Número DDMMAA-n ────────────────────────────────────────────────────────

def test_numero_del_dia_empieza_en_1_y_sigue(app, factory):
    cliente = factory.cliente()
    dia = date(2026, 12, 17)
    assert cs.siguiente_numero(dia) == "171226-1"
    db.session.add(Cotizacion(numero="171226-1", cliente_id=cliente.id))
    db.session.add(Cotizacion(numero="161226-7", cliente_id=cliente.id))  # otro día
    db.session.commit()
    assert cs.siguiente_numero(dia) == "171226-2"
    assert cs.siguiente_numero(date(2026, 12, 16)) == "161226-8"


def test_numero_no_confunde_10_con_1(app, factory):
    cliente = factory.cliente()
    for n in (1, 2, 10):
        db.session.add(Cotizacion(numero=f"010127-{n}", cliente_id=cliente.id))
    db.session.commit()
    assert cs.siguiente_numero(date(2027, 1, 1)) == "010127-11"


# ── Generar ────────────────────────────────────────────────────────────────

def _armar(usuario, cliente, lineas, **extra):
    borrador = bs.borrador_de(usuario.id)
    datos = bs.leer(borrador)
    datos["cliente_id"] = cliente.id
    for descripcion, cantidad, precio in lineas:
        bs.agregar_libre(datos, descripcion, precio)
        datos["lineas"][-1]["cantidad"] = str(cantidad)
    bs.cambiar_datos(datos, extra)
    bs.guardar(borrador, datos)
    return borrador


def test_generar_guarda_version_con_totales_y_son(app, factory):
    usuario = factory.usuario(rol="propietario")
    cliente = factory.cliente("VIPRESA")
    borrador = _armar(usuario, cliente, [("Surtidores", 3, "180"), ("Boyas", 3, "20"),
                                         ("Purificadores de agua", 3, "250")],
                      att="Sr. Álvaro Vega", subtitulo="Mantenimiento de sistema de agua")
    cotizacion = cs.generar(borrador, usuario.id)

    hoy = bs.hoy_ecuador()
    assert cotizacion.numero == f"{hoy:%d%m%y}-1"
    v = cotizacion.version_vigente
    assert (v.subtotal, v.iva_monto, v.total) == (D("1350.00"), D("202.50"), D("1552.50"))
    assert v.son == "MIL QUINIENTOS CINCUENTA Y DOS CON 50/100 DÓLARES"
    assert v.att == "Sr. Álvaro Vega"
    assert v.elaborada_por_id == usuario.id
    assert [l.orden for l in v.lineas] == [1, 2, 3]
    assert v.lineas[2].total == D("750.00")
    assert len(cotizacion.codigo_enlace) >= 20
    # El borrador queda vacío para la siguiente.
    assert bs.leer(borrador)["lineas"] == []


def test_dos_cotizaciones_el_mismo_dia(app, factory):
    usuario = factory.usuario(rol="propietario")
    cliente = factory.cliente()
    primera = cs.generar(_armar(usuario, cliente, [("A", 1, "10")]), usuario.id)
    segunda = cs.generar(_armar(usuario, cliente, [("B", 1, "10")]), usuario.id)
    assert primera.numero.endswith("-1") and segunda.numero.endswith("-2")


def test_no_genera_sin_cliente_ni_productos(app, factory):
    usuario = factory.usuario(rol="propietario")
    with pytest.raises(cs.NoSePuedeGenerar, match="el cliente y al menos un producto"):
        cs.generar(bs.borrador_de(usuario.id), usuario.id)
    assert db.session.query(Cotizacion).count() == 0


# ── Rutas ──────────────────────────────────────────────────────────────────

@pytest.fixture
def web(app, factory):
    usuario = factory.usuario(rol="administrativo")
    client = app.test_client()
    client.post("/auth/login", data={"email": usuario.email, "password": "secreta123"})
    client.usuario = usuario
    return client


def _png(ancho, alto):
    salida = io.BytesIO()
    Image.new("RGB", (ancho, alto), "white").save(salida, "PNG")
    return salida.getvalue()


def test_generar_desde_la_pantalla_y_ver_pdf(app, factory, web):
    cliente = factory.cliente("Covipen Cia Ltda.")
    _armar(web.usuario, cliente, [("Purificador de agua W14 con UV", 1, "300"),
                                  ("Bebedero de agua fría", 1, "580")],
           terminos_pago="Pago al momento de la instalación.")
    conf = ConfiguracionCotizador.actual()
    conf.encabezado, conf.pie = _png(1942, 574), _png(2050, 130)
    db.session.commit()

    r = web.post("/cotizador/generar", headers={"HX-Request": "true"})
    assert r.status_code == 204
    destino = r.headers["HX-Redirect"]
    pagina = web.get(destino).get_data(as_text=True)
    assert "Cotización lista" in pagina and "$1,012.00" in pagina and "Enviar por WhatsApp" in pagina

    cotizacion = db.session.query(Cotizacion).one()
    pdf = web.get(f"/cotizador/{cotizacion.id}/pdf")
    assert pdf.status_code == 200 and pdf.mimetype == "application/pdf"
    assert pdf.data.startswith(b"%PDF")
    assert f'filename="COT-{cotizacion.numero}.pdf"' in pdf.headers["Content-Disposition"]
    descarga = web.get(f"/cotizador/{cotizacion.id}/pdf?descargar=1")
    assert descarga.headers["Content-Disposition"].startswith("attachment")


def test_generar_incompleto_vuelve_a_la_pantalla(app, web):
    r = web.post("/cotizador/generar")
    assert r.status_code == 302 and r.headers["Location"].endswith("/cotizador/")
    assert db.session.query(Cotizacion).count() == 0


def test_pdf_con_foto_elegida(app, factory, web):
    p = Producto(codigo="W13UV", nombre="Purificador W13", precio_referencia=D("300"))
    p.foto = FotoProducto(contenido=_png(400, 500), tipo_contenido="image/png")
    db.session.add(p)
    db.session.commit()
    web.post("/cotizador/borrador/cliente/nuevo", data={"nombre": "Goddard"})
    r = web.post("/cotizador/borrador/lineas", data={"producto_id": p.id})
    assert 'id="fotos-cotizacion"' in r.get_data(as_text=True)
    web.post("/cotizador/borrador/datos", data={"foto_producto_id": str(p.foto.id)})
    web.post("/cotizador/generar")
    version = db.session.query(VersionCotizacion).one()
    assert version.foto_producto_id == p.foto.id
    assert web.get(f"/cotizador/{version.cotizacion_id}/pdf").status_code == 200


def test_quitar_foto_del_catalogo_no_rompe_cotizaciones(app, factory, web):
    p = Producto(codigo="W13UV", nombre="Purificador W13", precio_referencia=D("300"))
    p.foto = FotoProducto(contenido=_png(40, 50), tipo_contenido="image/png")
    db.session.add(p)
    db.session.commit()
    web.post("/cotizador/borrador/cliente/nuevo", data={"nombre": "Goddard"})
    web.post("/cotizador/borrador/lineas", data={"producto_id": p.id})
    web.post("/cotizador/borrador/datos", data={"foto_producto_id": str(p.foto.id)})
    web.post("/cotizador/generar")
    web.post(f"/cotizador/productos/{p.id}/editar", data={"nombre": "Purificador W13", "codigo": "W13UV",
                                                         "quitar_foto": "1"})
    version = db.session.query(VersionCotizacion).one()
    db.session.refresh(version)
    assert version.foto_producto_id is None
    assert web.get(f"/cotizador/{version.cotizacion_id}/pdf").status_code == 200


def test_configuracion_guarda_membrete_y_valores(app, web):
    r = web.post("/cotizador/configuracion", data={
        "lugar": "Guayaquil", "vigencia_dias_defecto": "20", "iva_defecto": "15",
        "terminos_frecuentes": "Pago contra entrega.",
        "encabezado": (io.BytesIO(_png(1942, 574)), "encabezado.png"),
    }, content_type="multipart/form-data")
    assert r.status_code == 302
    conf = ConfiguracionCotizador.actual()
    db.session.refresh(conf)
    assert conf.encabezado and conf.vigencia_dias_defecto == 20
    assert bs.terminos_frecuentes() == ["Pago contra entrega."]
    assert web.get("/cotizador/configuracion/encabezado.png").status_code == 200
    assert web.get("/cotizador/configuracion/pie.png").status_code == 404


def test_configuracion_rechaza_archivo_que_no_es_imagen(app, web):
    r = web.post("/cotizador/configuracion", data={
        "lugar": "Guayaquil", "vigencia_dias_defecto": "15", "iva_defecto": "15",
        "pie": (io.BytesIO(b"no soy imagen"), "pie.png"),
    }, content_type="multipart/form-data")
    assert r.status_code == 400
    assert ConfiguracionCotizador.actual().pie is None


def test_tecnico_no_ve_pdf_ni_configuracion(app, factory):
    tecnico = factory.usuario(rol="tecnico")
    client = app.test_client()
    client.post("/auth/login", data={"email": tecnico.email, "password": "secreta123"})
    assert client.get("/cotizador/configuracion").status_code in (302, 403)
    assert client.get("/cotizador/1/pdf").status_code in (302, 403)
