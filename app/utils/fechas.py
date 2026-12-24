"""Fecha de hoy en Ecuador para toda la app (issue #49).

El servidor de PythonAnywhere corre en UTC: desde las 19:00 de Ecuador,
date.today() ya devuelve el día siguiente. Ecuador continental no cambia
de horario, así que basta con UTC−5 fijo.
"""
from datetime import datetime, timedelta, timezone

HORA_ECUADOR = timezone(timedelta(hours=-5))


def hoy_ecuador():
    return datetime.now(HORA_ECUADOR).date()


def ahora_utc():
    """Fecha y hora UTC sin zona, como se guardan en la base (creado_en, etc.)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
