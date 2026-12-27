"""Captura de pantalla: piezas comunes a Linux y Windows.

Cada sistema aporta (lostark_helper/platform/…):
- una captura de escritorio por regiones (Linux: KWin/Spectacle; Windows: mss);
- una GameWindow que localiza la ventana del juego por su título, sabe su
  posición y si se ve, y captura su contenido SIN nuestras ventanas encima.

Todas las capturas devuelven un numpy array RGB (alto, ancho, 3) en píxeles.
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np

Region = tuple[int, int, int, int]  # x, y, ancho, alto (coordenadas de pantalla)


class CaptureError(RuntimeError):
    pass


class NotAuthorized(CaptureError):
    pass


class GameHidden(CaptureError):
    """El juego no está abierto, está minimizado o tapado: no hay nada que leer."""


class Capture:
    name = "base"

    def grab(self, region: Region) -> np.ndarray:  # pragma: no cover
        raise NotImplementedError

    def close(self) -> None:
        pass


class GameAwareCapture(Capture):
    """Lee regiones (coordenadas de pantalla) de una sola captura del juego.

    Si el juego no está abierto lanza GameHidden: no se lee el escritorio (antes
    se traducía lo que hubiera en la pantalla, p. ej. el navegador). Con
    `fallback_desktop=True` (región fijada a mano en config.json) sí se lee."""

    def __init__(self, base: Capture, game, fallback_desktop: bool = False):
        self.base, self.game, self.fallback_desktop = base, game, fallback_desktop
        self.name = f"{base.name}+juego"

    def grab_many(self, regions):
        if hasattr(self.game, "grab_regions"):          # la plataforma sabe capturar solo esas zonas
            out = self.game.grab_regions(regions)
            if out is not None:
                return out
        else:
            img = self.game.grab()
            if img is not None:
                g = self.game.geometry()
                if g is None:
                    raise GameHidden("el juego no se ve")
                gx, gy = g[0], g[1]
                return [img[max(0, y - gy):max(0, y - gy + h), max(0, x - gx):max(0, x - gx + w)].copy()
                        for x, y, w, h in regions]
        if self.fallback_desktop:
            return [self.base.grab(r) for r in regions]
        raise GameHidden("no se encuentra la ventana del juego")

    def grab(self, region):
        return self.grab_many([region])[0]

    def close(self):
        self.base.close()


class ReplayCapture(Capture):
    """Simula la pantalla con una lista de imágenes; avanza cada `seconds`."""

    name = "replay"

    def __init__(self, paths: list[Path], seconds: float = 2.0, origin: tuple[int, int] = (0, 0)):
        from PIL import Image

        if not paths:
            raise CaptureError("replay sin imágenes")
        self._imgs = [np.asarray(Image.open(p).convert("RGB")) for p in paths]
        self._seconds = seconds
        self._t0: float | None = None     # empieza a contar en la primera captura, no al crearse
                                          # (la app tarda unos segundos en cargar)
        self._origin = origin
        self.index = 0

    @property
    def size(self) -> tuple[int, int]:
        h, w = self._imgs[0].shape[:2]
        return w, h

    def grab(self, region: Region) -> np.ndarray:
        if self._t0 is None:
            self._t0 = time.monotonic()
        self.index = min(int((time.monotonic() - self._t0) / self._seconds), len(self._imgs) - 1)
        img = self._imgs[self.index]
        x, y, w, h = region
        x -= self._origin[0]
        y -= self._origin[1]
        return img[max(0, y):y + h, max(0, x):x + w].copy()

    @property
    def finished(self) -> bool:
        if self._t0 is None:
            return False
        return (time.monotonic() - self._t0) / self._seconds >= len(self._imgs)


class ReplayGame:
    """La "ventana del juego" en pruebas: la imagen entera de un ReplayCapture."""

    def __init__(self, replay: ReplayCapture):
        self.replay = replay

    def find(self):
        return True

    def geometry(self) -> Region:
        w, h = self.replay.size
        return 0, 0, w, h

    def grab(self):
        w, h = self.replay.size
        return self.replay.grab((0, 0, w, h))
