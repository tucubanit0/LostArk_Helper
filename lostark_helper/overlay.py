"""Ventanas Qt: overlay de traducción, modo pantalla y selector de región.

- Siempre encima del juego en ventana sin bordes, los clics pasan al juego
  (WindowTransparentForInput) y nunca roban el foco.
- Lo propio de cada sistema lo pone la plataforma: en Linux, override-redirect
  sobre XWayland; en Windows, fuera de las capturas (el traductor no se lee a sí mismo).
- Si las capturas sí ven las traducciones (Windows con «Mostrar traducciones en
  capturas»), ninguna traducción se pone encima de otra zona que se esté leyendo.
"""

from __future__ import annotations

import html

import numpy as np
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QRegion
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .platform import current as _platform

P = _platform()


def _prepare_native(widget: QWidget, click_through: bool = True) -> None:
    P.prepare_native(widget, click_through)


_OVERLAY_FLAGS = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                  | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)


class Overlay(QWidget):
    def __init__(self, cfg: dict):
        super().__init__(None, _OVERLAY_FLAGS | P.extra_window_flags())
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.cfg = cfg["overlay"]
        self.region = None
        self.label = QLabel(self)
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.RichText)
        self.label.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        f = QFont()
        f.setPointSize(int(self.cfg["font_size"]))
        self.label.setFont(f)
        alpha = int(255 * float(self.cfg["opacity"]))
        self.label.setStyleSheet(
            f"QLabel {{ color: #f4efe4; background-color: rgba(12, 12, 16, {alpha});"
            " border: 1px solid rgba(200, 170, 110, 120); border-radius: 10px; padding: 10px 16px; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.label)
        self.user_hidden = False
        self._native_done = False
        self.avoid: list = []      # zonas vigiladas que la traducción no debe tapar

    def showEvent(self, e):
        super().showEvent(e)
        if not self._native_done:
            _prepare_native(self)
            self._native_done = True

    def set_region(self, region):
        self.region = region
        self._place()

    def set_avoid(self, regions):
        """Zonas que se leen con OCR y que esta ventana no debe tapar (solo hace falta
        cuando las capturas ven nuestras ventanas: si no, se leería a sí misma)."""
        self.avoid = [tuple(r) for r in regions or ()]
        self._place()

    def show_text(self, translation: str, speaker: str = "", original: str = "",
                  engine: str = "", pending: bool = False):
        parts = []
        if speaker:
            parts.append(f"<span style='color:#e2b765; font-weight:600'>{html.escape(speaker)}</span><br>")
        if pending:
            parts.append(f"<span style='color:#9a9a9a; font-style:italic'>{html.escape(original)}</span>")
        else:
            parts.append(html.escape(translation))
            if self.cfg.get("show_original") and original:
                parts.append(f"<br><span style='color:#9a9a9a; font-size:small'>{html.escape(original)}</span>")
        if engine and not pending:
            parts.append(f"<br><span style='color:#6f6f6f; font-size:9pt'>{html.escape(engine)}</span>")
        self.label.setText("".join(parts))
        self._place()
        if not self.user_hidden:
            self.show()
            self.raise_()

    def clear(self):
        self.hide()

    def toggle(self):
        self.user_hidden = not self.user_hidden
        if self.user_hidden:
            self.hide()
        elif self.label.text():
            self.show()
        return not self.user_hidden

    def _place(self):
        if not self.region:
            return
        x, y, w, h = self.region
        width = min(int(self.cfg["max_width"]), max(w, 500))
        height = self.label.heightForWidth(width) if self.label.hasHeightForWidth() else self.label.sizeHint().height()
        height = max(height, 40)
        gap = int(self.cfg["gap"])
        above = self.cfg["position"] == "above"
        top = y - height - gap if above else y + h + gap
        left = x + (w - width) // 2
        # Si tapa otra zona vigilada (la traducción de la caja de diálogo llega a la
        # franja de cinemática), se aparta al otro lado de esa zona.
        others = [r for r in self.avoid if r != tuple(self.region)]
        for _ in range(len(others)):
            hit = next((r for r in others if _overlap((left, top, width, height), r)), None)
            if hit is None:
                break
            top = hit[1] - height - gap if above else hit[1] + hit[3] + gap
        self.setGeometry(left, max(0, top), width, height)


def _overlap(a, b) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


class RegionSelector(QWidget):
    """Muestra una captura congelada de una pantalla a tamaño completo; el usuario
    arrastra un rectángulo y confirma con Intro (Esc cancela)."""

    selected = Signal(tuple)   # (x, y, w, h) en coordenadas globales
    cancelled = Signal()

    def __init__(self, image: np.ndarray, screen_geom: QRect, accept_on_release: bool = False,
                 hint: str = "Arrastra un rectángulo sobre la caja de diálogo\nIntro para aceptar · Esc para cancelar"):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | P.extra_window_flags())
        self.accept_on_release = accept_on_release
        self.hint = hint
        h, w = image.shape[:2]
        self._qimg = QImage(np.ascontiguousarray(image).data, w, h, 3 * w, QImage.Format_RGB888).copy()
        self.geom = screen_geom
        self.setGeometry(screen_geom)
        self.setCursor(Qt.CrossCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._a: QPoint | None = None
        self._b: QPoint | None = None

    def showEvent(self, e):
        super().showEvent(e)
        _prepare_native(self, click_through=False)
        self.raise_()
        self.activateWindow()
        self.setFocus()
        self.grabKeyboard()

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawImage(self.rect(), self._qimg)
        p.fillRect(self.rect(), QColor(0, 0, 0, 90))
        if self._a and self._b:
            r = QRect(self._a, self._b).normalized()
            p.drawImage(r, self._qimg.copy(r))
            p.setPen(QPen(QColor(255, 170, 40), 2))
            p.drawRect(r)
            p.drawText(r.bottomLeft() + QPoint(4, 18), f"{r.width()}×{r.height()}" + (
                "" if self.accept_on_release else "  ·  Intro: aceptar  ·  Esc: cancelar"))
        else:
            p.setPen(QColor(255, 255, 255))
            f = p.font()
            f.setPointSize(16)
            p.setFont(f)
            p.drawText(self.rect(), Qt.AlignCenter, self.hint)

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.cancel()
            return
        self._a = self._b = e.position().toPoint()
        self.update()

    def mouseReleaseEvent(self, e):
        if self.accept_on_release and e.button() == Qt.LeftButton:
            self._accept()

    def cancel(self):
        self.releaseKeyboard()
        self.cancelled.emit()
        self.close()

    def _accept(self):
        if not (self._a and self._b):
            return
        r = QRect(self._a, self._b).normalized()
        if r.width() > 20 and r.height() > 10:
            self.releaseKeyboard()
            self.selected.emit((self.geom.x() + r.x(), self.geom.y() + r.y(), r.width(), r.height()))
            self.close()

    def mouseMoveEvent(self, e):
        if self._a:
            self._b = e.position().toPoint()
            self.update()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._accept()
        elif e.key() == Qt.Key_Escape:
            self.cancel()


class ScreenOverlay(QWidget):
    """Modo pantalla: cubre el monitor del juego (sin recibir clics) y pinta la
    traducción de cada bloque encima del texto original."""

    def __init__(self):
        super().__init__(None, _OVERLAY_FLAGS | P.extra_window_flags())
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.blocks = []
        self._native_done = False
        self.avoid: list = []      # zonas (coordenadas de pantalla) donde no se pinta

    def showEvent(self, e):
        super().showEvent(e)
        if not self._native_done:
            _prepare_native(self)
            self._native_done = True

    def set_avoid(self, regions):
        """No pintar sobre estas zonas (la caja de diálogo, que lee el modo diálogo)
        cuando las capturas ven nuestras ventanas."""
        self.avoid = [tuple(r) for r in regions or ()]
        self.update()

    def show_blocks(self, geom: QRect, blocks):
        self.setGeometry(geom)
        self.blocks = blocks
        self.update()
        self.show()
        self.raise_()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.avoid:
            clip = QRegion(self.rect())
            for x, y, w, h in self.avoid:
                clip -= QRegion(int(x) - self.x(), int(y) - self.y(), int(w), int(h))
            p.setClipRegion(clip)
        paint_blocks(p, self.blocks, self.width(), self.height())


def layout_blocks(blocks, max_w: int, max_h: int):
    """Calcula dónde y con qué letra va cada traducción.

    Dos reglas: cada caja tapa su texto original (que no asome el inglés) y
    ninguna pisa a otra. Como el español ocupa ~20 % más:
    - Renglón único: sin cortar palabras. Se reduce un poco la letra; si no basta,
      la caja se ensancha centrada hasta donde empiecen sus vecinas, y si aún no
      cabe se reduce más la letra.
    - Párrafo: ajuste de línea. Puede crecer hacia abajo solo hasta el siguiente
      texto que tenga debajo; si no cabe, se reduce la letra. Los párrafos de una
      misma columna (la descripción de una misión) usan todos la misma letra.
    - Solo si nada de eso basta (letra ya mínima) una caja se sale de su hueco.
    Devuelve [(bloque, QRectF, QFont, flags)]."""
    from statistics import median

    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QFontMetricsF

    if not blocks:
        return []
    med = median([b.line_h for b in blocks])

    def estimate(b):
        single = b.h < 1.6 * b.line_h
        est = max(10.0, min(max(b.line_h, 0.75 * med), 1.4 * med) * 0.72)
        if not single and getattr(b, "n", 1) >= 2:
            # Párrafo: la distancia entre renglones es la misma en todo el recuadro;
            # la altura de cada caja del detector no (unas salen infladas).
            est = max(10.0, min(est, (b.h / b.n) * 0.68))
        elif single and len(b.text) >= 3:
            # El ancho del texto original dice su tamaño de letra mejor que la altura
            # de la caja del detector (los botones la inflan): ~0,5 em por carácter.
            est = max(10.0, min(est, b.w / (0.5 * len(b.text)) * 0.95))
        return single, est

    ests = [estimate(b) for b in blocks]
    para = [e for single, e in ests if not single]
    ref = median(para) if para else median([e for _, e in ests])
    n = len(blocks)
    rects = [QRectF(b.x - 5, b.y - 4, b.w + 10, b.h + 9) for b in blocks]
    # Renglones muy juntos ("Candaria Territory" encima de "South Vern"): los textos no
    # se pisan, pero los márgenes sí. El margen se corta a mitad del hueco entre los dos.
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            a, c = blocks[i], blocks[j]
            ra, rc = rects[i], rects[j]
            same_col = min(a.x + a.w, c.x + c.w) - max(a.x, c.x) > 0
            same_row = min(a.y + a.h, c.y + c.h) - max(a.y, c.y) > 0
            if same_col and c.y >= a.y + a.h - 1 and ra.bottom() > rc.top():     # c debajo de a
                mid = (a.y + a.h + c.y) / 2
                ra.setBottom(max(a.y + a.h, mid - 0.5))
                rc.setTop(min(c.y, mid + 0.5))
            elif same_row and c.x >= a.x + a.w - 1 and ra.right() > rc.left():   # c a la derecha
                mid = (a.x + a.w + c.x) / 2
                ra.setRight(max(a.x + a.w, mid - 0.5))
                rc.setLeft(min(c.x, mid + 0.5))
    sizes = [0.0] * n
    flags = [0] * n
    MIN = 9.0
    wrap = int(Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop)
    line = int(Qt.AlignLeft | Qt.AlignVCenter)

    def font(size):
        f = QFont()
        f.setPixelSize(max(1, int(size)))
        return f

    def text_w(i, size):
        return QFontMetricsF(font(size)).horizontalAdvance(blocks[i].translation) + 10

    def text_h(i, size, r):
        return QFontMetricsF(font(size)).boundingRect(r.adjusted(5, 3, -5, 0), wrap, blocks[i].translation).height() + 6

    def room(i, r):
        """Hasta dónde puede crecer r sin pisar a otra caja: (abajo, izquierda, derecha)."""
        bottom, left, right = float(max_h), 0.0, float(max_w)
        for j in range(n):
            if j == i:
                continue
            q = rects[j]
            if q.right() > r.left() + 2 and q.left() < r.right() - 2 and q.top() >= r.bottom() - 3:
                bottom = min(bottom, q.top() - 2)          # debajo, en la misma columna
            if q.bottom() > r.top() + 2 and q.top() < r.bottom() - 2:   # en la misma franja
                if q.right() <= r.left() + 3:
                    left = max(left, q.right() + 2)
                if q.left() >= r.right() - 3:
                    right = min(right, q.left() - 2)
        return bottom, left, right

    order = sorted(range(n), key=lambda i: (rects[i].top(), rects[i].left()))
    for i in order:
        single, est = ests[i]
        r = rects[i]
        if single:
            # Todas las etiquetas cerca del tamaño de los párrafos (los títulos, algo mayores).
            base = min(max(est, 0.85 * ref), 1.35 * ref)
            size = base
            while text_w(i, size) > r.width() and size > max(10.0, base * 0.9):
                size -= 0.5
            need = text_w(i, size)
            if need > r.width():
                _bottom, left, right = room(i, r)
                while need > max(r.width(), right - left) and size > MIN:
                    size -= 0.5
                    need = text_w(i, size)
                w = max(r.width(), need)
                lo, hi = min(left, r.left()), max(right, r.right())
                x = min(max(lo, r.center().x() - w / 2), max(lo, hi - w))
                rects[i] = QRectF(x, r.top(), w, r.height())
            sizes[i], flags[i] = size, line
        else:
            base = est
            bottom, _l, _r = room(i, r)
            limit = max(r.height(), bottom - r.top())
            size = base
            while text_h(i, size, r) > limit and size > max(MIN, base * 0.6):
                size -= 0.5
            r.setHeight(max(r.height(), text_h(i, size, r)))
            sizes[i], flags[i] = size, wrap

    # Misma letra en los párrafos de una misma columna (la de quien tiene menos sitio).
    paras = [i for i in range(n) if flags[i] == wrap]
    groups: list[list[int]] = []
    for i in paras:
        for g in groups:
            j = g[0]
            if abs(rects[i].left() - rects[j].left()) < 30 and \
                    min(rects[i].right(), rects[j].right()) - max(rects[i].left(), rects[j].left()) > 0.6 * rects[i].width():
                g.append(i)
                break
        else:
            groups.append([i])
    for g in groups:
        common = min(sizes[i] for i in g)
        for i in g:
            if sizes[i] != common:
                sizes[i] = common
                b = blocks[i]
                orig_h = b.y + b.h + 1 - rects[i].top()
                rects[i].setHeight(max(orig_h, text_h(i, common, rects[i])))

    # Último recurso: si aún se pisan (letra ya mínima), bajar la de abajo. Salvo si
    # los textos originales ya se pisaban (el OCR da cajas que se solapan en dos
    # renglones apilados): ahí cada caja debe tapar el suyo aunque toque a la vecina.
    def orig(k):
        b = blocks[k]
        return QRectF(b.x, b.y, b.w, b.h)

    placed = []
    for i in sorted(range(n), key=lambda k: (rects[k].top(), rects[k].left())):
        r = rects[i]
        for j in placed:
            q = rects[j]
            if orig(i).intersects(orig(j)):
                continue
            if r.intersects(q) and r.intersected(q).width() > 4 and r.intersected(q).height() > 2:
                r.moveTop(q.bottom() + 2)
        if r.bottom() > max_h:
            r.moveBottom(max_h)
        placed.append(i)
    return [[blocks[i], rects[i], font(sizes[i]), flags[i]] for i in range(n)]


def paint_blocks(p: QPainter, blocks, max_w: int, max_h: int):
    for b, rect, f, flags in layout_blocks(blocks, max_w, max_h):
        p.setPen(QPen(QColor(200, 170, 110, 110), 1))
        p.setBrush(QColor(12, 12, 16, 252))   # opaco: que no asome el inglés de debajo
        p.drawRoundedRect(rect, 4, 4)
        p.setFont(f)
        p.setPen(QColor(244, 239, 228))
        p.drawText(rect.adjusted(5, 3 if flags & int(Qt.TextWordWrap) else 0, -5, 0), flags, b.translation)
