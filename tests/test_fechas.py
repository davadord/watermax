"""Issue #49: «hoy» es la fecha de Ecuador (UTC−5), no la del servidor (UTC)."""
from datetime import datetime, timezone
from unittest import mock

from app.utils import fechas


def _con_utc(año, mes, dia, hora):
    instante = datetime(año, mes, dia, hora, tzinfo=timezone.utc)

    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return instante.astimezone(tz) if tz else instante.replace(tzinfo=None)

    return mock.patch.object(fechas, "datetime", Reloj)


def test_a_las_20h_de_ecuador_sigue_siendo_el_mismo_dia():
    # 01:00 UTC del 24 = 20:00 del 23 en Ecuador.
    with _con_utc(2026, 12, 24, 1):
        assert fechas.hoy_ecuador().isoformat() == "2026-12-23"


def test_a_mediodia_coinciden():
    with _con_utc(2026, 12, 24, 17):
        assert fechas.hoy_ecuador().isoformat() == "2026-12-24"


def test_ahora_utc_no_lleva_zona_horaria():
    # Las columnas DateTime de la base guardan UTC sin zona.
    with _con_utc(2026, 12, 24, 1):
        assert fechas.ahora_utc().isoformat() == "2026-12-24T01:00:00"
