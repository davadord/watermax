"""Issue #51: listar, editar y anular mantenimientos, y reportes en pantalla y PDF."""
from datetime import timedelta

import pytest

from app import db
from app.blueprints.reports import _equipos_de_zona
from app.models.maintenance import DetalleMantenimiento
from app.services.report_service import (
    get_reporte_cliente, get_reporte_componentes_cambiados, get_reporte_zona,
)
from app.utils.fechas import hoy_ecuador


def _entrar(app, factory, rol="propietario"):
    usuario = factory.usuario(rol=rol)
    cliente = app.test_client()
    cliente.post("/auth/login", data={"email": usuario.email, "password": "secreta123"})
    return cliente


@pytest.fixture
def web(app, factory):
    return _entrar(app, factory)


@pytest.fixture
def datos(factory):
    """Equipo con un reemplazo válido hace 10 días y otro anulado hace 5."""
    hoy = hoy_ecuador()
    filtro = factory.componente("Filtro T33", intervalo_nominal_meses=6)
    equipo = factory.equipo(factory.tipo_equipo("W13", componentes=[filtro]),
                            fecha_instalacion=hoy - timedelta(days=400))
    valido = factory.mantenimiento(equipo, hoy - timedelta(days=10), [(filtro, "reemplazo")])
    anulado = factory.mantenimiento(equipo, hoy - timedelta(days=5), [(filtro, "reemplazo")],
                                    motivo_anulacion="Error")
    return {"hoy": hoy, "filtro": filtro, "equipo": equipo, "valido": valido, "anulado": anulado}


# ── Mantenimientos ─────────────────────────────────────────────────────────

def test_pantallas_de_mantenimientos(web, datos):
    for ruta in ("/maintenance/listado", "/maintenance/nuevo",
                 f"/maintenance/equipo/{datos['equipo'].id}",
                 f"/maintenance/cliente/{datos['equipo'].cliente_id}"):
        assert web.get(ruta).status_code == 200, ruta


def test_editar_reemplaza_los_detalles(web, datos):
    mant, filtro = datos["valido"], datos["filtro"]
    fecha = datos["hoy"] - timedelta(days=3)

    r = web.post(f"/maintenance/{mant.id}/editar", data={
        "fecha": fecha.isoformat(), "observaciones": "Revisado",
        f"accion_{filtro.id}": "limpieza", f"notas_{filtro.id}": "Ok"})

    assert r.status_code == 302
    db.session.expire_all()
    assert (mant.fecha, mant.observaciones) == (fecha, "Revisado")
    assert [(d.accion, d.notas) for d in mant.detalles] == [("limpieza", "Ok")]
    assert db.session.query(DetalleMantenimiento).filter_by(mantenimiento_id=mant.id).count() == 1


def test_editar_sin_componentes_no_guarda(web, datos):
    r = web.post(f"/maintenance/{datos['valido'].id}/editar", data={"fecha": datos["hoy"].isoformat()})

    assert "al menos un componente" in r.get_data(as_text=True)
    assert [d.accion for d in datos["valido"].detalles] == ["reemplazo"]


def test_no_se_edita_un_mantenimiento_anulado(web, datos):
    assert web.get(f"/maintenance/{datos['anulado'].id}/editar").status_code == 302


def test_anular_exige_motivo(web, datos):
    mant = datos["valido"]
    web.post(f"/maintenance/{mant.id}/anular", data={"motivo": " "})
    assert mant.motivo_anulacion is None

    web.post(f"/maintenance/{mant.id}/anular", data={"motivo": "Duplicado"})
    assert mant.motivo_anulacion == "Duplicado"


def test_tecnico_no_puede_anular(app, factory, datos):
    tecnico = _entrar(app, factory, rol="tecnico")

    r = tecnico.post(f"/maintenance/{datos['valido'].id}/anular", data={"motivo": "x"})

    assert r.status_code in (302, 403)
    assert datos["valido"].motivo_anulacion is None


# ── Reportes ───────────────────────────────────────────────────────────────

