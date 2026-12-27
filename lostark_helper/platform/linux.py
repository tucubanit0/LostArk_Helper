"""Linux (KDE Plasma 6, Wayland): captura con KWin, overlay sobre XWayland.

- KWinCapture: interfaz org.kde.KWin.ScreenShot2. ~3 ms la caja de diálogo; puede
  capturar una ventana sin las que tiene encima (el traductor no se ve a sí mismo).
- SpectacleCapture: respaldo lento (~0,5 s).
- GameWindow: la ventana del juego por su título, vía KWin.
- Las ventanas Qt van por XWayland (QT_QPA_PLATFORM=xcb): en Wayland una ventana
  normal no puede ponerse "siempre encima" ni dejar pasar los clics.
- Atajos: en Wayland una aplicación no puede leer el teclado globalmente; son
  comandos de KDE que envían la orden por un socket Unix (ver README).
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from ..capture import Capture, CaptureError, GameAwareCapture, GameHidden, NotAuthorized, Region

NAME = "linux"
# Socket de control (atajos de KDE -> aplicación). Ruta completa: el cliente no
# necesita Qt y la orden llega en ~30 ms. Es la misma ruta que usaba la versión
# anterior, así los atajos de KDE ya creados siguen funcionando.
CONTROL_ADDRESS = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/lostark-{os.getuid()}",
                               "lostark-traductor.sock")
HAS_HOTKEYS = False      # los pone KDE (Preferencias del sistema → Atajos)


def prepare_qt() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", os.environ.get("LOSTARK_QPA", "xcb"))


def extra_window_flags():
    """Flags Qt añadidos a las ventanas del overlay (override-redirect en X11)."""
    from PySide6.QtCore import Qt
    return Qt.X11BypassWindowManagerHint


def prepare_native(widget, click_through: bool = True) -> None:
    """Nada que hacer: XWayland + flags de Qt bastan."""


def capture_exclusion_supported() -> bool:
    """La captura de la ventana del juego (KWin) ya no incluye nuestras ventanas."""
    return True


def send_command(cmd: str) -> bool:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            s.connect(CONTROL_ADDRESS)
            s.sendall(cmd.encode() + b"\n")
        return True
    except OSError:
        return False


def server_name() -> str:
    os.makedirs(os.path.dirname(CONTROL_ADDRESS), exist_ok=True)
    return CONTROL_ADDRESS


# --------------------------------------------------------------------------- #
# KWin ScreenShot2
# --------------------------------------------------------------------------- #

# Valores de QImage::Format que KWin puede devolver.
_BGRA = {4, 5, 6}        # Format_RGB32 / ARGB32 / ARGB32_Premultiplied (little endian: B,G,R,A)
_RGBA = {16, 17, 18, 19}  # Format_RGBX8888 / RGBA8888 / RGBA8888_Premultiplied
_RGB888 = {13}


class KWinCapture(Capture):
    name = "kwin"

    def __init__(self):
        from jeepney import DBusAddress
        from jeepney.io.blocking import open_dbus_connection

        self._conn = open_dbus_connection(bus="SESSION", enable_fds=True)
        self._addr = DBusAddress("/org/kde/KWin/ScreenShot2", bus_name="org.kde.KWin",
                                 interface="org.kde.KWin.ScreenShot2")
        self._lock = threading.Lock()

    def grab(self, region: Region) -> np.ndarray:
        from jeepney import new_method_call
        from jeepney.wrappers import DBusErrorResponse

        x, y, w, h = map(int, region)
        r, wfd = os.pipe()
        try:
            msg = new_method_call(self._addr, "CaptureArea", "iiuua{sv}h",
                                  (x, y, w, h, {"include-cursor": ("b", False),
                                                "native-resolution": ("b", True)}, wfd))
            with self._lock:
                try:
                    reply = self._conn.send_and_get_reply(msg, timeout=5)
                except DBusErrorResponse as e:
                    if "NoAuthorized" in str(e.name) or "authorized" in str(e).lower():
                        raise NotAuthorized(
                            "KWin no autoriza la captura (ver README: 'Captura rechazada por KWin')") from e
                    raise CaptureError(str(e)) from e
            os.close(wfd)
            wfd = -1
            meta = {k: v[1] for k, v in reply.body[0].items()}
            data = _read_all(r)
        finally:
            if wfd >= 0:
                os.close(wfd)
            os.close(r)
        return _to_rgb(data, meta)

    def grab_window(self, handle: str | None = None) -> tuple[np.ndarray, str]:
        """Contenido de una ventana (la activa si handle es None), SIN las ventanas
        que tenga encima: el overlay no se ve a sí mismo. Devuelve (imagen, id)."""
        from jeepney import new_method_call
        from jeepney.wrappers import DBusErrorResponse

        opts = {"include-cursor": ("b", False), "include-decoration": ("b", False),
                "include-shadow": ("b", False), "native-resolution": ("b", True)}
        r, wfd = os.pipe()
        try:
            if handle is None:
                msg = new_method_call(self._addr, "CaptureActiveWindow", "a{sv}h", (opts, wfd))
            else:
                msg = new_method_call(self._addr, "CaptureWindow", "sa{sv}h", (handle, opts, wfd))
            with self._lock:
                try:
                    reply = self._conn.send_and_get_reply(msg, timeout=5)
                except DBusErrorResponse as e:
                    raise CaptureError(str(e)) from e
            os.close(wfd)
            wfd = -1
            meta = {k: v[1] for k, v in reply.body[0].items()}
            data = _read_all(r)
        finally:
            if wfd >= 0:
                os.close(wfd)
            os.close(r)
        return _to_rgb(data, meta), str(meta.get("windowId", handle or ""))

    def window_info(self, handle: str) -> dict:
        """Título, clase, posición y estado de una ventana (vacío si ya no existe)."""
        from jeepney import DBusAddress, new_method_call

        addr = DBusAddress("/KWin", bus_name="org.kde.KWin", interface="org.kde.KWin")
        with self._lock:
            reply = self._conn.send_and_get_reply(new_method_call(addr, "getWindowInfo", "s", (handle,)), timeout=2)
        return {k: v[1] for k, v in reply.body[0].items()}

    def close(self):
        self._conn.close()


class GameWindow:  # noqa: D101 - ver docstring
    """Localiza la ventana del juego por su título/clase (no basta con "la ventana
    activa de 1920×1080": podría ser otra en el otro monitor) y captura su contenido
    sin nuestras ventanas encima. Si el juego se minimiza, grab() lanza GameHidden;
    si no se conoce aún, devuelve None y se usa la captura por área."""

    # Título "LOST ARK (64-bit, DX11) v…" o clase de Steam. Nada más genérico: la
    # carpeta del proyecto ("LostArk_Linux") sale en el título del editor.
    def __init__(self, kwin: KWinCapture):
        self.kwin = kwin
        self.wid: str | None = None
        self._info: dict = {}
        self._info_t = 0.0
        self._try_t = 0.0

    @staticmethod
    def _is_game(info: dict) -> bool:
        """El título "LOST ARK (64-bit, DX11) …", o la clase de Steam del juego en una
        ventana de tamaño de juego: la pantalla de carga ("SplashScreen") comparte
        clase pero es pequeña, y no debe tomarse por el juego."""
        caption = str(info.get("caption", ""))
        cls = str(info.get("resourceClass", "")).lower()
        big = float(info.get("width", 0) or 0) >= 1000 and float(info.get("height", 0) or 0) >= 600
        return caption.startswith("LOST ARK") or (cls in ("steam_app_1599340", "lostark.exe") and big)

    def info(self) -> dict | None:
        now = time.monotonic()
        if self.wid and now - self._info_t < 0.5:
            return self._info
        if self.wid:
            try:
                info = self.kwin.window_info(self.wid)
            except Exception:  # noqa: BLE001
                info = {}
            if info.get("uuid"):
                self._info, self._info_t = info, now
                return info
            self.wid = None            # el juego se cerró
        if now - self._try_t < 1.5:    # buscarlo de vez en cuando: el juego puede ser la ventana activa
            return None
        self._try_t = now
        try:
            _img, wid = self.kwin.grab_window()
            info = self.kwin.window_info(wid)
        except Exception:  # noqa: BLE001
            return None
        if self._is_game(info):
            self.wid, self._info, self._info_t = wid, info, now
            print(f"Juego encontrado: {info.get('caption')} en x={info.get('x')} y={info.get('y')}")
            return info
        return None

    def find(self):
        return self.info()

    def geometry(self) -> tuple[int, int, int, int] | None:
        i = self.info()
        return (int(i["x"]), int(i["y"]), int(i["width"]), int(i["height"])) if i else None

    def grab(self) -> np.ndarray | None:
        """Imagen completa de la ventana del juego, o None si aún no se ha encontrado."""
        info = self.info()
        if not info:
            return None
        if info.get("minimized"):
            raise GameHidden("el juego está minimizado")
        try:
            return self.kwin.grab_window(self.wid)[0]
        except CaptureError:
            self.wid = None
            raise GameHidden("no se pudo capturar la ventana del juego")


def _read_all(fd: int) -> bytes:
    chunks = []
    while True:
        b = os.read(fd, 1 << 20)
        if not b:
            break
        chunks.append(b)
    return b"".join(chunks)


def _to_rgb(data: bytes, meta: dict) -> np.ndarray:
    w, h = int(meta["width"]), int(meta["height"])
    stride = int(meta.get("stride", w * 4))
    fmt = int(meta.get("format", 6))
    if len(data) < stride * h:
        raise CaptureError(f"Datos incompletos de KWin ({len(data)} < {stride * h})")
    if fmt in _RGB888:
        arr = np.frombuffer(data, np.uint8)[: stride * h].reshape(h, stride)[:, : w * 3]
        return arr.reshape(h, w, 3).copy()
    arr = np.frombuffer(data, np.uint8)[: stride * h].reshape(h, stride)[:, : w * 4].reshape(h, w, 4)
    if fmt in _BGRA:
        return arr[:, :, 2::-1].copy()
    if fmt in _RGBA:
        return arr[:, :, :3].copy()
    raise CaptureError(f"Formato de imagen de KWin no soportado: {fmt}")


class SpectacleCapture(Capture):
    name = "spectacle"

    def __init__(self):
        if not shutil.which("spectacle"):
            raise CaptureError("spectacle no está instalado")
        self._tmp = Path(tempfile.mkdtemp(prefix="lostark-trad-"))

    def grab(self, region: Region) -> np.ndarray:
        from PIL import Image

        out = self._tmp / "full.png"
        out.unlink(missing_ok=True)
        subprocess.run(["spectacle", "-b", "-n", "-f", "-o", str(out)], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        for _ in range(60):
            if out.exists() and out.stat().st_size:
                break
            time.sleep(0.05)
        else:
            raise CaptureError("spectacle no generó la captura")
        x, y, w, h = region
        with Image.open(out) as im:
            return np.asarray(im.convert("RGB").crop((x, y, x + w, y + h)))

    def close(self):
        shutil.rmtree(self._tmp, ignore_errors=True)


def create(backend: str = "auto") -> Capture:
    if backend in ("auto", "kwin"):
        try:
            cap = KWinCapture()
            cap.grab((0, 0, 8, 8))  # comprueba el permiso al arrancar
            return cap
        except NotAuthorized:
            if backend == "kwin":
                raise
            print("Aviso: KWin no autoriza la captura rápida; uso Spectacle (lento). "
                  "Ver README: 'Captura rechazada por KWin'.")
        except Exception as e:  # noqa: BLE001
            if backend == "kwin":
                raise
            print(f"Aviso: captura KWin no disponible ({e}); uso Spectacle.")
    return SpectacleCapture()


def create_capture(cfg: dict):
    """(captura del escritorio, ventana del juego)."""
    base = create(cfg["capture"]["backend"])
    game = GameWindow(base) if isinstance(base, KWinCapture) else None
    return base, game
