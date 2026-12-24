# Restaurar la base de datos de Watermax

Sirve para dos casos: recuperar datos perdidos en el servidor actual, o levantar la app en un servidor nuevo.

La base guarda todo: clientes, equipos, mantenimientos, cotizaciones, usuarios y también las fotos de productos. El código no está en el respaldo; se baja de GitHub.

> **Regla principal:** un respaldo hecho con `mysqldump` ya trae las tablas, los datos y la versión de las migraciones. Al restaurar **no** ejecutes `setup_db.py` ni `flask db stamp head`. Esos dos pasos son solo para una instalación nueva y sin datos (ver [`produccion.md`](produccion.md), sección 6).

En los comandos, cambia `USUARIO` por tu usuario de PythonAnywhere. Las comillas simples son necesarias porque el nombre de la base lleva `$`. La clave es la de la sección *Databases*; si `~/.my.cnf` ya la tiene, `mysqldump` y `mysql` no la piden.

---

## 1. Hacer un respaldo

En una consola Bash de PythonAnywhere:

```bash
mkdir -p ~/respaldos
set -o pipefail
mysqldump -u USUARIO -h USUARIO.mysql.pythonanywhere-services.com \
  --single-transaction --set-gtid-purged=OFF --no-tablespaces \
  --default-character-set=utf8mb4 \
  'USUARIO$watermax_db' | gzip > ~/respaldos/watermax_$(date +%F_%H%M).sql.gz
```

Si aparece un error sobre `column_statistics`, agrega `--column-statistics=0`.

Comprueba que quedó completo. La última línea debe decir `Dump completed`:

```bash
zcat ~/respaldos/watermax_AAAA-MM-DD_HHMM.sql.gz | tail -1
```

Descarga una copia a tu PC desde la pestaña *Files*. Un respaldo que solo está en PythonAnywhere se pierde junto con la cuenta. El archivo contiene datos de clientes: no lo subas al repositorio, que es público.

### Respaldo diario automático

`scripts/respaldo_diario.sh` hace lo mismo que el comando anterior, comprueba que el archivo quedó completo y guarda los últimos 14 días en `~/respaldos/diario`. No toca los respaldos manuales.

1. Pruébalo una vez en una consola Bash. Debe terminar en `Respaldo listo` y no pedir la clave:

   ```bash
   bash ~/watermax/scripts/respaldo_diario.sh
   ```

   Si aparece `Access denied`, falta la clave en `~/.my.cnf`.
2. En la pestaña *Tasks*, crea una tarea diaria a las **07:00** (hora UTC, 2 de la mañana en Ecuador) con ese mismo comando.
3. Al día siguiente, revisa en el registro de la tarea que diga `Respaldo listo`.
4. Una vez por semana, descarga el más reciente a tu PC desde *Files*.

---

## 2. Probar el respaldo sin tocar la app

Hazlo al menos una vez, y repítelo cada cierto tiempo.

1. En *Databases*, crea una base vacía llamada `prueba`. Su nombre completo será `USUARIO$prueba`.
2. Carga el respaldo en ella:

   ```bash
   zcat ~/respaldos/watermax_AAAA-MM-DD_HHMM.sql.gz | \
     mysql -u USUARIO -h USUARIO.mysql.pythonanywhere-services.com \
     --default-character-set=utf8mb4 'USUARIO$prueba'
   ```

3. Compara las cantidades. Ejecuta esto en las dos bases, `'USUARIO$prueba'` y `'USUARIO$watermax_db'`:

   ```bash
   mysql -u USUARIO -h USUARIO.mysql.pythonanywhere-services.com 'USUARIO$prueba' -e "
     SELECT (SELECT COUNT(*) FROM clientes) AS clientes,
            (SELECT COUNT(*) FROM equipos_instalados) AS equipos,
            (SELECT COUNT(*) FROM mantenimientos) AS mantenimientos,
            (SELECT version_num FROM alembic_version) AS version;"
   ```

   Deben coincidir, salvo lo registrado después del respaldo.

---

## 3. Restaurar en el servidor actual

> Esto **reemplaza** los datos actuales por los del respaldo. Lo registrado después del respaldo se pierde.

1. Haz un respaldo del estado actual (sección 1), aunque esté dañado.
2. Avisa a los usuarios y desactiva la web app en la pestaña *Web*, para que nadie guarde datos mientras tanto.
3. Carga el respaldo como en la sección 2, pero en `'USUARIO$watermax_db'`.
4. Aplica las migraciones que falten, si el respaldo es anterior al código actual:

   ```bash
   cd ~/watermax
   source ~/.virtualenvs/watermax-env/bin/activate
   flask db upgrade
   flask db current    # debe mostrar (head)
   ```

5. Activa la web app, recárgala y haz la verificación de la sección 5.

---

## 4. Restaurar en un servidor nuevo

1. Sigue [`produccion.md`](produccion.md), secciones 2 a 5: código, entorno virtual, base MySQL vacía y variables de entorno. **Sáltate la sección 6** (`setup_db.py` y `stamp`).
2. Sube el respaldo al servidor y cárgalo en la base vacía, como en la sección 2.
3. Ejecuta `flask db upgrade` y `flask db current`, como en la sección 3.
4. Configura la web app (`produccion.md`, sección 7) y haz la verificación de la sección 5.

`flask db upgrade` sobre una base vacía falla con `Table '...componentes' doesn't exist`, porque la primera migración supone que las tablas ya existen. Si ves ese error, el respaldo no se cargó.

`SECRET_KEY` no está en el respaldo. Con una clave nueva la app funciona igual, pero todos deben volver a iniciar sesión.

---

## 5. Verificación

- Entrar con una cuenta real (las contraseñas vienen en el respaldo).
- *Críticos* y *Clientes* muestran los datos esperados.
- El historial de un cliente conocido tiene su último mantenimiento.
- En el cotizador se ven las fotos de los productos y una cotización anterior abre su PDF.

---

## Qué se comprobó

El 24-dic-2026 se ensayó con MySQL 8.0 y datos de prueba: respaldo, carga en una base vacía, `flask db upgrade`, e inicio de sesión. Las 17 tablas quedaron idénticas (`CHECKSUM TABLE`). **Falta** hacer el ensayo de la sección 2 en PythonAnywhere con el respaldo real.
