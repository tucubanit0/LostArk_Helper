"""Windows: captura con mss (GDI), ventana del juego vía API de Windows, atajos
globales con RegisterHotKey y overlay excluido de las capturas (salvo que el
usuario active «Mostrar traducciones en capturas»).

Solo se leen la pantalla y datos públicos de ventanas (título, posición): nada de
abrir el proceso del juego, leer su memoria ni enviarle teclas.
"""

from __future__ import annotations

import threading
import time
import weakref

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


# Ventanas de traducción ya creadas (para cambiar la opción en caliente) y la opción.
_translation_windows: "weakref.WeakSet" = weakref.WeakSet()
_in_captures = False


def prepare_native(widget, click_through: bool = True) -> None:
    """Al crear la ventana nativa: nunca robar el foco y quedar fuera de las capturas.
    Las ventanas de traducción (las que dejan pasar los clics) siguen la opción
    «Mostrar traducciones en capturas»; el selector de zona queda siempre fuera."""
    hwnd = int(widget.winId())
    if click_through:
        winapi.set_no_activate(hwnd)
        _translation_windows.add(widget)
        _apply_capture_mode(widget, _in_captures)
    else:
        _apply_capture_mode(widget, False)


def _apply_capture_mode(widget, visible: bool) -> None:
    hwnd = int(widget.winId())
    if visible:
        winapi.include_in_capture(hwnd)
    elif not winapi.exclude_from_capture(hwnd) and not getattr(widget, "_warned", False):
        widget._warned = True
        print("Aviso: Windows no permite excluir el overlay de las capturas (hace falta Windows 10 2004+)")


def capture_exclusion_supported() -> bool:
    """¿Sabe Windows dejar nuestras ventanas fuera de las capturas? (No dice si el
    usuario las quiere ver en ellas: eso es visible_in_captures().)"""
    return winapi.CAPTURE_EXCLUSION is not False


def set_visible_in_captures(visible: bool) -> None:
    """Opción «Mostrar traducciones en capturas» (Win+Mayús+S, Impr Pant, OBS,
    Discord): quita la exclusión de las ventanas de traducción ya creadas y de las
    que se creen después; al desactivarla se vuelven a excluir. Mientras está
    activa, nuestra propia captura también las ve: app.py no sigue el modo
    pantalla en vivo y oculta las traducciones al capturar."""
    global _in_captures
    _in_captures = bool(visible)
    for w in list(_translation_windows):
        try:
            _apply_capture_mode(w, _in_captures)
        except RuntimeError:          # la ventana de Qt ya no existe
            _translation_windows.discard(w)


def visible_in_captures() -> bool:
    return _in_captures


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
        try:
            import cv2
            self._cv2 = cv2
        except ImportError:
            self._cv2 = None

    def _sct(self):
        s = getattr(self._local, "sct", None)
        if s is None:
            import mss
            # mss 10 renombró mss.mss() a mss.MSS() (el viejo avisa de que se irá).
            s = self._local.sct = (getattr(mss, "MSS", None) or mss.mss)()
        return s

    def grab(self, region: Region) -> np.ndarray:
        x, y, w, h = map(int, region)
        try:
            shot = self._sct().grab({"left": x, "top": y, "width": max(1, w), "height": max(1, h)})
        except Exception as e:  # noqa: BLE001
            raise CaptureError(str(e)) from e
        bgra = np.frombuffer(shot.raw, np.uint8).reshape(shot.height, shot.width, 4)
        if self._cv2 is not None:      # 1920x1080: <1 ms, frente a ~8 ms reordenando con numpy
            return self._cv2.cvtColor(bgra, self._cv2.COLOR_BGRA2RGB)
        return bgra[:, :, 2::-1].copy()


