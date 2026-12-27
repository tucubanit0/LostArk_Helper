"""Modo pantalla: traducir bajo demanda todo el texto visible (ventanas de
misiones, Una's Tasks, tooltips, menús).

Con un atajo se captura el monitor del juego, se leen todos los renglones con su
posición, se agrupan en bloques (un párrafo de descripción se traduce entero,
no renglón a renglón) y se dibuja la traducción encima de cada bloque original.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

import numpy as np
from PIL import Image

from . import textproc


def log(msg: str):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


@dataclass(eq=False)        # identidad de objeto: los bloques van en sets (ocultos, ya vistos)
class Block:
    x: float
    y: float
    w: float
    h: float
    text: str
    line_h: float           # altura de un renglón (para elegir el tamaño de letra)
    last: str = ""          # último renglón añadido
    n: int = 1              # número de renglones
    translation: str = ""


# Cosas que no se traducen: cifras, contadores, teclas, tiempos ("0/30", "1/6", "240", "11 AM").
_NO_TEXT = re.compile(r"^[\d\s/.,:%×x+\-()\[\]#]*(?:[AP]M)?$")


def worth_translating(text: str) -> bool:
    t = text.strip()
    if not t or _NO_TEXT.match(t):
        return False
    return bool(textproc.real_words(t))


_TITLE_WORD = re.compile(r"^[A-Z0-9][\w'’\-.]*$|^(of|the|to|a|an|in|on|for|and|at)$")


def title_like(line: str) -> bool:
    """Encabezado o etiqueta: pocas palabras en mayúscula inicial, sin punto final
    ("Objective", "Start Requirements", "Candaria Merchant Group")."""
    words = line.split()
    # Un renglón largo cortado al final es la continuación de una frase, no un título.
    return (0 < len(words) <= 4 and len(line) < 28 and not line.rstrip().endswith((".", "!", "?", ","))
            and all(_TITLE_WORD.match(w) for w in words))


_NON_EN = re.compile(r"[^\x20-\x7E’‘“”…—–]")


def group_blocks(lines) -> list[Block]:
    """Une renglones consecutivos del mismo párrafo: alineados a la izquierda,
    de altura parecida y separados menos de ~0,9 renglones."""
    lines = sorted(lines, key=lambda b: (b.y, b.x))
    blocks: list[Block] = []
    for ln in lines:
        # El texto original es inglés: fuera lo que no sea ASCII (restos de iconos: "èSome").
        text = textproc.clean(_NON_EN.sub("", ln.text))
        if not text:
            continue
        # Todos los bloques, no solo los últimos: entre dos renglones de una descripción
        # puede haber muchas filas de otra columna (la lista de misiones de al lado).
        for b in reversed(blocks):
            same_col = abs(ln.x - b.x) < 0.8 * b.line_h
            similar = 0.75 < ln.h / b.line_h < 1.33
            gap = ln.y - (b.y + b.h)
            prev_open = not b.text.rstrip().endswith((":",))
            headers = title_like(b.last) or title_like(text)
            if same_col and similar and -0.3 * b.line_h < gap < 0.9 * b.line_h and prev_open and not headers:
                b.text += " " + text
                b.last = text
                b.n += 1
                x1, y1 = max(b.x + b.w, ln.x + ln.w), ln.y + ln.h
                b.w, b.h = x1 - b.x, y1 - b.y
                break
        else:
            blocks.append(Block(ln.x, ln.y, ln.w, ln.h, text, ln.h, last=text))
    return [b for b in blocks if worth_translating(b.text)]


def translate_screen(img: Image.Image, ocr, lookup, chain, cache, target: str, log=log,
                     area=None, progress=None) -> list[Block]:
    """OCR de la imagen (o de `area` = x, y, ancho, alto) -> bloques traducidos,
    en coordenadas de la imagen completa.

    progress(bloques): si se da, se llama en cuanto hay algo que enseñar: primero
    con lo que ya estaba traducido (caché/paquetes) y luego tras cada tanda de
    traducciones nuevas, empezando por las etiquetas cortas."""
    t0 = time.perf_counter()
    ox = oy = 0
    if area:
        ox, oy, w, h = area
        img = img.crop((ox, oy, ox + w, oy + h))
    lines = ocr.recognize_boxes(img)
    if area:  # renglones cortados por el borde del recorte ("eted" de "Completed")
        W, H = img.size
        lines = [ln for ln in lines if not ((ox > 0 and ln.x < 3) or (oy > 0 and ln.y < 2)
                                            or ln.x + ln.w > W - 3 or ln.y + ln.h > H - 2)]
    for ln in lines:
        ln.x += ox
        ln.y += oy
    blocks = group_blocks(lines)
    t_ocr = time.perf_counter() - t0

    todo = []
    for b in blocks:
        hit = lookup(b.text)
        if hit:
            b.translation = hit[0]
        else:
            todo.append(b)
    shown = lambda: [b for b in blocks if b.translation and b.translation.strip() != b.text.strip()]  # noqa: E731
    t1 = time.perf_counter()
    if progress and todo and len(todo) < len(blocks):
        progress(shown())
    todo.sort(key=lambda b: len(b.text))
    step = 12 if progress else len(todo) or 1
    for i in range(0, len(todo), step):
        part = todo[i:i + step]
        outs = chain.translate_many([b.text for b in part])
        for b, (tr, engine) in zip(part, outs):
            if tr:
                b.translation = tr
                cache.put(b.text, target, tr, engine)
        if progress and i + step < len(todo):
            progress(shown())
    # Las relecturas parciales vacías son el 90 % de las vueltas del modo en vivo: no
    # se registran (salvo si tardan, que eso sí interesa).
    if blocks or not area or time.perf_counter() - t0 > 1.0:
        log(f"[pantalla{' parcial' if area else ''}] {len(blocks)} bloques ({len(blocks) - len(todo)} ya conocidos) · "
            f"OCR {t_ocr * 1000:.0f} ms · traducción {(time.perf_counter() - t1) * 1000:.0f} ms")
    return shown()


class ScreenSession:
    """Modo pantalla en vivo. Mientras está activo vigila la ventana del juego
    (capturada SIN nuestras ventanas encima):

    - Si cambia lo que hay debajo de una traducción, la oculta al instante
      (cerrar un menú, cambiar de pestaña, desplazar).
    - Cualquier zona que cambie y luego se quede quieta se vuelve a leer, haya
      tenido traducción o no: así aparece traducido el texto nuevo que entra al
      desplazar, al cambiar de pestaña o al abrir otro menú. Cada zona se trata
      por separado, así que el mundo animado de detrás no frena a los menús.
    - Lo ya traducido sale de la caché al instante; una zona pequeña se lee en
      50–350 ms.
    """

    CELL = 8            # tamaño de la rejilla de comparación (px)
    DIFF = 10           # diferencia de brillo medio de un cuadro para contar como cambio
    MIN_CELLS = 6       # zonas más pequeñas se ignoran (parpadeos)
    STILL = 0.08        # fracción de cuadros que aún se mueven y se tolera como "quieta"
    MOVE = 4            # umbral (más fino que DIFF) para decir que un cuadro aún se mueve:
                        # un ruido que ronda DIFF no puede parecer "cambiado y quieto" a la vez
    STILL_POLLS = 2     # capturas seguidas sin moverse (aunque una vuelta tarde más que `stable`)

    def __init__(self, grab, translate, emit, poll=0.08, stable=0.15, area=None,
                 exclude=(), hidden_exc=()):
        self.grab, self.translate, self.emit = grab, translate, emit
        self.poll, self.stable = poll, stable
        self.area = area          # (x, y, ancho, alto) en la imagen: solo esa zona (modo zona)
        self.exclude = list(exclude)   # zonas de las que se encarga otro modo (caja de diálogo)
        self.hidden_exc = hidden_exc   # excepción de grab() cuando el juego no se ve
        self.blocks: list[Block] = []
        self._stop = False

    def stop(self):
        self._stop = True

    @staticmethod
    def _key(b: Block):
        return (round(b.x / 12), round(b.y / 12), b.text)

    @staticmethod
    def _same(old: list[Block], new: list[Block]) -> bool:
        """¿La relectura dio lo mismo? (texto casi igual y en el mismo sitio)."""
        from rapidfuzz import fuzz

        if len(old) != len(new):
            return False
        return all(any(abs(a.x - b.x) < 12 and abs(a.y - b.y) < 12 and fuzz.ratio(a.text, b.text) >= 85
                       for a in old) for b in new)

    def _thumb(self, frame):
        """Media de cada cuadro de CELL×CELL (canal verde). Con un solo píxel por
        cuadro los trazos finos de las letras casi nunca caen en la muestra."""
        c = self.CELL
        g = frame[:, :, 1]
        h, w = (g.shape[0] // c) * c, (g.shape[1] // c) * c
        return g[:h, :w].reshape(h // c, c, w // c, c).mean(axis=(1, 3)).astype(np.int16)

    def _cells(self, b: Block, shape):
        c = self.CELL
        y0, y1 = max(0, int(b.y) // c), min(shape[0], int(b.y + b.h) // c + 1)
        x0, x1 = max(0, int(b.x) // c), min(shape[1], int(b.x + b.w) // c + 1)
        return slice(y0, y1), slice(x0, x1)

    def _zones(self, ready):
        """Zonas listas para leer (componentes conexos de cuadros cambiados y ya quietos)."""
        import cv2

        m = cv2.dilate(ready.astype(np.uint8), np.ones((3, 5), np.uint8))
        n, _, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
        out = []
        for i in range(1, n):
            x, y, w, h, _area = stats[i]
            if ready[y:y + h, x:x + w].sum() >= self.MIN_CELLS:
                out.append((x, y, w, h))
        return out

    def _excluded(self, b: Block) -> bool:
        cx, cy = b.x + b.w / 2, b.y + b.h / 2
        return any(x <= cx <= x + w and y <= cy <= y + h for x, y, w, h in self.exclude)

    def _first(self):
        """Primera lectura completa. Devuelve la imagen leída, o None si se paró o
        no hay captura."""
        while not self._stop:
            try:
                frame = self.grab()
            except self.hidden_exc or ():
                time.sleep(0.5)
                continue
            if frame is None:
                self.emit(None)
                return None
            show = lambda bl: self.emit([b for b in bl if not self._excluded(b)])  # noqa: E731
            self.blocks = [b for b in self.translate(frame, self.area, show) if not self._excluded(b)]
            self.emit(self.blocks)
            return frame
        return None

    def run(self):
        frame = self._first()
        if frame is None or self._stop:   # sin captura de ventana: traducción fija
            return
        c = self.CELL
        ref = self._thumb(frame)
        prev = ref
        moved_at = np.zeros(ref.shape)
        still_n = np.zeros(ref.shape, np.int32)   # capturas seguidas sin moverse
        quiet_until = np.zeros(ref.shape)    # mundo animado sin texto: se ignora un rato
        quiet_level = np.zeros(ref.shape, np.int32)   # cada relectura vacía duplica la espera
        ignore_until = np.zeros(ref.shape)   # etiquetas animadas (mismo texto): se ignoran un rato
        hidden: set[Block] = set()      # traducciones ocultas porque su fondo cambió
        watch = np.ones(ref.shape, bool)
        if self.area:   # modo zona: solo se vigila esa zona
            ax, ay, aw, ah = self.area
            watch[:] = False
            watch[ay // c:(ay + ah) // c + 1, ax // c:(ax + aw) // c + 1] = True
        for x, y, w, h in self.exclude:
            watch[max(0, y) // c:(y + h) // c + 1, max(0, x) // c:(x + w) // c + 1] = False
        was_hidden = False
        fail = ["", 0.0, 0]        # último fallo de captura registrado: mensaje, cuándo, repeticiones calladas
        while not self._stop:
            time.sleep(self.poll)
            try:
                frame = self.grab()
            except self.hidden_exc or ():
                if not was_hidden:          # el juego no se ve: ocultar y esperar
                    self.emit([])
                    was_hidden = True
                time.sleep(0.4)
                continue
            except Exception as e:  # noqa: BLE001 - la sesión no debe morir por un fallo de captura
                if self._stop:
                    return
                # El mismo fallo, una vez y luego como mucho cada 30 s (si no, dos por segundo).
                msg, t = str(e), time.monotonic()
                if msg != fail[0] or t - fail[1] >= 30:
                    again = f" (repetido {fail[2]} veces)" if msg == fail[0] and fail[2] else ""
                    log(f"[pantalla] fallo de captura: {msg}{again}")
                    fail[:] = [msg, t, 0]
                else:
                    fail[2] += 1
                time.sleep(0.5)
                continue
            if frame is None:
                self.emit(None)
                return
            now = time.monotonic()
            thumb = self._thumb(frame)
            if was_hidden or thumb.shape != ref.shape:
                # Vuelve a verse el juego (o cambió de tamaño): todo puede ser distinto.
                was_hidden = False
                show = lambda bl: self.emit([b for b in bl if not self._excluded(b)])  # noqa: E731
                self.blocks = [b for b in self.translate(frame, self.area, show) if not self._excluded(b)]
                hidden = set()
                ref = prev = thumb
                moved_at = np.zeros(thumb.shape)
                still_n = np.zeros(thumb.shape, np.int32)
                quiet_until = np.zeros(thumb.shape)
                quiet_level = np.zeros(thumb.shape, np.int32)
                ignore_until = np.zeros(thumb.shape)
                self.emit(self.blocks)
                continue
            moving = np.abs(thumb - prev) > self.MOVE
            moved_at[moving] = now
            still_n[moving] = 0
            still_n[~moving] += 1
            prev = thumb
            dirty = (np.abs(thumb - ref) > self.DIFF) & watch & (ignore_until <= now)

            # 1) Ocultar al instante las traducciones cuyo fondo cambió.
            newly = [b for b in self.blocks if b not in hidden
                     and dirty[self._cells(b, dirty.shape)].mean() > 0.08]
            if newly:
                hidden |= set(newly)
                self.emit([b for b in self.blocks if b not in hidden])

            # 2) Leer los trozos que cambiaron y ya están quietos, aunque alrededor
            #    siga moviéndose el combate. Primero los que tapan traducciones
            #    ocultas y los grandes (menús).
            ready = (dirty & (quiet_until <= now) & ((now - moved_at) >= self.stable)
                     & (still_n >= self.STILL_POLLS))
            if not ready.any():
                continue
            H, W = frame.shape[:2]
            hidden_blocks = [b for b in self.blocks if b in hidden]

            def priority(z):
                zx, zy, zw, zh = z
                covers = any(zx * c <= b.x + b.w / 2 <= (zx + zw) * c and zy * c <= b.y + b.h / 2 <= (zy + zh) * c
                             for b in hidden_blocks)
                return (not covers, -zw * zh)

            t_start = time.monotonic()
            changed_any = False
            for zx, zy, zw, zh in sorted(self._zones(ready), key=priority):
                if time.monotonic() - t_start > 0.25:
                    break   # el resto, en la vuelta siguiente
                sl = (slice(zy, zy + zh), slice(zx, zx + zw))
                x0, y0 = max(0, zx * c - 16), max(0, zy * c - 16)
                x1, y1 = min(W, (zx + zw) * c + 16), min(H, (zy + zh) * c + 16)
                new = [b for b in self.translate(frame, (x0, y0, x1 - x0, y1 - y0)) if not self._excluded(b)]
                inside = lambda b: (b.x + b.w / 2 >= x0 and b.x + b.w / 2 <= x1  # noqa: E731
                                    and b.y + b.h / 2 >= y0 and b.y + b.h / 2 <= y1)
                old = [b for b in self.blocks if inside(b)]
                ref[sl] = np.where(ready[sl], thumb[sl], ref[sl])
                if not old and not new:
                    # Sin texto: no mirar en un rato, cada vez más (1,5 s, 3 s y como mucho 6 s,
                    # para que un menú que se abra encima no tarde mucho en traducirse).
                    wait = 1.5 * 2.0 ** np.minimum(quiet_level[sl], 2)
                    quiet_until[sl] = np.where(ready[sl], now + wait, quiet_until[sl])
                    quiet_level[sl] = np.where(ready[sl], quiet_level[sl] + 1, quiet_level[sl])
                    continue
                if self._same(old, new):
                    # Mismo texto en el mismo sitio: era animación (un botón que brilla).
                    for b in old:
                        ignore_until[self._cells(b, ignore_until.shape)] = now + 6
                    if hidden & set(old):
                        hidden -= set(old)
                        changed_any = True
                    continue
                self.blocks = [b for b in self.blocks if not inside(b)] + new
                quiet_level[sl] = 0          # aquí hay texto: sin espera la próxima vez
                changed_any = True
            if changed_any:
                # Traducciones ocultas cuyo fondo ya volvió a ser el de antes.
                still_dirty = (np.abs(thumb - ref) > self.DIFF) & watch
                hidden = {b for b in self.blocks if b in hidden
                          and still_dirty[self._cells(b, still_dirty.shape)].mean() > 0.08}
                self.emit([b for b in self.blocks if b not in hidden])
