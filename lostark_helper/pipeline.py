"""Bucle principal (sin Qt): vigilar región -> OCR -> limpiar -> caché -> traducir.

Solo se lee cuando la imagen cambia y luego se queda quieta `stable_ms`
(así no se lee a medias un fundido de subtítulos ni se gasta CPU en balde).
"""

from __future__ import annotations

import sys
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass, field

import numpy as np
from PIL import Image
from rapidfuzz import fuzz

from . import textproc
from .cache import TranslationCache
from .packs import Packs
from .capture import Capture, CaptureError, Region
from .translators import TranslateError, TranslatorChain


@dataclass
class Event:
    kind: str                      # pending | show | clear | error | status
    original: str = ""
    speaker: str = ""
    translation: str = ""
    engine: str = ""
    timings: dict = field(default_factory=dict)
    message: str = ""
    region: tuple | None = None    # franja donde apareció el texto (para colocar la traducción)


@dataclass
class _Slot:
    """Estado de una franja vigilada."""
    region: Region
    main: bool = True                  # la caja de diálogo (la otra: subtítulos de cinemática)
    thumb: np.ndarray | None = None
    pending: bool = True
    last_change: float = 0.0
    pending_since: float | None = None
    has_text: bool = False

    def reset(self):
        """Olvidar lo leído: la próxima vez que se vigile, se vuelve a leer desde cero."""
        self.thumb, self.pending, self.pending_since, self.has_text = None, True, None, False


