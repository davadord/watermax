# Guía para trabajar el cotizador con Claude Code

> Reglas de trabajo del módulo cotizador. `CLAUDE.md` está en `.gitignore`, por eso estas
> reglas viven aquí: al empezar una sesión, pide a Claude Code que lea este archivo,
> `docs/architecture.md` y `docs/current-state.md`.

## Objetivo del módulo

Que Carlos arme y envíe una cotización desde el celular en menos de 5 minutos, con una sola
pantalla tipo formulario (tan simple como Contífico). Se instala en Android como un APK que
abre la pantalla web de esta misma app (TWA con Bubblewrap).

## Stack (no agregar otro sin acordarlo)

- Flask 3.1, SQLAlchemy 2.0, Flask-Migrate, MySQL 8 en PythonAnywhere.
- Bootstrap 5.3 + htmx para la pantalla única. Sin React ni build de JavaScript.
- PDF con reportlab (ya usado en los reportes de zona).
- Pillow para reducir fotos; num2words para el «SON:» en letras.
- PWA (manifest + service worker) y Bubblewrap para el APK.

## Reglas para cada sprint

1. Una rama y un PR por sprint. El PR dice qué se probó y cómo.
2. Antes de escribir código, Claude Code resume en 5 líneas lo que va a cambiar.
3. Cada cambio de tablas va en una migración de Alembic; se prueba `upgrade`, `downgrade`
   y `upgrade` otra vez contra MySQL/MariaDB, no solo SQLite.
4. Toda ruta nueva lleva `@login_required` y `@role_required(*ROLES_COTIZADOR)`.
5. Todo formulario POST pasa por CSRF (ya activo de forma global).
6. Pruebas pytest para servicios y rutas nuevas; la suite completa debe pasar.
7. Textos de pantalla en español neutro, cortos, pensados para el celular.
8. Nada de claves, tokens ni datos personales en el repositorio. El membrete de Watermax
   (RUC, teléfono, dirección) se sube desde la pantalla de configuración, no se versiona.
9. Los scripts `scripts/seed_*.py` borran datos: solo se corren con `WATERMAX_PERMITIR_SEED=si`
   y contra una base de prueba.
10. Al cerrar el sprint, actualizar `docs/current-state.md` y, si cambió la estructura,
    `docs/architecture.md`.

## Decisiones ya tomadas

- Número de cotización: `DDMMAA-n` (día, mes y año en dos dígitos + secuencial del día), ej. `171226-1`.
- Vigencia por defecto: 15 días.
- Cuentas propias con los roles actuales; cotizan `propietario` y `administrativo`.
- La sesión queda abierta 30 días si se marca «Mantener la sesión abierta».
- El enlace público muestra «Actualizada el…» cuando la cotización tiene una versión nueva.
- Formato del PDF: el de las cotizaciones Word actuales (membrete, tabla con foto, medida,
  marca y modelo, condiciones al pie, total en letras).

## Sprints

| Sprint | Entrega |
|--------|---------|
| C0 | Esta guía; scripts de prueba protegidos |
| C1 | Tablas nuevas, catálogo de productos con foto, recordar sesión |
| C2 | Pantalla única de cotización con htmx y borrador automático |
| C3 | PDF con membrete y número DDMMAA-n; compartir por WhatsApp |
| C4 | Historial, estados (emitida, aceptada, pagada, perdida), versiones y enlace público |
| C5 | PWA y APK con Bubblewrap (`/.well-known/assetlinks.json`) |
| C6 | Prueba en campo con Carlos y ajustes |

## Cómo arrancar en local

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL="mysql://usuario:clave@localhost/watermax_dev"   # base de prueba
flask db upgrade
python -m pytest -q
```