def test_componentes_cambiados_no_cuenta_anulados(datos):
    hoy, equipo = datos["hoy"], datos["equipo"]
    desde = hoy - timedelta(days=30)

    todo = get_reporte_componentes_cambiados(desde, hoy)
    otra_zona = get_reporte_componentes_cambiados(desde, hoy, zona_id=equipo.zona_id + 99)
    antes = get_reporte_componentes_cambiados(desde, hoy - timedelta(days=20))

    assert todo["total_reemplazos"] == 1
    assert otra_zona["total_reemplazos"] == 0
    assert antes["total_reemplazos"] == 0


def test_reporte_cliente_filtra_fechas_y_anulados(datos):
    cliente_id, hoy = datos["equipo"].cliente_id, datos["hoy"]

    completo = get_reporte_cliente(cliente_id)
    reciente = get_reporte_cliente(cliente_id, desde=hoy - timedelta(days=7))

    assert completo["items"][0]["historial"] == [datos["valido"]]
    assert reciente["items"][0]["historial"] == []


def test_reporte_zona_resume_por_estado(datos, factory):
    equipo = datos["equipo"]
    factory.equipo(equipo.tipo_equipo, zona=equipo.zona,
                   fecha_instalacion=datos["hoy"] - timedelta(days=400))

    completo = get_reporte_zona(equipo.zona_id)
    vencidos = get_reporte_zona(equipo.zona_id, estado="vencido")

    assert completo["resumen"] == {"total": 2, "vencidos": 1, "proximos": 0, "en_plazo": 1}
    assert len(completo["items"]) == 2
    assert len(vencidos["items"]) == 1


def test_pantallas_de_reportes(web, datos):
    equipo = datos["equipo"]
    for ruta in (f"/reports/dashboard?zona_id={equipo.zona_id}&estado=en_plazo",
                 "/reports/componentes-cambiados", "/reports/componentes-cambiados?desde=x&hasta=y",
                 f"/reports/cliente/{equipo.cliente_id}"):
        assert web.get(ruta).status_code == 200, ruta


def test_pdf_de_zona_y_de_cliente(web, datos):
    equipo = datos["equipo"]
    for ruta in (f"/reports/zona/{equipo.zona_id}/pdf", f"/reports/cliente/{equipo.cliente_id}/pdf"):
        r = web.get(ruta)
        assert r.status_code == 200, ruta
        assert r.mimetype == "application/pdf"
        assert r.data.startswith(b"%PDF")


def test_reportes_de_algo_que_no_existe(web):
    assert web.get("/reports/zona/999/pdf").status_code == 404
    assert web.get("/reports/cliente/999").status_code == 404
    assert web.get("/reports/cliente/999/pdf").status_code == 404


def test_inicio_ordena_por_urgencia_y_cuenta_toda_la_zona(web, datos, factory):
    al_dia = datos["equipo"]
    vencido = factory.equipo(al_dia.tipo_equipo, zona=al_dia.zona,
                             cliente=factory.cliente("Cliente Vencido"),
                             fecha_instalacion=datos["hoy"] - timedelta(days=400))

    with web.application.test_request_context():
        filas, resumen = _equipos_de_zona(al_dia.zona_id, datos["hoy"], "")
        en_plazo, resumen_filtrado = _equipos_de_zona(al_dia.zona_id, datos["hoy"], "en_plazo")

    assert [f["equipo"] for f in filas] == [vencido, al_dia]
    assert [f["equipo"] for f in en_plazo] == [al_dia]
    assert resumen == resumen_filtrado == {"vencidos": 1, "proximos": 0, "total": 1}


def test_si_falla_al_editar_se_conservan_los_detalles(web, datos, monkeypatch):
    mant, filtro = datos["valido"], datos["filtro"]

    def falla():
        raise RuntimeError("sin conexión")

    monkeypatch.setattr(db.session, "commit", falla)
    r = web.post(f"/maintenance/{mant.id}/editar",
                 data={"fecha": datos["hoy"].isoformat(), f"accion_{filtro.id}": "limpieza"})

    assert "Error al guardar" in r.get_data(as_text=True)
    assert [d.accion for d in db.session.get(type(mant), mant.id).detalles] == ["reemplazo"]


def test_head_del_formulario_no_guarda(web, datos):
    assert web.head(f"/maintenance/nuevo/{datos['equipo'].id}").status_code == 200
    assert web.head(f"/maintenance/{datos['valido'].id}/editar").status_code == 200