def _group_boxes(boxes: list[Region], slack: float = 1.5) -> list[tuple[Region, list[int]]]:
    """Agrupa zonas cercanas para capturarlas de una vez (cada captura tiene un coste
    fijo): una zona entra en un grupo si el rectángulo que engloba a todas no pasa
    de `slack` veces la suma de sus áreas. Devuelve [(rectángulo, índices)]."""
    groups: list[list] = []          # [rectángulo, índices, suma de áreas]
    for i, (x, y, w, h) in enumerate(boxes):
        if w <= 0 or h <= 0:
            continue
        for gr in groups:
            bx, by, bw, bh = gr[0]
            x0, y0 = min(bx, x), min(by, y)
            x1, y1 = max(bx + bw, x + w), max(by + bh, y + h)
            if (x1 - x0) * (y1 - y0) <= slack * (gr[2] + w * h):
                gr[0], gr[2] = (x0, y0, x1 - x0, y1 - y0), gr[2] + w * h
                gr[1].append(i)
                break
        else:
            groups.append([(x, y, w, h), [i], w * h])
    return [(r, idx) for r, idx, _ in groups]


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
        now = time.monotonic()
        if self.hwnd and winapi.user32.IsWindow(self.hwnd):
            if now - self._t_find < 5:
                return self.hwnd
            # De vez en cuando, mirar si hay otra "LOST ARK" más grande: la de carga
            # o el lanzador pueden aparecer antes que la del juego y seguir abiertos.
            self._t_find = now
            best = winapi.find_window(self.title)
            if best and best != self.hwnd and winapi.window_area(best) > winapi.window_area(self.hwnd):
                self._use(best)
            return self.hwnd
        self.hwnd = None
        if now - self._t_find < 1.5:
            return None
        self._t_find = now
        found = winapi.find_window(self.title)
        if found:
            self._use(found)
        return self.hwnd

    def _use(self, hwnd: int) -> None:
        self.hwnd, self._geom = hwnd, None
        print(f"Juego encontrado: {winapi.window_title(hwnd)} en {winapi.client_rect(hwnd)}")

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

    def _visible_geometry(self) -> Region | None:
        """Posición del juego si se ve; None si aún no se ha encontrado. Se lee una
        sola vez por captura: si la ventana desaparece a medias, GameHidden (no un
        recorte con una geometría None)."""
        if not self.find():
            return None
        if not self.visible():
            raise GameHidden("el juego no se ve")
        g = self.geometry()
        if not g:
            raise GameHidden("el juego no se ve")
        return tuple(int(v) for v in g)

    def grab(self) -> np.ndarray | None:
        """Imagen del área del juego, o None si aún no se ha encontrado."""
        g = self._visible_geometry()
        return None if g is None else self.screen.grab(g)

    def grab_regions(self, regions: list[Region]) -> list[np.ndarray] | None:
        """Solo las zonas pedidas (coordenadas de pantalla), recortadas a la ventana
        del juego y en el mismo orden. La caja de diálogo son ~0,6 MB por captura
        frente a los ~8 MB de la ventana entera; zonas cercanas (diálogo y franja de
        cinemática) se capturan de una vez. None si el juego no se ha encontrado."""
        g = self._visible_geometry()
        if g is None:
            return None
        gx, gy, gw, gh = g
        boxes = []
        for x, y, w, h in regions:
            x0, y0 = max(int(x), gx), max(int(y), gy)
            x1, y1 = min(int(x + w), gx + gw), min(int(y + h), gy + gh)
            boxes.append((x0, y0, max(0, x1 - x0), max(0, y1 - y0)))
        out: list[np.ndarray] = [np.zeros((0, 0, 3), np.uint8)] * len(boxes)
        for (bx, by, bw, bh), idx in _group_boxes(boxes):
            img = self.screen.grab((bx, by, bw, bh))
            if len(idx) == 1:
                out[idx[0]] = img
                continue
            for i in idx:
                x, y, w, h = boxes[i]
                out[i] = img[y - by:y - by + h, x - bx:x - bx + w].copy()
        return out


def create_capture(cfg: dict):
    """(captura del escritorio, ventana del juego)."""
    base = ScreenCapture()
    return base, GameWindow(base, cfg.get("game_title", "LOST ARK"))
