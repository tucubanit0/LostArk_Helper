# Componentes de terceros y licencias

Lost Ark Helper es software libre con licencia MIT (fichero [LICENSE](LICENSE)). Para
funcionar usa el trabajo de otros proyectos, cada uno con su licencia. Este fichero
dice cuáles son, qué licencia tienen y qué hay que cumplir al redistribuirlos.

- **Versión de Windows (zip):** todo lo de las secciones 1 a 4 va dentro del zip.
  Los textos completos de las licencias están en la carpeta `licencias\` junto a
  `LostArkHelper.exe` (`build.sh` la genera con los ficheros de licencia de cada
  paquete incluido) y en [docs/licencias/](docs/licencias/).
- **Linux (desde el código):** no se redistribuye nada; `uv sync` instala los
  paquetes de PyPI, cada uno con su licencia (sección 6).

Versiones y licencias comprobadas en los metadatos (`*.dist-info`) de los paquetes
instalados en el Python 3.12 para Windows con el que se compila
(`requirements-windows.txt`).

## Aviso de marcas

Lost Ark Helper es un proyecto **no oficial**, hecho por aficionados, sin relación con
Smilegate ni con Amazon Games, que no lo patrocinan ni lo respaldan. «Lost Ark» y los
nombres del juego son marcas de sus respectivos titulares y aquí solo se usan para
indicar con qué juego funciona el programa. La terminología del glosario
(`glosario/glosario.csv`) procede de materiales oficiales públicos en español
(notas de parche y guías de playlostark.com/es-es) y de guías de la comunidad; se
recoge solo para que la traducción use los mismos nombres que el juego.

## 1. Modelo de traducción: Opus-MT tc-big en-es (CC-BY 4.0)

| Dato | Detalle |
|---|---|
| Obra | [opus-mt-tc-big-en-es](https://huggingface.co/Helsinki-NLP/opus-mt-tc-big-en-es), modelo de traducción automática inglés → español del proyecto [OPUS-MT](https://github.com/Helsinki-NLP/Opus-MT) |
| Autores | Helsinki-NLP (Universidad de Helsinki) |
| Licencia | [Creative Commons Atribución 4.0 Internacional (CC-BY 4.0)](https://creativecommons.org/licenses/by/4.0/deed.es); texto en `licencias/CC-BY-4.0.txt` |
| Dónde va | `models\opus-mt-en-es\` (zip con modelo) o se descarga al primer arranque (zip `sin-modelo`) |
| Cambios | **Modificado:** convertido por este proyecto del formato de Hugging Face al de CTranslate2 con cuantización int8 (`ct2-transformers-converter --model Helsinki-NLP/opus-mt-tc-big-en-es --quantization int8 --copy_files source.spm target.spm`, CTranslate2 4.9.4). `source.spm` y `target.spm` son los del original. No se ha reentrenado ni modificado de ninguna otra forma; en 76 frases del juego da las mismas traducciones que la versión float16 y ocupa la mitad (236 MB) |
| Dónde se publica | Release [`modelo-opus-mt-en-es-1`](https://github.com/tucubanit0/LostArk_Helper/releases/tag/modelo-opus-mt-en-es-1) del repositorio. Si no está disponible, la descarga usa como respaldo una conversión float16 de terceros: [ooeoeo/opus-mt-tc-big-en-es-ct2-float16](https://huggingface.co/ooeoeo/opus-mt-tc-big-en-es-ct2-float16), revisión fijada `685e28454c38f960d9cddc89e3a6881ec62dc765` (misma obra y licencia) |
| Garantía | Se ofrece tal cual, sin garantías de ningún tipo (sección 5 de la licencia) |

La descarga comprueba el tamaño y el SHA-256 de cada fichero
(`lostark_helper/model_download.py`) y deja en la carpeta del modelo un `LEEME.txt`
con la atribución.

La tarjeta del modelo pide citar estos trabajos:

```bibtex
@inproceedings{tiedemann-thottingal-2020-opus,
    title = "{OPUS}-{MT} {--} Building open translation services for the World",
    author = {Tiedemann, J{\"o}rg  and Thottingal, Santhosh},
    booktitle = "Proceedings of the 22nd Annual Conference of the European Association for Machine Translation",
    month = nov,
    year = "2020",
    address = "Lisboa, Portugal",
    publisher = "European Association for Machine Translation",
    url = "https://aclanthology.org/2020.eamt-1.61",
    pages = "479--480",
}

@inproceedings{tiedemann-2020-tatoeba,
    title = "The Tatoeba Translation Challenge {--} Realistic Data Sets for Low Resource and Multilingual {MT}",
    author = {Tiedemann, J{\"o}rg},
    booktitle = "Proceedings of the Fifth Conference on Machine Translation",
    month = nov,
    year = "2020",
    address = "Online",
    publisher = "Association for Computational Linguistics",
    url = "https://aclanthology.org/2020.wmt-1.139",
    pages = "1174--1182",
}
```

Nota: la tarjeta de la conversión de respaldo (ooeoeo) declara Apache-2.0 «heredada» del
original, pero el modelo de Helsinki-NLP tiene licencia CC-BY 4.0, que es la que se aplica
aquí a las dos versiones (cumplirla cumple también la Apache-2.0).

## 2. Programa: componentes incluidos en el zip de Windows

| Componente | Versión | Licencia | Para qué |
|---|---|---|---|
| [Python](https://www.python.org/) (intérprete y biblioteca estándar) | 3.12.8 | PSF-2.0; incluye OpenSSL (Apache-2.0), bzip2, libffi, SQLite, zlib y otros: ver `licencias/Python-LICENSE.txt` | base del programa |
| [PyInstaller](https://pyinstaller.org/) (cargador del `.exe`) | 6.22.3 | GPL-2.0-or-later con una excepción para el cargador que permite distribuir el programa empaquetado con cualquier licencia | empaquetar |
| [Qt](https://www.qt.io/) | 6.12.1 | LGPL-3.0 (sección 3) | ventanas, icono, menú |
| [PySide6 y shiboken6](https://pyside.org/) (PySide6_Essentials) | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only; se usa la LGPL-3.0 (sección 3) | Qt desde Python |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) | 3.10.1 | Apache-2.0, © RapidAI / RapidOCR Authors | OCR |
| Modelos [PP-OCR de PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) que trae RapidOCR: `PP-OCRv6_det_small.onnx`, `PP-OCRv6_rec_small.onnx`, `ch_ppocr_mobile_v2.0_cls_mobile.onnx` | los de RapidOCR 3.10.1 | Apache-2.0, © Baidu y titulares de PaddleOCR; convertidos a ONNX por RapidOCR (`licencias/rapidocr-3.10.1/MODEL_LICENSES.md`) | OCR (detectar y leer texto) |
| [ONNX Runtime](https://onnxruntime.ai/) (onnxruntime-directml) | 1.24.4 | MIT, © Microsoft; avisos de terceros en `ThirdPartyNotices.txt` | ejecuta los modelos de OCR |
| DirectML (`DirectML.dll`, dentro de onnxruntime-directml) | 1.15.4 | redistribuible de Microsoft («DirectML Redistributable Library»); sus términos no vienen en el paquete | OCR con la tarjeta gráfica (opcional) |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2) | 4.9.4 | MIT, © SYSTRAN y The OpenNMT Authors (`licencias/CTranslate2-MIT.txt`; el paquete no trae el texto) | ejecuta el traductor |
| Intel OpenMP Runtime (`libiomp5md.dll`, dentro de ctranslate2) | 2025 | © Intel; redistribuible de Intel, sus términos no vienen en el paquete | hilos del traductor |
| [SentencePiece](https://github.com/google/sentencepiece) | 0.2.3 | Apache-2.0 (`licencias/Apache-2.0.txt`) | trocea el texto para el traductor |
| [OpenCV](https://opencv.org/) (opencv-python-headless) | 5.1.0.95 | Apache-2.0; terceros en `LICENSE-3RD-PARTY.txt` | imágenes para el OCR |
| [NumPy](https://numpy.org/) | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0; incluye OpenBLAS (BSD-3-Clause), LAPACK (BSD-3-Clause-Open-MPI) y el runtime de GCC (GPL-3.0-or-later WITH GCC-exception-3.1) | cálculo |
| [Pillow](https://python-pillow.org/) | 13.0.0 | MIT-CMU; incluye FreeType, libjpeg-turbo, libpng, zlib y otros (ver su `LICENSE`) | imágenes |
| [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) | 4.0.1 | MIT | comparar textos |
| [mss](https://github.com/BoboTiG/python-mss) | 10.2.0 | MIT, © Mickaël Schoentgen | captura de pantalla |
| [Shapely](https://github.com/shapely/shapely) | 2.2.0 | BSD-3-Clause | geometría (la usa RapidOCR) |
| [GEOS](https://libgeos.org/) (`Shapely.libs\geos*.dll`) | 3.14.1 | LGPL-2.1 (sección 4) | geometría (la usa Shapely) |
| [pyclipper](https://github.com/fonttools/pyclipper) | 1.4.0 | MIT | geometría (la usa RapidOCR) |
| [PyYAML](https://pyyaml.org/) | 6.0.5 | MIT | configuración de RapidOCR |
| [OmegaConf](https://github.com/omry/omegaconf) | 2.4.0 | BSD-3-Clause; incluye el runtime de ANTLR4 (BSD-3-Clause) | configuración de RapidOCR |
| [colorlog](https://github.com/borntyping/python-colorlog) | 6.12.0 | MIT | registro de RapidOCR |
| [colorama](https://github.com/tartley/colorama) | 0.4.6 | BSD-3-Clause | registro de RapidOCR |
| [tqdm](https://github.com/tqdm/tqdm) | 4.70.2 | MPL-2.0 AND MIT | progreso de RapidOCR |
| [Requests](https://requests.readthedocs.io/) | 2.34.2 | Apache-2.0 (con `NOTICE`) | descargas de RapidOCR |
| [urllib3](https://github.com/urllib3/urllib3) | 2.8.1 | MIT | descargas |
| [idna](https://github.com/kjd/idna) | 3.22 | BSD-3-Clause | descargas |
| [charset-normalizer](https://github.com/jawah/charset_normalizer) | 3.5.3 | MIT | descargas |
| [certifi](https://github.com/certifi/python-certifi) | 2026.11.20 | MPL-2.0 | certificados para HTTPS |
| [protobuf](https://github.com/protocolbuffers/protobuf) | 7.37.1 | BSD-3-Clause | lo usa ONNX Runtime |
| Runtime de Visual C++ (`vcruntime140*.dll`, `msvcp140*.dll`, `concrt140.dll`) | 14.42–14.44 | redistribuible de Microsoft (ver abajo) | lo necesitan Python, Qt y el resto |

Avisos que piden estas licencias:

- **FreeType** (dentro de Pillow y de Qt): este programa se basa en parte en el trabajo
  del FreeType Team (https://freetype.org).
- **libjpeg-turbo** (dentro de Pillow, OpenCV y Qt): este programa se basa en parte en el
  trabajo del Independent JPEG Group.
- **Código MPL-2.0** (certifi, tqdm): su código fuente está en sus repositorios (enlaces
  de la tabla) y en PyPI.
- **Runtime de Visual C++ y demás código distribuible de Microsoft** (también enlazado
  dentro de Python, según su `LICENSE.txt`): se redistribuye sin modificar. Quien
  redistribuya este programa no debe alterar los avisos de copyright, marcas o patentes
  de ese código, ni usar las marcas de Microsoft de forma que parezca que el programa
  viene de Microsoft o está respaldado por ella, ni distribuirlo para plataformas que no
  sean de Microsoft, ni incluirlo en programas maliciosos, engañosos o ilegales.

Lo que **no** va en el zip aunque lo traigan los paquetes (el programa no lo usa):
NVIDIA cuDNN (`cudnn64_9.dll`), el FFmpeg de OpenCV (`opencv_videoio_ffmpeg*.dll`),
el OpenGL por software de Qt (`opengl32sw.dll`), las herramientas de conversión de
ONNX Runtime y CTranslate2, los otros motores de RapidOCR y setuptools. Ver
`LostArkHelper.spec`.

## 3. Qt y PySide6 (LGPLv3)

Este programa usa **Qt 6.12.1** (© The Qt Company Ltd. y otros colaboradores) y
**PySide6/shiboken6 6.12.1** (Qt for Python) bajo la **GNU Lesser General Public License
versión 3**. El texto de la LGPLv3, seguido del de la GPLv3 a la que remite, está en
`licencias/LGPL-3.0.txt`.

- Se distribuyen **sin modificar** y como **bibliotecas dinámicas separadas** en
  `_internal\PySide6\` (`Qt6*.dll`, `pyside6.abi3.dll`, módulos `*.pyd` y plugins) y en
  `_internal\shiboken6\`. Sus partes en Python (`__init__.py`) van como ficheros sueltos,
  no dentro del ejecutable.
- **Puedes sustituirlas** por otra versión compatible (por ejemplo, una compilada por ti):
  reemplaza esos ficheros por los de la misma versión de PySide6 para Windows de 64 bits
  y Python 3.12. El resto del programa no las lleva copiadas dentro.
- Se permite modificar el programa para uso propio y la ingeniería inversa necesaria
  para depurar esas modificaciones (además, el código de Lost Ark Helper es público y
  con licencia MIT).
- Solo se incluyen módulos de **qtbase** (QtCore, QtGui, QtWidgets, QtNetwork y sus
  plugins de plataforma, estilos, imágenes GIF/ICO/JPEG, red y TLS); los plugins de
  qtimageformats y qtsvg se quitan al compilar porque el programa no los usa.
- **Código fuente** de las versiones usadas, adjunto también a cada release del
  repositorio (`qtbase-everywhere-src-6.12.1.tar.xz`, `pyside-setup-everywhere-src-6.12.1.tar.xz`):
  - Qt 6.12.1: https://download.qt.io/official_releases/qt/6.12/ (carpeta 6.12.1) y
    https://code.qt.io/ (repositorios de Qt, etiqueta v6.12.1).
  - PySide6/shiboken6 6.12.1: https://download.qt.io/official_releases/QtForPython/ y
    https://code.qt.io/cgit/pyside/pyside-setup.git (etiqueta v6.12.1).
  - Si alguno de estos enlaces deja de funcionar, pídelo abriendo una incidencia en
    https://github.com/tucubanit0/LostArk_Helper/issues y se te facilitará una copia.

## 4. GEOS (LGPL-2.1)

Shapely incluye **GEOS 3.14.1** (Geometry Engine Open Source, https://libgeos.org) como
bibliotecas dinámicas separadas (`_internal\Shapely.libs\geos-*.dll` y `geos_c-*.dll`),
sin modificar, bajo la **GNU Lesser General Public License versión 2.1** (texto en
`licencias/shapely-2.2.0/LICENSE_GEOS`). Puedes sustituirlas por otra
compilación compatible. Código fuente: adjunto a cada release del repositorio
(`geos-3.14.1.tar.bz2`), y en https://libgeos.org/usage/download/ y
https://github.com/libgeos/geos (etiqueta 3.14.1).

## 5. Servicios opcionales en internet

No se incluyen ni hacen falta; cada uno tiene sus propias condiciones de uso:

- **Google Translate** (respaldo si el modelo local no está): endpoint web no oficial.
- **DeepL** y **Claude** (Anthropic): solo si el jugador pone su propia clave en `.env`.
- **GitHub** (y **Hugging Face** como respaldo): de ahí se descarga el modelo en la
  versión `sin-modelo` (sección 1).

## 6. Linux (instalación desde el código)

En Linux no se distribuye ningún binario: `uv sync` instala desde PyPI los mismos
paquetes de la sección 2 (con `onnxruntime` en vez de `onnxruntime-directml` y `PySide6`
completo) y además, según `pyproject.toml`:

| Paquete | Versión | Licencia | Para qué |
|---|---|---|---|
| [jeepney](https://gitlab.com/takluyver/jeepney) | 0.9.0 | MIT | D-Bus: captura con KWin |
| [pytesseract](https://github.com/madmaze/pytesseract) | 0.3.13 | Apache-2.0 | banco de OCR (`ocrbench`) |
| [anthropic](https://github.com/anthropics/anthropic-sdk-python) | 2.23.0 | Apache-2.0 | traductor Claude (opcional) |
| [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) (`uv sync --extra paddle`) | ≥ 3 | Apache-2.0 (según el aviso de modelos de RapidOCR; no instalado aquí) | banco de OCR (opcional) |
| [pytest](https://pytest.org/) (desarrollo) | 9.2.0 | MIT | pruebas |

Tesseract, Spectacle y KWin son programas del sistema que instala la distribución.
