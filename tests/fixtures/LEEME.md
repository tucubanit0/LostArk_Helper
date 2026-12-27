# Imágenes y datos de prueba

Todo sale de capturas reales del juego a 1920x1080 (Lost Ark, cliente en inglés).
Las capturas originales no están en el repositorio (`dataset/raw` está en `.gitignore`).

| Fichero | De dónde sale | Qué se ve |
|---|---|---|
| `una_tasks.png` | `.build/prueba.png` (captura completa, sin recortar) | Ventana de misiones "Una's Tasks" sobre el juego, con la barra de habilidades visible (HUD `305800/305800`). |
| `krissa_113.png` | `dataset/raw/20261219-150848-485.png` (índice 113 en orden alfabético) | Krissa: "I have been waiting for you." |
| `krissa_114.png` | `dataset/raw/20261219-150900-485.png` (114) | Krissa: "Now I think I can finally move forward.." |
| `krissa_115.png` | `dataset/raw/20261219-150902-485.png` (115) | Krissa: "... and confront my past." |
| `krissa_116.png` | `dataset/raw/20261219-150906-485.png` (116) | La misma frase que la 115 (para comprobar que no se repite). |
| `krissa_117.png` | `dataset/raw/20261219-150924-486.png` (117) | Krissa: "I couldn't bring myself to put her out of her misery." |
| `una_tasks_bloques.json` | Generado una vez a partir de `una_tasks.png` | Bloques del modo pantalla: `[x, y, ancho, alto, renglones, alto_de_renglón, texto, traducción]`. |

## Recortes `krissa_*.png`

Para ahorrar espacio son solo la franja inferior de la captura: **x 0–1920, y 680–1080**
(1920x400). Incluye la caja de diálogo (`PRESETS["dialogo"]` = 450, 920, 1030, 150) y la
franja de subtítulos de cinemática (`PRESETS["cine_banda"]` = 240, 690, 1440, 150).

- Con `ReplayCapture(..., origin=(0, 680))` las regiones se piden en coordenadas de la
  pantalla de 1920x1080, como en el juego (`utiles.CROP_ORIGIN`).
- `utiles.full_frame("krissa_113.png")` reconstruye la captura completa (lo que queda
  fuera de la franja, en negro); la usan la prueba de arranque y la de fin de diálogo.

Los textos esperados (`utiles.KRISSA`) se comprobaron pasando el OCR del modo diálogo
(`config.OCR_FAST`) por cada recorte.

## `una_tasks_bloques.json`

Geometría real de `screen.group_blocks` con el OCR del modo pantalla (`config.OCR_SCREEN`)
sobre `una_tasks.png`, y traducción real del modelo local (Opus-MT) con el glosario.
Se guardó para probar `overlay.layout_blocks` sin depender del OCR ni del modelo. Si cambia
mucho el OCR o la agrupación, se puede regenerar con:

```python
from PIL import Image
from lostark_helper import config, engines, screen
from lostark_helper.glossary import Glossary
from lostark_helper.translators import GlossaryWrapper, LocalTranslator

img = Image.open("tests/fixtures/una_tasks.png").convert("RGB")
blocks = screen.group_blocks(engines.create(config.OCR_SCREEN).recognize_boxes(img))
tr = GlossaryWrapper(LocalTranslator("opus-mt-en-es"), Glossary.load())
rows = [[b.x, b.y, b.w, b.h, b.n, b.line_h, b.text, t]
        for b, t in zip(blocks, tr.translate_many([b.text for b in blocks]))]
```

## Lo sintético

Las cinemáticas con bandas negras se generan en cada prueba con PIL
(`utiles.cinematic_frame`): escena en y 0–870, negro debajo, subtítulo blanco de ~30 px
centrado en y≈745, con la fuente DejaVuSans.
