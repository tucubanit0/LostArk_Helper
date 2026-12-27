# Traductor overlay para Lost Ark — versión Linux

> **Documento histórico** (fases 1–3, diciembre de 2026). Era el README de la primera
> versión, solo para Linux, cuyo paquete se llamaba `traductor/`. Hoy el proyecto
> unificado para Linux y Windows es `lostark_helper/` (`python -m lostark_helper …` en
> vez de `python -m traductor …`) y algunas órdenes han cambiado, como `--replay` o
> `region`. Instalación y uso actuales: [README](../README.md).

Para iniciarlo (versión antigua): `uv run python -m traductor run`

Programa externo que lee la pantalla con OCR, traduce con un glosario propio de
Lost Ark y muestra el texto en una ventana transparente encima del juego. No
toca el proceso ni los archivos del cliente.

Se desarrolla primero en Linux (KDE Plasma / Wayland). Si funciona, se porta a
Windows en otro proyecto. El conjunto de pruebas (`dataset/crops`) y el
glosario están pensados para copiarse tal cual al port.

**Estado:** Fase 1 superada (OCR 99–100 % en diálogos de NPC). Fase 2: prototipo funcional en Linux — captura, OCR, caché, traducción local gratuita, paquetes comunitarios y overlay probados en Plasma 6.8; falta probarlo jugando.

## Reglas que no se rompen

- Nada de inyectar DLL, leer memoria, modificar archivos del cliente ni interceptar tráfico.
- No automatizar ninguna acción dentro del juego. Solo leer la pantalla y mostrar texto.
- Si el juego no arranca en Linux por Easy Anti-Cheat, **no intentar saltárselo** (ver más abajo).
- Revisar la política de Smilegate cuando asuma la gestión en 2027.

## Estructura

```
ocrbench/            banco de pruebas de OCR (Fase 1)
  engines.py         motores: tesseract, rapidocr, paddleocr (ampliable)
  metrics.py         precisión de palabras y CER
  dataset.py         carga de recortes + texto correcto
  __main__.py        CLI: python -m ocrbench
tools/
  capture.py         capturas de pantalla con Spectacle (KDE/Wayland)
  labeler.py         recortar regiones y transcribir el texto correcto
  make_synthetic.py  muestras sintéticas para comprobar que todo funciona
dataset/
  raw/               capturas completas (no se versionan)
  crops/<categoria>/ recortes .png + .gt.txt (texto correcto) + .json (origen)
docs/fase0.md        comprobación de seguridad y mensaje para soporte
results/             salida del banco (no se versiona)
```

## Instalación

