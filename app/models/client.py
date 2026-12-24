from app import db
from app.utils.fechas import ahora_utc


class Zona(db.Model):
    __tablename__ = "zonas"

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False, unique=True)
    descripcion = db.Column(db.String(200))

    def __repr__(self):
        return f"<Zona {self.nombre}>"


TIPOS_IDENTIFICADOR = ["Cédula", "RUC", "Pasaporte", "Otro"]


class Cliente(db.Model):
    __tablename__ = "clientes"

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), nullable=False)
    tipo_identificador = db.Column(db.Enum("Cédula", "RUC", "Pasaporte", "Otro"), nullable=False)
    identificador = db.Column(db.String(30), nullable=False, unique=True)
    telefono = db.Column(db.String(20))
    direccion = db.Column(db.String(250))
    email = db.Column(db.String(120))
    activo = db.Column(db.Boolean, default=True)
    creado_en = db.Column(db.DateTime, default=ahora_utc)
    equipos = db.relationship("EquipoInstalado", backref="cliente", lazy=True)

    def __repr__(self):
        return f"<Cliente {self.nombre}>"
