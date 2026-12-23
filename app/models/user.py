import hashlib
import hmac

from flask_login import UserMixin
from app import db, login_manager
import bcrypt


class Usuario(UserMixin, db.Model):
    __tablename__ = "usuarios"

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    rol = db.Column(db.Enum("propietario", "administrativo", "tecnico"), nullable=False)
    activo = db.Column(db.Boolean, default=True)
    intentos_fallidos = db.Column(db.Integer, default=0)
    bloqueado_hasta = db.Column(db.DateTime, nullable=True)

    def set_password(self, password):
        self.password_hash = bcrypt.hashpw(
            password.encode("utf-8"), bcrypt.gensalt()
        ).decode("utf-8")

    def check_password(self, password):
        return bcrypt.checkpw(
            password.encode("utf-8"), self.password_hash.encode("utf-8")
        )

    @property
    def is_active(self):
        """Flask-Login no deja iniciar sesión a un usuario desactivado."""
        return bool(self.activo)

    def _sello_sesion(self):
        """Huella corta del hash de la contraseña: cambia al cambiar la clave."""
        return hashlib.sha256(self.password_hash.encode("utf-8")).hexdigest()[:16]

    def get_id(self):
        # La sesión y la cookie «Recordarme» guardan "id:sello". Si la contraseña
        # cambia, el sello ya no coincide y todas las sesiones abiertas se cierran.
        return f"{self.id}:{self._sello_sesion()}"

    def __repr__(self):
        return f"<Usuario {self.email} [{self.rol}]>"


@login_manager.user_loader
def load_user(user_id):
    """Recupera al usuario de la sesión; None la invalida (issue #45).

    Rechaza sesiones de usuarios desactivados, sesiones abiertas antes de un
    cambio de contraseña y el formato antiguo (solo el id).
    """
    id_str, sep, sello = str(user_id).partition(":")
    if not sep or not id_str.isdigit():
        return None
    usuario = db.session.get(Usuario, int(id_str))
    if usuario is None or not usuario.activo:
        return None
    if not hmac.compare_digest(sello, usuario._sello_sesion()):
        return None
    return usuario
