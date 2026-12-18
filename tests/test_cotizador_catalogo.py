"""
Pruebas del sprint 1 del cotizador: catálogo de productos y «recordarme».

Capas:
  1. Servicio (catalogo_service): códigos, precios, fotos y «más usados».
  2. Rutas del blueprint cotizador con el test client (acceso por rol, alta,
     edición, foto, activar/desactivar).
  3. Login con la casilla «Mantener la sesión abierta» (cookie remember_token).
"""
import io
from datetime import date
from decimal import Decimal

import pytest
from PIL import Image

from app import db
from app.models.cotizacion import (
    Cotizacion,
    LineaCotizacion,
    Producto,
    VersionCotizacion,
)
from app.services.catalogo_service import (
    FotoInvalida,
    leer_precio,
    normalizar_codigo,
    productos_mas_usados,
    reducir_foto,
    sugerir_codigo,
)


def _producto(codigo, nombre=None, **kwargs):
    p = Producto(codigo=codigo, nombre=nombre or codigo, **kwargs)
    db.session.add(p)
    db.session.commit()
    return p


def _imagen(ancho, alto, formato="PNG", modo="RGB"):
    salida = io.BytesIO()
    Image.new(modo, (ancho, alto), "blue").save(salida, formato)
    return salida.getvalue()


def _entrar(client, usuario, password="secreta123", recordar=False):
    datos = {"email": usuario.email, "password": password}
    if recordar:
        datos["recordar"] = "1"
    return client.post("/auth/login", data=datos)


# ── 1. Servicio ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("entrada,esperado", [
    ("puri w13", "PURI-W13"),
    ("  Ósmosis  inversa ", "OSMOSIS-INVERSA"),
    ("a--b", "A-B"),
    ("", ""),
])
def test_normalizar_codigo(entrada, esperado):
    assert normalizar_codigo(entrada) == esperado


def test_sugerir_codigo_usa_palabras_con_digitos(app):
    assert sugerir_codigo("Purificador de agua W13 con UV") == "PURI-W13"


def test_sugerir_codigo_agrega_sufijo_si_ya_existe(app):
    _producto("PURI-W13")
    assert sugerir_codigo("Purificador W13") == "PURI-W13-2"


@pytest.mark.parametrize("texto,esperado", [
    ("20", Decimal("20.00")),
    ("20.5", Decimal("20.50")),
    ("20,50", Decimal("20.50")),
    ("$ 1,250.00", Decimal("1250.00")),
    ("", None),
])
def test_leer_precio_formatos_validos(texto, esperado):
    assert leer_precio(texto) == esperado


@pytest.mark.parametrize("texto", ["-5", "abc"])
def test_leer_precio_rechaza_negativos_y_texto(texto):
    with pytest.raises(ValueError):
        leer_precio(texto)


def test_reducir_foto_limita_a_1200_px_y_devuelve_jpeg():
    resultado = Image.open(io.BytesIO(reducir_foto(_imagen(3000, 1500))))
    assert resultado.format == "JPEG"
    assert max(resultado.size) == 1200


def test_reducir_foto_acepta_png_con_transparencia():
    resultado = Image.open(io.BytesIO(reducir_foto(_imagen(100, 100, modo="RGBA"))))
    assert resultado.mode == "RGB"


def test_reducir_foto_rechaza_archivo_que_no_es_imagen():
    with pytest.raises(FotoInvalida):
        reducir_foto(b"no soy una imagen")


def test_mas_usados_pone_primero_los_fijados_y_luego_los_cotizados(app, factory):
    fijado = _producto("FIJO", orden_fijado=1)
    poco = _producto("POCO")
    mucho = _producto("MUCHO")
    inactivo = _producto("INACTIVO", activo=False)
    usuario = factory.usuario(rol="propietario")
    cliente = factory.cliente()

    cot = Cotizacion(numero="171226-1", cliente_id=cliente.id)
    db.session.add(cot)
    db.session.flush()
    version = VersionCotizacion(cotizacion_id=cot.id, numero_version=1, fecha=date(2026, 12, 17),
                                elaborada_por_id=usuario.id)
    db.session.add(version)
    db.session.flush()
    orden = 0
    for producto, veces in ((mucho, 3), (poco, 1), (inactivo, 5)):
        for _ in range(veces):
            orden += 1
            db.session.add(LineaCotizacion(
                version_id=version.id, orden=orden, producto_id=producto.id,
                descripcion=producto.nombre, cantidad=1, precio_unitario=10,
                total=10,
            ))
    db.session.commit()

    assert [p.codigo for p in productos_mas_usados()] == ["FIJO", "MUCHO", "POCO"]
    assert productos_mas_usados(limite=1) == [fijado]