Requisitos del sistema (Arch/CachyOS): `tesseract`, `tesseract-data-eng`, `spectacle`, [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync                    # Tesseract + RapidOCR + PySide6 (Python 3.12)
uv sync --extra paddle     # opcional: PaddleOCR (unos cientos de MB más)
uv run python -m ocrbench engines
```

## Fase 1: validar el OCR

Esta fase decide si el proyecto es viable. Flujo:

### 1. Capturar (en modo ventana sin bordes)

```bash
uv run python tools/capture.py loop -i 2     # cada 2 s mientras juegas; descarta capturas casi iguales
uv run python tools/capture.py once -d 3     # una sola, tras 3 s
```

Apunta a 50–100 capturas variadas: diálogos de NPC, misiones, tooltips, menús,
chat y avisos de eventos. Varía zonas (fondos claros y oscuros), hora del día
y, si puedes, la escala de la interfaz.

### 2. Recortar y etiquetar

```bash
uv run python tools/labeler.py
```

Arrastra un rectángulo sobre el texto, elige la categoría (teclas 1–6), corrige
el borrador del OCR y guarda con `Ctrl+S`. Recorta como lo haría el usuario en
la Fase 2: la caja de diálogo entera, no frase a frase.

- **Transcribe exactamente lo que se ve**, con mayúsculas y puntuación. El
  borrador del OCR ahorra teclear, pero si dejas pasar sus fallos el banco
  favorecerá a ese motor.
- Reparto orientativo: diálogo 25–30, misión 15–20, tooltip 15, menú 10, chat 10, evento 5–10.
- Para que el porcentaje de diálogos sea fiable hacen falta **≥ 500 palabras** de diálogo.

### 3. Ejecutar el banco

```bash
uv run python -m ocrbench run                               # motores instalados, opciones por defecto
uv run python -m ocrbench run -c dialogo -c mision          # solo esas categorías
uv run python -m ocrbench run -e tesseract:psm=4,scale=3 -e rapidocr:scale=2 -e paddleocr:det=PP-OCRv5_mobile_det
uv run python -m ocrbench engines                           # opciones de cada motor
```

Resultados en `results/<fecha>/`:
- `summary.md`: tabla motor × categoría (precisión de palabras flexible y
  estricta, CER, latencia p50/p95) y veredicto.
- `per_image.csv`: detalle por imagen.
- `hyp/<motor>/<categoria>/<imagen>.txt`: lo que leyó cada motor, para ver *por qué* falla.

**Criterio:** precisión de palabras ≥ 95 % en diálogos (sin contar mayúsculas
ni puntuación, que no afectan a la traducción). La latencia orientativa es
de < 300 ms por recorte.

### Resultados con capturas reales (19/12/2026)

89 recortes de 158 capturas, 2138 palabras: diálogos de NPC, subtítulos de
cinemática, misiones (Una's Tasks, "Quest accepted"), tooltips, menús y avisos.
Transcribió Claude mirando cada recorte ampliado, sin partir del borrador de
ningún motor (`"labeled_by": "claude"` en el .json). Conviene revisar algunos
en el modo "Recortes" del etiquetador.

| Motor | Diálogo NPC | Subtítulos | Misión | Tooltip | Menú | Total | p50 (CPU) |
|---|---|---|---|---|---|---|---|
| `tesseract` | 71 % | 29 % | 96 % | 93 % | 65 % | 77 % | 140 ms |
| `rapidocr` (por defecto) | **100 %** | 79 % | 100 % | 99 % | 96 % | 96 % | 370 ms |
| `rapidocr:Det.limit_side_len=320,Det.box_thresh=0.3,Det.thresh=0.2` | 99,3 % | 97,3 % | 100 % | 98,5 % | 90 % | 97,5 % | **79 ms** |
| `rapidocr:Det.model_type=medium,Det.limit_side_len=480` | **100 %** | 97,3 % | 100 % | 99 % | 98 % | **98,9 %** | 434 ms |
| `paddleocr` | **100 %** | 95 % | 100 % | 97 % | 85 % | 96 % | 769 ms |

Conclusiones:
- **Fase 1 superada.** Los diálogos de NPC (la barra oscura inferior) y las
  misiones se leen al 99–100 %. Los subtítulos de cinemática, al 97 %, son
  el caso más difícil.
- **Motor elegido: RapidOCR**, ligero y portable a Windows. Configuración
  rápida (~80 ms) para diálogo, misión y avisos; detector `medium` para
  menús y tooltips, que se leen bajo demanda y toleran ~0,4 s.
- Tesseract no sirve para texto sobre fondos de escena.
- RapidOCR por defecto no detecta el texto en recortes de fondo claro. Amplía
  la imagen hasta 736 px de lado corto: un recorte de 110 px de alto se
  multiplica casi por 7. Con `Det.limit_side_len=320` se arregla y va 4 veces más rápido.
- Errores restantes: puntos suspensivos pegados ("I...", "... I'll"),
  espacios perdidos ("conflictso") y menús con iconos o columnas.

### Referencia con muestras sintéticas

`tools/make_synthetic.py` genera 15 recortes de texto limpio para comprobar la
instalación. Ahí los tres motores dan entre el 98 % y el 100 %, así que **no sirven
para decidir**.

### Ajustes ya incorporados

- RapidOCR y PaddleOCR a veces parten un renglón en cajas que se solapan y
  duplican letras ("Accept t Quest", "Inve ntory"). Por defecto (`merge=1`) se
  fusionan las cajas de cada renglón y se relee el renglón entero. En las
  muestras sintéticas sube RapidOCR del 96,3 % al 99,4 %.
- Tesseract amplía ×2 e invierte si el fondo es oscuro (rinde mejor con texto oscuro sobre claro).
- PaddleOCR desactiva oneDNN, que falla en CPU con los modelos PP-OCRv5.

## Fase 2: prototipo (`traductor/`)

```
traductor/
  capture.py     captura de región: KWin ScreenShot2 (~3 ms) → Spectacle de respaldo
  pipeline.py    vigila la región, lee solo cuando cambia y se queda quieta, caché, traduce
  textproc.py    limpieza del OCR y separación del nombre del NPC
  translators.py local (gratis) → Google; DeepL y Claude opcionales con clave propia
  packs.py       paquetes comunitarios de traducciones (packs/*.jsonl)
  screen.py      modo pantalla: traduce ventanas/menús visibles bajo demanda
  glossary.py    carga glosario/glosario.csv (Fase 3)
  cache.py       SQLite en data/cache.sqlite (un texto se traduce una sola vez)
  overlay.py     ventana transparente, siempre encima, click-through; selector de región
  app.py         icono en la bandeja + control por socket local
```

### Puesta en marcha

```bash
uv run python -m traductor modelo  # traductor local gratuito (~470 MB, una vez)
uv run python -m traductor screens # ¿en qué monitor está el juego?
uv run python -m traductor region --preset dialogo -s 0    # caja de diálogo en el monitor 0
uv run python -m traductor run
```

- Juego en **ventana sin bordes**. Con el traductor en marcha, el icono de la
  bandeja permite ocultar o pausar y "Elegir región…" (arrastrar e Intro).
- **Atajos** (en Wayland una aplicación no puede leer el teclado globalmente, así
  que son comandos de KDE en *Preferencias del sistema → Atajos*, ficheros
  `~/.local/share/applications/net.local.lostark-*.desktop`):
  | Atajo | Orden | Qué hace |
  |---|---|---|
  | Meta+Z | `pantalla` | traduce todo lo visible y sigue al desplazar; otra vez: ocultar |
  | Meta+X | `zona` | congela la imagen, arrastras sobre un texto y al soltar se traduce; Esc/clic derecho cancela |
  | Meta+C | `toggle` | oculta o muestra la traducción de diálogos |

  La orden llega a la aplicación por un socket Unix (`$XDG_RUNTIME_DIR/lostark-traductor.sock`) en ~30 ms.
- **Dos modos.** *Diálogo* (siempre activo): vigila la caja de diálogo y
  subtítulos; si ve la barra de habilidades (números de vida "305800/305800")
  sabe que no hay diálogo y no traduce. *Pantalla* (bajo demanda): icono de la
  bandeja → "Traducir pantalla" o `python -m traductor pantalla` (asígnalo a un
  atajo igual que `toggle`). Lee todo el monitor del juego (~1,7 s de OCR +
  0,5–1 s de traducción) y pinta la traducción encima de cada texto de misiones,
  Una's Tasks, tooltips o menús. Otra pulsación lo oculta.
- Probar sin el juego: `uv run python -m traductor run --replay 113 156` reproduce
  capturas de `dataset/raw` como si fueran la pantalla y muestra el overlay real.
- `uv run python -m traductor translate "texto"` prueba cada traductor disponible.

### Traductores y coste: gratis para todos

Una herramienta comunitaria no puede depender de que cada jugador pague una API.
Por eso **por defecto no se gasta nada**, y las frases se reutilizan en tres niveles:

1. **Caché propia** (`data/cache.sqlite`): una frase ya vista no se vuelve a traducir.
2. **Paquetes comunitarios** (`packs/*.jsonl`): las frases de Lost Ark son las
   mismas para todos, así que cada una solo hay que traducirla *una vez para toda
   la comunidad*. `python -m traductor exportar` vuelca tu caché a
   `packs/aportacion.jsonl` (solo texto del juego y su traducción) para enviarla;
   los paquetes juntados y revisados se publican con cada versión. Quien los tiene
   ve esas frases al instante. Prioridad: tu corrección a mano > frase revisada del
   paquete > tu caché > frase sin revisar del paquete.
3. **Traductor**, solo para lo que no está en ningún sitio:

| Motor | Requisito | Coste | Notas |
|---|---|---|---|
| `local` | `python -m traductor modelo` | **Gratis**, sin internet ni límites | Opus-MT tc-big (Helsinki-NLP, CC-BY 4.0) en CTranslate2; ~130 ms por frase en CPU. **Motor por defecto** |
| `google` | nada | Gratis | Endpoint web no oficial; respaldo si no está el modelo local |
| `deepl` | `DEEPL_API_KEY` propia | Gratis hasta 500 000 caracteres/mes | Opcional; acepta contexto y glosarios |
| `claude` | `ANTHROPIC_API_KEY` propia | ~0,0001 $ por frase con Haiku | Opcional; la mejor calidad (género, tono, contexto). Haiku 5.5 sin razonamiento y solo los términos del glosario que aparecen en la frase. `claude-opus-5-5` traduce mejor pero cuesta ~40 veces más |

Solo se usan los motores disponibles, en el orden de `config.json` →
`translate.order` (por defecto `deepl, claude, local, google`): sin claves, todo
va por `local`.

Comparado con Google, el modelo local acierta igual en la mayoría de diálogos
("Tan impaciente. Nuestro amigo Valicio tiene ambiciones audaces.") pero no usa
contexto: a veces trata de usted o falla el género. Y es más sensible a los
errores del OCR: "I'l fgure out ai way" acabó en una frase sin sentido, que un
LLM habría entendido.

### Medido en este equipo (19/12/2026)

- Captura de la caja de diálogo por KWin: **3 ms** (pantalla completa: 21 ms).
- OCR de la caja: **60–160 ms** en CPU. Google: 0,2–1,1 s por frase.
- Reproducción de 21 capturas: todas las frases distintas detectadas y
  traducidas con el modelo local; los fotogramas sin evento repetían la frase
  anterior y se omiten a propósito. Las frases presentes en un paquete de prueba
  salieron del paquete.
- El overlay (Qt sobre XWayland, override-redirect) se ve por encima de un
  juego a pantalla completa en Plasma 6.8.4.

### Pendiente de comprobar jugando

- Que el click-through no robe clics ni foco al juego.
- Tiempos con diálogos reales y el ajuste de `watch.stable_ms` / `max_wait_ms`
  (el texto que aparece letra a letra puede necesitar más espera).

### Captura rechazada por KWin

Si una versión futura de Plasma restringe `org.kde.KWin.ScreenShot2`, el
programa usa Spectacle automáticamente (unos 0,5 s por captura). La solución es
crear un `.desktop` con `X-KDE-DBUS-Restricted-Interfaces=org.kde.KWin.ScreenShot2`
cuyo `Exec` apunte al ejecutable de Python que lanza el traductor.

## Fase 3: glosario (`glosario/glosario.csv`)

Columnas `en, es, tipo, genero, fuente, notas` (las líneas con `#` son comentarios):

- `es` igual a `en`: no se traduce (nombres de NPC, zonas). `es` vacío: pendiente.
- `genero` (m/f/mp/fp): corrige el artículo que pone el traductor ("un elenco", "una afinidad").
- `fuente`: **oficial** = terminología de Amazon en playlostark.com/es-es (notas de parche
  de 2025–2026 y la guía de misiones; las posteriores ya no se tradujeron), **comunidad** =
  guías en español, **propuesta** = pendiente de confirmar.

Cómo se aplica en cada traductor:

| Traductor | Cómo |
|---|---|
| local, Google | Si el texto entero es un término (botón, título), se usa la traducción directamente. Si va dentro de una frase, se sustituye por una marca que el modelo copia tal cual ("ZZA") y luego por la traducción oficial, corrigiendo el artículo y el plural ("Fate Embers" → "Ascuas del destino") |
| Claude | Los términos que aparecen en la frase van en la petición |
| DeepL | Glosario propio de DeepL, que se sube solo cuando cambia el CSV |

- Los números largos o con separadores ("99,999,999,999") también van con marca: el modelo local los estropeaba.
- Al cambiar el glosario, las traducciones guardadas que contienen sus términos se borran de la caché y se rehacen.
- `python -m traductor glosario prueba "texto"` enseña cómo se aplica a una frase.
- `python -m traductor glosario candidatos` lista los términos con mayúscula que más se repiten
  en lo que has visto y aún no están en el glosario.

Ejemplos con el traductor local:

| Inglés | Sin glosario | Con glosario |
|---|---|---|
| Una's Tasks | Las tareas de una | Encargos de Una |
| South Vern | Sur de Vern | Berna del Sur |
| Bound Gold cannot be used… | No se puede usar Bound Gold… | Oro vinculado no se puede utilizar… |
| Character-bound Gold > Roster-bound Gold > Deposit Gold. | Lista de oro de caracteres | Oro ligado al personaje > Oro ligado al elenco > Oro de depósito. |
| Gold Owned: 4,235/99,999,999,999 | Propiedad de oro: 4.235/99.999.999.1999 | Oro en posesión: 4,235/99,999,999,999 |
| …to earn Fate Embers | …para ganar Fate Embers | …para ganar Ascuas del destino |

Pendiente: confirmar los términos marcados como «propuesta» o «verificar», y sumar los que
vaya sacando `glosario candidatos`. La traducción automática sigue fallando en
concordancias ("el nuevo Grabados"); con Claude o DeepL eso desaparece.

## Diferencias con el plan original por ser Linux

- **Windows OCR no existe en Linux.** Su lugar como opción rápida y ligera lo
  ocupa **RapidOCR**: los modelos PP-OCR de Paddle exportados a ONNX, sin
  PaddlePaddle, fáciles de empaquetar y que también funcionan en Windows. En
  el port se añade un `WindowsOcrEngine` a `engines.py` y se ejecuta sobre el
  mismo `dataset/crops`, así la comparación es directa.
- **Captura en Wayland.** Spectacle (~470 ms por captura) sirve para el
  dataset, no para tiempo real. En la Fase 2 se usará el portal ScreenCast
  (xdg-desktop-portal + PipeWire): KDE pide permiso una vez y puede recordarlo.
- **Overlay en Wayland.** Una ventana Wayland normal no puede colocarse donde
  quiera ni forzar "siempre encima". Opciones, por orden de preferencia:
  1. `layer-shell` vía LayerShellQt (lo que usa Plasma para paneles y avisos), con entrada vacía para el click-through.
  2. Qt sobre XWayland (`QT_QPA_PLATFORM=xcb`), donde las flags `WindowStaysOnTopHint` / `WindowTransparentForInput` funcionan, más una regla de ventana de KWin.
- **Atajos globales.** En Wayland una aplicación no puede leer el teclado
  globalmente. El atajo para ocultar el overlay irá por el portal
  GlobalShortcuts o KGlobalAccel (Preferencias del sistema → Atajos).
- **Easy Anti-Cheat y Proton.** Históricamente Lost Ark no funciona en Linux
  ni Steam Deck porque su EAC no está habilitado para Proton. Comprueba si
  hoy arranca. Si no, **no intentes forzarlo**: eso sí incumpliría los
  términos. Se puede seguir desarrollando en Linux con capturas hechas en
  Windows (o vídeos a resolución nativa) y probar el overlay sobre un visor
  de imágenes a pantalla completa.

## Fases siguientes (resumen)

- **Fase 2 — prototipo** (diálogos y misiones): región marcada por el usuario →
  captura solo cuando cambia → OCR → limpieza → caché → traducción con fallback
  (local gratis; DeepL / LLM con clave propia) → overlay transparente, siempre encima, click-through y
  con atajo para ocultarlo.
- **Fase 3 — glosario**: hecho (ver arriba). Seguir ampliándolo.
- **Fase 4 — versión pública**: port a Windows (C#/.NET o PyInstaller), modos de
  tooltip y chat, publicación en GitHub con el glosario abierto y los paquetes
  comunitarios. Pendiente para entonces:
  - Convertir nosotros el modelo desde `Helsinki-NLP/opus-mt-tc-big-en-es`
    (ahora se descarga una conversión de terceros) y alojarlo en las releases.
  - Un sitio para recibir aportaciones (issues/PR de GitHub al principio).
  - Antes de publicar paquetes con el guion del juego, revisar si el texto
    original puede redistribuirse; si no, publicar solo las traducciones con una
    clave hash del original.
