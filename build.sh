#!/usr/bin/env bash
# Compila la versión de Windows desde Linux con Wine y deja un zip listo para probar.
#
#   ./build.sh               -> dist/LostArkHelper/ y dist/LostArkHelper-<versión>.zip (con el modelo)
#   ./build.sh --sin-modelo  -> dist/LostArkHelper-<versión>-sin-modelo.zip (el modelo se
#                               descarga solo al primer arranque; para la release de GitHub)
#
# Variables de entorno (lo que no está en el repositorio):
#   WINEPREFIX  prefijo de Wine con Python 3.12 para Windows en C:\Python312 y los paquetes
#               de requirements-windows.txt          (por defecto: ./.build/wine)
#   MODEL_DIR   carpeta del traductor local opus-mt-en-es (config.json, model.bin, *.spm…)
#                                                      (por defecto: ./models/opus-mt-en-es)
# Ejemplo:
#   WINEPREFIX=~/lostark-wine MODEL_DIR=~/modelos/opus-mt-en-es ./build.sh
#
# Preparar el prefijo (una vez): instalar Python 3.12 de 64 bits para Windows en
# C:\Python312 y luego
#   wine 'C:\Python312\python.exe' -m pip install -r requirements-windows.txt
set -euo pipefail
# Rutas relativas de las variables: respecto a donde se lanza, antes de cambiar de carpeta.
if [[ -n "${WINEPREFIX:-}" ]]; then WINEPREFIX=$(realpath -m -- "$WINEPREFIX"); fi
if [[ -n "${MODEL_DIR:-}" ]]; then MODEL_DIR=$(realpath -m -- "$MODEL_DIR"); fi
cd "$(dirname "$0")"
ROOT=$PWD

SIN_MODELO=0
for arg in "$@"; do
  case "$arg" in
    --sin-modelo) SIN_MODELO=1 ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "Opción desconocida: $arg (usa --sin-modelo o --help)"; exit 2 ;;
  esac
done

VERSION=$(tr -d '[:space:]' < VERSION)
export WINEPREFIX="${WINEPREFIX:-$ROOT/.build/wine}"
export WINEDEBUG=-all
MODEL_DIR="${MODEL_DIR:-$ROOT/models/opus-mt-en-es}"
PYDIR="$WINEPREFIX/drive_c/Python312"
SP="$PYDIR/Lib/site-packages"
PY='C:\Python312\python.exe'

test -x "$(command -v wine)" || { echo "Error: falta wine"; exit 1; }
test -f "$PYDIR/python.exe" || { echo "Error: no hay Python de Windows en $PYDIR (¿WINEPREFIX?)"; exit 1; }
if [[ $SIN_MODELO == 0 ]]; then
  test -f "$MODEL_DIR/model.bin" || {
    echo "Error: no está el modelo en $MODEL_DIR (pon MODEL_DIR=… o usa --sin-modelo)"; exit 1; }
fi

echo "== Lost Ark Helper $VERSION · Wine: $WINEPREFIX"
rm -rf build dist/LostArkHelper
wine "$PY" -m PyInstaller LostArkHelper.spec --noconfirm --log-level WARN 2>&1 | grep -v -E "MESA|fixme|pci id|Excluding Wine built-in DLL" || true
OUT=dist/LostArkHelper
test -f "$OUT/LostArkHelper.exe" || {
  echo "Error: no se generó el .exe (si PyInstaller no dijo nada, puede que se cortara Wine, p. ej. por un 'wineserver -k' en el mismo prefijo: vuelve a intentarlo)"; exit 1; }

# Runtime de Visual C++ (originales de Microsoft, redistribuibles): PyInstaller las
# descarta en Wine porque allí son imitaciones. Así no hace falta instalar nada en Windows.
for f in "$PYDIR"/vcruntime140.dll "$PYDIR"/vcruntime140_1.dll "$SP"/shiboken6/{msvcp140,msvcp140_1,msvcp140_2,concrt140}.dll; do
  name=$(basename "$f")
  # sin duplicados que solo cambian en mayúsculas (en Windows chocarían al descomprimir)
  ls "$OUT/_internal" | grep -qix "$name" || cp "$f" "$OUT/_internal/"
