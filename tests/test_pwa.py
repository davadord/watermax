"""
Pruebas del sprint 5: manifest, service worker y assetlinks.json del APK.
"""
import json

HUELLA = ":".join(["AB"] * 32)


def test_manifest_apunta_al_cotizador(app):
    r = app.test_client().get("/manifest.webmanifest")
    assert r.status_code == 200 and r.mimetype == "application/manifest+json"
    datos = json.loads(r.data)
    assert datos["start_url"].startswith("/cotizador/")
    assert datos["display"] == "standalone"
    tamanos = {(i["sizes"], i["purpose"]) for i in datos["icons"]}
    assert ("512x512", "maskable") in tamanos and ("192x192", "any") in tamanos
    for icono in datos["icons"]:
        assert app.test_client().get(icono["src"]).status_code == 200


def test_service_worker_desde_la_raiz(app):
    r = app.test_client().get("/sw.js")
    assert r.status_code == 200 and r.mimetype == "application/javascript"
    assert r.headers["Service-Worker-Allowed"] == "/"
    assert "/offline" in r.get_data(as_text=True)
    assert app.test_client().get("/offline").status_code == 200


def test_paginas_enlazan_el_manifest(app):
    html = app.test_client().get("/auth/login").get_data(as_text=True)
    assert 'rel="manifest"' in html and "serviceWorker" in html


def test_assetlinks_sin_configurar_da_404(app, monkeypatch):
    monkeypatch.delenv("TWA_PACKAGE_NAME", raising=False)
    monkeypatch.delenv("TWA_SHA256_FINGERPRINTS", raising=False)
    assert app.test_client().get("/.well-known/assetlinks.json").status_code == 404


def test_assetlinks_desde_variables_de_entorno(app, monkeypatch):
    monkeypatch.setenv("TWA_PACKAGE_NAME", "ec.watermax.cotizador")
    monkeypatch.setenv("TWA_SHA256_FINGERPRINTS", f" {HUELLA.lower()} , no-es-huella")
    r = app.test_client().get("/.well-known/assetlinks.json")
    assert r.status_code == 200 and r.mimetype == "application/json"
    datos = json.loads(r.data)
    assert datos[0]["relation"] == ["delegate_permission/common.handle_all_urls"]
    assert datos[0]["target"]["package_name"] == "ec.watermax.cotizador"
    assert datos[0]["target"]["sha256_cert_fingerprints"] == [HUELLA]