# ── 2. Rutas ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("rol", ["propietario", "administrativo"])
def test_catalogo_abre_para_propietario_y_administrativo(app, factory, rol):
    client = app.test_client()
    _entrar(client, factory.usuario(rol=rol))
    assert client.get("/cotizador/productos").status_code == 200


def test_catalogo_cerrado_para_tecnico(app, factory):
    client = app.test_client()
    _entrar(client, factory.usuario(rol="tecnico"))
    assert client.get("/cotizador/productos").status_code in (302, 403)


def test_catalogo_pide_login(app):
    respuesta = app.test_client().get("/cotizador/productos")
    assert respuesta.status_code == 302
    assert "/auth/login" in respuesta.headers["Location"]


def test_alta_de_producto_con_foto_y_codigo_sugerido(app, factory):
    client = app.test_client()
    _entrar(client, factory.usuario(rol="administrativo"))
    respuesta = client.post("/cotizador/productos/nuevo", data={
        "nombre": "Purificador W13 con UV",
        "codigo": "",
        "precio_referencia": "350,00",
        "marca": "Watermax",
        "foto": (io.BytesIO(_imagen(2400, 1800, "JPEG")), "foto.jpg"),
    }, content_type="multipart/form-data")
    assert respuesta.status_code == 302

    producto = db.session.execute(db.select(Producto)).scalars().one()
    assert producto.codigo == "PURI-W13"
    assert producto.precio_referencia == Decimal("350.00")
    assert producto.foto is not None

    foto = client.get(f"/cotizador/productos/{producto.id}/foto")
    assert foto.status_code == 200
    assert foto.mimetype == "image/jpeg"
    assert max(Image.open(io.BytesIO(foto.data)).size) == 1200


def test_alta_rechaza_codigo_repetido(app, factory):
    _producto("PURI-W13")
    client = app.test_client()
    _entrar(client, factory.usuario(rol="propietario"))
    respuesta = client.post("/cotizador/productos/nuevo",
                            data={"nombre": "Otro", "codigo": "puri-w13"})
    assert respuesta.status_code == 200
    assert "ya lo usa otro producto" in respuesta.get_data(as_text=True)
    assert db.session.query(Producto).count() == 1


def test_editar_producto_y_quitar_foto(app, factory):
    producto = _producto("FILTRO", "Filtro", precio_referencia=Decimal("10"))
    client = app.test_client()
    _entrar(client, factory.usuario(rol="propietario"))
    client.post(f"/cotizador/productos/{producto.id}/editar", data={
        "nombre": "Filtro", "codigo": "FILTRO", "precio_referencia": "12.5",
        "foto": (io.BytesIO(_imagen(50, 50)), "f.png"),
    }, content_type="multipart/form-data")
    db.session.refresh(producto)
    assert producto.precio_referencia == Decimal("12.50")
    assert producto.foto is not None

    client.post(f"/cotizador/productos/{producto.id}/editar", data={
        "nombre": "Filtro", "codigo": "FILTRO", "quitar_foto": "1",
    })
    db.session.expire_all()
    assert db.session.get(Producto, producto.id).foto is None


def test_desactivar_y_reactivar_producto(app, factory):
    producto = _producto("FILTRO")
    client = app.test_client()
    _entrar(client, factory.usuario(rol="propietario"))
    client.post(f"/cotizador/productos/{producto.id}/estado")
    db.session.refresh(producto)
    assert producto.activo is False
    client.post(f"/cotizador/productos/{producto.id}/estado")
    db.session.refresh(producto)
    assert producto.activo is True


def test_busqueda_filtra_por_nombre_o_codigo(app, factory):
    _producto("PURI-W13", "Purificador W13")
    _producto("FILTRO", "Filtro de sedimentos")
    client = app.test_client()
    _entrar(client, factory.usuario(rol="propietario"))
    html = client.get("/cotizador/productos?q=sedim").get_data(as_text=True)
    assert "FILTRO" in html
    assert "PURI-W13" not in html


# ── 3. Recordarme ──────────────────────────────────────────────────────────

def _cookie_remember(client):
    return client.get_cookie("remember_token")


def test_login_con_recordar_deja_cookie_de_30_dias(app, factory):
    client = app.test_client()
    _entrar(client, factory.usuario(rol="propietario"), recordar=True)
    cookie = _cookie_remember(client)
    assert cookie is not None
    assert cookie.http_only
    assert app.config["REMEMBER_COOKIE_DURATION"].days == 30


def test_login_sin_recordar_no_deja_cookie(app, factory):
    client = app.test_client()
    _entrar(client, factory.usuario(rol="propietario"))
    assert _cookie_remember(client) is None
