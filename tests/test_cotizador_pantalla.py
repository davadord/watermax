"""
Pruebas del sprint 2: cálculo de totales y pantalla única con borrador.

El cálculo se prueba con los totales de las cotizaciones reales de Watermax
(muestras del 17-dic-2026 y del correo): si una no coincide al centavo, la
app no reproduciría la cotización de Word.
"""
import json
from decimal import Decimal

import pytest

from app import db
from app.models.client import Cliente
from app.models.cotizacion import BorradorCotizacion, Producto
from app.services import borrador_service as bs
from app.services.calculo_cotizacion import calcular, formato_dinero

D = Decimal


# ── 1. Cálculo con las cotizaciones reales ─────────────────────────────────

MUESTRAS = [
    # (cotización, líneas (cantidad, precio), descuento $, subtotal, IVA, total)
    ("Avícola San Isidro", [(1, 690)], 0, "690.00", "103.50", "793.50"),
    ("0814-6 Frigolandia", [(1, 450), (1, 890)], 80, "1260.00", "189.00", "1449.00"),
    ("0818-6 Frigolandia", [(4, 20), (1, 15), (1, 890)], 0, "985.00", "147.75", "1132.75"),
    ("0831-6 Supercines Manta", [(2, 22), (1, 40), (2, 80)], 0, "244.00", "36.60", "280.60"),
    ("0924-6 Vipresa", [(3, 180), (3, 20), (3, 250)], 0, "1350.00", "202.50", "1552.50"),
    ("0630-6 Goddard", [(1, 300)], 0, "300.00", "45.00", "345.00"),
    ("0631-6 Consorcio Alimentario", [(4, 20)], 0, "80.00", "12.00", "92.00"),
    ("0807-6 Goddard", [(1, 300)], 30, "270.00", "40.50", "310.50"),
]


@pytest.mark.parametrize("nombre,lineas,descuento,subtotal,iva,total", MUESTRAS,
                         ids=[m[0] for m in MUESTRAS])
def test_totales_coinciden_con_las_cotizaciones_reales(nombre, lineas, descuento, subtotal, iva, total):
    t = calcular(lineas, descuento_tipo="monto", descuento_valor=descuento, iva_porcentaje=15)
    assert (t.subtotal, t.iva_monto, t.total) == (D(subtotal), D(iva), D(total))


def test_descuento_en_porcentaje_sobre_la_suma():
    t = calcular([(1, 300)], descuento_tipo="porcentaje", descuento_valor="10")
    assert t.descuento_monto == D("30.00")
    assert t.total == D("310.50")


def test_descuento_no_deja_el_subtotal_negativo():
    t = calcular([(1, 20)], descuento_valor=50)
    assert t.subtotal == D("0.00")
    assert t.total == D("0.00")


def test_iva_redondea_mitad_hacia_arriba():
    # 0.10 × 15 % = 0.015 → 0.02
    assert calcular([(1, "0.10")]).iva_monto == D("0.02")


def test_precio_cero_es_incluido_y_no_suma():
    t = calcular([(1, 300), (2, 0)])
    assert t.lineas == [D("300.00"), D("0.00")]
    assert t.suma_lineas == D("300.00")


def test_acepta_coma_decimal_e_iva_editable():
    t = calcular([("1,5", "20,50")], iva_porcentaje="12")
    assert t.suma_lineas == D("30.75")
    assert t.iva_monto == D("3.69")


def test_formato_dinero():
    assert formato_dinero(D("1552.5")) == "$1,552.50"


# ── 2. Borrador (servicio) ─────────────────────────────────────────────────

def _producto(codigo, precio, **kw):
    p = Producto(codigo=codigo, nombre=kw.pop("nombre", codigo), precio_referencia=D(precio), **kw)
    db.session.add(p)
    db.session.commit()
    return p


def test_borrador_nuevo_usa_iva_y_vigencia_por_defecto(app, factory):
    usuario = factory.usuario(rol="propietario")
    datos = bs.leer(bs.borrador_de(usuario.id))
    assert D(datos["iva"]) == D("15")
    assert datos["vigencia_dias"] == 15
    assert datos["lineas"] == []


