import threading
import time
from collections import defaultdict
from datetime import timedelta
from statistics import mean
from flask import g, has_request_context
from sqlalchemy import select
from sqlalchemy.orm import joinedload
from app.utils.fechas import hoy_ecuador
from app import db
from app.models.maintenance import DetalleMantenimiento, Mantenimiento
from app.models.equipment import EquipoInstalado, TipoEquipo, TipoEquipoComponente


URGENCIA_VENCIDO = "vencido"
URGENCIA_PROXIMO = "proximo"
URGENCIA_EN_PLAZO = "en_plazo"

UMBRAL_ALERTA_DIAS = 15
MAXIMO_URGENTES_INICIO = 8


def _get_historial_reemplazos_map():
    """
    Mapa request-scoped {(equipo_id, componente_id): [fecha_ordenada, ...]}
    con todos los reemplazos válidos del sistema. Pre-cargado en 1 query.
    Sustituye las ~20.000 queries de _intervalo_efectivo por una sola.
    Fuera de contexto de request (CLI/tests) retorna None y los callers
    caen al query per-call.
    """
    if not has_request_context():
        return None

    cached = getattr(g, "_historial_reemplazos", None)
    if cached is not None:
        return cached

    stmt = (
        select(
            Mantenimiento.equipo_id,
            DetalleMantenimiento.componente_id,
            Mantenimiento.fecha,
        )
        .select_from(DetalleMantenimiento)
        .join(Mantenimiento)
        .where(
            Mantenimiento.completado == True,
            Mantenimiento.motivo_anulacion == None,
            DetalleMantenimiento.accion == "reemplazo",
        )
        .order_by(Mantenimiento.fecha)
    )

    mapa = defaultdict(list)
    for equipo_id, componente_id, fecha in db.session.execute(stmt).all():
        mapa[(equipo_id, componente_id)].append(fecha)

    g._historial_reemplazos = mapa
    return mapa


def _intervalo_efectivo(equipo, componente):
    """
    Retorna (intervalo_dias, fuente, ultima_fecha_reemplazo).
    fuente='historico' si ≥ 2 ciclos con desviación ≤ 50% del nominal; 'nominal' si no.
    ultima_fecha_reemplazo es el date del último reemplazo filtrado, o None si no hay.
    """
    intervalo_nominal = componente.intervalo_nominal * 30

    mapa = _get_historial_reemplazos_map()
    if mapa is not None:
        fechas = list(mapa.get((equipo.id, componente.id), []))
    else:
        stmt = (
            select(DetalleMantenimiento)
            .join(Mantenimiento)
            .where(
                Mantenimiento.equipo_id == equipo.id,
                Mantenimiento.completado == True,
                Mantenimiento.motivo_anulacion == None,
                DetalleMantenimiento.componente_id == componente.id,
                DetalleMantenimiento.accion == "reemplazo",
            )
            .order_by(Mantenimiento.fecha)
        )
        historial = db.session.execute(stmt).scalars().all()
        fechas = [d.mantenimiento.fecha for d in historial]

    if equipo.fecha_reactivacion:
        fechas = [f for f in fechas if f >= equipo.fecha_reactivacion]

    ultima = fechas[-1] if fechas else None

    if len(fechas) >= 2 and intervalo_nominal > 0:
        ciclos_dias = [(fechas[i + 1] - fechas[i]).days for i in range(len(fechas) - 1)]
        intervalo_real = int(mean(ciclos_dias))
        if abs(intervalo_real - intervalo_nominal) / intervalo_nominal <= 0.5:
            return intervalo_real, "historico", ultima

    return intervalo_nominal, "nominal", ultima


