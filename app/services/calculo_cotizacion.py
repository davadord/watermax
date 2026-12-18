"""
Cálculo de una cotización (RF-08). Funciones puras, sin base de datos ni Flask,
para probarlas con los totales de las cotizaciones reales.

Orden del cálculo, igual al de las cotizaciones en Word de Watermax:

    suma de líneas − descuento = SUB-TOTAL
    SUB-TOTAL × IVA %          = IVA
    SUB-TOTAL + IVA            = TOTAL

Cada importe se redondea a centavos con «mitad hacia arriba», como la calculadora.
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENTAVO = Decimal("0.01")
CIEN = Decimal("100")


def a_decimal(valor, defecto=Decimal("0")):
    """Convierte texto o número a Decimal. Acepta coma o punto decimal."""
    if valor is None:
        return defecto
    if isinstance(valor, Decimal):
        return valor
    texto = str(valor).strip().replace("$", "").replace(" ", "").replace("%", "")
    if not texto:
        return defecto
    if "," in texto and "." not in texto:
        texto = texto.replace(",", ".")
    else:
        texto = texto.replace(",", "")
    try:
        return Decimal(texto)
    except InvalidOperation:
        return defecto


def redondear(valor):
    return Decimal(valor).quantize(CENTAVO, rounding=ROUND_HALF_UP)


@dataclass
class Totales:
    lineas: list = field(default_factory=list)  # total de cada línea, en orden
    suma_lineas: Decimal = Decimal("0.00")
    descuento_monto: Decimal = Decimal("0.00")
    subtotal: Decimal = Decimal("0.00")
    iva_porcentaje: Decimal = Decimal("0")
    iva_monto: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")


def total_linea(cantidad, precio):
    cantidad = max(a_decimal(cantidad), Decimal("0"))
    precio = max(a_decimal(precio), Decimal("0"))
    return redondear(cantidad * precio)


def calcular(lineas, descuento_tipo="monto", descuento_valor=0, iva_porcentaje=15):
    """
    lineas: iterable de pares (cantidad, precio_unitario) o dicts con esas claves.
    descuento_tipo: "monto" (dólares) o "porcentaje" (sobre la suma de líneas).
    El descuento nunca deja el subtotal por debajo de cero.
    """
    totales_lineas = []
    for linea in lineas:
        if isinstance(linea, dict):
            cantidad, precio = linea.get("cantidad"), linea.get("precio")
        else:
            cantidad, precio = linea
        totales_lineas.append(total_linea(cantidad, precio))

    suma = redondear(sum(totales_lineas, Decimal("0")))
    valor = max(a_decimal(descuento_valor), Decimal("0"))
    if descuento_tipo == "porcentaje":
        descuento = redondear(suma * min(valor, CIEN) / CIEN)
    else:
        descuento = redondear(valor)
    descuento = min(descuento, suma)

    subtotal = suma - descuento
    iva_pct = max(a_decimal(iva_porcentaje), Decimal("0"))
    iva = redondear(subtotal * iva_pct / CIEN)
    return Totales(
        lineas=totales_lineas,
        suma_lineas=suma,
        descuento_monto=descuento,
        subtotal=subtotal,
        iva_porcentaje=iva_pct,
        iva_monto=iva,
        total=subtotal + iva,
    )


def formato_dinero(valor):
    """1260.5 → «$1,260.50». Coma de miles y punto decimal, como en la muestra."""
    return f"${redondear(valor):,.2f}"


# ── Total en letras (SON) ──────────────────────────────────────────────────
# Decidido el 3-dic-2026 (etapas, 2.8): num2words para la parte entera, con el
# ajuste de «uno mil» → «un mil», centavos como NN/100 y moneda DÓLARES.

def _ajustar_apocope(texto):
    import re
    texto = re.sub(r"\bveintiuno (mil|millón|millones)\b", r"veintiún \1", texto)
    return re.sub(r"\buno (mil|millón|millones)\b", r"un \1", texto)


def texto_son(total):
    from num2words import num2words

    total = redondear(total)
    enteros = int(total)
    centavos = int((total - enteros) * 100)
    letras = _ajustar_apocope(num2words(enteros, lang="es"))
    return f"{letras} con {centavos:02d}/100 dólares".upper()