def test_tocar_dos_veces_un_producto_suma_cantidad(app):
    w13 = _producto("W13UV", "300", sublineas="Modelo W13 con UV")
    datos = bs.contenido_vacio()
    bs.agregar_producto(datos, w13)
    bs.agregar_producto(datos, w13)
    assert len(datos["lineas"]) == 1
    assert datos["lineas"][0]["cantidad"] == "2"
    assert datos["lineas"][0]["sublineas"] == "Modelo W13 con UV"


def test_menos_hasta_cero_quita_la_linea(app):
    datos = bs.contenido_vacio()
    bs.agregar_libre(datos, "Instalación", "0")
    bs.cambiar_cantidad(datos, 0, delta=-1)
    assert datos["lineas"] == []


def test_cambiar_precio_no_toca_el_catalogo(app):
    w13 = _producto("W13UV", "300")
    datos = bs.contenido_vacio()
    bs.agregar_producto(datos, w13)
    bs.cambiar_precio(datos, 0, "250")
    assert bs.totales(datos).suma_lineas == D("250.00")
    db.session.refresh(w13)
    assert w13.precio_referencia == D("300.00")


def test_cliente_rapido_con_codigo_sindoc_del_dia(app):
    primero = bs.crear_cliente_rapido("  Covipen  ")
    segundo = bs.crear_cliente_rapido("Edhesa")
    hoy = f"{bs.hoy_ecuador():%Y%m%d}"
    assert primero.nombre == "Covipen"
    assert primero.tipo_identificador == "Otro"
    assert primero.identificador == f"SINDOC-{hoy}-1"
    assert segundo.identificador == f"SINDOC-{hoy}-2"


def test_cliente_rapido_sin_nombre_falla(app):
    with pytest.raises(ValueError):
        bs.crear_cliente_rapido("   ")


def test_faltantes_para_generar(app):
    datos = bs.contenido_vacio()
    assert bs.faltantes(datos) == ["el cliente", "al menos un producto"]


def test_terminos_frecuentes_confirmados(app):
    assert bs.terminos_frecuentes()[0] == "Pago al momento de la instalación."
    assert len(bs.terminos_frecuentes()) == 4


# ── 3. Pantalla (rutas htmx) ───────────────────────────────────────────────

@pytest.fixture
def cliente_web(app, factory):
    usuario = factory.usuario(rol="administrativo")
    client = app.test_client()
    client.post("/auth/login", data={"email": usuario.email, "password": "secreta123"})
    client.usuario = usuario
    return client


def _datos_guardados(usuario):
    borrador = db.session.query(BorradorCotizacion).filter_by(usuario_id=usuario.id).one()
    db.session.refresh(borrador)
    return json.loads(borrador.contenido)


def test_pantalla_abre_para_administrativo_y_no_para_tecnico(app, factory, cliente_web):
    assert cliente_web.get("/cotizador/").status_code == 200
    tecnico = factory.usuario(rol="tecnico")
    otro = app.test_client()
    otro.post("/auth/login", data={"email": tecnico.email, "password": "secreta123"})
    assert otro.get("/cotizador/").status_code in (302, 403)


def test_armar_la_cotizacion_0807_6_en_pantalla(app, cliente_web):
    """Reproduce la 0807-6 de Goddard: W13 a $300 con boya incluida y $30 de descuento."""
    w13 = _producto("W13UV", "300")
    boya = _producto("BOYA", "20")

    r = cliente_web.post("/cotizador/borrador/cliente/nuevo", data={"nombre": "Goddard Catering Group"})
    assert "Goddard Catering Group" in r.get_data(as_text=True)
    cliente_web.post("/cotizador/borrador/lineas", data={"producto_id": w13.id})
    cliente_web.post("/cotizador/borrador/lineas", data={"producto_id": boya.id})
    cliente_web.post("/cotizador/borrador/lineas/1", data={"precio": "0"})
    r = cliente_web.post("/cotizador/borrador/datos", data={"descuento_tipo": "monto", "descuento_valor": "30"})
    html = r.get_data(as_text=True)
    assert "$270.00" in html and "$40.50" in html and "$310.50" in html

    # El borrador sobrevive: al volver a abrir la pantalla sigue ahí (RF-10).
    pagina = cliente_web.get("/cotizador/").get_data(as_text=True)
    assert "Goddard Catering Group" in pagina and "$310.50" in pagina and "incluido" in pagina


