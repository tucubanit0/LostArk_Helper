"""Configuración (Linux y Windows).

config.json junto al programa guarda SOLO lo que el usuario cambia: el resto sale
de DEFAULTS, así las mejoras de valores por defecto de cada versión llegan también
a quien ya tiene un config.json. config.ejemplo.json lista todas las opciones.

Las claves de API (opcionales) van en .env, nunca en config.json:
    DEEPL_API_KEY=...
    ANTHROPIC_API_KEY=...
"""

from __future__ import annotations

import json
import os
import sys
from copy import deepcopy
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"

# Carpeta del programa: junto al .exe (PyInstaller) o la raíz del proyecto.
if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
EXAMPLE_PATH = ROOT / "config.ejemplo.json"
ENV_PATH = ROOT / ".env"
DATA_DIR = ROOT / "data"
# Modelos: junto al programa, o donde diga LOSTARK_MODELS (pruebas, copias de trabajo).
MODELS_DIR = Path(os.environ["LOSTARK_MODELS"]) if os.environ.get("LOSTARK_MODELS") else ROOT / "models"

# Zonas del juego medidas a 1920x1080, relativas a la ventana del juego (se escalan
# con su resolución). "dialogo" cubre la barra de diálogo de NPC y los subtítulos de
# cinemática; "cine_banda", los subtítulos de las cinemáticas con bandas negras (solo
# se lee cuando hay banda negra abajo y no se ve la barra de habilidades).
PRESETS = {
    "dialogo": [450, 920, 1030, 150],
    "npc": [450, 975, 1030, 93],
    "cine": [480, 925, 960, 110],
    "cine_banda": [240, 690, 1440, 150],
}

# OCR elegido en la Fase 1 (docs/desarrollo-linux.md).
OCR_FAST = "rapidocr:Det.limit_side_len=320,Det.box_thresh=0.3,Det.thresh=0.2"
OCR_ACCURATE = "rapidocr:Det.model_type=medium,Det.limit_side_len=480"
# Modo pantalla: detector ligero sin ampliar recortes pequeños (una pestaña se lee en
# ~50 ms); cajas separadas por columnas y pestañas.
OCR_SCREEN = "rapidocr:merge_gap=0.6,Det.limit_type=max,Det.limit_side_len=2048"

DEFAULTS: dict = {
    "game_title": "LOST ARK",                # la ventana del juego empieza por este título
    "region": None,                          # [x, y, ancho, alto] fijo; None = automático según la ventana del juego
    "cinematic_band": True,
    "capture": {"backend": "auto"},          # Linux: auto | kwin | spectacle
    # Atajos de Windows (en Linux: atajos de KDE, ver README). Modificadores: ctrl,
    # alt, shift, win; teclas: A–Z, 0–9, F1–F12 (p. ej. "ctrl+shift+f5", "f9").
    # Ojo con AltGr: en teclados españoles equivale a Ctrl+Alt, así que un atajo
    # ctrl+alt+TECLA también salta con AltGr+TECLA y deja de escribir lo que AltGr
    # pone en esa tecla (2 = @, 3 = #, E = €, 1 = |, 4 = ~). Z, X y C no escriben
    # nada con AltGr: por eso son los de por defecto.
    "hotkeys": {
        "pantalla": "ctrl+alt+z",            # traducir todo lo visible (otra vez: ocultar)
        "zona": "ctrl+alt+x",                # arrastrar un rectángulo y traducir solo eso
        "toggle": "ctrl+alt+c",              # ocultar/mostrar la traducción de diálogos
    },
    "ocr": {
        "engine": OCR_FAST,
        "screen_engine": OCR_SCREEN,
        "gpu": True,
        "threads": 0,                        # núcleos para leer; 0 = automático (ver resolve_threads())
    },
    "watch": {
        "poll_ms": 200,                      # cada cuánto se mira la caja de diálogo
        "stable_ms": 250,                    # cuánto debe estar quieta la imagen antes de leer
        "change_pct": 0.3,                   # % de píxeles que cambian para contar como cambio
        "max_wait_ms": 700,                  # si nunca se queda quieta (cinemáticas), leer igualmente
        "same_text_ratio": 90,               # % de parecido para considerar que es el mismo texto
        "clear_after_ms": 1500,              # sin texto durante este tiempo -> se oculta la traducción
    },
    "translate": {
        # Solo se usan los disponibles: sin claves -> local (gratis) -> google.
        "order": ["deepl", "claude", "local", "google"],
        "source": "EN",
        "target": "ES",
        "claude_model": "claude-haiku-5-5",  # el más barato; claude-opus-5-5 traduce mejor pero ~40x más caro
        "claude_effort": "low",
        "local_model": "opus-mt-en-es",      # carpeta dentro de models/
        "context_lines": 3,                  # frases anteriores que se pasan al LLM como contexto
        "threads": 0,                        # núcleos del traductor local; 0 = automático
    },
    "overlay": {
        "font_size": 22,
        "show_original": False,
        "max_width": 1100,
        "gap": 8,                            # separación respecto a la caja de diálogo
        "position": "above",                 # above | below
        "opacity": 0.82,
        # Windows: que las traducciones salgan en capturas, OBS o Discord (menú de la
        # bandeja). Mientras está activa, el modo pantalla traduce una sola vez.
        "visible_in_captures": False,
    },
    "log": {"max_mb": 5},                    # data/traductor.log: se rota al pasar de este tamaño
}


