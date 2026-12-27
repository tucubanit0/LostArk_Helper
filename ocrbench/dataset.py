"""Conjunto de pruebas.

Estructura (portable tal cual al proyecto de Windows):

    dataset/crops/<categoria>/<nombre>.png      recorte de la región con texto
    dataset/crops/<categoria>/<nombre>.gt.txt   texto correcto (transcripción humana)
    dataset/crops/<categoria>/<nombre>.json     opcional: captura de origen y región

Solo cuentan las imágenes con .gt.txt; el resto se ignora y se avisa.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

CATEGORIES = ["dialogo", "mision", "tooltip", "menu", "chat", "evento"]
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


@dataclass
class Sample:
    path: Path
    category: str
    gt: str

    @property
    def name(self) -> str:
        return self.path.stem


def gt_path(img: Path) -> Path:
    return img.with_name(img.stem + ".gt.txt")


def load(root: Path, categories: list[str] | None = None) -> tuple[list[Sample], list[Path]]:
    samples: list[Sample] = []
    unlabeled: list[Path] = []
    if not root.is_dir():
        return samples, unlabeled
    for cat_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        if categories and cat_dir.name not in categories:
            continue
        for img in sorted(cat_dir.iterdir()):
            if img.suffix.lower() not in IMAGE_EXTS:
                continue
            gt = gt_path(img)
            if gt.exists():
                samples.append(Sample(img, cat_dir.name, gt.read_text(encoding="utf-8")))
            else:
                unlabeled.append(img)
    return samples, unlabeled
