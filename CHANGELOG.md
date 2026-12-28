# Cambios

## 0.2.0 — primera versión pública de prueba

Primera versión para Windows y Linux desde un único código. Es una versión de prueba:
lo propio de Windows (captura, click-through, atajos, DirectML) se ha probado en Wine,
no todavía en un Windows real.

**Qué hace**

- Traduce al español, sin internet y gratis, los diálogos de NPC y los subtítulos
  (también los de cinemáticas con bandas negras), automáticamente.
- **Pantalla** (Ctrl+Alt+Z en Windows): traduce todo lo visible —misiones, Encargos de
  Una, tooltips, menús— y se actualiza al desplazar, cambiar de pestaña o abrir otra
  ventana.
- **Zona** (Ctrl+Alt+X): arrastra un rectángulo y traduce solo eso.
- Glosario con la terminología oficial de Lost Ark en español (Elenco, Oro vinculado,
  Encargos de Una, Mazmorra del Caos, Asalto de guardianes…).

**Novedades respecto al prototipo**

- Traductor local propio: Opus-MT de Helsinki-NLP convertido por el proyecto a
  CTranslate2 int8 (240 MB, la mitad; mismas traducciones).
- No se lee nada hasta que se abre el juego (antes podía traducir el escritorio), y si el
  juego se minimiza o se tapa, la traducción se oculta y vuelve sola.
- Opción «Mostrar traducciones en capturas» (Windows): por defecto no salen en capturas,
  OBS ni Discord, para que el traductor no se lea a sí mismo.
- Las traducciones tapan su texto original sin pisarse; los párrafos de un recuadro
  llevan la misma letra.
- El subtítulo de una cinemática ya no se queda en pantalla al volver al juego.
- Menos procesador: el OCR usa como mucho la mitad de los núcleos y en Windows solo se
  captura la zona que se lee.
- Una sola copia en marcha; el icono aparece nada más arrancar y el modelo se precarga.
- config.json guarda solo lo que cambias (config.ejemplo.json tiene todas las opciones).
- El registro (data/traductor.log) se rota y ya no se llena de líneas vacías.
- Descarga del modelo reanudable y comprobada con SHA-256.
- 241 pruebas automáticas.

**Descargas**

| Fichero | Para |
|---|---|
| `LostArkHelper-0.2.0.zip` | Windows, con el traductor dentro: descomprimir y usar |
| `LostArkHelper-0.2.0-sin-modelo.zip` | Windows, más ligero: el traductor (240 MB) se descarga en el primer arranque |
| `qtbase-…`, `pyside-setup-…`, `geos-…` | Código fuente de las bibliotecas LGPL incluidas (ver THIRD_PARTY.md) |
| `SHA256SUMS.txt` | Huellas de todos los ficheros |

El modelo se publica aparte, en la release `modelo-opus-mt-en-es-1`, para que no haya
que volver a bajarlo con cada versión.
