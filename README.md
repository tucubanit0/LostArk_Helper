# Lost Ark Helper

Traductor en pantalla para **Lost Ark**, de inglés a español. Lee el texto del juego
con OCR, lo traduce **en tu PC, gratis y sin internet**, con la terminología oficial
en español de Lost Ark, y dibuja la traducción encima del juego.

Funciona en **Windows 10 (2004 o posterior) y 11** y en **Linux con KDE Plasma 6
(Wayland)**. Herramienta comunitaria y no oficial: ver [Aviso de marcas](#licencias).

## Qué hace

- **Diálogos y subtítulos, solos.** Vigila la caja de diálogo de los NPC y los
  subtítulos de las cinemáticas, y en cuanto cambian pone la traducción encima.
- **Modo pantalla** (Ctrl+Alt+Z en Windows): traduce todo lo que se ve (diario de
  misiones, Encargos de Una, tooltips, menús) y pinta cada traducción sobre su texto.
  Si desplazas o cambias de pestaña, se actualiza. Otra pulsación lo quita.
- **Modo zona** (Ctrl+Alt+X): arrastras un rectángulo sobre un texto y se traduce
  solo eso.

Ejemplos reales (traductor local con el glosario):

| Inglés (en el juego) | Lost Ark Helper |
|---|---|
| Krissa: Now I think I can finally move forward.. | Ahora creo que por fin puedo avanzar... |
| Krissa: ... and confront my past. | ... y confrontar mi pasado. |
| Una's Tasks | Encargos de Una |
| South Vern | Berna del Sur |
| Bound Gold cannot be used… | Oro vinculado no se puede utilizar… |
| Character-bound Gold > Roster-bound Gold > Deposit Gold. | Oro ligado al personaje > Oro ligado al elenco > Oro de depósito. |
| Gold Owned: 4,235/99,999,999,999 | Oro en posesión: 4,235/99,999,999,999 |
| …to earn Fate Embers | …para ganar Ascuas del destino |

Sin el glosario, el mismo traductor daba «Las tareas de una», «Sur de Vern» o
«Propiedad de oro: 4.235/99.999.999.1999» ([más ejemplos](docs/desarrollo-linux.md#fase-3-glosario-glosarioglosariocsv)).

## Seguridad y anticheat

Lost Ark Helper es un programa **totalmente separado del juego**:

- **Solo lee la pantalla**, igual que un programa de capturas, OBS o compartir pantalla
  en Discord, y muestra texto en una ventana transparente encima.
- **No** lee ni modifica la memoria del juego, **no** inyecta código ni DLL, **no** toca
  los archivos del cliente, **no** intercepta el tráfico de red y **no** envía teclas ni
  clics ni automatiza nada dentro del juego.
- De la ventana del juego solo consulta datos públicos (título, posición, si está
  minimizada); nunca abre su proceso.
- Las ventanas de traducción dejan pasar los clics al juego y no cogen el foco
  (pendiente de confirmar jugando en Windows).

Aun así, Smilegate y Amazon Games no han aprobado este programa: úsalo bajo tu
responsabilidad. En [docs/fase0.md](docs/fase0.md) hay una plantilla para preguntar a
soporte por escrito. Históricamente Lost Ark no funciona en Linux (su Easy Anti-Cheat
no está habilitado para Proton): si no arranca, **no intentes saltarte el anticheat**;
la versión de Linux se desarrolla y prueba con capturas del juego.

## Requisitos

**Windows**
- Windows 10 versión 2004 o posterior, u 11, de 64 bits (hace falta 2004 para que el
  programa pueda esconder sus ventanas de las capturas y no leerse a sí mismo).
- Lost Ark en **ventana sin bordes** (Opciones > Pantalla). En pantalla completa
  exclusiva no se puede leer la pantalla.
- Unos 2 GB de espacio libre y 1 GB de RAM. Tarjeta gráfica opcional (DirectML acelera
  el OCR del modo pantalla; sin ella va por el procesador).

**Linux**
- KDE Plasma 6 en Wayland (probado en Plasma 6.8) con XWayland.
- Python 3.11 o 3.12 y [uv](https://docs.astral.sh/uv/).
- Opcional: `spectacle` (captura de respaldo) y `tesseract` + `tesseract-data-eng`
  (solo para el banco de OCR).

## Instalación

### Windows

1. Descarga el zip de la última versión en
   [Releases](https://github.com/tucubanit0/LostArk_Helper/releases):
   - `LostArkHelper-<versión>.zip`: con el traductor dentro (unos 570 MB).
   - `LostArkHelper-<versión>-sin-modelo.zip`: más ligero (unos 160 MB); la primera
     vez que lo abras descarga el traductor (240 MB) con una barra de progreso,
     comprueba cada fichero y, si se corta, continúa donde se quedó.
2. Descomprímelo donde quieras y abre `LostArkHelper\LostArkHelper.exe`.
3. Si sale Windows SmartScreen: «Más información» > «Ejecutar de todas formas». El
   programa no está firmado y algunos antivirus desconfían de un programa sin firmar
   que captura la pantalla y usa atajos globales; el código es este repositorio.

Las instrucciones para jugadores, en lenguaje sencillo, están en [LEEME.txt](LEEME.txt)
(va dentro del zip).

### Linux

```bash
git clone https://github.com/tucubanit0/LostArk_Helper.git
cd LostArk_Helper
uv sync                                     # dependencias (Python 3.12)
uv run python -m lostark_helper modelo      # traductor local, ~240 MB, una vez
uv run python -m lostark_helper             # arrancar
```

En Wayland una aplicación no puede leer el teclado globalmente, así que los atajos
son **comandos de KDE** (Preferencias del sistema > Atajos > Añadir orden) que envían
la orden a la instancia en marcha por un socket Unix
(`$XDG_RUNTIME_DIR/lostark-traductor.sock`, llega en ~30 ms):

| Atajo sugerido | Orden | Qué hace |
|---|---|---|
| Meta+Z | `python -m lostark_helper pantalla` | traducir todo lo visible; otra vez: ocultar |
| Meta+X | `python -m lostark_helper zona` | arrastrar un rectángulo y traducir solo eso |
| Meta+C | `python -m lostark_helper toggle` | ocultar o mostrar la traducción de diálogos |

La orden tiene que ejecutarse desde la carpeta del proyecto con el Python de `.venv`.
Por ejemplo, `~/.local/share/applications/net.local.lostark-pantalla.desktop`:

```ini
[Desktop Entry]
Type=Application
Name=Lost Ark Helper: traducir pantalla
Exec=/home/TU_USUARIO/LostArk_Helper/.venv/bin/python -m lostark_helper pantalla
Path=/home/TU_USUARIO/LostArk_Helper
NoDisplay=true
Terminal=false
X-KDE-GlobalAccel-CommandShortcut=true
```

y después asígnale la tecla en Preferencias del sistema > Atajos.

#### Captura rechazada por KWin

La captura rápida usa la interfaz `org.kde.KWin.ScreenShot2` de KWin (~3 ms la caja de
diálogo). Si una versión de Plasma la restringe, el programa usa Spectacle (unos 0,5 s
por captura) y lo avisa en el registro. Para recuperar la rápida, crea un `.desktop`
con `X-KDE-DBUS-Restricted-Interfaces=org.kde.KWin.ScreenShot2` cuyo `Exec` apunte al
Python que lanza el programa.

## Uso

| | Windows | Linux |
|---|---|---|
| Diálogos y subtítulos | automáticos | automáticos |
| Traducir pantalla | Ctrl+Alt+Z | orden `pantalla` (atajo de KDE) |
| Traducir zona | Ctrl+Alt+X (Esc o clic derecho: cancelar) | orden `zona` |
| Ocultar/mostrar diálogos | Ctrl+Alt+C | orden `toggle` |

El icono dorado «ES» de la bandeja aparece enseguida y en unos segundos el programa
está listo (carga el OCR y el traductor). Su menú tiene lo mismo que los atajos y
además: pausar, fijar a mano la caja de diálogo (si la automática no cuadra con tu
interfaz), abrir la carpeta del programa, «Acerca de» y salir. Si se abre una segunda
copia, avisa de que ya está en marcha y se cierra.

En Windows, las capturas de pantalla (Impr Pant, Win+Shift+S, OBS, Discord) **no
muestran las traducciones**: el programa excluye sus ventanas de las capturas para no
leerse a sí mismo. Para enseñar lo que ves, activa en el menú «Mostrar traducciones en
capturas» o ponle un atajo (`hotkeys.capturas`). Mientras está activa, la traducción de
diálogos sale un poco más arriba y el modo pantalla traduce una sola vez en vez de seguir
los cambios.

Otras órdenes (`python -m lostark_helper <orden>`; en Windows, `LostArkHelper.exe <orden>`
también envía `pantalla`, `zona` y `toggle` a la copia en marcha, pero no tiene consola
para mostrar resultados, así que el resto conviene usarlo desde el código):

```
run --replay CARPETA [--desde N --hasta M]   probar con capturas guardadas en vez del juego
translate "Hello there"                      probar la cadena de traductores
glosario prueba "texto"                      ver cómo se aplica el glosario a una frase
glosario candidatos                          términos que se repiten y faltan en el glosario
exportar                                     tu caché -> packs/aportacion.jsonl para compartir
screens                                      listar los monitores
pause | region | quit                        más órdenes para la instancia en marcha
```

## Configuración

- **`config.ejemplo.json`** (se crea al arrancar) lista **todas** las opciones con sus
  valores por defecto: atajos (`hotkeys`), tamaño de letra y opacidad (`overlay`),
  tiempos de espera (`watch`), orden de los traductores (`translate.order`), OCR…
- **`config.json`** guarda **solo lo que cambias** (el resto sale de los valores por
  defecto, así las mejoras de cada versión te llegan aunque tengas tu propio
  `config.json`). Por ejemplo:

  ```json
  {"overlay": {"font_size": 26}, "hotkeys": {"pantalla": "ctrl+alt+t"}}
  ```

  Algunas opciones:

  | Opción | Por defecto | Qué hace |
  |---|---|---|
  | `hotkeys.pantalla`, `.zona`, `.toggle` | `ctrl+alt+z`, `ctrl+alt+x`, `ctrl+alt+c` | atajos globales (Windows); `""` desactiva uno. En teclados españoles AltGr equivale a Ctrl+Alt |
  | `hotkeys.capturas` | `""` (ninguno) | atajo opcional para «Mostrar traducciones en capturas» (Windows) |
  | `overlay.visible_in_captures` | `false` | solo Windows; lo mismo que la opción del menú. Activa, las traducciones salen en las capturas, la de diálogos se coloca más arriba (por encima de la franja de subtítulos de las cinemáticas) y el modo pantalla traduce una sola vez sin seguir los cambios |
  | `overlay.font_size`, `overlay.opacity` | `22`, `0.82` | tamaño de letra y opacidad del fondo de la traducción |
  | `ocr.threads`, `translate.threads` | `0` | hilos del OCR y del traductor; `0` = automático (la mitad de los núcleos lógicos, entre 2 y 6) |
  | `translate.order` | `deepl, claude, local, google` | orden de los traductores; solo se usan los disponibles |
  | `region` | `null` | caja de diálogo fija `[x, y, ancho, alto]`; `null` = automática según la ventana del juego |

- **`.env`** (opcional, ver `.env.example`): claves propias para traductores de pago o
  con cuenta. Sin claves todo va por el traductor local gratuito.
  - `DEEPL_API_KEY`: DeepL; la clave gratuita (termina en `:fx`) da 500 000 caracteres
    al mes. Se le sube el glosario.
  - `ANTHROPIC_API_KEY`: Claude (de pago por uso; con Haiku, ~0,0001 $ por frase). Recibe
    el contexto y los términos del glosario que aparecen en la frase.

La configuración, el registro (`data/traductor.log`), la caché y el modelo se guardan
en la carpeta del programa.

## Cómo funciona

```
captura de la zona ──► ¿ha cambiado y se ha quedado quieta? ──► OCR (RapidOCR)
   ──► limpieza del texto y nombre del NPC ──► caché / paquetes comunitarios
   ──► traductor (local, con el glosario) ──► overlay encima del juego
```

| Pieza | Windows | Linux (KDE Plasma 6, Wayland) |
|---|---|---|
| Captura | `mss` (GDI) por regiones | KWin `ScreenShot2` por D-Bus (~3 ms la caja de diálogo, 21 ms la pantalla); Spectacle de respaldo (~0,5 s) |
| Ventana del juego | API de Windows: ventana cuyo título empieza por «LOST ARK», su área y si se ve | KWin: ventana con título «LOST ARK…» o clase de Steam; se captura su contenido sin nuestras ventanas encima |
| No leerse a sí mismo | `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` en las ventanas propias | la captura de la ventana del juego ya no incluye las nuestras |
| Overlay | Qt, siempre encima, transparente a los clics, sin coger el foco (`WS_EX_NOACTIVATE`) | Qt sobre XWayland (`QT_QPA_PLATFORM=xcb`) con override-redirect |
| Atajos | globales con `RegisterHotKey` (Ctrl+Alt+Z/X/C, configurables) | comandos de KDE que envían la orden por un socket Unix |
| Una sola copia y órdenes | tubería con nombre `\\.\pipe\lostark-helper` | socket `$XDG_RUNTIME_DIR/lostark-traductor.sock` |
| OCR | RapidOCR (modelos PP-OCR en ONNX Runtime); DirectML opcional en modo pantalla | RapidOCR en el procesador |
| Traducción | Opus-MT tc-big en-es (Helsinki-NLP) en CTranslate2, int8 en el procesador (~130 ms por frase medidos en Linux); Google de respaldo; DeepL o Claude con clave propia | igual |
| Glosario | `glosario/glosario.csv` | igual |
| Caché y paquetes | SQLite en `data/cache.sqlite`; `packs/*.jsonl` | igual |

- **OCR.** Elegido en la Fase 1 con capturas reales: RapidOCR lee los diálogos de NPC al
  99–100 % y los subtítulos de cinemática al ~97 %, con ~80 ms por recorte en CPU
  ([resultados](docs/desarrollo-linux.md#resultados-con-capturas-reales-19122026)).
- **Glosario.** Terminología oficial de playlostark.com/es-es (columnas `en, es, tipo,
  genero, fuente, notas`). Al traductor local cada término le llega como una marca que
  copia tal cual y que luego se sustituye por la traducción oficial, corrigiendo
  artículo y plural; a DeepL se le sube como glosario; a Claude, los términos de la frase.
- **Caché y paquetes comunitarios.** Una frase ya traducida no se vuelve a traducir. Las
  frases de Lost Ark son las mismas para todos, así que cada una solo hace falta
  traducirla una vez para toda la comunidad: `exportar` vuelca tu caché a
  `packs/aportacion.jsonl` (solo texto del juego y su traducción) para compartirla, y
  los paquetes revisados se publicarán con cada versión. Manda tu corrección a mano;
  después, la frase revisada de un paquete, tu caché y, por último, la frase sin revisar.

## Estructura del código

```
lostark_helper/          núcleo común a Linux y Windows
  __main__.py            línea de órdenes (python -m lostark_helper …)
  app.py                 icono de la bandeja, menú, atajos, modos diálogo/pantalla/zona
  config.py              config.json + valores por defecto, .env, zonas del juego
  capture.py             piezas comunes de captura y reproducción de capturas (--replay)
  pipeline.py            vigila la caja de diálogo: cambio -> OCR -> caché -> traducción
  screen.py              modo pantalla: renglones -> bloques -> traducción en lote
  engines.py             motores de OCR (RapidOCR; Tesseract y PaddleOCR para el banco)
  textproc.py            limpieza del texto del OCR
  translators.py         local (Opus-MT) -> Google; DeepL y Claude opcionales
  glossary.py            carga y aplica glosario/glosario.csv
  cache.py, packs.py     caché SQLite y paquetes comunitarios
  overlay.py             ventanas Qt: traducción, modo pantalla, selector de zona
  model_download.py      descarga del traductor con progreso y SHA-256
  about.py               ventana «Acerca de» (versión, licencias, atribución del modelo)
  platform/
    linux.py             KWin (captura y ventana del juego), XWayland, socket
    windows.py           mss, ventana del juego, atajos, exclusión de capturas
    winapi.py            llamadas a la API de Windows con ctypes
ocrbench/                banco de pruebas de OCR (Fase 1): python -m ocrbench
tools/                   capture.py (capturas con Spectacle), labeler.py (recortar y
                         transcribir), make_synthetic.py (muestras sintéticas)
tests/                   pruebas (pytest)
glosario/glosario.csv    terminología oficial y de la comunidad
dataset/crops/           recortes etiquetados (imagen + texto correcto) del banco de OCR
packs/                   paquetes comunitarios de traducciones (*.jsonl)
docs/                    historia del desarrollo, Fase 0 y textos de licencias
LostArkHelper.py, LostArkHelper.spec, build.sh, requirements-windows.txt
                         compilación de la versión de Windows
```

## Desarrollo

```bash
uv sync                                  # con el grupo dev (pytest)
uv run pytest                            # todas las pruebas
uv run pytest -m "not slow"              # sin las lentas
uv run python -m lostark_helper run --replay dataset/raw --desde 113 --hasta 156
uv run python -m ocrbench run            # banco de OCR sobre dataset/crops
```

`--replay` reproduce capturas guardadas como si fueran la pantalla y muestra el overlay
real, sin necesidad del juego. Las capturas completas (`dataset/raw`) no se versionan;
los recortes etiquetados sí (`dataset/crops`). Cómo capturar y etiquetar más, y cómo
leer los resultados del banco: [docs/desarrollo-linux.md](docs/desarrollo-linux.md).

## Compilar la versión de Windows

**Desde Linux con Wine** (así se hacen las versiones de prueba):

1. Prefijo de Wine con Python 3.12 de 64 bits para Windows en `C:\Python312`:
   ```bash
   export WINEPREFIX=$PWD/.build/wine
   wine python-3.12.8-amd64.exe /quiet InstallAllUsers=1 TargetDir='C:\Python312'
   wine 'C:\Python312\python.exe' -m pip install -r requirements-windows.txt
   ```
2. Compilar (el modelo se toma de `MODEL_DIR`; por defecto `models/opus-mt-en-es`):
   ```bash
   WINEPREFIX=$PWD/.build/wine MODEL_DIR=$PWD/models/opus-mt-en-es ./build.sh
   ./build.sh --sin-modelo        # zip sin el traductor, para la release
   ```

`build.sh` deja `dist/LostArkHelper/` y `dist/LostArkHelper-<versión>[-sin-modelo].zip`.
Además de lo que hace PyInstaller, copia el runtime de Visual C++ original (en Wine
PyInstaller descarta las imitaciones de Wine), el glosario, los paquetes, `LEEME.txt`,
`LICENSE`, `THIRD_PARTY.md`, `VERSION`, la carpeta `licencias\` con la licencia de cada
paquete incluido y, salvo con `--sin-modelo`, el modelo. Para probar el `.exe` sin
Windows:

```bash
WINEPREFIX=$PWD/.build/wine WINEDEBUG=-all wine dist/LostArkHelper/LostArkHelper.exe \
    run --replay 'Z:/ruta/a/dataset/raw' --desde 113 --hasta 116 --seconds 3
cat dist/LostArkHelper/data/traductor.log
```

**En Windows:** `py -3.12 -m pip install -r requirements-windows.txt` y
`py -3.12 -m PyInstaller LostArkHelper.spec --noconfirm`; después copia junto a
`dist\LostArkHelper\LostArkHelper.exe` lo mismo que copia `build.sh` (glosario, packs,
textos, `licencias` y `models\opus-mt-en-es`).

## Estado y pendientes

- **Linux:** prototipo probado en Plasma 6.8 con capturas reales (Fases 1–3,
  [historia y mediciones](docs/desarrollo-linux.md)).
- **Windows:** compila y funciona en Wine con capturas guardadas; falta **probarlo en
  Windows de verdad**, jugando (click-through, FPS, DirectML, exclusión de capturas).
- Pendiente:
  - modo chat;
  - firmar el ejecutable (para evitar SmartScreen y falsos positivos del antivirus;
    SignPath Foundation firma gratis proyectos de código abierto previa solicitud);
  - sumar al glosario los términos que saque `glosario candidatos` (el cliente del
    juego hoy solo está en inglés: los términos sin traducción oficial están marcados
    como «revisado»);
  - recibir aportaciones de traducciones (issues y pull requests al principio) y, antes
    de publicar paquetes con el guion del juego, revisar si el texto original puede
    redistribuirse.

## Licencias

- Código de Lost Ark Helper: **MIT** ([LICENSE](LICENSE)).
- Modelo de traducción: **Opus-MT tc-big en-es** de Helsinki-NLP, **CC-BY 4.0**
  (atribución obligatoria; también en «Acerca de» dentro del programa).
- Resto de componentes (RapidOCR y modelos PP-OCR, ONNX Runtime, CTranslate2, Qt y
  PySide6 con LGPLv3, OpenCV, NumPy…): ver [THIRD_PARTY.md](THIRD_PARTY.md), que va
  también en el zip junto con la carpeta `licencias\`.

**Aviso de marcas.** Proyecto no oficial, sin relación con Smilegate ni con Amazon
Games. «Lost Ark» es una marca de sus respectivos titulares. La terminología del
glosario procede de materiales oficiales públicos en español.
