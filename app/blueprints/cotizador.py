"""
Blueprint del Cotizador.
Sprint 1: catálogo de productos (RF-02, RF-03).
Sprint 2: pantalla única con htmx y borrador automático (RF-04 a RF-10).

Acceso: roles propietario y administrativo (Carlos y sus hijas, cada uno con
su cuenta; decisión del 18-dic-2026). Los técnicos no cotizan.
"""
from flask import (
    Blueprint, Response, abort, flash, redirect, render_template, request, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_, select, update

from app import db
from app.models.client import Cliente
from app.models.cotizacion import (
    ConfiguracionCotizador, Cotizacion, FotoProducto, Producto, VersionCotizacion,
)
from app.services import borrador_service as bs
from app.services.calculo_cotizacion import formato_dinero
from app.services.catalogo_service import (
    FotoInvalida, codigo_en_uso, leer_precio, normalizar_codigo, reducir_foto,
    productos_mas_usados, sugerir_codigo,
)
from app.utils.decorators import role_required

cotizador_bp = Blueprint("cotizador", __name__)

ROLES_COTIZADOR = ("propietario", "administrativo")
TAMANO_MAXIMO_FOTO = 15 * 1024 * 1024  # 15 MB antes de reducir (fotos del celular)


@cotizador_bp.route("/productos")
@login_required
@role_required(*ROLES_COTIZADOR)
def productos():
    q = request.args.get("q", "").strip()
    ver = request.args.get("ver", "activos")
    consulta = select(Producto)
    if ver != "todos":
        consulta = consulta.where(Producto.activo.is_(True))
    if q:
        patron = f"%{q}%"
        consulta = consulta.where(or_(
            Producto.nombre.ilike(patron),
            Producto.codigo.ilike(patron),
            Producto.marca.ilike(patron),
            Producto.modelo.ilike(patron),
        ))
    # Fijados primero (por su orden), luego alfabético.
    consulta = consulta.order_by(
        Producto.orden_fijado.is_(None), Producto.orden_fijado, Producto.nombre
    )
    lista = db.session.execute(consulta).scalars().all()
    return render_template("cotizador/productos.html", productos=lista, q=q, ver=ver)


@cotizador_bp.route("/productos/nuevo", methods=["GET", "POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def nuevo_producto():
    if request.method == "POST":
        producto = Producto()
        if _guardar_producto(producto):
            db.session.add(producto)
            db.session.commit()
            flash(f"Producto {producto.codigo} creado.", "success")
            return redirect(url_for("cotizador.productos"))
        db.session.rollback()
    return render_template("cotizador/producto_form.html", producto=None)


@cotizador_bp.route("/productos/<int:id>/editar", methods=["GET", "POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def editar_producto(id):
    producto = db.session.get(Producto, id)
    if not producto:
        flash("Producto no encontrado.", "danger")
        return redirect(url_for("cotizador.productos"))
    if request.method == "POST":
        if _guardar_producto(producto):
            db.session.commit()
            flash(f"Producto {producto.codigo} actualizado.", "success")
            return redirect(url_for("cotizador.productos"))
        db.session.rollback()
    return render_template("cotizador/producto_form.html", producto=producto)


@cotizador_bp.route("/productos/<int:id>/estado", methods=["POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def cambiar_estado_producto(id):
    """Desactivar en vez de borrar: las cotizaciones guardan su referencia."""
    producto = db.session.get(Producto, id)
    if not producto:
        flash("Producto no encontrado.", "danger")
        return redirect(url_for("cotizador.productos"))
    producto.activo = not producto.activo
    db.session.commit()
    estado = "reactivado" if producto.activo else "desactivado"
    flash(f"Producto {producto.codigo} {estado}.", "success")
    return redirect(url_for("cotizador.productos", ver=request.args.get("ver", "activos")))


@cotizador_bp.route("/productos/<int:id>/foto")
@login_required
@role_required(*ROLES_COTIZADOR)
def foto_producto(id):
    foto = db.session.execute(
        select(FotoProducto).where(FotoProducto.producto_id == id)
    ).scalars().first()
    if not foto:
        abort(404)
    respuesta = Response(foto.contenido, mimetype=foto.tipo_contenido)
    respuesta.headers["Cache-Control"] = "private, max-age=86400"
    return respuesta


def _guardar_producto(producto):
    """Valida el formulario y copia los datos al producto. True si quedó listo."""
    form = request.form
    nombre = form.get("nombre", "").strip()
    if not nombre:
        flash("El nombre es obligatorio.", "danger")
        return False

    codigo = normalizar_codigo(form.get("codigo", ""))
    if not codigo:
        codigo = sugerir_codigo(nombre, excluir_id=producto.id)
    if codigo_en_uso(codigo, excluir_id=producto.id):
        flash(f"El código {codigo} ya lo usa otro producto.", "danger")
        return False

    try:
        precio = leer_precio(form.get("precio_referencia"))
    except ValueError as exc:
        flash(str(exc), "danger")
        return False

    orden = form.get("orden_fijado", "").strip()
    if orden and (not orden.isdigit() or int(orden) < 1):
        flash("El orden en «más usados» debe ser un número desde 1.", "danger")
        return False

    archivo = request.files.get("foto")
    datos_foto = None
    if archivo and archivo.filename:
        datos = archivo.read(TAMANO_MAXIMO_FOTO + 1)
        if len(datos) > TAMANO_MAXIMO_FOTO:
            flash("La foto pesa más de 15 MB.", "danger")
            return False
        try:
            datos_foto = reducir_foto(datos)
        except FotoInvalida as exc:
            flash(str(exc), "danger")
            return False

    producto.codigo = codigo
    producto.nombre = nombre
    producto.sublineas = form.get("sublineas", "").strip() or None
    producto.medida = form.get("medida", "").strip() or None
    producto.marca = form.get("marca", "").strip() or None
    producto.modelo = form.get("modelo", "").strip() or None
    producto.precio_referencia = precio
    producto.orden_fijado = int(orden) if orden else None

    if form.get("quitar_foto") and producto.foto:
        # Las cotizaciones que usaban esta foto quedan sin foto (no se rompen).
        db.session.execute(
            update(VersionCotizacion)
            .where(VersionCotizacion.foto_producto_id == producto.foto.id)
            .values(foto_producto_id=None)
        )
        producto.foto = None
    if datos_foto:
        if producto.foto:
            producto.foto.contenido = datos_foto
        else:
            producto.foto = FotoProducto(contenido=datos_foto, tipo_contenido="image/jpeg")
    return True


# ── Sprint 2: pantalla única ───────────────────────────────────────────────
#
# Cada toque llama al servidor con htmx; el servidor cambia el borrador, lo
# guarda y devuelve el pedazo de pantalla que cambió. Los totales se calculan
# solo aquí (calculo_cotizacion), así hay una sola fuente de verdad.

@cotizador_bp.app_template_filter("dinero")
def _filtro_dinero(valor):
    return formato_dinero(valor)


def _contexto(datos):
    cliente = db.session.get(Cliente, datos["cliente_id"]) if datos.get("cliente_id") else None
    return {
        "datos": datos,
        "cliente": cliente,
        "totales": bs.totales(datos),
        "fotos": bs.fotos_disponibles(datos),
        "faltan": (["el cliente"] if cliente is None else [])
                  + (["al menos un producto"] if not datos["lineas"] else []),
    }


def _borrador():
    borrador = bs.borrador_de(current_user.id)
    return borrador, bs.leer(borrador)


def _responder(plantilla, datos, **extra):
    """Devuelve el fragmento pedido y, fuera de banda, los totales actualizados."""
    contexto = _contexto(datos) | extra
    html = render_template(plantilla, **contexto)
    if plantilla != "cotizador/_totales.html":
        html += render_template("cotizador/_totales.html", oob=True, **contexto)
    if plantilla == "cotizador/_lineas.html":
        html += render_template("cotizador/_fotos.html", oob=True, **contexto)
    return html


def _sugeridos(q=""):
    if q:
        patron = f"%{q}%"
        return db.session.execute(
            select(Producto).where(Producto.activo.is_(True), or_(
                Producto.nombre.ilike(patron), Producto.codigo.ilike(patron),
                Producto.modelo.ilike(patron), Producto.marca.ilike(patron),
            )).order_by(Producto.orden_fijado.is_(None), Producto.orden_fijado, Producto.nombre)
            .limit(12)
        ).scalars().all()
    lista = productos_mas_usados(limite=8)
    if len(lista) < 8:  # catálogo nuevo: completa con los demás activos
        ids = [p.id for p in lista]
        consulta = select(Producto).where(Producto.activo.is_(True)).order_by(Producto.nombre)
        if ids:
            consulta = consulta.where(Producto.id.not_in(ids))
        lista += db.session.execute(consulta.limit(8 - len(lista))).scalars().all()
    return lista


@cotizador_bp.route("/")
@login_required
@role_required(*ROLES_COTIZADOR)
def nueva():
    _, datos = _borrador()
    return render_template(
        "cotizador/nueva.html",
        sugeridos=_sugeridos(),
        recientes=bs.clientes_recientes(),
        terminos=bs.terminos_frecuentes(),
        hoy=bs.hoy_ecuador(),
        **_contexto(datos),
    )


@cotizador_bp.route("/clientes/buscar")
@login_required
@role_required(*ROLES_COTIZADOR)
def buscar_clientes():
    q = request.args.get("q", "").strip()
    lista = bs.buscar_clientes(q) if q else bs.clientes_recientes()
    return render_template("cotizador/_clientes_resultados.html", clientes=lista, q=q)


@cotizador_bp.route("/borrador/cliente", methods=["POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def elegir_cliente():
    borrador, datos = _borrador()
    cliente_id = request.form.get("cliente_id", "")
    cliente = db.session.get(Cliente, int(cliente_id)) if cliente_id.isdigit() else None
    datos["cliente_id"] = cliente.id if cliente and cliente.activo else None
    bs.guardar(borrador, datos)
    return _responder("cotizador/_cliente.html", datos, recientes=bs.clientes_recientes())


@cotizador_bp.route("/borrador/cliente/nuevo", methods=["POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def crear_cliente():
    borrador, datos = _borrador()
    try:
        cliente = bs.crear_cliente_rapido(request.form.get("nombre", ""))
    except ValueError:
        return _responder("cotizador/_cliente.html", datos, recientes=bs.clientes_recientes())
    datos["cliente_id"] = cliente.id
    bs.guardar(borrador, datos)
    return _responder("cotizador/_cliente.html", datos)


@cotizador_bp.route("/productos/buscar")
@login_required
@role_required(*ROLES_COTIZADOR)
def buscar_productos():
    q = request.args.get("q", "").strip()
    return render_template("cotizador/_productos_resultados.html", sugeridos=_sugeridos(q), q=q)


@cotizador_bp.route("/borrador/lineas", methods=["POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def agregar_linea():
    borrador, datos = _borrador()
    producto_id = request.form.get("producto_id", "")
    if producto_id.isdigit():
        producto = db.session.get(Producto, int(producto_id))
        if producto and producto.activo:
            bs.agregar_producto(datos, producto)
    else:
        bs.agregar_libre(datos, request.form.get("descripcion"), request.form.get("precio"))
    bs.guardar(borrador, datos)
    return _responder("cotizador/_lineas.html", datos)


@cotizador_bp.route("/borrador/lineas/<int:indice>", methods=["POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def cambiar_linea(indice):
    borrador, datos = _borrador()
    accion = request.form.get("accion")
    if accion == "mas":
        bs.cambiar_cantidad(datos, indice, delta=1)
    elif accion == "menos":
        bs.cambiar_cantidad(datos, indice, delta=-1)
    elif accion == "quitar":
        bs.quitar_linea(datos, indice)
    else:
        if "precio" in request.form:
            bs.cambiar_precio(datos, indice, request.form["precio"])
        if "descripcion" in request.form or "sublineas" in request.form:
            bs.cambiar_texto_linea(datos, indice, request.form.get("descripcion"),
                                   request.form.get("sublineas"))
        if "cantidad" in request.form:
            bs.cambiar_cantidad(datos, indice, valor=request.form["cantidad"])
    bs.guardar(borrador, datos)
    return _responder("cotizador/_lineas.html", datos)


@cotizador_bp.route("/borrador/datos", methods=["POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def cambiar_datos():
    borrador, datos = _borrador()
    bs.cambiar_datos(datos, request.form)
    bs.guardar(borrador, datos)
    return _responder("cotizador/_totales.html", datos)


@cotizador_bp.route("/borrador/descartar", methods=["POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def descartar_borrador():
    borrador, _ = _borrador()
    bs.descartar(borrador)
    flash("Empezaste una cotización nueva.", "info")
    destino = url_for("cotizador.nueva")
    if request.headers.get("HX-Request"):
        return Response(status=204, headers={"HX-Redirect": destino})
    return redirect(destino)


# ── Sprint 3: generar, PDF y compartir ─────────────────────────────────────

from app.services import cotizacion_service  # noqa: E402
from app.services.pdf_cotizacion import generar_pdf  # noqa: E402

TAMANO_MAXIMO_MEMBRETE = 5 * 1024 * 1024


def _cotizacion_o_404(id):
    cotizacion = db.session.get(Cotizacion, id)
    if cotizacion is None or cotizacion.version_vigente is None:
        abort(404)
    return cotizacion


@cotizador_bp.route("/generar", methods=["POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def generar():
    borrador, datos = _borrador()
    try:
        cotizacion = cotizacion_service.generar(borrador, current_user.id)
    except cotizacion_service.NoSePuedeGenerar as exc:
        flash(str(exc), "warning")
        destino = url_for("cotizador.nueva")
    else:
        destino = url_for("cotizador.lista", id=cotizacion.id)
    if request.headers.get("HX-Request"):
        return Response(status=204, headers={"HX-Redirect": destino})
    return redirect(destino)


@cotizador_bp.route("/<int:id>")
@login_required
@role_required(*ROLES_COTIZADOR)
def lista(id):
    cotizacion = _cotizacion_o_404(id)
    return render_template("cotizador/lista.html", cotizacion=cotizacion,
                           version=cotizacion.version_vigente)


def _nombre_pdf(cotizacion):
    return f"COT-{cotizacion.numero}.pdf"


@cotizador_bp.route("/<int:id>/pdf")
@login_required
@role_required(*ROLES_COTIZADOR)
def pdf(id):
    cotizacion = _cotizacion_o_404(id)
    contenido = generar_pdf(cotizacion, cotizacion.version_vigente, ConfiguracionCotizador.actual())
    modo = "attachment" if request.args.get("descargar") else "inline"
    return Response(contenido, mimetype="application/pdf", headers={
        "Content-Disposition": f'{modo}; filename="{_nombre_pdf(cotizacion)}"',
        "Cache-Control": "private, no-store",
    })


@cotizador_bp.route("/configuracion", methods=["GET", "POST"])
@login_required
@role_required(*ROLES_COTIZADOR)
def configuracion():
    conf = ConfiguracionCotizador.actual()
    if request.method == "POST":
        conf.lugar = (request.form.get("lugar") or "Guayaquil").strip()[:60]
        try:
            conf.vigencia_dias_defecto = min(max(int(request.form.get("vigencia_dias_defecto", 15)), 1), 365)
            conf.iva_defecto = min(max(leer_precio(request.form.get("iva_defecto")) or 0, 0), 100)
        except ValueError:
            flash("Revisa la vigencia y el IVA: deben ser números.", "danger")
            return render_template("cotizador/configuracion.html", conf=conf), 400
        conf.terminos_frecuentes = (request.form.get("terminos_frecuentes") or "").strip() or None
        for campo in ("encabezado", "pie"):
            archivo = request.files.get(campo)
            if archivo and archivo.filename:
                datos = archivo.read(TAMANO_MAXIMO_MEMBRETE + 1)
                if len(datos) > TAMANO_MAXIMO_MEMBRETE or not _es_imagen(datos):
                    flash(f"La imagen del {campo} no es válida o pesa más de 5 MB.", "danger")
                    return render_template("cotizador/configuracion.html", conf=conf), 400
                setattr(conf, campo, datos)
            elif request.form.get(f"quitar_{campo}"):
                setattr(conf, campo, None)
        db.session.commit()
        flash("Configuración guardada.", "success")
        return redirect(url_for("cotizador.configuracion"))
    return render_template("cotizador/configuracion.html", conf=conf)


def _es_imagen(datos):
    from PIL import Image, UnidentifiedImageError
    import io
    try:
        Image.open(io.BytesIO(datos)).verify()
        return True
    except (UnidentifiedImageError, OSError, SyntaxError):
        return False


@cotizador_bp.route("/configuracion/<campo>.png")
@login_required
@role_required(*ROLES_COTIZADOR)
def imagen_membrete(campo):
    if campo not in ("encabezado", "pie"):
        abort(404)
    datos = getattr(ConfiguracionCotizador.actual(), campo)
    if not datos:
        abort(404)
    return Response(datos, mimetype="image/png", headers={"Cache-Control": "private, no-store"})
