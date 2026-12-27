"""Captura de pantallas para el conjunto de pruebas (KDE Plasma / Wayland).

Usa Spectacle en modo segundo plano, que en Wayland pasa por KWin y no necesita
permisos extra. No toca el proceso del juego: es una captura de pantalla normal.

    uv run python tools/capture.py once                 # una captura del monitor actual
    uv run python tools/capture.py loop -i 2            # cada 2 s, solo si la imagen cambió
    uv run python tools/capture.py loop -i 2 --mode window

Las capturas van a dataset/raw/. Luego se recortan y etiquetan con tools/labeler.py.
Para la Fase 2 (tiempo real) Spectacle es lento; allí se usará el portal
ScreenCast de xdg-desktop-portal con PipeWire.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "dataset" / "raw"
MODES = {"monitor": "-m", "screen": "-f", "window": "-a"}


def grab(path: Path, mode: str) -> bool:
    if shutil.which("spectacle"):
        cmd = ["spectacle", "-b", "-n", MODES[mode], "-o", str(path)]
    elif shutil.which("grim"):  # compositores wlroots (Sway, Hyprland)
        cmd = ["grim", str(path)]
    else:
        sys.exit("No encuentro spectacle ni grim.")
    subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    # Spectacle puede volver antes de terminar de escribir el archivo.
    for _ in range(50):
        if path.exists() and path.stat().st_size > 0:
            time.sleep(0.05)
            return True
        time.sleep(0.05)
    return False


def thumb(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("L").resize((160, 90)), dtype=np.float32)


def name() -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]  # hasta milisegundos
    return RAW / f"{stamp}.png"


def cmd_once(args) -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    if args.delay:
        time.sleep(args.delay)
    p = name()
    t = time.perf_counter()
    ok = grab(p, args.mode)
    print(f"{p}  ({(time.perf_counter() - t) * 1000:.0f} ms)" if ok else "La captura falló.")
    return 0 if ok else 1


def cmd_loop(args) -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    prev = None
    kept = 0
    print(f"Capturando cada {args.interval} s en {RAW} (Ctrl+C para parar)…")
    try:
        while True:
            t0 = time.monotonic()
            p = name()
            if grab(p, args.mode):
                cur = thumb(p)
                diff = float(np.abs(cur - prev).mean()) if prev is not None else 255.0
                if diff >= args.threshold:
                    kept += 1
                    prev = cur
                    print(f"  + {p.name}  (cambio {diff:.1f})  total {kept}")
                else:
                    p.unlink(missing_ok=True)
            time.sleep(max(0.0, args.interval - (time.monotonic() - t0)))
    except KeyboardInterrupt:
        print(f"\n{kept} capturas guardadas.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("once", help="una captura")
    o.add_argument("-d", "--delay", type=float, default=0, help="esperar N segundos antes")
    lp = sub.add_parser("loop", help="captura periódica, descarta imágenes casi iguales")
    lp.add_argument("-i", "--interval", type=float, default=2.0)
    lp.add_argument("-t", "--threshold", type=float, default=4.0,
                    help="diferencia media mínima (0-255) para guardar; súbelo si guarda demasiadas")
    for sp in (o, lp):
        sp.add_argument("--mode", choices=MODES, default="monitor",
                        help="monitor actual (defecto), escritorio completo o ventana activa")
    o.set_defaults(func=cmd_once)
    lp.set_defaults(func=cmd_loop)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
