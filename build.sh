#!/usr/bin/env bash
# Compila la versión de Windows desde Linux con Wine y deja un zip listo para probar.
#   ./build.sh            -> dist/LostArkHelper/ y dist/LostArkHelper-<versión>.zip (con el modelo)
#   ./build.sh --sin-modelo  -> zip sin el traductor local (para la release de GitHub)
set -euo pipefail
cd "$(dirname "$0")"
VERSION=$(cat VERSION)
export WINEPREFIX="$PWD/.build/wine" WINEDEBUG=-all
PY='C:\Python312\python.exe'

rm -rf build dist/LostArkHelper
wine "$PY" -m PyInstaller LostArkHelper.spec --noconfirm --log-level WARN 2>&1 | grep -v -E "MESA|fixme" || true
OUT=dist/LostArkHelper
test -f "$OUT/LostArkHelper.exe" || { echo "Error: no se generó el .exe"; exit 1; }

# Runtime de Visual C++ (originales de Microsoft, redistribuibles): PyInstaller las
# descarta en Wine porque allí son imitaciones. Así no hace falta instalar nada en Windows.
SP=".build/wine/drive_c/Python312"
for f in "$SP"/vcruntime140.dll "$SP"/vcruntime140_1.dll "$SP"/Lib/site-packages/shiboken6/{msvcp140,msvcp140_1,msvcp140_2,concrt140}.dll; do
  name=$(basename "$f")
  # sin duplicados que solo cambian en mayúsculas (en Windows chocarían al descomprimir)
  ls "$OUT/_internal" | grep -qix "$name" || cp "$f" "$OUT/_internal/"
done

# Junto al .exe (lo que el jugador puede tocar): glosario, paquetes, modelo y el LÉEME.
mkdir -p "$OUT/glosario" "$OUT/packs" "$OUT/models"
cp glosario/glosario.csv "$OUT/glosario/"
cp -r packs/. "$OUT/packs/" 2>/dev/null || true
cp LEEME.txt "$OUT/"
if [[ "${1:-}" != "--sin-modelo" ]]; then
  cp -rL models/opus-mt-en-es "$OUT/models/"
  ZIP="dist/LostArkHelper-$VERSION.zip"
else
  ZIP="dist/LostArkHelper-$VERSION-sin-modelo.zip"
fi
rm -f "$ZIP"
python3 -c "import shutil,sys; shutil.make_archive(sys.argv[1][:-4], \"zip\", \"dist\", \"LostArkHelper\")" "$ZIP"
du -sh "$OUT" "$ZIP"
