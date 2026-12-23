# Generar el APK del cotizador con Bubblewrap

El APK es una *Trusted Web Activity* (TWA): abre `https://cmms.watermax.ec/cotizador/`
en el Chrome del teléfono, a pantalla completa y con ícono propio. No hay que
reinstalarlo cuando cambia la app: solo cuando cambia el ícono, el nombre o la llave.

Se hace una vez, en la PC de David. Toma unos 30 minutos la primera vez, porque
Bubblewrap descarga el JDK 17 y el Android SDK.

## 1. Lo que hace falta

- Node.js LTS instalado (`node -v` debe responder).
- Bubblewrap: `npm install -g @bubblewrap/cli`
- El PR del sprint 5 publicado en PythonAnywhere. Revisa que
  `https://cmms.watermax.ec/manifest.webmanifest` abra un JSON.

## 2. Crear el proyecto Android

En una carpeta nueva, **fuera del repositorio** (por ejemplo `~/watermax-apk`):

```bash
bubblewrap init --manifest=https://cmms.watermax.ec/manifest.webmanifest
```

Si pregunta si instala el JDK y el Android SDK, responde que sí. Para lo demás,
casi todo viene del manifest:

| Pregunta | Respuesta sugerida |
|---|---|
| Domain | `cmms.watermax.ec` |
| URL path | `/cotizador/?origen=app` |
| Application name | `Cotizador Watermax` |
| Short name | `Cotizador` |
| Application ID (package) | `ec.watermax.cotizador` |
| Display mode | `standalone` |
| Status bar color | `#0B5F86` |
| Include support for Play Billing / Location | No |
| Key store location | `./android.keystore` (la crea) |
| Key name (alias) | `android` |

Bubblewrap pide dos contraseñas para la llave. **Guárdalas en tu gestor de
contraseñas.** Sin la llave y sus contraseñas no se puede actualizar el APK
después.

> `android.keystore` y sus contraseñas no van al repositorio ni a los documentos
> del proyecto. Haz una copia de la llave en un lugar seguro (USB o nube personal).

## 3. Generar el APK

```bash
bubblewrap build
```

Salen `app-release-signed.apk` (el que se instala) y `assetlinks.json`.

## 4. Unir el APK con el dominio

Abre el `assetlinks.json` generado y copia el valor de `sha256_cert_fingerprints`
(son 32 pares de letras y números separados por `:`). También se puede ver con:

```bash
keytool -list -v -keystore android.keystore -alias android
```

En PythonAnywhere, agrega al archivo `.env` de `~/watermax`:

```
TWA_PACKAGE_NAME=ec.watermax.cotizador
TWA_SHA256_FINGERPRINTS=AA:BB:CC:...:FF
```

Recarga la web app y comprueba que
`https://cmms.watermax.ec/.well-known/assetlinks.json` muestre esos datos.
Mientras falten, esa dirección responde 404 y el APK abre con la barra del
navegador arriba.

## 5. Instalar en el Android de Carlos

1. Envía `app-release-signed.apk` por WhatsApp (o cópialo por cable).
2. En el teléfono, tócalo. Android pedirá permitir «instalar apps desconocidas»
   para WhatsApp o el administrador de archivos: actívalo solo para esta vez.
3. Abre «Cotizador». Debe entrar directo a la pantalla de cotizar, **sin barra
   del navegador**. Si aparece la barra, revisa el paso 4 (la huella o el nombre
   del paquete no coinciden) y espera unos minutos: Android guarda la
   verificación un rato.
4. Inicia sesión con «Mantener la sesión abierta» marcado.

## Si hay que cambiar algo después

- Cambios de pantallas, precios o lógica: **no** hace falta un APK nuevo.
- Nuevo ícono o nombre: sube `appVersionCode` en `twa-manifest.json` y corre
  `bubblewrap update` y `bubblewrap build` con la **misma** llave.

Referencias: [Bubblewrap CLI](https://www.npmjs.com/package/@bubblewrap/cli) y
[guía de inicio de Trusted Web Activities](https://developer.chrome.com/docs/android/trusted-web-activity/quick-start).