class Watcher:
    """Vigila la caja de diálogo y, durante cinemáticas (sin barra de habilidades),
    también la franja de subtítulos de las cinemáticas con bandas negras."""

    ERROR_EVERY = 30.0        # s entre avisos del mismo error
    ERROR_PAUSE = 1.0         # s de espera tras un error inesperado (si no, se repite cada 200 ms)

    def __init__(self, cfg: dict, capture: Capture, ocr, chain: TranslatorChain,
                 cache: TranslationCache, emit, region: Region, packs: Packs | None = None,
                 extra_regions: list[Region] | None = None):
        w = cfg["watch"]
        self.poll = w["poll_ms"] / 1000
        self.stable = w["stable_ms"] / 1000
        self.change_frac = w["change_pct"] / 100
        self.max_wait = w["max_wait_ms"] / 1000
        self.same_ratio = w["same_text_ratio"]
        self.clear_after = w["clear_after_ms"] / 1000
        self.target = cfg["translate"]["target"]
        self.capture, self.ocr, self.chain, self.cache, self.emit = capture, ocr, chain, cache, emit
        self.packs = packs or Packs({})
        self.context: deque[str] = deque(maxlen=max(0, cfg["translate"]["context_lines"]))
        self.paused = False
        self._stop = threading.Event()
        self.slots = [_Slot(tuple(region))] + [_Slot(tuple(r), main=False) for r in (extra_regions or [])]
        self._last_text = ""
        self._empty_since: float | None = None
        self._shown = False
        self._hud = True          # ¿se ve la barra de habilidades? (jugando, no en cinemática)
        self._letterbox = False   # ¿banda negra abajo? (cinemática panorámica)
        self._hidden = False
        # Errores repetidos: el mismo mensaje se avisa una vez y luego como mucho cada ERROR_EVERY s.
        self._err_msg = ""
        self._err_at = 0.0
        self._err_count = 0       # repeticiones calladas desde el último aviso

    @property
    def region(self) -> Region:
        return self.slots[0].region

    # ------------------------------------------------------------------ API
    def stop(self):
        self._stop.set()

    # set_region(s) se llaman desde el hilo de Qt mientras step() corre en el suyo:
    # se sustituye la lista entera (asignación atómica) y step() trabaja con la
    # lista que había al empezar.
    def set_region(self, region: Region):
        self.slots = [_Slot(tuple(region))] + self.slots[1:]
        self._last_text = ""

    def set_regions(self, region: Region, extra: list[Region]):
        """La ventana del juego se movió o cambió de tamaño."""
        self.slots = [_Slot(tuple(region))] + [_Slot(tuple(r), main=False) for r in extra]
        self._last_text = ""

    def _forget(self):
        """Juego oculto o vigilancia en pausa: lo que hubiera en pantalla ya no se
        ve. Al volver se relee todo (si no, el mismo diálogo de antes, que no ha
        cambiado, se quedaría sin traducción)."""
        for sl in self.slots:
            sl.reset()
        self._shown, self._last_text, self._empty_since = False, "", None

    def _report(self, message: str, detail: str = "") -> None:
        """Emite un error sin inundar el registro: el mismo mensaje sale una vez y
        luego como mucho cada ERROR_EVERY s, con cuántas veces se repitió."""
        now = time.monotonic()
        shown = message
        if message == self._err_msg:
            if now - self._err_at < self.ERROR_EVERY:
                self._err_count += 1
                return
            if self._err_count:
                shown += f" (repetido {self._err_count} veces en {now - self._err_at:.0f} s)"
        elif detail:
            print(detail, file=sys.stderr, flush=True)   # la primera vez, con el detalle (traza)
        self._err_msg, self._err_at, self._err_count = message, now, 0
        self.emit(Event("error", message=shown))

    def run(self):
        from .capture import GameHidden

        was_paused = False
        while not self._stop.is_set():
            t0 = time.monotonic()
            if self.paused:
                if not was_paused:   # la app oculta la traducción al pausar
                    self._forget()
                was_paused = True
            else:
                was_paused = False
                try:
                    self.step(t0)
                    self._hidden = False
                except GameHidden:
                    if not self._hidden:
                        if self._shown:
                            self.emit(Event("clear"))
                        self._forget()
                    self._hidden = True
                    self._stop.wait(0.5)
                except CaptureError as e:
                    self._report(f"Captura: {e}")
                    self._stop.wait(2.0)
                except Exception as e:  # noqa: BLE001 - el bucle no debe morir
                    self._report(f"{type(e).__name__}: {e}", traceback.format_exc())
                    self._stop.wait(self.ERROR_PAUSE)
            self._stop.wait(max(0.0, self.poll - (time.monotonic() - t0)))

    # ---------------------------------------------------------------- lógica
    def _active(self, sl: _Slot) -> bool:
        # La franja de cinemática solo cuenta con bandas negras de verdad (la caja de
        # diálogo, abajo, completamente negra): jugando o en menús, ahí hay nombres,
        # números de daño o ventanas.
        return sl.main or (self._letterbox and not self._hud)

    def step(self, now: float):
        slots = self.slots        # la de este paso, aunque set_regions la cambie a la vez
        active = [sl for sl in slots if self._active(sl)]
        grab_many = getattr(self.capture, "grab_many", None)
        frames = grab_many([sl.region for sl in active]) if grab_many else \
            [self.capture.grab(sl.region) for sl in active]
        for sl, frame in zip(active, frames):
            if frame.size == 0:   # zona fuera de la imagen: ahí no hay texto
                sl.reset()
                continue
            if sl.main:
                self._letterbox = float(np.percentile(frame[::2, ::2].max(axis=2), 99)) < 25
            thumb = frame.mean(axis=2)[::4, ::4]
            changed = (sl.thumb is None or sl.thumb.shape != thumb.shape
                       or float((np.abs(thumb - sl.thumb) > 25).mean()) >= self.change_frac)
            if changed:
                sl.thumb, sl.last_change, sl.pending = thumb, now, True
                if sl.pending_since is None:
                    sl.pending_since = now
            if sl.pending and (now - sl.last_change >= self.stable
                               or now - (sl.pending_since or now) >= self.max_wait):
                sl.pending, sl.pending_since = False, None
                self.process(frame, now, sl)

        # Las franjas que han dejado de vigilarse (la de cinemática al volver la barra
        # de habilidades) no cuentan como "con texto": si no, la traducción del último
        # subtítulo no se borraría nunca. Y al volver a vigilarlas se leen de nuevo.
        for sl in slots:
            if not self._active(sl) and (sl.has_text or sl.thumb is not None):
                sl.reset()
        if any(sl.has_text for sl in slots):
            self._empty_since = None
        elif self._empty_since is None:
            self._empty_since = now
        if self._shown and self._empty_since is not None and now - self._empty_since >= self.clear_after:
            self._shown = False
            self._last_text = ""
            self.emit(Event("clear"))

    def lookup(self, text: str) -> tuple[str, str] | None:
        """Traducción ya conocida, sin gastar nada. Prioridad: tu corrección a mano
        > paquete comunitario revisado > tu caché > paquete comunitario."""
        local = self.cache.get(text, self.target)
        pack = self.packs.get(text, self.target)
        if local and (local[2] or not (pack and pack.reviewed)):
            return local[0], f"{local[1]} (caché)"
        if pack:
            return pack.translation, f"{pack.engine} (paquete{', revisada' if pack.reviewed else ''})"
        return None

    def process(self, frame: np.ndarray, now: float, slot: _Slot | None = None):
        slot = slot or self.slots[0]
        t0 = time.perf_counter()
        raw = self.ocr.recognize(Image.fromarray(frame))
        speaker, text = textproc.split_speaker(raw)
        if slot.main:
            self._hud = textproc.hud_visible(raw)
        if self._hud:
            speaker, text = "", ""  # barra de habilidades a la vista: no hay diálogo
        t_ocr = (time.perf_counter() - t0) * 1000
        slot.has_text = textproc.has_content(text)
        if not slot.has_text:
            return
        if self._last_text and fuzz.ratio(text, self._last_text) >= self.same_ratio:
            return  # el mismo texto con otra lectura del OCR
        self._last_text = text
        self.emit(Event("pending", original=text, speaker=speaker, timings={"ocr_ms": t_ocr}, region=slot.region))

        t1 = time.perf_counter()
        hit = self.lookup(text)
        if hit:
            translation, engine = hit
        else:
            try:
                translation, engine = self.chain.translate(text, list(self.context))
            except TranslateError as e:
                self.emit(Event("error", original=text, message=str(e)))
                return
            self.cache.put(text, self.target, translation, engine)
        self.context.append(text)
        self._shown = True
        self.emit(Event("show", original=text, speaker=speaker, translation=translation, engine=engine,
                        timings={"ocr_ms": t_ocr, "translate_ms": (time.perf_counter() - t1) * 1000},
                        region=slot.region))