def calcular_vencimientos(equipo, fecha_ref=None):
    """
    Retorna una lista de dicts con la proyección por componente:
    {
        componente, fecha_proyectada, urgencia, dias_restantes,
        intervalo_usado, fuente ('historico' | 'nominal')
    }
    fecha_ref permite proyectar al futuro (planificación). Por defecto: hoy.
    """
    resultados = []
    hoy = fecha_ref or hoy_ecuador()

    for tec in equipo.tipo_equipo.componentes:
        comp = tec.componente

        intervalo_dias, fuente, ultima_reemplazo = _intervalo_efectivo(equipo, comp)

        fecha_base = equipo.fecha_instalacion
        if equipo.fecha_reactivacion:
            fecha_base = max(equipo.fecha_instalacion, equipo.fecha_reactivacion)

        ultima_fecha = ultima_reemplazo if ultima_reemplazo is not None else fecha_base
        fecha_proyectada = ultima_fecha + timedelta(days=intervalo_dias)
        dias_restantes = (fecha_proyectada - hoy).days

        if dias_restantes < 0:
            urgencia = URGENCIA_VENCIDO
        elif dias_restantes <= UMBRAL_ALERTA_DIAS:
            urgencia = URGENCIA_PROXIMO
        else:
            urgencia = URGENCIA_EN_PLAZO

        resultados.append({
            "componente": comp,
            "fecha_proyectada": fecha_proyectada,
            "urgencia": urgencia,
            "dias_restantes": dias_restantes,
            "intervalo_usado": intervalo_dias,
            "fuente": fuente,
        })

    orden = {URGENCIA_VENCIDO: 0, URGENCIA_PROXIMO: 1, URGENCIA_EN_PLAZO: 2}
    resultados.sort(key=lambda x: (orden[x["urgencia"]], x["dias_restantes"]))
    return resultados


def calcular_proximo_componente(equipo, componente, fecha_intervencion):
    """
    Calcula la fecha de próximo mantenimiento para un componente específico
    al momento de registrar una intervención. Excluye la intervención actual
    (aún no commiteada) del cálculo del promedio histórico.

    Retorna un objeto date.
    """
    intervalo_dias, _fuente, _ultima = _intervalo_efectivo(equipo, componente)
    return fecha_intervencion + timedelta(days=intervalo_dias)


def get_equipos_criticos(zona_id=None, urgencia=None, cliente_id=None, with_detail=True):
    """
    Retorna lista de dicts para todos los equipos activos que tienen al menos
    un componente vencido o próximo a vencer.

    Carga relaciones con joinedload para evitar N+1 queries.
    Filtra opcionalmente por zona_id y/o urgencia ('vencido' | 'proximo').

    with_detail=False omite el joinedload de zona y cliente: el dashboard y el
    badge del navbar solo cuentan (urgencia_maxima), no acceden a esas
    relaciones, y cargarlas para 2000 equipos infla la hidratación ORM ~27%.
    La vista /criticos sí las muestra, así que usa el default (True).

    Cada dict:
    {
        equipo, urgencia_maxima, dias_min, componentes_criticos: [
            {componente, fecha_proyectada, urgencia, dias_restantes}
        ]
    }
    """
    # Cache request-scoped: dashboard view y context_processor (navbar) llaman
    # a esta función en el mismo request. Sin cache, con 2000 equipos se
    # duplican ~10.000 queries del motor predictivo por request.
    cache = None
    if has_request_context():
        cache = getattr(g, "_equipos_criticos_cache", None)
        if cache is None:
            cache = {}
            g._equipos_criticos_cache = cache
        cache_key = (zona_id, urgencia, cliente_id)
        if cache_key in cache:
            return cache[cache_key]

    orden_urgencia = {URGENCIA_VENCIDO: 0, URGENCIA_PROXIMO: 1, URGENCIA_EN_PLAZO: 2}

    opciones = [
        joinedload(EquipoInstalado.tipo_equipo)
            .joinedload(TipoEquipo.componentes)
            .joinedload(TipoEquipoComponente.componente),
    ]
    if with_detail:
        opciones.append(joinedload(EquipoInstalado.zona))
        opciones.append(joinedload(EquipoInstalado.cliente))

    stmt = (
        select(EquipoInstalado)
        .where(EquipoInstalado.activo == True)
        .options(*opciones)
    )
    if zona_id:
        stmt = stmt.where(EquipoInstalado.zona_id == zona_id)
    if cliente_id:
        stmt = stmt.where(EquipoInstalado.cliente_id == cliente_id)

    equipos = db.session.execute(stmt).unique().scalars().all()

    resultado = []
    for equipo in equipos:
        vencimientos = calcular_vencimientos(equipo)
        criticos = [
            v for v in vencimientos
            if v["urgencia"] in (URGENCIA_VENCIDO, URGENCIA_PROXIMO)
        ]
        if not criticos:
            continue

        if urgencia and urgencia in (URGENCIA_VENCIDO, URGENCIA_PROXIMO):
            if not any(v["urgencia"] == urgencia for v in criticos):
                continue

        urgencia_maxima = min(criticos, key=lambda v: orden_urgencia[v["urgencia"]])["urgencia"]
        dias_min = min(v["dias_restantes"] for v in criticos)

        resultado.append({
            "equipo": equipo,
            "urgencia_maxima": urgencia_maxima,
            "dias_min": dias_min,
            "componentes_criticos": criticos,
        })

    resultado.sort(key=lambda x: (orden_urgencia[x["urgencia_maxima"]], x["dias_min"]))

    if cache is not None:
        cache[cache_key] = resultado
    return resultado


