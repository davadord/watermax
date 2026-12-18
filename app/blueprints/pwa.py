"""
App instalable (RF-17, sprint 5): manifest web, service worker y
/.well-known/assetlinks.json para la Trusted Web Activity que arma Bubblewrap.

assetlinks.json une el APK con el dominio; sin él, Android muestra la barra
del navegador. Sus datos salen de variables de entorno, no del repositorio:

    TWA_PACKAGE_NAME          p. ej. ec.watermax.cotizador
    TWA_SHA256_FINGERPRINTS   huella(s) SHA-256 de la llave de firma, separadas por coma
"""
import json
import os
import re

from flask import Blueprint, Response, abort, current_app, render_template, url_for

pwa_bp = Blueprint("pwa", __name__)

COLOR_TEMA = "#0b5f86"
_HUELLA = re.compile(r"^([0-9A-F]{2}:){31}[0-9A-F]{2}$")


@pwa_bp.route("/manifest.webmanifest")
def manifest():
    datos = {
        "name": "Cotizador Watermax",
        "short_name": "Cotizador",
        "description": "Cotizaciones de purificadores en una sola pantalla.",
        "lang": "es",
        "start_url": url_for("cotizador.nueva") + "?origen=app",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#f6f8fb",
        "theme_color": COLOR_TEMA,
        "icons": [
            {"src": url_for("static", filename=f"icons/cotizador-{t}.png"),
             "sizes": f"{t}x{t}", "type": "image/png", "purpose": "any"}
            for t in (192, 512)
        ] + [
            {"src": url_for("static", filename=f"icons/cotizador-maskable-{t}.png"),
             "sizes": f"{t}x{t}", "type": "image/png", "purpose": "maskable"}
            for t in (192, 512)
        ],
    }
    return Response(json.dumps(datos, ensure_ascii=False), mimetype="application/manifest+json")


@pwa_bp.route("/sw.js")
def service_worker():
    # Se sirve desde la raíz para que su alcance cubra toda la app.
    respuesta = Response(render_template("pwa/sw.js", offline=url_for("pwa.offline")),
                         mimetype="application/javascript")
    respuesta.headers["Cache-Control"] = "no-cache"
    respuesta.headers["Service-Worker-Allowed"] = "/"
    return respuesta


@pwa_bp.route("/offline")
def offline():
    return render_template("pwa/offline.html")


def huellas_configuradas():
    texto = os.environ.get("TWA_SHA256_FINGERPRINTS", "")
    huellas = [h.strip().upper() for h in texto.split(",") if h.strip()]
    validas = [h for h in huellas if _HUELLA.match(h)]
    if len(validas) != len(huellas):
        current_app.logger.warning("TWA_SHA256_FINGERPRINTS tiene huellas con formato inválido.")
    return validas


@pwa_bp.route("/.well-known/assetlinks.json")
def assetlinks():
    paquete = os.environ.get("TWA_PACKAGE_NAME", "").strip()
    huellas = huellas_configuradas()
    if not paquete or not huellas:
        abort(404)
    datos = [{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": paquete,
            "sha256_cert_fingerprints": huellas,
        },
    }]
    return Response(json.dumps(datos, indent=2), mimetype="application/json")