def _merge(base: dict, over: dict) -> dict:
    out = deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _diff(cfg: dict, base: dict) -> dict:
    """Solo lo que difiere de los valores por defecto."""
    out = {}
    for k, v in cfg.items():
        b = base.get(k, object())
        if isinstance(v, dict) and isinstance(b, dict):
            d = _diff(v, b)
            if d:
                out[k] = d
        elif v != b:
            out[k] = v
    return out


def load() -> dict:
    load_env()
    _write_example()
    if CONFIG_PATH.exists():
        try:
            return _merge(DEFAULTS, json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except ValueError as e:
            print("Aviso: config.json no es válido, uso los valores por defecto:", e)
    return deepcopy(DEFAULTS)


def save(cfg: dict) -> None:
    """Guarda solo los cambios respecto a DEFAULTS (o borra config.json si no hay)."""
    changes = _diff(cfg, DEFAULTS)
    try:
        if changes:
            CONFIG_PATH.write_text(json.dumps(changes, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        elif CONFIG_PATH.exists():
            CONFIG_PATH.unlink()
    except OSError:
        pass


def _write_example() -> None:
    """config.ejemplo.json con todas las opciones, para quien quiera cambiar algo."""
    text = json.dumps(DEFAULTS, indent=2, ensure_ascii=False) + "\n"
    try:
        if not EXAMPLE_PATH.exists() or EXAMPLE_PATH.read_text(encoding="utf-8") != text:
            EXAMPLE_PATH.write_text(text, encoding="utf-8")
    except OSError:
        pass


def load_env() -> None:
    """Carga .env sin dependencias externas. No pisa variables ya definidas."""
    if not ENV_PATH.exists():
        return
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def resolve_threads(n=0) -> int:
    """Hilos para el OCR o el traductor local. 0 (automático) = la mitad de los
    núcleos lógicos, entre 2 y 6: el resto queda libre para el juego (onnxruntime
    usa por defecto un hilo por núcleo físico y cada lectura puede dar tirones)."""
    cores = os.cpu_count() or 4
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        n = 0
    if n > 0:
        return min(n, cores)
    return max(2, min(6, cores // 2))


def scaled(preset: list[int], game: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Zona medida a 1920x1080 -> coordenadas de pantalla para una ventana del juego."""
    gx, gy, gw, gh = game
    kx, ky = gw / 1920, gh / 1080
    x, y, w, h = preset
    return gx + round(x * kx), gy + round(y * ky), round(w * kx), round(h * ky)
