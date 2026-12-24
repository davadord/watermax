"""Teléfonos de clientes en formato internacional para llamar o escribir (#53)."""
import re


def telefono_internacional(texto):
    """
    Dígitos con código de país («593991234567»), o None si no se reconoce.

    Acepta celulares (09…) y fijos (02…–07…) de Ecuador con espacios, guiones
    o paréntesis, y números extranjeros que empiecen con «+». Si el campo trae
    varios números separados por «/», «,», «;» o «y», usa el primero.
    """
    primero = re.split(r"[/,;]|\sy\s", (texto or "").strip())[0].strip()
    digitos = re.sub(r"\D", "", primero)
    if digitos.startswith("593"):
        digitos = "0" + digitos[3:].lstrip("0")
    elif primero.startswith("+"):
        return digitos if 8 <= len(digitos) <= 15 else None
    if re.fullmatch(r"09\d{8}|0[2-7]\d{7}", digitos):
        return "593" + digitos[1:]
    return None


def telefono_whatsapp(texto):
    """Como telefono_internacional, pero None para los fijos de Ecuador."""
    numero = telefono_internacional(texto)
    if numero and numero.startswith("593") and not numero.startswith("5939"):
        return None
    return numero