done

# Junto al .exe (lo que el jugador puede tocar o leer): glosario, paquetes, LÉEME,
# licencias, versión y el modelo.
mkdir -p "$OUT/glosario" "$OUT/packs" "$OUT/models"
cp glosario/glosario.csv "$OUT/glosario/"
cp -r packs/. "$OUT/packs/" 2>/dev/null || true
rm -f "$OUT/packs/aportacion.jsonl"          # aportación personal de quien compila
cp LEEME.txt LICENSE THIRD_PARTY.md VERSION "$OUT/"

# licencias\: textos de licencia de cada paquete que va dentro (los piden Apache-2.0, MIT,
# BSD, LGPL…), de Python y de PyInstaller, más docs/licencias (LGPLv3 de Qt, CC-BY del modelo).
python3 - "$OUT" "$SP" "$PYDIR" build/LostArkHelper/PYZ-00.toc docs/licencias <<'EOF'
import email, re, shutil, sys
from pathlib import Path

out, sp, pydir, pyz_toc, extra = map(Path, sys.argv[1:])
internal, lic = out / "_internal", out / "licencias"
shutil.rmtree(lic, ignore_errors=True)
lic.mkdir()
# Qué va dentro: carpetas y ficheros de _internal + módulos del archivo PYZ.
bundled = {p.name.lower().removesuffix(".pyd") for p in internal.iterdir()}
bundled |= {m.lower() for m in re.findall(r"\('([A-Za-z0-9_]+)[.']", pyz_toc.read_text(encoding="utf-8"))}
KEYS = ("LICEN", "COPYING", "NOTICE")
for di in sorted(sp.glob("*.dist-info")):
    meta = email.message_from_string((di / "METADATA").read_text(encoding="utf-8", errors="replace"))
    tops = {l.split(",")[0].split("/")[0] for l in (di / "RECORD").read_text(encoding="utf-8").splitlines() if l}
    tops = {t.lower().removesuffix(".py"): t for t in tops if not t.endswith(".dist-info") and t != ".."}
    if meta["Name"].lower() != "pyinstaller" and not tops.keys() & bundled:   # el cargador del .exe es de PyInstaller
        continue
    dest = lic / f"{meta['Name']}-{meta['Version']}"
    dest.mkdir()
    for p in di.rglob("*"):
        if p.is_file() and any(k in p.name.upper() for k in KEYS):
            shutil.copy(p, dest / p.relative_to(di).as_posix().removeprefix("licenses/").replace("/", "_"))
    for top in tops.keys() & bundled:   # avisos que vienen dentro del paquete (onnxruntime, cv2…)
        for p in (sp / tops[top]).glob("*") if (sp / tops[top]).is_dir() else []:
            if p.is_file() and any(k in p.name.upper().replace("-", "") for k in KEYS + ("THIRDPARTY",)):
                shutil.copy(p, dest / p.name)
    name = (meta.get("License-Expression") or (meta.get("License") or "").strip().split("\n")[0]
            or ", ".join(c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License")))
    (dest / "LICENCIA.txt").write_text(f"{meta['Name']} {meta['Version']}\nLicencia: {name}\n", encoding="utf-8")
shutil.copy(pydir / "LICENSE.txt", lic / "Python-LICENSE.txt")
for p in extra.glob("*.txt"):
    shutil.copy(p, lic / p.name)
print("Licencias:", ", ".join(sorted(p.name for p in lic.iterdir())))
EOF

if [[ $SIN_MODELO == 0 ]]; then
  cp -rL "$MODEL_DIR" "$OUT/models/opus-mt-en-es"
  ZIP="dist/LostArkHelper-$VERSION.zip"
else
  ZIP="dist/LostArkHelper-$VERSION-sin-modelo.zip"
fi
rm -f "$ZIP"
python3 -c "import shutil,sys; shutil.make_archive(sys.argv[1][:-4], 'zip', 'dist', 'LostArkHelper')" "$ZIP"
du -sh "$OUT" "$ZIP"
