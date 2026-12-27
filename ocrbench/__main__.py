"""Banco de pruebas de OCR (Fase 1).

    uv run python -m ocrbench engines
    uv run python -m ocrbench run                         # motores por defecto
    uv run python -m ocrbench run -e tesseract -e tesseract:psm=4,scale=3 -e rapidocr
    uv run python -m ocrbench run -c dialogo -c mision    # solo esas categorías

Resultados en results/<fecha>/: summary.md, per_image.csv y el texto que leyó
cada motor (hyp/<motor>/<categoria>/<imagen>.txt) para revisar los fallos.
"""

from __future__ import annotations

import argparse
import csv
import re
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

from PIL import Image

from . import dataset, engines, metrics

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENGINES = [
    "tesseract",
    "rapidocr",
    # Mejor resultado en subtítulos reales (19/12/2026): 98,4 % y ~90 ms en CPU.
    "rapidocr:Det.limit_side_len=320,Det.box_thresh=0.3,Det.thresh=0.2",
    "rapidocr:Det.model_type=medium,Det.limit_side_len=480",
    "paddleocr",
]
THRESHOLD = 0.95          # precisión de palabras mínima en diálogos para seguir
LATENCY_TARGET_MS = 300   # orientativo: por encima, el overlay se notará lento


def cmd_engines(_args) -> int:
    for name, cls in engines.ENGINES.items():
        ok, why = cls.available()
        print(f"  {'✔' if ok else '✘'} {name:10s} {why}")
        doc = (cls.__doc__ or "").strip().splitlines()
        for ln in doc[1:]:
            print(f"      {ln.strip()}")
    return 0


def pct(x: float) -> str:
    return f"{x * 100:5.1f} %"


def safe(spec: str) -> str:
    return re.sub(r"[^\w.=-]+", "_", spec)


