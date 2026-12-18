"""
Borrador de la pantalla única (RF-04 a RF-10).

Cada usuario tiene un borrador abierto. Cada toque en la pantalla lo cambia y
lo guarda en `borradores_cotizacion.contenido` (JSON), así la cotización a
medio armar sigue ahí al volver (RF-10). Los importes se guardan como texto
para no perder centavos al pasar por JSON.
"""
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app import db
from app.models.client import Cliente
from app.models.cotizacion import (
    BorradorCotizacion, ConfiguracionCotizador, Cotizacion,
)
from app.services.calculo_cotizacion import a_decimal, calcular, redondear

# Ecuador continental no cambia de horario: UTC−5 todo el año.
HORA_ECUADOR = timezone(timedelta(hours=-5))

# Textos frecuentes confirmados por David el 18-dic-2026. Se usan mientras la
# configuración del cotizador no tenga los suyos.
TERMINOS_PAGO_FRECUENTES = (
    "Pago al momento de la instalación.",
    "50 % de anticipo y 50 % al instalar.",
    "Pago a 15 días después de la instalación.",
    "Pago a 30 días después de la instalación.",
)

MAXIMO_LINEAS = 60
LARGO_DESCRIPCION = 200


def hoy_ecuador():
    return datetime.now(HORA_ECUADOR).date()


def contenido_vacio():
    conf = ConfiguracionCotizador.actual()
    return {
        "cliente_id": None,
        "lineas": [],
        "descuento_tipo": "monto",
        "descuento_valor": "0",
        "iva": str(conf.iva_defecto),
        "vigencia_dias": conf.vigencia_dias_defecto,
        "att": "",
        "subtitulo": "",
        "nota": "",
        "terminos_pago": "",
        "foto_producto_id": None,
    }


def borrador_de(usuario_id):
    """El borrador abierto del usuario (nueva cotización). Lo crea si no hay."""
    borrador = db.session.execute(
        select(BorradorCotizacion)
        .where(BorradorCotizacion.usuario_id == usuario_id,
               BorradorCotizacion.cotizacion_id.is_(None))
        .order_by(BorradorCotizacion.id.desc())
    ).scalars().first()
    if borrador is None:
        borrador = BorradorCotizacion(
            usuario_id=usuario_id, contenido=json.dumps(contenido_vacio()),
        )
        db.session.add(borrador)
        db.session.commit()
    return borrador


def leer(borrador):
    datos = contenido_vacio()
    try:
        guardado = json.loads(borrador.contenido or "{}")
    except ValueError:
        guardado = {}
    if isinstance(guardado, dict):
        datos.update({k: v for k, v in guardado.items() if k in datos})
    if not isinstance(datos["lineas"], list):
        datos["lineas"] = []
    return datos


def guardar(borrador, datos):
    borrador.contenido = json.dumps(datos, ensure_ascii=False)
    borrador.actualizado_en = datetime.utcnow()
    db.session.commit()


def descartar(borrador):
    guardar(borrador, contenido_vacio())


# ── Líneas ──────────────────────────────────────────────────────────────────

def linea_de_producto(producto):
    precio = producto.precio_referencia
    return {
        "producto_id": producto.id,
        "codigo": producto.codigo,
        "descripcion": producto.nombre[:LARGO_DESCRIPCION],
        "sublineas": producto.sublineas or "",
        "medida": producto.medida or "",
        "marca": producto.marca or "",
        "modelo": producto.modelo or "",
        "cantidad": "1",
        "precio": str(redondear(precio)) if precio is not None else "0.00",
    }


def agregar_producto(datos, producto):
    """Si el producto ya está, suma 1 a su cantidad (como tocarlo dos veces)."""
    for linea in datos["lineas"]:
        if linea.get("producto_id") == producto.id:
            linea["cantidad"] = _texto_cantidad(a_decimal(linea.get("cantidad")) + 1)
            return
    if len(datos["lineas"]) < MAXIMO_LINEAS:
        datos["lineas"].append(linea_de_producto(producto))


