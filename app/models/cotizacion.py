"""
Modelos del módulo Cotizador (plan de implementación, sección «Modelo de datos»).

Tablas nuevas; las existentes (clientes, usuarios) no cambian:
    productos, fotos_producto, cotizaciones, versiones_cotizacion,
    lineas_cotizacion, borradores_cotizacion, configuracion_cotizador.

«Elaborada por» y el dueño de un borrador apuntan a `usuarios`: Carlos y sus
hijas entran con su propia cuenta y los roles actuales (propietario y
administrativo), decisión del 18-dic-2026.
"""
import secrets
from datetime import datetime

from sqlalchemy.dialects import mysql

from app import db

# MEDIUMBLOB (hasta 16 MB) en MySQL; BLOB genérico en SQLite (pruebas).
Imagen = db.LargeBinary().with_variant(mysql.MEDIUMBLOB(), "mysql")

ESTADOS_COTIZACION = ("emitida", "aceptada", "pagada", "perdida")
TIPOS_DESCUENTO = ("monto", "porcentaje")

VIGENCIA_DIAS_DEFECTO = 15
IVA_DEFECTO = 15


class Producto(db.Model):
    __tablename__ = "productos"

    id = db.Column(db.Integer, primary_key=True)
    # Código corto obligatorio y único; se guarda en mayúsculas para que la
    # unicidad no distinga mayúsculas de minúsculas.
    codigo = db.Column(db.String(30), nullable=False, unique=True)
    nombre = db.Column(db.String(150), nullable=False)
    sublineas = db.Column(db.Text)  # un renglón por sublínea (modelo, pasos, «incluye»)
    medida = db.Column(db.String(60))
    marca = db.Column(db.String(60))
    modelo = db.Column(db.String(60))
    precio_referencia = db.Column(db.Numeric(12, 2))
    # Orden manual entre los «más usados» (1 = primero). Vacío = no fijado.
    orden_fijado = db.Column(db.Integer)
    activo = db.Column(db.Boolean, default=True, nullable=False)
    creado_en = db.Column(db.DateTime, default=datetime.utcnow)

    foto = db.relationship(
        "FotoProducto", back_populates="producto", uselist=False,
        cascade="all, delete-orphan",
    )

    @property
    def lista_sublineas(self):
        return [s.strip() for s in (self.sublineas or "").splitlines() if s.strip()]

    def __repr__(self):
        return f"<Producto {self.codigo}>"


class FotoProducto(db.Model):
    __tablename__ = "fotos_producto"

    id = db.Column(db.Integer, primary_key=True)
    producto_id = db.Column(
        db.Integer, db.ForeignKey("productos.id"), nullable=False, unique=True
    )
    contenido = db.Column(Imagen, nullable=False)
    tipo_contenido = db.Column(db.String(40), nullable=False, default="image/jpeg")
    creado_en = db.Column(db.DateTime, default=datetime.utcnow)

    producto = db.relationship("Producto", back_populates="foto")


class Cotizacion(db.Model):
    __tablename__ = "cotizaciones"

    id = db.Column(db.Integer, primary_key=True)
    # DDMMAA-n: día, mes y año en dos dígitos + secuencial del día (171226-1).
    numero = db.Column(db.String(20), nullable=False, unique=True)
    cliente_id = db.Column(db.Integer, db.ForeignKey("clientes.id"), nullable=False)
    version_vigente_id = db.Column(
        db.Integer,
        db.ForeignKey("versiones_cotizacion.id", use_alter=True,
                      name="fk_cotizaciones_version_vigente"),
    )
    estado = db.Column(db.Enum(*ESTADOS_COTIZACION), nullable=False, default="emitida")
    # Código no adivinable para el enlace público de la cotización (sprint 4).
    codigo_enlace = db.Column(
        db.String(32), nullable=False, unique=True,
        default=lambda: secrets.token_urlsafe(16),
    )
    creado_en = db.Column(db.DateTime, default=datetime.utcnow)

    cliente = db.relationship("Cliente")
    versiones = db.relationship(
        "VersionCotizacion", back_populates="cotizacion",
        foreign_keys="VersionCotizacion.cotizacion_id",
        order_by="VersionCotizacion.numero_version",
    )
    version_vigente = db.relationship(
        "VersionCotizacion", foreign_keys=[version_vigente_id], post_update=True,
    )

    def __repr__(self):
        return f"<Cotizacion {self.numero}>"


