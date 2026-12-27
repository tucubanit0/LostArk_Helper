"""Llamadas a la API de Windows (ctypes, sin dependencias).

Solo lectura de la pantalla y de datos públicos de ventanas (título, posición):
nada de abrir el proceso del juego, leer su memoria ni enviarle teclas.
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
from ctypes import wintypes

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                ("rcNormalPosition", wintypes.RECT)]


if IS_WINDOWS:
    user32.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(WINDOWPLACEMENT)]

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
WDA_NONE = 0x00000000                   # se ve en las capturas (lo normal)
WDA_EXCLUDEFROMCAPTURE = 0x00000011     # Windows 10 2004 o posterior
ERROR_HOTKEY_ALREADY_REGISTERED = 1409
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000


def make_dpi_aware() -> None:
    """Coordenadas en píxeles reales en todos los monitores (si no, con escala
    125 % las regiones y la captura no cuadran)."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)   # per-monitor
    except Exception:  # noqa: BLE001
        try:
            user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- #
# Ventanas propias: click-through y fuera de las capturas
# --------------------------------------------------------------------------- #

def set_no_activate(hwnd: int) -> None:
    """El overlay nunca roba el foco al juego. (El click-through lo pone Qt con
    WindowTransparentForInput: WS_EX_TRANSPARENT | WS_EX_LAYERED.)"""
    if not IS_WINDOWS:
        return
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)


CAPTURE_EXCLUSION: bool | None = None    # None = aún no se sabe; False = Windows no lo admite


def exclude_from_capture(hwnd: int) -> bool:
    """Nuestras ventanas no salen en las capturas de pantalla: el traductor ve el
    juego sin sus propias traducciones encima (equivale a la captura de ventana
    de KWin en Linux). Requiere Windows 10 2004 o posterior."""
    global CAPTURE_EXCLUSION
    if not IS_WINDOWS:
        return False
    ok = bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
    if CAPTURE_EXCLUSION is None or not ok:
        CAPTURE_EXCLUSION = ok
    return ok


def include_in_capture(hwnd: int) -> bool:
    """Lo contrario: la ventana vuelve a salir en capturas, OBS o Discord (opción
    «Mostrar traducciones en capturas»). No toca CAPTURE_EXCLUSION: que el usuario
    quiera ver las traducciones no dice nada de si Windows sabe excluirlas."""
    if not IS_WINDOWS:
        return False
    return bool(user32.SetWindowDisplayAffinity(hwnd, WDA_NONE))


# --------------------------------------------------------------------------- #
# Ventana del juego
# --------------------------------------------------------------------------- #

def window_title(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def find_window(prefix: str = "LOST ARK") -> int | None:
    """Ventana visible cuyo título empieza por "LOST ARK" (no basta con que lo
    contenga: el explorador o un editor pueden tener "LostArk" en el título). Si
    hay varias (la de carga o el lanzador pueden llamarse parecido), la más grande."""
    if not IS_WINDOWS:
        return None
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd) and window_title(hwnd).startswith(prefix):
            found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return max(found, key=window_area) if found else None


def window_area(hwnd: int) -> int:
    """Área de dibujo en píxeles; si está minimizada, la que tendrá al restaurarla
    (minimizada mide 0 y perdería frente a cualquier ventana pequeña)."""
    if not hwnd or not user32.IsWindow(hwnd):
        return 0
    if is_minimized(hwnd):
        wp = WINDOWPLACEMENT()
        wp.length = ctypes.sizeof(WINDOWPLACEMENT)
        if user32.GetWindowPlacement(hwnd, ctypes.byref(wp)):
            r = wp.rcNormalPosition
            return max(0, r.right - r.left) * max(0, r.bottom - r.top)
        return 0
    g = client_rect(hwnd)
    return g[2] * g[3] if g else 0


def client_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Área de dibujo de la ventana (sin bordes) en coordenadas de pantalla."""
    if not user32.IsWindow(hwnd):
        return None
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    p = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(p))
    return p.x, p.y, r.right - r.left, r.bottom - r.top


def is_minimized(hwnd: int) -> bool:
    return bool(user32.IsIconic(hwnd))


def foreground() -> int:
    return user32.GetForegroundWindow() or 0


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


# --------------------------------------------------------------------------- #
# Atajos globales (RegisterHotKey: el sistema avisa; no se lee el teclado)
# --------------------------------------------------------------------------- #

_VK = {**{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
       **{str(d): 0x30 + d for d in range(10)},
       **{f"F{i}": 0x6F + i for i in range(1, 13)}}
_MODS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT,
         "win": MOD_WIN}


def parse_hotkey(spec: str) -> tuple[int, int]:
    """"ctrl+alt+z", "ctrl+shift+f5", "f9" -> (modificadores, tecla virtual).

    Modificadores: ctrl, alt, shift, win. Teclas: A–Z, 0–9, F1–F12. En teclados
    españoles AltGr es Ctrl+Alt: ctrl+alt+TECLA también salta con AltGr+TECLA."""
    mods, vk = 0, 0
    for part in spec.lower().replace(" ", "").split("+"):
        if part in _MODS:
            mods |= _MODS[part]
        elif part.upper() in _VK:
            if vk:
                raise ValueError(f"atajo con dos teclas: {spec!r}")
            vk = _VK[part.upper()]
        else:
            raise ValueError(f"tecla desconocida en el atajo {spec!r}: {part!r}")
    if not vk:
        raise ValueError(f"atajo sin tecla: {spec!r}")
    return mods | MOD_NOREPEAT, vk


class Hotkeys:
    """Registra atajos globales y llama a callback(nombre) al pulsarlos (desde
    otro hilo: el callback debe pasarlo a Qt con una señal)."""

    def __init__(self, keys: dict[str, str], callback):
        self.keys, self.callback = keys, callback
        self.failed: list[str] = []
        self._thread_id = 0
        self._ready = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def start(self):
        if IS_WINDOWS:
            self._t.start()
            self._ready.wait(2)
        return self

    def _run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        names = {}
        used: dict[tuple[int, int], str] = {}
        for i, (name, spec) in enumerate(self.keys.items(), start=1):
            if not spec:
                continue                         # atajo desactivado ("")
            try:
                combo = parse_hotkey(spec)
            except ValueError as e:
                self.failed.append(f"{name}: {e}")
                continue
            if combo in used:
                self.failed.append(f"{name} ({spec}): repetido, ya es el de «{used[combo]}»")
                continue
            if user32.RegisterHotKey(None, i, *combo):
                names[i] = name
                used[combo] = name
            else:
                err = ctypes.get_last_error()
                why = ("ocupado por otro programa" if err == ERROR_HOTKEY_ALREADY_REGISTERED
                       else f"Windows no lo acepta (error {err})")
                self.failed.append(f"{name} ({spec}): {why}")
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam in names:
                try:
                    self.callback(names[msg.wParam])
                except Exception:  # noqa: BLE001
                    pass
        for i in names:
            user32.UnregisterHotKey(None, i)

    def stop(self):
        if IS_WINDOWS and self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)


def own_pid() -> int:
    return os.getpid()
