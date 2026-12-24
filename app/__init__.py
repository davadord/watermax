from flask import Flask, render_template
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect

from config import config

db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()
csrf = CSRFProtect()

login_manager.login_view = "auth.login"
login_manager.login_message = "Inicia sesión para acceder a esta página."
login_manager.login_message_category = "warning"


def create_app(config_name="default"):
    app = Flask(__name__)
    app.config.from_object(config[config_name])

    if config_name == "production":
        missing = [v for v in ("SECRET_KEY", "SQLALCHEMY_DATABASE_URI") if not app.config.get(v)]
        if missing:
            raise RuntimeError(
                f"Variables de entorno no configuradas: {', '.join(missing)}. "
                "Defínelas antes de iniciar la aplicación."
            )

    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    from app.blueprints.auth import auth_bp
    from app.blueprints.admin import admin_bp
    from app.blueprints.maintenance import maintenance_bp
    from app.blueprints.reports import reports_bp
    from app.blueprints.cotizador import cotizador_bp
    from app.blueprints.enlace import enlace_bp
    from app.blueprints.pwa import pwa_bp

    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(maintenance_bp, url_prefix="/maintenance")
    app.register_blueprint(reports_bp, url_prefix="/reports")
    app.register_blueprint(cotizador_bp, url_prefix="/cotizador")
    app.register_blueprint(enlace_bp, url_prefix="/c")  # enlace público, sin login
    app.register_blueprint(pwa_bp)  # manifest, service worker y assetlinks (APK)

    from app.utils.telefonos import telefono_internacional, telefono_whatsapp
    app.add_template_filter(telefono_internacional)
    app.add_template_filter(telefono_whatsapp)

    @app.after_request
    def cabeceras_seguridad(respuesta):
        """Cabeceras de seguridad en todas las páginas (issue #58)."""
        respuesta.headers.setdefault("X-Content-Type-Options", "nosniff")
        respuesta.headers.setdefault("X-Frame-Options", "DENY")
        respuesta.headers.setdefault("Referrer-Policy", "same-origin")
        # El proxy de PythonAnywhere termina el HTTPS, así que request.is_secure
        # no sirve. Los navegadores ignoran HSTS si llega por http.
        if not app.debug and not app.testing:
            respuesta.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return respuesta

    from flask import redirect, url_for
    from flask_login import current_user

    @app.route("/")
    def index():
        return redirect(url_for("reports.dashboard"))

    NAVBAR_REPORTS_ENDPOINTS = {"reports.dashboard", "reports.criticos"}

    @app.context_processor
    def inject_globals():
        from flask import request as _req
        from app.services.prediction_service import get_resumen_global
        is_admin = (
            current_user.is_authenticated
            and getattr(current_user, "rol", None) in ("propietario", "administrativo")
        )
        alertas_count = 0
        if current_user.is_authenticated and _req.endpoint in NAVBAR_REPORTS_ENDPOINTS:
            alertas_count = get_resumen_global()["vencidos"]
        return {"is_admin": is_admin, "alertas_count": alertas_count}

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(e):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    return app
