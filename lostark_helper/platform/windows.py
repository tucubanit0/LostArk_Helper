"""Windows: captura con mss (GDI), ventana del juego vía API de Windows, atajos
globales con RegisterHotKey y overlay excluido de las capturas.

Solo se leen la pantalla y datos públicos de ventanas (título, posición): nada de
abrir el proceso del juego, leer su memoria ni enviarle teclas.
"""

from __future__ import annotations

import threading
import time

import numpy as np

from ..capture import Capture, CaptureError, GameHidden, Region
from . import winapi

NAME = "windows"
CONTROL_ADDRESS = "lostark-helper"          # tubería con nombre: \\.\pipe\lostark-helper
PIPE_PATH = r"\\.\pipe\lostark-helper"
HAS_HOTKEYS = True
Hotkeys = winapi.Hotkeys


def prepare_qt() -> None:
    import os
    winapi.make_dpi_aware()
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")   # píxeles reales, como la captura


def extra_window_flags():
    from PySide6.QtCore import Qt
    return Qt.WindowType(0)


def prepare_native(widget, click_through: bool = True) -> None:
    """Al crear la ventana nativa: nunca robar el foco y quedar fuera de las capturas."""
    hwnd = int(widget.winId())
    if click_through:
        winapi.set_no_activate(hwnd)
    if not winapi.exclude_from_capture(hwnd) and not getattr(widget, "_warned", False):
        widget._warned = True
        print("Aviso: Windows no permite excluir el overlay de las capturas (hace falta Windows 10 2004+)")


def capture_exclusion_supported() -> bool:
    return winapi.CAPTURE_EXCLUSION is not False


def send_command(cmd: str) -> bool:
    """Envía una orden a la instancia en marcha por la tubería (sin Qt: rápido)."""
    try:
        with open(PIPE_PATH, "wb", buffering=0) as f:
            f.write(cmd.encode() + b"\n")
        return True
    except OSError:
        return False


def server_name() -> str:
    return CONTROL_ADDRESS


class ScreenCapture(Capture):
    name = "pantalla"

    def __init__(self):
        import mss  # noqa: F401  (comprobar que está)
        self._local = threading.local()

    def _sct(self):
        s = getattr(self._local, "sct", None)
        if s is None:
            import mss
            s = self._local.sct = mss.mss()
        return s

    def grab(self, region: Region) -> np.ndarray:
        x, y, w, h = map(int, region)
        try:
            shot = self._sct().grab({"left": x, "top": y, "width": max(1, w), "height": max(1, h)})
        except Exception as e:  # noqa: BLE001
            raise CaptureError(str(e)) from e
        return np.frombuffer(shot.bgra, np.uint8).reshape(shot.height, shot.width, 4)[:, :, 2::-1].copy()


class GameWindow:
    """La ventana de Lost Ark. Solo se leen datos públicos de la ventana (título,
    posición, si está minimizada); nunca se abre el proceso del juego."""

    def __init__(self, screen: ScreenCapture, title: str = "LOST ARK"):
        self.screen, self.title = screen, title
        self.hwnd: int | None = None
        self._t_find = 0.0
        self._geom = None
        self._t_geom = 0.0

    def find(self) -> int | None:
        if self.hwnd and winapi.user32.IsWindow(self.hwnd):
            return self.hwnd
        self.hwnd = None
        now = time.monotonic()
        if now - self._t_find < 1.5:
            return None
        self._t_find = now
        self.hwnd = winapi.find_window(self.title)
        if self.hwnd:
            print(f"Juego encontrado: {winapi.window_title(self.hwnd)} en {winapi.client_rect(self.hwnd)}")
        return self.hwnd

    def geometry(self) -> Region | None:
        now = time.monotonic()
        if self._geom and now - self._t_geom < 0.5 and self.hwnd:
            return self._geom
        hwnd = self.find()
        if not hwnd:
            return None
        g = winapi.client_rect(hwnd)
        if not g or g[2] < 200 or g[3] < 200:      # minimizado: la ventana mide 0
            return self._geom
        self._geom, self._t_geom = g, now
        return g

    def visible(self) -> bool:
        """Ni minimizado ni tapado por otra ventana (que no sea nuestra) en su sitio."""
        hwnd = self.find()
        if not hwnd or winapi.is_minimized(hwnd):
            return False
        fg = winapi.foreground()
        if not fg or fg == hwnd or winapi.window_pid(fg) == winapi.own_pid():
            return True
        g = self.geometry()
        if not g:
            return False
        fx, fy, fw, fh = winapi.window_rect(fg)
        gx, gy, gw, gh = g
        ix = max(0, min(fx + fw, gx + gw) - max(fx, gx))
        iy = max(0, min(fy + fh, gy + gh) - max(fy, gy))
        return ix * iy < 0.15 * gw * gh      # otra ventana tapa poco o nada del juego

    def grab(self) -> np.ndarray | None:
        """Imagen del área del juego, o None si aún no se ha encontrado."""
        if not self.find():
            return None
        if not self.visible():
            raise GameHidden("el juego no se ve")
        g = self.geometry()
        if not g:
            raise GameHidden("el juego no se ve")
        return self.screen.grab(g)


def create_capture(cfg: dict):
    """(captura del escritorio, ventana del juego)."""
    base = ScreenCapture()
    return base, GameWindow(base, cfg.get("game_title", "LOST ARK"))