# Caché cross-request del resumen global del dashboard. La caché request-scoped
# (flask.g de get_equipos_criticos) no ayuda bajo carga: cada request rehidrata
# los 2000 equipos, y 5 dashboards concurrentes sobre los pocos workers de PA
# multiplicaban la latencia (era el cuello de C1). Aquí el panorama se calcula
# una vez y se comparte entre requests.
_RESUMEN_TTL_SEGUNDOS = 60
_resumen_lock = threading.Lock()
_resumen_estado = (None, 0.0)  # (resumen_dict, monotonic_ts); tupla inmutable -> swap atómico bajo GIL


def invalidar_cache_resumen_global():
    """
    Invalida la caché del resumen global. Llamar tras escribir lo que cambia el
    panorama (mantenimientos y equipos). La caché es POR PROCESO: en el modelo
    multi-proceso de PythonAnywhere esta invalidación solo refresca el proceso que
    atendió la escritura; el TTL corto acota el desfase en los demás procesos.
    """
    global _resumen_estado
    _resumen_estado = (None, 0.0)


def get_resumen_global(force_refresh=False):
    """
    Resumen global de equipos críticos para el dashboard (vista sin zona) y el
    badge del navbar: {"vencidos", "proximos", "total"}.

    Caché cross-request con TTL corto + invalidación en escritura. Se cachea el
    resumen DERIVADO (enteros), no la lista de objetos ORM: estos quedarían
    detached al cerrarse la sesión por request. El detalle (/criticos) se mantiene
    live con get_equipos_criticos().

    Lock single-flight: si la caché está fría/expirada y llegan varias requests a
    la vez, solo una recomputa (~coste single-user) y las demás esperan ese único
    cómputo, en vez de recomputar todas en paralelo (evita el cache stampede).
    """
    global _resumen_estado
    if not force_refresh:
        resumen, ts = _resumen_estado
        if resumen is not None and (time.monotonic() - ts) < _RESUMEN_TTL_SEGUNDOS:
            return resumen
    with _resumen_lock:
        resumen, ts = _resumen_estado
        if not force_refresh and resumen is not None and (time.monotonic() - ts) < _RESUMEN_TTL_SEGUNDOS:
            return resumen
        criticos = get_equipos_criticos(with_detail=False)
        resumen = {
            "vencidos": sum(1 for i in criticos if i["urgencia_maxima"] == URGENCIA_VENCIDO),
            "proximos": sum(1 for i in criticos if i["urgencia_maxima"] == URGENCIA_PROXIMO),
            "total": len(criticos),
            # Los más urgentes para el inicio (#53): datos sueltos, no objetos ORM.
            "urgentes": [
                {
                    "equipo_id": i["equipo"].id,
                    "urgencia": i["urgencia_maxima"],
                    "componente": i["componentes_criticos"][0]["componente"].nombre,
                    "dias": i["componentes_criticos"][0]["dias_restantes"],
                }
                for i in criticos[:MAXIMO_URGENTES_INICIO]
            ],
        }
        _resumen_estado = (resumen, time.monotonic())
        return resumen
