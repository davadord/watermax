"""
Lógica del catálogo del Cotizador, separada de las vistas para probarla sola.
"""
import io
import re
import unicodedata
from decimal import Decimal, InvalidOperation

from PIL import Image, ImageOps
from sqlalchemy import func, select

from app import db
from app.models.cotizacion import LineaCotizacion, Producto

LADO_MAXIMO_FOTO = 1200  # px (plan, RF-02)
CALIDAD_JPEG = 80
LARGO_MAXIMO_CODIGO = 20

_PALABRAS_VACIAS = {"de", "del", "la", "el", "los", "las", "y", "con", "para", "en", "a", "por"}


class FotoInvalida(ValueError):
    pass


def normalizar_codigo(codigo):
    """Mayúsculas, sin tildes ni espacios; solo letras, dígitos y guiones."""
    texto = unicodedata.normalize("NFKD", codigo or "").encode("ascii", "ignore").decode()
    texto = re.sub(r"[^A-Za-z0-9-]+", "-", texto.strip()).strip("-").upper()
    return re.sub(r"-{2,}", "-", texto)[:LARGO_MAXIMO_CODIGO]


def sugerir_codigo(nombre, excluir_id=None):
    """
    Código corto a partir del nombre: primeras 4 letras de la primera palabra
    más cada palabra que lleve dígitos (modelos, medidas). Si ya existe, agrega
    -2, -3… Ejemplo: «Purificador de agua W13 con UV» → «PURI-W13».
    """
    palabras = [p for p in re.split(r"\s+", (nombre or "").strip()) if p]
    utiles = [p for p in palabras if p.lower() not in _PALABRAS_VACIAS]
    if not utiles:
        return ""
    partes = [utiles[0][:4]] + [p for p in utiles[1:] if re.search(r"\d", p)]
    base = normalizar_codigo("-".join(partes)) or "PROD"
    codigo, n = base, 1
    while codigo_en_uso(codigo, excluir_id):
        n += 1
        sufijo = f"-{n}"
        codigo = base[: LARGO_MAXIMO_CODIGO - len(sufijo)] + sufijo
    return codigo


def codigo_en_uso(codigo, excluir_id=None):
    consulta = select(Producto.id).where(func.upper(Producto.codigo) == codigo.upper())
    if excluir_id is not None:
        consulta = consulta.where(Producto.id != excluir_id)
    return db.session.execute(consulta).first() is not None


def leer_precio(texto):
    """Acepta «20», «20.50» o «20,50». Vacío → None. Inválido o negativo → ValueError."""
    texto = (texto or "").strip().replace("$", "").replace(" ", "")
    if not texto:
        return None
    if "," in texto and "." not in texto:
        texto = texto.replace(",", ".")
    else:
        texto = texto.replace(",", "")
    try:
        valor = Decimal(texto).quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValueError("Precio no válido.") from exc
    if valor < 0:
        raise ValueError("El precio no puede ser negativo.")
    return valor


def reducir_foto(datos):
    """Devuelve la foto como JPEG con su lado mayor en 1200 px como máximo."""
    try:
        imagen = Image.open(io.BytesIO(datos))
        imagen = ImageOps.exif_transpose(imagen)  # respeta la orientación del celular
    except Exception as exc:  # Pillow lanza varios tipos según el formato
        raise FotoInvalida("El archivo no es una imagen válida.") from exc
    if imagen.mode not in ("RGB", "L"):
        fondo = Image.new("RGB", imagen.size, "white")
        imagen = imagen.convert("RGBA")
        fondo.paste(imagen, mask=imagen.split()[-1])
        imagen = fondo
    imagen.thumbnail((LADO_MAXIMO_FOTO, LADO_MAXIMO_FOTO))
    salida = io.BytesIO()
    imagen.convert("RGB").save(salida, "JPEG", quality=CALIDAD_JPEG, optimize=True)
    return salida.getvalue()


def productos_mas_usados(limite=8):
    """
    «Más usados» mixto (RF-03): primero los fijados a mano según su orden,
    luego los más cotizados, sin repetir. Solo productos activos.
    """
    fijados = db.session.execute(
        select(Producto)
        .where(Producto.activo.is_(True), Producto.orden_fijado.is_not(None))
        .order_by(Producto.orden_fijado, Producto.nombre)
        .limit(limite)
    ).scalars().all()
    restantes = limite - len(fijados)
    if restantes <= 0:
        return fijados

    ids_fijados = [p.id for p in fijados]
    uso = func.count(LineaCotizacion.id)
    consulta = (
        select(Producto)
        .join(LineaCotizacion, LineaCotizacion.producto_id == Producto.id)
        .where(Producto.activo.is_(True))
        .group_by(Producto.id)
        .order_by(uso.desc(), Producto.nombre)
        .limit(restantes)
    )
    if ids_fijados:
        consulta = consulta.where(Producto.id.not_in(ids_fijados))
    return fijados + db.session.execute(consulta).scalars().all()
