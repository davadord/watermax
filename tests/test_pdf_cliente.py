"""PDF del reporte de cliente: casos que podrían romper la maquetación (issue #56)."""
import re
from datetime import date, timedelta
from types import SimpleNamespace as N

import pytest

from app.services.pdf_cliente import build_reporte_cliente_pdf

HOY = date(2026, 12, 24)


def _visita(observaciones=None, detalles=1, tecnico="Ana"):
    return N(
        fecha=HOY, tecnico=N(nombre=tecnico) if tecnico else None, observaciones=observaciones,
        detalles=[N(componente=N(nombre=f"Filtro {i}"), accion=accion)
                  for i in range(detalles) for accion in ("reemplazo", "limpieza", "revision")],
    )


def _datos(historial=(), proyeccion=None, sin_equipos=False, **cliente):
    equipo = N(
        tipo_equipo=N(nombre="Ósmosis"), zona=N(nombre="Norte"), numero_serie=None,
        fecha_instalacion=HOY, fecha_reactivacion=HOY,
    )
    if proyeccion is None:
        proyeccion = [
            {"componente": N(nombre="Filtro"), "fecha_proyectada": HOY + timedelta(days=d),
             "dias_restantes": d, "urgencia": u}
            for d, u in ((-3, "vencido"), (0, "proximo"), (90, "en_plazo"))
        ]
    base = dict(nombre="Pérez & Hijos <S.A.>", tipo_identificador="RUC", identificador="099",
                telefono=None, direccion=None, email=None)
    return {
        "cliente": N(**{**base, **cliente}), "fecha_generacion": HOY, "desde": None, "hasta": HOY,
        "items": [] if sin_equipos else
                 [{"equipo": equipo, "historial": list(historial), "proyeccion": proyeccion}],
    }


def _paginas(pdf):
    return len(re.findall(rb"/Type /Page\b", pdf))


@pytest.mark.parametrize("datos", [
    _datos(sin_equipos=True),
    _datos(proyeccion=[]),
    _datos([_visita("A & B <b> 😀 ñ", tecnico=None), _visita(detalles=0)], email="a@b.ec"),
])
def test_caben_en_una_pagina(datos):
    pdf = build_reporte_cliente_pdf(datos)

    assert pdf.startswith(b"%PDF")
    assert _paginas(pdf) == 1


def test_textos_y_tablas_mas_largos_que_una_pagina():
    fila = _datos()["items"][0]["proyeccion"][0]
    visitas = [_visita("palabra " * 3000), _visita(detalles=150)]

    pdf = build_reporte_cliente_pdf(_datos(visitas, proyeccion=[fila] * 80))

    assert _paginas(pdf) > 4


def test_un_fallo_del_pdf_da_503(app, factory, monkeypatch):
    equipo = factory.equipo(factory.tipo_equipo(), HOY)
    usuario = factory.usuario()
    web = app.test_client()
    with web.session_transaction() as sesion:
        sesion["_user_id"] = usuario.get_id()

    def falla(_):
        raise ValueError("x")

    monkeypatch.setattr("app.blueprints.reports.build_reporte_cliente_pdf", falla)
    assert web.get(f"/reports/cliente/{equipo.cliente_id}/pdf").status_code == 503
