#!/usr/bin/env bash
# Respaldo diario de la base de datos en PythonAnywhere (issue #46).
#
# Se programa en la pestaña Tasks; ver docs/restauracion.md, sección 1.
# La clave se lee de ~/.my.cnf: nunca se escribe aquí ni en la tarea.
# Guarda los últimos 14 días en ~/respaldos/diario. No toca los respaldos
# manuales de ~/respaldos.
set -euo pipefail
umask 077

usuario="${WATERMAX_DB_USUARIO:-$(id -un)}"
servidor="${WATERMAX_DB_SERVIDOR:-$usuario.mysql.pythonanywhere-services.com}"
base="${WATERMAX_DB_NOMBRE:-$usuario\$watermax_db}"
carpeta="${WATERMAX_RESPALDOS:-$HOME/respaldos/diario}"
dias=14

mkdir -p "$carpeta"
destino="$carpeta/watermax_diario_$(date +%F_%H%M%S).sql.gz"
temporal="$destino.incompleto"
trap 'rm -f "$temporal"' EXIT

mysqldump -u "$usuario" -h "$servidor" \
  --single-transaction --set-gtid-purged=OFF --no-tablespaces \
  --default-character-set=utf8mb4 "$base" | gzip > "$temporal"

if ! zcat "$temporal" | tail -n 1 | grep -q "Dump completed"; then
  echo "ERROR: el respaldo quedó incompleto; se conservan los anteriores." >&2
  exit 1
fi
mv "$temporal" "$destino"

# Solo se borra lo viejo después de tener un respaldo nuevo y completo.
find "$carpeta" -maxdepth 1 -type f -name 'watermax_diario_*.sql.gz' -mtime +$((dias - 1)) -delete

echo "Respaldo listo: $destino ($(du -h "$destino" | cut -f1))"
echo "Respaldos guardados: $(find "$carpeta" -maxdepth 1 -name 'watermax_diario_*.sql.gz' | wc -l)"