class VersionCotizacion(db.Model):
    __tablename__ = "versiones_cotizacion"

    id = db.Column(db.Integer, primary_key=True)
    cotizacion_id = db.Column(db.Integer, db.ForeignKey("cotizaciones.id"), nullable=False)
    numero_version = db.Column(db.Integer, nullable=False, default=1)
    fecha = db.Column(db.Date, nullable=False)
    att = db.Column(db.String(120))
    subtitulo = db.Column(db.String(150))
    nota = db.Column(db.Text)
    terminos_pago = db.Column(db.Text)  # un renglón por viñeta
    foto_producto_id = db.Column(db.Integer, db.ForeignKey("fotos_producto.id"))
    descuento_tipo = db.Column(db.Enum(*TIPOS_DESCUENTO), nullable=False, default="monto")
    descuento_valor = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    iva_porcentaje = db.Column(db.Numeric(5, 2), nullable=False, default=IVA_DEFECTO)
    vigencia_dias = db.Column(db.Integer, nullable=False, default=VIGENCIA_DIAS_DEFECTO)
    # Totales guardados (no se recalculan al leer).
    suma_lineas = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    descuento_monto = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    subtotal = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    iva_monto = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    total = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    son = db.Column(db.String(300))
    elaborada_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    creado_en = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("cotizacion_id", "numero_version", name="uq_version_por_cotizacion"),
    )

    cotizacion = db.relationship(
        "Cotizacion", back_populates="versiones", foreign_keys=[cotizacion_id]
    )
    elaborada_por = db.relationship("Usuario")
    foto = db.relationship("FotoProducto")
    lineas = db.relationship(
        "LineaCotizacion", back_populates="version",
        order_by="LineaCotizacion.orden", cascade="all, delete-orphan",
    )


class LineaCotizacion(db.Model):
    __tablename__ = "lineas_cotizacion"

    id = db.Column(db.Integer, primary_key=True)
    version_id = db.Column(db.Integer, db.ForeignKey("versiones_cotizacion.id"), nullable=False)
    orden = db.Column(db.Integer, nullable=False)
    producto_id = db.Column(db.Integer, db.ForeignKey("productos.id"))  # vacío = línea libre
    # Copia del catálogo al momento de cotizar (editable sin tocar el catálogo).
    descripcion = db.Column(db.String(200), nullable=False)
    sublineas = db.Column(db.Text)
    medida = db.Column(db.String(60))
    marca = db.Column(db.String(60))
    modelo = db.Column(db.String(60))
    cantidad = db.Column(db.Numeric(10, 2), nullable=False)
    precio_unitario = db.Column(db.Numeric(12, 2), nullable=False)  # 0 = incluido
    total = db.Column(db.Numeric(12, 2), nullable=False)

    version = db.relationship("VersionCotizacion", back_populates="lineas")
    producto = db.relationship("Producto")


class BorradorCotizacion(db.Model):
    __tablename__ = "borradores_cotizacion"

    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    contenido = db.Column(db.Text, nullable=False, default="{}")  # JSON
    cotizacion_id = db.Column(db.Integer, db.ForeignKey("cotizaciones.id"))  # al editar
    creado_en = db.Column(db.DateTime, default=datetime.utcnow)
    actualizado_en = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    usuario = db.relationship("Usuario")
    cotizacion = db.relationship("Cotizacion")


class ConfiguracionCotizador(db.Model):
    """Una sola fila. Guarda el membrete fuera del repositorio público."""

    __tablename__ = "configuracion_cotizador"

    id = db.Column(db.Integer, primary_key=True)
    lugar = db.Column(db.String(60), nullable=False, default="Guayaquil")
    vigencia_dias_defecto = db.Column(db.Integer, nullable=False, default=VIGENCIA_DIAS_DEFECTO)
    iva_defecto = db.Column(db.Numeric(5, 2), nullable=False, default=IVA_DEFECTO)
    terminos_frecuentes = db.Column(db.Text)  # un término por renglón
    encabezado = db.Column(Imagen)  # PNG del membrete superior
    pie = db.Column(Imagen)  # PNG del pie
    actualizado_en = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @classmethod
    def actual(cls):
        conf = db.session.get(cls, 1)
        if conf is None:
            conf = cls(id=1)
            db.session.add(conf)
            db.session.flush()
        return conf
