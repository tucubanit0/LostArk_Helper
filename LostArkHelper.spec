# PyInstaller: carpeta con LostArkHelper.exe (sin consola). Se compila con build.sh (Wine) o en Windows:
#   python -m PyInstaller LostArkHelper.spec --noconfirm
from PyInstaller.utils.hooks import collect_all, collect_data_files

datas, binaries, hidden = [], [], []
for pkg in ("rapidocr", "onnxruntime", "ctranslate2"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hidden += h
datas += collect_data_files("sentencepiece")

a = Analysis(
    ["LostArkHelper.py"],
    datas=datas, binaries=binaries, hiddenimports=hidden + ["PySide6.QtNetwork"],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest",
              "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore",
              "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtCharts", "PySide6.QtDataVisualization"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LostArkHelper", console=False,
          icon=None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="LostArkHelper", upx=False)
