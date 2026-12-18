"""
Blueprint del Cotizador. Sprint 1: catálogo de productos (RF-02, RF-03).

Acceso: roles propietario y administrativo (Carlos y sus hijas, cada uno con
su cuenta; decisión del 18-dic-2026). Los técnicos no cotizan.
"""
from flask import (
    Blueprint, Response, abort, flash, redirect, render_template, request, url_for,
)
from flask_login import login_required
from sqlalchemy import or_, select

from app import db
from app.models.cotizacion import FotoProducto, Producto
from app.services.catalogo_service import (
    FotoInvalida, codigo_en_uso, leer_precio, normalizar_codigo, reducir_foto,
    sugerir_codigo,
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
        producto.foto = None
    if datos_foto:
        if producto.foto:
            producto.foto.contenido = datos_foto
        else:
            producto.foto = FotoProducto(contenido=datos_foto, tipo_contenido="image/jpeg")
    return True
