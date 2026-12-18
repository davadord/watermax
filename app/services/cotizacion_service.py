"""
Generar una cotización a partir del borrador (RF-11).

Número DDMMAA-n: día, mes y año en dos dígitos con fecha de Ecuador y el
secuencial del día al final (171226-1), decidido el 18-dic-2026. El número es
único en la base; si dos personas generan a la vez y chocan, se reintenta con
el siguiente.
"""
import json

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import db
from app.models.client import Cliente
from app.models.cotizacion import (
    Cotizacion, FotoProducto, LineaCotizacion, VersionCotizacion,
)
from app.services import borrador_service as bs
from app.services.calculo_cotizacion import a_decimal, texto_son

INTENTOS_NUMERO = 5


class NoSePuedeGenerar(ValueError):
    pass


def prefijo_del_dia(fecha):
    return f"{fecha:%d%m%y}-"


def siguiente_numero(fecha):
    prefijo = prefijo_del_dia(fecha)
    usados = db.session.execute(
        select(Cotizacion.numero).where(Cotizacion.numero.like(prefijo + "%"))
    ).scalars().all()
    secuenciales = [int(n[len(prefijo):]) for n in usados if n[len(prefijo):].isdigit()]
    return f"{prefijo}{max(secuenciales, default=0) + 1}"


def _version_desde(datos, usuario_id, fecha):
    t = bs.totales(datos)
    foto_id = datos.get("foto_producto_id")
    if foto_id and not db.session.get(FotoProducto, foto_id):
        foto_id = None
    version = VersionCotizacion(
        numero_version=1,
        fecha=fecha,
        att=datos["att"] or None,
        subtitulo=datos["subtitulo"] or None,
        nota=datos["nota"] or None,
        terminos_pago=datos["terminos_pago"] or None,
        foto_producto_id=foto_id,
        descuento_tipo=datos["descuento_tipo"],
        descuento_valor=a_decimal(datos["descuento_valor"]),
        iva_porcentaje=t.iva_porcentaje,
        vigencia_dias=int(datos["vigencia_dias"]),
        suma_lineas=t.suma_lineas,
        descuento_monto=t.descuento_monto,
        subtotal=t.subtotal,
        iva_monto=t.iva_monto,
        total=t.total,
        son=texto_son(t.total),
        elaborada_por_id=usuario_id,
    )
    for orden, (linea, total) in enumerate(zip(datos["lineas"], t.lineas), start=1):
        version.lineas.append(LineaCotizacion(
            orden=orden,
            producto_id=linea.get("producto_id"),
            descripcion=linea["descripcion"],
            sublineas=linea.get("sublineas") or None,
            medida=linea.get("medida") or None,
            marca=linea.get("marca") or None,
            modelo=linea.get("modelo") or None,
            cantidad=a_decimal(linea.get("cantidad")),
            precio_unitario=a_decimal(linea.get("precio")),
            total=total,
        ))
    return version


def generar(borrador, usuario_id):
    """
    Crea la cotización con su versión 1 y vacía el borrador. Si el borrador es
    la edición de una cotización, crea su versión siguiente con fecha de hoy y
    el mismo número (RF-15). Devuelve la cotización.
    """
    datos = bs.leer(borrador)
    falta = bs.faltantes(datos)
    cliente = db.session.get(Cliente, datos["cliente_id"]) if datos.get("cliente_id") else None
    if cliente is None and "el cliente" not in falta:
        falta.insert(0, "el cliente")
    if falta:
        raise NoSePuedeGenerar("Falta " + " y ".join(falta) + ".")

    fecha = bs.hoy_ecuador()
    if borrador.cotizacion_id:
        return _nueva_version(borrador, datos, usuario_id, cliente, fecha)
    for _ in range(INTENTOS_NUMERO):
        cotizacion = Cotizacion(numero=siguiente_numero(fecha), cliente_id=cliente.id)
        version = _version_desde(datos, usuario_id, fecha)
        cotizacion.versiones.append(version)
        cotizacion.version_vigente = version
        db.session.add(cotizacion)
        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()  # otro generó ese número primero: probar el siguiente
            continue
        # El borrador se vacía en la misma transacción: o queda todo o nada.
        borrador.contenido = json.dumps(bs.contenido_vacio())
        db.session.commit()
        return cotizacion
    raise NoSePuedeGenerar("No se pudo asignar el número. Intenta de nuevo.")


def _nueva_version(borrador, datos, usuario_id, cliente, fecha):
    cotizacion = db.session.get(Cotizacion, borrador.cotizacion_id)
    ultima = max(v.numero_version for v in cotizacion.versiones)
    version = _version_desde(datos, usuario_id, fecha)
    version.numero_version = ultima + 1
    cotizacion.versiones.append(version)
    cotizacion.version_vigente = version
    cotizacion.cliente_id = cliente.id
    db.session.delete(borrador)  # la edición terminó
    db.session.commit()
    return cotizacion


def cambiar_estado(cotizacion, estado):
    from app.models.cotizacion import ESTADOS_COTIZACION
    if estado not in ESTADOS_COTIZACION:
        raise ValueError("Estado no válido.")
    cotizacion.estado = estado
    db.session.commit()