def agregar_libre(datos, descripcion, precio):
    descripcion = (descripcion or "").strip()[:LARGO_DESCRIPCION]
    if not descripcion or len(datos["lineas"]) >= MAXIMO_LINEAS:
        return False
    datos["lineas"].append({
        "producto_id": None,
        "codigo": "",
        "descripcion": descripcion,
        "sublineas": "",
        "medida": "",
        "marca": "",
        "modelo": "",
        "cantidad": "1",
        "precio": str(redondear(max(a_decimal(precio), 0))),
    })
    return True


def _texto_cantidad(valor):
    valor = redondear(max(valor, 0))
    return str(valor.normalize()) if valor == valor.to_integral() else str(valor)


def cambiar_cantidad(datos, indice, delta=None, valor=None):
    """Botones − / + (delta) o cantidad escrita (valor). Con 0 se quita la línea."""
    if not 0 <= indice < len(datos["lineas"]):
        return
    linea = datos["lineas"][indice]
    nueva = a_decimal(valor) if valor is not None else a_decimal(linea.get("cantidad")) + a_decimal(delta)
    if nueva <= 0:
        datos["lineas"].pop(indice)
    else:
        linea["cantidad"] = _texto_cantidad(nueva)


def cambiar_precio(datos, indice, valor):
    if 0 <= indice < len(datos["lineas"]):
        datos["lineas"][indice]["precio"] = str(redondear(max(a_decimal(valor), 0)))


def cambiar_texto_linea(datos, indice, descripcion=None, sublineas=None):
    if not 0 <= indice < len(datos["lineas"]):
        return
    linea = datos["lineas"][indice]
    if descripcion is not None and descripcion.strip():
        linea["descripcion"] = descripcion.strip()[:LARGO_DESCRIPCION]
    if sublineas is not None:
        linea["sublineas"] = sublineas.strip()[:1000]


def quitar_linea(datos, indice):
    if 0 <= indice < len(datos["lineas"]):
        datos["lineas"].pop(indice)


# ── Datos generales ─────────────────────────────────────────────────────────

def cambiar_datos(datos, form):
    """Descuento, IVA y «Más datos». Solo toca los campos que vienen en el form."""
    if "descuento_tipo" in form and form["descuento_tipo"] in ("monto", "porcentaje"):
        datos["descuento_tipo"] = form["descuento_tipo"]
    if "descuento_valor" in form:
        datos["descuento_valor"] = str(max(a_decimal(form["descuento_valor"]), 0))
    if "iva" in form:
        datos["iva"] = str(min(max(a_decimal(form["iva"], a_decimal(datos["iva"])), 0), 100))
    if "vigencia_dias" in form:
        try:
            datos["vigencia_dias"] = min(max(int(form["vigencia_dias"]), 1), 365)
        except (TypeError, ValueError):
            pass
    if "foto_producto_id" in form:
        valor = str(form["foto_producto_id"] or "")
        datos["foto_producto_id"] = int(valor) if valor.isdigit() else None
    for campo, largo in (("att", 120), ("subtitulo", 120), ("nota", 1000), ("terminos_pago", 1000)):
        if campo in form:
            datos[campo] = (form[campo] or "").strip()[:largo]


def totales(datos):
    return calcular(
        datos["lineas"],
        descuento_tipo=datos["descuento_tipo"],
        descuento_valor=datos["descuento_valor"],
        iva_porcentaje=datos["iva"],
    )


def fotos_disponibles(datos):
    """Fotos de los productos que están en la cotización, para elegir una (PDF)."""
    from app.models.cotizacion import FotoProducto
    ids = [l["producto_id"] for l in datos["lineas"] if l.get("producto_id")]
    if not ids:
        return []
    return db.session.execute(
        select(FotoProducto).where(FotoProducto.producto_id.in_(ids))
    ).scalars().all()


def faltantes(datos):
    """Lo que falta para poder generar. Lista vacía = lista para generar."""
    falta = []
    if not datos.get("cliente_id"):
        falta.append("el cliente")
    if not datos["lineas"]:
        falta.append("al menos un producto")
    return falta


def terminos_frecuentes():
    conf = ConfiguracionCotizador.actual()
    propios = [t.strip() for t in (conf.terminos_frecuentes or "").splitlines() if t.strip()]
    return propios or list(TERMINOS_PAGO_FRECUENTES)


