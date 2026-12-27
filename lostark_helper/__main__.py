"""Lost Ark Helper — traductor en pantalla para Lost Ark (inglés → español).

    python -m lostark_helper                       arranca el traductor (en Windows: doble clic en el .exe)
    python -m lostark_helper pantalla|zona|toggle|pause|quit   órdenes a la instancia en marcha
    python -m lostark_helper run --replay CARPETA  prueba con capturas guardadas en vez del juego
    python -m lostark_helper modelo                descarga el traductor local si falta (~470 MB)
    python -m lostark_helper translate "Hello"     prueba la cadena de traductores
    python -m lostark_helper glosario prueba "texto"   cómo aplica el glosario a una frase
    python -m lostark_helper glosario candidatos   términos que se repiten y faltan en el glosario
    python -m lostark_helper exportar              tu caché -> packs/aportacion.jsonl para compartir
    python -m lostark_helper screens               lista los monitores
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path


def cmd_run(a, cfg) -> int:
    from . import app

    replay = None
    if a.replay:
        from .capture import ReplayCapture
        src = Path(a.replay)
        files = sorted(src.glob("*.png")) if src.is_dir() else [src]
        if a.desde is not None or a.hasta is not None:
            files = files[a.desde or 0:(a.hasta + 1) if a.hasta is not None else None]
        replay = ReplayCapture(files, seconds=a.seconds)
    return app.run(cfg, replay)


def cmd_control(a, _cfg) -> int:
    from .app import send_command

    if not send_command(a.cmd):
        print("Lost Ark Helper no está en marcha.")
        return 1
    return 0


def cmd_modelo(a, cfg) -> int:
    from . import config as C
    from .model_download import TOTAL, download, missing

    dest = C.MODELS_DIR / cfg["translate"]["local_model"]
    if not missing(dest):
        print("El traductor ya está descargado en", dest)
        return 0
    last = [-1]

    def progress(done, total, name):
        pct = int(done * 100 / total)
        if pct != last[0]:
            last[0] = pct
            print(f"\r{pct:3d} %  {done / 1e6:.0f}/{TOTAL / 1e6:.0f} MB", end="", flush=True)
    download(dest, progress)
    print("\nListo:", dest)
    return 0


def cmd_translate(a, cfg) -> int:
    from .glossary import Glossary
    from .translators import build_chain

    chain = build_chain(cfg, Glossary.load())
    print("Disponibles:", " → ".join(chain.names) or "ninguno")
    for t in chain.translators:
        t0 = time.perf_counter()
        try:
            out = t.translate(a.text, [])
            print(f"  {t.name:7s} {(time.perf_counter() - t0) * 1000:6.0f} ms  {out}")
        except Exception as e:  # noqa: BLE001
            print(f"  {t.name:7s} ERROR {e}")
    return 0


def cmd_glosario(a, cfg) -> int:
    import re
    from collections import Counter

    from . import config as C
    from .cache import TranslationCache
    from .glossary import Glossary
    from .translators import build_chain

    g = Glossary.load()
    if a.accion == "prueba":
        prot, found = g.protect(a.texto or "")
        print("Exacto:", g.exact(a.texto or ""))
        print("Con marcas:", prot)
        for ph, t, orig in found:
            print(f"  {ph} = {orig} -> {t.es}")
        print("Traducción:", build_chain(cfg, g).translate(a.texto or "", [])[0])
        return 0
    cache = TranslationCache(C.DATA_DIR / "cache.sqlite")
    known = {t.en.lower() for t in g.terms}
    cnt: Counter = Counter()
    for src, *_ in cache.rows(cfg["translate"]["target"]):
        for sent in re.split(r"(?<=[.!?:])\s+", src):
            words = sent.split()
            for n in (3, 2, 1):
                for i in range(1, len(words) - n + 1):       # no la primera palabra de la frase
                    chunk = [w.strip(".,!?:;()\"'") for w in words[i:i + n]]
                    term = " ".join(chunk)
                    if all(c[:1].isupper() for c in chunk) and term.lower() not in known and len(term) > 3:
                        cnt[term] += 1
    print("Términos frecuentes que no están en el glosario (añádelos a glosario/glosario.csv):")
    for term, k in cnt.most_common(a.n):
        print(f"  {k:3d}  {term}")
    return 0


def cmd_exportar(a, cfg) -> int:
    import json

    from . import config as C
    from .cache import TranslationCache

    target = cfg["translate"]["target"]
    rows = TranslationCache(C.DATA_DIR / "cache.sqlite").rows(target, reviewed_only=a.solo_revisadas)
    out = C.ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for src, tr, engine, reviewed in rows:
            f.write(json.dumps({"en": src, target.lower(): tr, "engine": engine.replace(" (caché)", ""),
                                "reviewed": bool(reviewed)}, ensure_ascii=False) + "\n")
    print(f"{len(rows)} frases exportadas a {out}. Solo contiene texto del juego y su traducción.")
    return 0


def cmd_screens(_a, _cfg) -> int:
    from .platform import current

    current().prepare_qt()
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication(sys.argv[:1])
    for i, s in enumerate(QApplication.screens()):
        g = s.geometry()
        print(f"  {i}: {s.name():12s} x={g.x()} y={g.y()} {g.width()}x{g.height()}")
    return 0


def main(argv=None) -> int:
    from . import config as C

    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(prog="lostark_helper", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    ru = sub.add_parser("run", help="arranca el traductor (por defecto)")
    ru.add_argument("--replay", help="carpeta (o imagen) de capturas .png para probar sin el juego")
    ru.add_argument("--desde", type=int, help="con --replay: primera captura (índice)")
    ru.add_argument("--hasta", type=int, help="con --replay: última captura (índice)")
    ru.add_argument("--seconds", type=float, default=2.5, help="segundos por imagen en --replay")
    ru.set_defaults(func=cmd_run)
    for c in ("pantalla", "zona", "toggle", "pause", "region", "quit"):
        sub.add_parser(c, help=f"orden '{c}' a la instancia en marcha").set_defaults(func=cmd_control)
    sub.add_parser("modelo", help="descarga el traductor local (~470 MB)").set_defaults(func=cmd_modelo)
    tr = sub.add_parser("translate", help="prueba los traductores con un texto")
    tr.add_argument("text")
    tr.set_defaults(func=cmd_translate)
    gl = sub.add_parser("glosario", help="prueba el glosario o busca términos que faltan")
    gl.add_argument("accion", choices=["prueba", "candidatos"])
    gl.add_argument("texto", nargs="?")
    gl.add_argument("-n", type=int, default=40)
    gl.set_defaults(func=cmd_glosario)
    ex = sub.add_parser("exportar", help="exporta tu caché de traducciones para compartirla")
    ex.add_argument("-o", "--out", default="packs/aportacion.jsonl")
    ex.add_argument("--solo-revisadas", action="store_true")
    ex.set_defaults(func=cmd_exportar)
    sub.add_parser("screens", help="lista los monitores").set_defaults(func=cmd_screens)

    if not argv or argv[0].startswith("-") and argv[0] not in ("-h", "--help"):
        argv = ["run"] + argv                  # doble clic en el .exe
    a = ap.parse_args(argv)
    cfg = C.load()
    return a.func(a, cfg)


if __name__ == "__main__":
    sys.exit(main())
