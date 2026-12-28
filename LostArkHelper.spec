# PyInstaller: carpeta con LostArkHelper.exe (sin consola). Se compila con build.sh (Wine)
# o en Windows con:   python -m PyInstaller LostArkHelper.spec --noconfirm
# (build.sh además copia junto al .exe el glosario, el LÉEME, las licencias y el modelo).
import importlib.util
import os

from PyInstaller.utils.hooks import collect_all, collect_data_files

excludes = [
    # Solo Linux o solo el banco de OCR (no están en el Python de Windows)
    "lostark_helper.platform.linux", "jeepney", "pytesseract", "paddleocr", "paddle", "paddlex",
    "ocrbench", "tools", "tests", "pytest",
    # Otros motores de rapidocr: aquí solo se usa ONNX Runtime
    "rapidocr.inference_engine.openvino", "rapidocr.inference_engine.paddle",
    "rapidocr.inference_engine.pytorch", "rapidocr.inference_engine.tensorrt",
    "rapidocr.inference_engine.mnn", "torch", "tensorflow", "openvino", "MNN", "tensorrt",
    # Herramientas de onnxruntime para convertir o cuantizar modelos (no hacen falta para
    # ejecutarlos y arrastran sympy) y los conversores de CTranslate2
    "onnxruntime.transformers", "onnxruntime.quantization", "onnxruntime.tools",
    "onnxruntime.datasets", "onnxruntime.backend", "sympy", "mpmath", "ctranslate2.converters",
    # Compilar paquetes, no ejecutarlos
    "setuptools", "distutils", "_distutils_hack", "pkg_resources",
    "tkinter", "matplotlib", "scipy", "pandas", "IPython",
    "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore",
    "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtCharts", "PySide6.QtDataVisualization",
]
if importlib.util.find_spec("anthropic") is None:   # Claude es opcional: va dentro si está instalado
    excludes.append("anthropic")


def wanted(name):
    return not any(name == e or name.startswith(e + ".") for e in excludes)


datas, binaries, hidden = [], [], []
for pkg in ("rapidocr", "onnxruntime", "ctranslate2"):
    d, b, h = collect_all(pkg, include_py_files=False, filter_submodules=wanted)
    datas += d; binaries += b; hidden += h
datas += collect_data_files("sentencepiece")

# Se importan dentro de funciones: se nombran para no depender del análisis.
hidden += [
    "PySide6.QtNetwork",                      # canal de órdenes (QLocalServer)
    "lostark_helper.platform.windows",
    "lostark_helper.platform.winapi",
    "lostark_helper.about",                   # ventana "Acerca de" del menú
]

a = Analysis(
    ["LostArkHelper.py"],
    datas=datas, binaries=binaries, hiddenimports=[h for h in hidden if wanted(h)], excludes=excludes,
    # PySide6 y shiboken6 (LGPLv3) como ficheros sueltos en _internal\, no dentro del
    # archivo del programa: así se pueden sustituir por otra versión, igual que las DLL de Qt.
    module_collection_mode={"PySide6": "py", "shiboken6": "py"},
    noarchive=False,
)

# Bibliotecas que traen los paquetes pero el programa no usa:
#   cudnn64_9.dll               NVIDIA cuDNN (GPU NVIDIA); el traductor va en el procesador
#   opencv_videoio_ffmpeg*.dll  FFmpeg para leer vídeo (~40 MB); solo se usan imágenes
#   opengl32sw.dll              OpenGL por software (~20 MB); el overlay no usa OpenGL
#   plugins de imagen de qtimageformats (icns, tga, tiff, wbmp, webp) y todo lo de SVG
#   (qsvg, qsvgicon, Qt6Svg.dll): el programa dibuja sus imágenes en memoria. Así lo que
#   va de Qt sale todo de qtbase, y basta con publicar su código fuente (LGPL).
_UNUSED = ("cudnn64_", "opencv_videoio_ffmpeg", "opengl32sw", "qicns", "qtga", "qtiff", "qwbmp",
           "qwebp", "qsvg", "qt6svg")
a.binaries = [b for b in a.binaries if not os.path.basename(b[0]).lower().startswith(_UNUSED)]
a.datas = [d for d in a.datas if not os.path.basename(d[0]).lower().startswith(_UNUSED)]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LostArkHelper", console=False,
          icon=None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="LostArkHelper", upx=False)