# ── Clientes ────────────────────────────────────────────────────────────────

def clientes_recientes(limite=5):
    """Primero los últimos cotizados; si faltan, los últimos registrados."""
    ultimos = (
        select(Cotizacion.cliente_id, func.max(Cotizacion.creado_en).label("ultima"))
        .group_by(Cotizacion.cliente_id).subquery()
    )
    cotizados = db.session.execute(
        select(Cliente).join(ultimos, ultimos.c.cliente_id == Cliente.id)
        .where(Cliente.activo.is_(True))
        .order_by(ultimos.c.ultima.desc()).limit(limite)
    ).scalars().all()
    if len(cotizados) >= limite:
        return cotizados
    ids = [c.id for c in cotizados]
    consulta = select(Cliente).where(Cliente.activo.is_(True)).order_by(Cliente.id.desc())
    if ids:
        consulta = consulta.where(Cliente.id.not_in(ids))
    return cotizados + db.session.execute(consulta.limit(limite - len(cotizados))).scalars().all()


def buscar_clientes(texto, limite=8):
    patron = f"%{texto.strip()}%"
    return db.session.execute(
        select(Cliente)
        .where(Cliente.activo.is_(True),
               (Cliente.nombre.ilike(patron)) | (Cliente.identificador.ilike(patron)))
        .order_by(Cliente.nombre).limit(limite)
    ).scalars().all()


def crear_cliente_rapido(nombre):
    """
    Cliente nuevo solo con el nombre (RF-04): tipo «Otro» e identificador
    SINDOC-AAAAMMDD-n, que se completa después en la ficha del cliente.
    """
    nombre = " ".join((nombre or "").split())[:150]
    if not nombre:
        raise ValueError("Escribe el nombre del cliente.")
    prefijo = f"SINDOC-{hoy_ecuador():%Y%m%d}-"
    usados = db.session.execute(
        select(Cliente.identificador).where(Cliente.identificador.like(prefijo + "%"))
    ).scalars().all()
    n = 1 + max((int(i.rsplit("-", 1)[1]) for i in usados if i.rsplit("-", 1)[1].isdigit()), default=0)
    cliente = Cliente(nombre=nombre, tipo_identificador="Otro", identificador=f"{prefijo}{n}")
    db.session.add(cliente)
    db.session.commit()
    return cliente


# ── Duplicar y editar (sprint 4) ────────────────────────────────────────────

def contenido_de_version(version):
    """Lleva una versión guardada al formato del borrador."""
    datos = contenido_vacio()
    datos.update({
        "cliente_id": version.cotizacion.cliente_id,
        "descuento_tipo": version.descuento_tipo,
        "descuento_valor": str(version.descuento_valor),
        "iva": str(version.iva_porcentaje),
        "vigencia_dias": version.vigencia_dias,
        "att": version.att or "",
        "subtitulo": version.subtitulo or "",
        "nota": version.nota or "",
        "terminos_pago": version.terminos_pago or "",
        "foto_producto_id": version.foto_producto_id,
        "lineas": [{
            "producto_id": l.producto_id,
            "codigo": l.producto.codigo if l.producto else "",
            "descripcion": l.descripcion,
            "sublineas": l.sublineas or "",
            "medida": l.medida or "",
            "marca": l.marca or "",
            "modelo": l.modelo or "",
            "cantidad": _texto_cantidad(l.cantidad),
            "precio": str(redondear(l.precio_unitario)),
        } for l in version.lineas],
    })
    return datos


def borrador_de_edicion(usuario_id, cotizacion):
    """Borrador para editar una cotización. Si ya había uno a medio editar, se retoma."""
    borrador = db.session.execute(
        select(BorradorCotizacion)
        .where(BorradorCotizacion.usuario_id == usuario_id,
               BorradorCotizacion.cotizacion_id == cotizacion.id)
    ).scalars().first()
    if borrador is None:
        borrador = BorradorCotizacion(
            usuario_id=usuario_id, cotizacion_id=cotizacion.id,
            contenido=json.dumps(contenido_de_version(cotizacion.version_vigente), ensure_ascii=False),
        )
        db.session.add(borrador)
        db.session.commit()
    return borrador
