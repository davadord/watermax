"""
Protección de los scripts de datos de prueba (seed_demo, seed_operacion, seed_jmeter).

Esos scripts BORRAN datos. Para evitar correrlos por error contra la base real
(por ejemplo en PythonAnywhere), exigen la variable de entorno
WATERMAX_PERMITIR_SEED=si y muestran a qué servidor de base de datos apuntan.

Uso:  WATERMAX_PERMITIR_SEED=si python scripts/seed_demo.py
"""
import os
import sys

# Permite «from app import …» al correr los scripts desde scripts/.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

VARIABLE = "WATERMAX_PERMITIR_SEED"


def _host_de(uri):
    """Devuelve el servidor de la URI sin usuario ni clave."""
    if not uri:
        return "(sin DATABASE_URL)"
    resto = uri.split("://", 1)[-1]
    resto = resto.rsplit("@", 1)[-1]
    return resto.split("/", 1)[0] or "(local)"


def confirmar_seed(nombre_script):
    """Detiene el script salvo que WATERMAX_PERMITIR_SEED=si."""
    host = _host_de(os.environ.get("DATABASE_URL", ""))
    if os.environ.get(VARIABLE, "").strip().lower() != "si":
        print(
            f"{nombre_script}: este script borra datos y está bloqueado.\n"
            f"Base de datos destino: {host}\n"
            f"Si es una base de prueba, vuelve a correrlo con {VARIABLE}=si"
        )
        sys.exit(1)
    print(f"{nombre_script}: base de datos destino {host}")
