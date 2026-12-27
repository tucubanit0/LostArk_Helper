"""Piezas comunes de las pruebas: traductores falsos, reloj falso, imágenes
de las capturas y generadores de imágenes sintéticas."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from lostark_helper.translators import TranslateError, Translator

FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Las capturas de diálogo de fixtures/ son la franja inferior (y 680–1080) de
# capturas de 1920x1080: incluye la caja de diálogo y la franja de subtítulos.
CROP_ORIGIN = (0, 680)
SCREEN = (1920, 1080)

# Texto que lee el OCR del modo diálogo en cada captura (comprobado a mano).
KRISSA = {
    "krissa_113.png": "I have been waiting for you.",
    "krissa_114.png": "Now I think I can finally move forward..",
    "krissa_115.png": "... and confront my past.",
    "krissa_116.png": "... and confront my past.",          # la misma frase que la anterior
    "krissa_117.png": "I couldn't bring myself to put her out of her misery.",
}

FONT_PATHS = [
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
]


def font(size: int):
    for p in FONT_PATHS:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size=size)


def full_frame(crop: Path | str) -> Image.Image:
    """Reconstruye una captura de 1920x1080 a partir de una franja de fixtures/
    (lo que queda fuera de la franja, en negro)."""
    img = Image.new("RGB", SCREEN)
    img.paste(Image.open(FIXTURES / crop).convert("RGB"), CROP_ORIGIN)
    return img


def cinematic_frame(subtitle: str, seed: int = 0) -> Image.Image:
    """Cinemática con bandas negras: escena (degradado suave) en y 0–870, negro
    debajo, y el subtítulo en blanco (~30 px) centrado en y≈745."""
    w, h = SCREEN
    yy, xx = np.mgrid[0:870, 0:w]
    scene = np.stack([(40 + 60 * xx / w + 10 * seed) % 255, 50 + 50 * yy / 870,
                      np.full_like(xx, 70.0)], axis=-1).astype(np.uint8)
    arr = np.zeros((h, w, 3), np.uint8)
    arr[:870] = scene
    img = Image.fromarray(arr)
    d = ImageDraw.Draw(img)
    f = font(30)
    x0, y0, x1, y1 = d.textbbox((0, 0), subtitle, font=f)
    d.text(((w - (x1 - x0)) // 2, 745 - (y1 - y0) // 2), subtitle, font=f, fill=(245, 245, 245))
    return img


class FakeClock:
    """Reloj controlado por la prueba (sustituye a time.monotonic)."""

    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> float:
        self.t += dt
        return self.t


class FakeTranslator(Translator):
    """Traductor de pega: devuelve "<prefijo><texto>" y apunta lo que recibe.

    fail: lanza TranslateError en translate(); fail_many: en translate_many();
    fail_on: lanza solo con los textos que contienen esa cadena."""

    def __init__(self, name="falso", prefix=None, available=True, fail=False, fail_many=False,
                 fail_on=None, fail_warmup=False):
        self.name = name
        self.prefix = f"{name}:" if prefix is None else prefix
        self._available = available
        self.fail, self.fail_many, self.fail_on, self.fail_warmup = fail, fail_many, fail_on, fail_warmup
        self.calls: list[str] = []
        self.batches: list[list[str]] = []
        self.contexts: list[list[str]] = []

    def available(self):
        return self._available

    def warmup(self):
        if self.fail_warmup:
            raise RuntimeError("no se pudo precargar")

    def translate(self, text, context):
        self.calls.append(text)
        self.contexts.append(list(context))
        if self.fail or (self.fail_on and self.fail_on in text):
            raise TranslateError(f"{self.name} falló")
        return self.prefix + text

    def translate_many(self, texts):
        self.batches.append(list(texts))
        if self.fail_many:
            raise TranslateError(f"{self.name} falló en lote")
        return [self.translate(t, []) for t in texts]


class FakeChain:
    """Lo que el modo pantalla espera de una TranslatorChain."""

    def __init__(self, prefix="ES:"):
        self.prefix = prefix
        self.batches: list[list[str]] = []

    def translate_many(self, texts):
        self.batches.append(list(texts))
        return [(self.prefix + t, "falso") for t in texts]


class FakeCache:
    def __init__(self):
        self.puts: list[tuple] = []

    def put(self, text, target, translation, engine):
        self.puts.append((text, target, translation, engine))


def insert_reviewed(db_path, text, translation, target="ES"):
    """Una corrección a mano en la caché: se escribe directamente con sqlite."""
    import sqlite3
    import time

    from lostark_helper.textproc import cache_key

    db = sqlite3.connect(str(db_path))
    db.execute("INSERT OR REPLACE INTO translations (key, target, source_text, translation, engine, reviewed, created)"
               " VALUES (?, ?, ?, ?, 'manual', 1, ?)", (cache_key(text), target, text, translation, time.time()))
    db.commit()
    db.close()