def cmd_run(args) -> int:
    data_root = Path(args.dataset)
    samples, unlabeled = dataset.load(data_root, args.category)
    if unlabeled:
        print(f"Aviso: {len(unlabeled)} imágenes sin .gt.txt se ignoran (etiquétalas con tools/labeler.py).")
    if not samples:
        print(f"No hay imágenes etiquetadas en {data_root}.")
        return 1

    specs = args.engine or DEFAULT_ENGINES
    if not args.engine:  # con la lista por defecto, saltar los que no estén instalados
        specs = [s for s in specs if engines.ENGINES[engines.parse_spec(s)[0]].available()[0]]

    out = Path(args.out) / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    images = {s.path: Image.open(s.path).convert("RGB") for s in samples}
    cats = sorted({s.category for s in samples}, key=lambda c: (c not in dataset.CATEGORIES, dataset.CATEGORIES.index(c) if c in dataset.CATEGORIES else 0, c))

    rows = []
    summary: dict[str, dict] = {}
    for spec in specs:
        print(f"\n== {spec} ==")
        t0 = time.perf_counter()
        eng = engines.create(spec)
        init_s = time.perf_counter() - t0
        eng.recognize(images[samples[0].path])  # calentamiento: carga perezosa de modelos
        per_cat: dict[str, metrics.Score] = {}
        lat: list[float] = []
        for s in samples:
            times = []
            for _ in range(args.repeat):
                t = time.perf_counter()
                hyp = eng.recognize(images[s.path])
                times.append((time.perf_counter() - t) * 1000)
            ms = min(times)
            lat.append(ms)
            sc = metrics.score(s.gt, hyp)
            per_cat[s.category] = per_cat.get(s.category, metrics.ZERO) + sc
            hyp_file = out / "hyp" / safe(spec) / s.category / f"{s.name}.txt"
            hyp_file.parent.mkdir(parents=True, exist_ok=True)
            hyp_file.write_text(hyp + "\n", encoding="utf-8")
            rows.append({
                "engine": spec, "category": s.category, "image": s.path.name,
                "word_acc": round(sc.word_acc, 4), "word_acc_strict": round(sc.word_acc_strict, 4),
                "cer": round(sc.cer, 4), "ref_words": sc.loose_len, "ms": round(ms, 1),
            })
            flag = "" if sc.word_acc >= THRESHOLD else "  <--"
            print(f"  {s.category:8s} {s.name:32s} {pct(sc.word_acc)}  {ms:7.0f} ms{flag}")
        total = sum(per_cat.values(), metrics.ZERO)
        summary[spec] = {"per_cat": per_cat, "total": total, "lat": lat, "init": init_s}

    with open(out / "per_image.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    md = render_summary(summary, cats, len(samples), data_root)
    (out / "summary.md").write_text(md, encoding="utf-8")
    print("\n" + md)
    print(f"Resultados guardados en {out}")
    return 0


def render_summary(summary: dict, cats: list[str], n: int, data_root: Path) -> str:
    lines = [
        f"# Banco de OCR — {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"{n} imágenes etiquetadas de `{data_root}`. Precisión de palabras sin mayúsculas ni puntuación "
        f"(entre paréntesis, la estricta). Latencia por recorte con modelos ya cargados.",
        "",
        "| Motor | " + " | ".join(cats) + " | **Total** | CER | p50 | p95 | carga |",
        "|---|" + "---|" * len(cats) + "---|---|---|---|---|",
    ]
    for spec, d in summary.items():
        cells = []
        for c in cats:
            sc = d["per_cat"].get(c)
            cells.append(f"{pct(sc.word_acc)} ({pct(sc.word_acc_strict)})" if sc else "—")
        lat = sorted(d["lat"])
        p50 = statistics.median(lat)
        p95 = lat[min(len(lat) - 1, round(0.95 * (len(lat) - 1)))]
        t = d["total"]
        lines.append(f"| `{spec}` | " + " | ".join(cells) +
                     f" | **{pct(t.word_acc)}** | {pct(t.cer)} | {p50:.0f} ms | {p95:.0f} ms | {d['init']:.1f} s |")

    lines += ["", "## Veredicto (criterio: diálogos ≥ 95 %)", ""]
    with_dialog = {s: d for s, d in summary.items() if "dialogo" in d["per_cat"]}
    if not with_dialog:
        lines.append("No hay muestras de la categoría `dialogo`; etiqueta algunas para decidir.")
    else:
        best = max(with_dialog, key=lambda s: with_dialog[s]["per_cat"]["dialogo"].word_acc)
        acc = with_dialog[best]["per_cat"]["dialogo"].word_acc
        p50 = statistics.median(with_dialog[best]["lat"])
        ok = acc >= THRESHOLD
        lines.append(f"Mejor motor en diálogos: `{best}` con {pct(acc).strip()} y {p50:.0f} ms de mediana.")
        lines.append("")
        lines.append("**✔ Viable: seguir con la Fase 2.**" if ok else
                     "**✘ Por debajo del umbral:** revisa los fallos en `hyp/`, prueba otras opciones "
                     "(scale, psm, bin) o mejora los recortes antes de descartar.")
        if p50 > LATENCY_TARGET_MS:
            lines.append("")
            lines.append(f"Ojo: la latencia supera {LATENCY_TARGET_MS} ms; prueba GPU (cuda=1 / gpu=1) o recortes más ajustados.")
    n_diag = sum(d["per_cat"]["dialogo"].loose_len for d in with_dialog.values()) // max(1, len(with_dialog))
    if with_dialog and n_diag < 500:
        lines += ["", f"Aviso: solo ~{n_diag} palabras de referencia en diálogos; con menos de ~500 el porcentaje es poco fiable."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="ocrbench", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("engines", help="lista los motores y si están instalados").set_defaults(func=cmd_engines)
    r = sub.add_parser("run", help="ejecuta el banco de pruebas")
    r.add_argument("-e", "--engine", action="append", help="spec de motor (repetible), p. ej. tesseract:psm=4")
    r.add_argument("-c", "--category", action="append", help="limitar a esta categoría (repetible)")
    r.add_argument("--dataset", default=str(ROOT / "dataset" / "crops"))
    r.add_argument("--out", default=str(ROOT / "results"))
    r.add_argument("--repeat", type=int, default=1, help="repeticiones por imagen; se toma el mínimo")
    r.set_defaults(func=cmd_run)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
