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
    """Calcula dónde y con qué letra va cada traducción, sin que se pisen.

    - Renglón único: sin cortar palabras (se reduce la letra y, si no basta, la
      caja se ensancha centrada sobre el original).
    - Párrafo: ajuste de línea; si el español (≈20 % más largo) no cabe, primero
      se reduce la letra y luego la caja crece hacia abajo.
    - Si una caja crecida tapa a la de debajo, esa se desplaza hacia abajo (y así
      en cadena), en vez de quedar una encima de otra.
    Devuelve [(bloque, QRectF, QFont, flags)]."""
    from statistics import median

    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QFontMetricsF

    med = median([b.line_h for b in blocks]) if blocks else 20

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
    ref = median(para) if para else (median([e for _, e in ests]) if ests else 14)

    out = []
    for b, (single, est) in zip(blocks, ests):
        rect = QRectF(b.x - 5, b.y - 4, b.w + 10, b.h + 9)
        # Todas las etiquetas cerca del tamaño de los párrafos (los títulos, algo mayores).
        base = min(max(est, 0.85 * ref), 1.35 * ref) if single else est
        f = QFont()
        if single:
            flags = int(Qt.AlignLeft | Qt.AlignVCenter)
            size = base
            while True:
                f.setPixelSize(int(size))
                need_w = QFontMetricsF(f).horizontalAdvance(b.translation) + 10
                if need_w <= rect.width() or size <= max(10, base * 0.9):
                    break
                size -= 0.5
            if need_w > rect.width():  # ensanchar centrado sobre el original
                cx = rect.center().x()
                left = min(max(0.0, cx - need_w / 2), max(0.0, max_w - need_w))
                rect = QRectF(left, rect.top(), need_w, rect.height())
        else:
            flags = int(Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop)
            size = base
            while True:
                f.setPixelSize(int(size))
                need = QFontMetricsF(f).boundingRect(rect.adjusted(5, 3, -5, 0), flags, b.translation)
                if need.height() + 6 <= rect.height() or size <= max(10, base * 0.72):
                    break
                size -= 0.5
            if need.height() + 6 > rect.height():  # crecer hacia abajo
                rect.setHeight(need.height() + 6)
        out.append([b, rect, f, flags])

    # Quitar solapes: de arriba abajo, cada caja baja hasta quedar debajo de las que pisa.
    out.sort(key=lambda t: (t[1].top(), t[1].left()))
    placed = []
    for item in out:
        r = item[1]
        moved = True
        while moved:
            moved = False
            for q in placed:
                if r.intersects(q) and r.intersected(q).width() > 4 and r.intersected(q).height() > 2:
                    r.moveTop(q.bottom() + 2)
                    moved = True
        if r.bottom() > max_h:
            r.moveBottom(max_h)
        placed.append(r)
    return out


def paint_blocks(p: QPainter, blocks, max_w: int, max_h: int):
    for b, rect, f, flags in layout_blocks(blocks, max_w, max_h):
        p.setPen(QPen(QColor(200, 170, 110, 110), 1))
        p.setBrush(QColor(12, 12, 16, 252))   # opaco: que no asome el inglés de debajo
        p.drawRoundedRect(rect, 4, 4)
        p.setFont(f)
        p.setPen(QColor(244, 239, 228))
        p.drawText(rect.adjusted(5, 3 if flags & int(Qt.TextWordWrap) else 0, -5, 0), flags, b.translation)