def test_agregar_linea_devuelve_totales_fuera_de_banda(app, cliente_web):
    p = _producto("SURT", "180")
    r = cliente_web.post("/cotizador/borrador/lineas", data={"producto_id": p.id})
    html = r.get_data(as_text=True)
    assert 'id="lineas"' in html
    assert 'hx-swap-oob="true"' in html
    assert "$207.00" in html  # 180 + 15 % IVA


def test_mas_menos_y_quitar(app, cliente_web):
    p = _producto("GAC", "20")
    cliente_web.post("/cotizador/borrador/lineas", data={"producto_id": p.id})
    cliente_web.post("/cotizador/borrador/lineas/0", data={"accion": "mas"})
    cliente_web.post("/cotizador/borrador/lineas/0", data={"accion": "mas"})
    cliente_web.post("/cotizador/borrador/lineas/0", data={"accion": "menos"})
    assert _datos_guardados(cliente_web.usuario)["lineas"][0]["cantidad"] == "2"
    cliente_web.post("/cotizador/borrador/lineas/0", data={"accion": "quitar"})
    assert _datos_guardados(cliente_web.usuario)["lineas"] == []


def test_linea_libre_y_mas_datos(app, cliente_web):
    cliente_web.post("/cotizador/borrador/lineas", data={"descripcion": "Instalación", "precio": "25"})
    cliente_web.post("/cotizador/borrador/datos", data={
        "att": "Sr. Álvaro Vega", "subtitulo": "MANTENIMIENTO DE SISTEMA DE AGUA",
        "terminos_pago": "Pago al momento de la instalación.", "vigencia_dias": "30", "iva": "12",
    })
    datos = _datos_guardados(cliente_web.usuario)
    assert datos["lineas"][0]["descripcion"] == "Instalación"
    assert datos["att"] == "Sr. Álvaro Vega"
    assert datos["vigencia_dias"] == 30
    assert D(datos["iva"]) == D("12")


def test_producto_inactivo_no_se_agrega(app, cliente_web):
    p = _producto("VIEJO", "10", activo=False)
    cliente_web.post("/cotizador/borrador/lineas", data={"producto_id": p.id})
    assert _datos_guardados(cliente_web.usuario)["lineas"] == []


def test_buscar_cliente_ofrece_crearlo(app, cliente_web):
    db.session.add(Cliente(nombre="Frigolandia", tipo_identificador="RUC", identificador="0990000000001"))
    db.session.commit()
    html = cliente_web.get("/cotizador/clientes/buscar?q=frigo").get_data(as_text=True)
    assert "Frigolandia" in html and "Crear «frigo»" in html


def test_buscar_producto_por_codigo(app, cliente_web):
    _producto("MESON304", "500", nombre="Mesón de acero 304")
    _producto("CALEFON", "300", nombre="Calefón")
    html = cliente_web.get("/cotizador/productos/buscar?q=meson").get_data(as_text=True)
    assert "MESON304" in html and "CALEFON" not in html


def test_empezar_de_nuevo_vacia_el_borrador(app, cliente_web):
    cliente_web.post("/cotizador/borrador/lineas", data={"descripcion": "Algo", "precio": "1"})
    r = cliente_web.post("/cotizador/borrador/descartar", headers={"HX-Request": "true"})
    assert r.status_code == 204 and r.headers["HX-Redirect"].endswith("/cotizador/")
    assert _datos_guardados(cliente_web.usuario)["lineas"] == []


def test_borrador_es_de_cada_usuario(app, factory, cliente_web):
    cliente_web.post("/cotizador/borrador/lineas", data={"descripcion": "Solo mío", "precio": "1"})
    otro = factory.usuario(rol="propietario")
    assert bs.leer(bs.borrador_de(otro.id))["lineas"] == []
