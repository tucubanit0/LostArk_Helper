"""Recortar y etiquetar capturas para el banco de OCR.

    uv run python tools/labeler.py

Modo "Capturas": abre las imágenes de dataset/raw, arrastra un rectángulo sobre
el texto (p. ej. la caja de diálogo), elige la categoría (teclas 1-6), corrige
el texto que propone el OCR y guarda con Ctrl+S. Puedes hacer varios recortes
por captura.

Modo "Recortes": revisa o corrige el texto de recortes ya guardados.

IMPORTANTE: el texto propuesto por el OCR es solo un borrador. Corrígelo letra a
letra mirando la imagen; si dejas pasar sus errores, el banco de pruebas
premiará a ese motor injustamente.

Atajos: Ctrl+S guardar · Ctrl+R releer OCR · AvPág/RePág captura siguiente/anterior
        1-6 categoría (con el foco fuera del cuadro de texto) · Supr borrar recorte
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QColor, QImage, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout, QWidget,
)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ocrbench.dataset import CATEGORIES, IMAGE_EXTS, gt_path  # noqa: E402

RAW = ROOT / "dataset" / "raw"
CROPS = ROOT / "dataset" / "crops"


class ImageView(QWidget):
    """Muestra una imagen ajustada al widget y permite seleccionar un rectángulo."""

    selectionChanged = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(400, 300)
        self.setMouseTracking(True)
        self.pix: QPixmap | None = None
        self.sel: QRectF | None = None     # en coordenadas de imagen
        self.marks: list[tuple[QRectF, str]] = []
        self.selectable = True
        self._drag: QPointF | None = None

    def set_image(self, pix: QPixmap | None, selectable: bool):
        self.pix, self.sel, self.selectable, self.marks = pix, None, selectable, []
        self.update()

    def _geom(self):
        if not self.pix:
            return 1.0, 0.0, 0.0
        s = min(self.width() / self.pix.width(), self.height() / self.pix.height())
        if not self.selectable:
            s = min(s, 3.0)
        ox = (self.width() - self.pix.width() * s) / 2
        oy = (self.height() - self.pix.height() * s) / 2
        return s, ox, oy

    def to_img(self, p: QPointF) -> QPointF:
        s, ox, oy = self._geom()
        x = min(max((p.x() - ox) / s, 0), self.pix.width())
        y = min(max((p.y() - oy) / s, 0), self.pix.height())
        return QPointF(x, y)

    def to_view(self, r: QRectF) -> QRectF:
        s, ox, oy = self._geom()
        return QRectF(ox + r.x() * s, oy + r.y() * s, r.width() * s, r.height() * s)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(30, 30, 34))
        if not self.pix:
            p.setPen(QColor(160, 160, 160))
            p.drawText(self.rect(), Qt.AlignCenter, "Sin imagen")
            return
        s, ox, oy = self._geom()
        p.setRenderHint(QPainter.SmoothPixmapTransform, s < 1)
        p.drawPixmap(QRectF(ox, oy, self.pix.width() * s, self.pix.height() * s), self.pix, QRectF(self.pix.rect()))
        for r, label in self.marks:
            p.setPen(QPen(QColor(80, 200, 120), 2, Qt.DashLine))
            vr = self.to_view(r)
            p.drawRect(vr)
            p.drawText(vr.topLeft() + QPointF(3, -4), label)
        if self.sel:
            p.setPen(QPen(QColor(255, 170, 40), 2))
            p.drawRect(self.to_view(self.sel))

    def mousePressEvent(self, e):
        if self.pix and self.selectable and e.button() == Qt.LeftButton:
            self._drag = self.to_img(e.position())
            self.sel = None
            self.update()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.sel = QRectF(self._drag, self.to_img(e.position())).normalized()
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            if self.sel and (self.sel.width() < 8 or self.sel.height() < 8):
                self.sel = None
            self.update()
            self.selectionChanged.emit()


def qimage_to_pil(img: QImage):
    from PIL import Image

    img = img.convertToFormat(QImage.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    buf = bytes(img.constBits())
    return Image.frombuffer("RGB", (w, h), buf, "raw", "RGB", bpl, 1).copy()


class Labeler(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Etiquetador OCR — Lost Ark")
        self.resize(1500, 900)
        self._engines: dict = {}
        self.current: Path | None = None
        self.image: QImage | None = None

        self.mode = QComboBox()
        self.mode.addItems(["Capturas (dataset/raw)", "Recortes (dataset/crops)"])
        self.engine = QComboBox()
        from ocrbench import engines as E

        for name in ("rapidocr", "tesseract", "paddleocr"):
            if E.ENGINES[name].available()[0]:
                self.engine.addItem(name)
        self.files = QListWidget()
        self.view = ImageView()
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(140)
        self.preview.setStyleSheet("background:#1e1e22;")
        self.category = QComboBox()
        self.category.addItems(CATEGORIES)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Texto exacto del recorte, un renglón por línea…")
        f = self.text.font()
        f.setPointSize(f.pointSize() + 2)
        self.text.setFont(f)
        self.status = QLabel()
        self.status.setWordWrap(True)
        btn_ocr = QPushButton("Releer OCR (Ctrl+R)")
        btn_save = QPushButton("Guardar (Ctrl+S)")
        self.btn_del = QPushButton("Borrar recorte")

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.addWidget(self.mode)
        lv.addWidget(self.files)
        right = QWidget()
        rv = QVBoxLayout(right)
        row = QHBoxLayout()
        row.addWidget(QLabel("Categoría:"))
        row.addWidget(self.category, 1)
        row.addWidget(QLabel("OCR:"))
        row.addWidget(self.engine, 1)
        rv.addLayout(row)
        rv.addWidget(self.preview)
        rv.addWidget(self.text, 1)
        bt = QHBoxLayout()
        bt.addWidget(btn_ocr)
        bt.addWidget(btn_save)
        bt.addWidget(self.btn_del)
        rv.addLayout(bt)
        rv.addWidget(self.status)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.view)
        split.addWidget(right)
        split.setSizes([260, 840, 400])
        self.setCentralWidget(split)

        self.mode.currentIndexChanged.connect(self.reload)
        self.files.currentItemChanged.connect(lambda cur, _: self.open(cur))
        self.view.selectionChanged.connect(self.on_selection)
        btn_ocr.clicked.connect(self.run_ocr)
        btn_save.clicked.connect(self.save)
        self.btn_del.clicked.connect(self.delete)
        for seq, fn in (("Ctrl+S", self.save), ("Ctrl+R", self.run_ocr),
                        ("PgDown", lambda: self.step(1)), ("PgUp", lambda: self.step(-1)),
                        ("Delete", self.delete)):
            a = QAction(self)
            a.setShortcut(QKeySequence(seq))
            a.setShortcutContext(Qt.WindowShortcut)
            a.triggered.connect(fn)
            self.addAction(a)
        self.reload()

    # ------------------------------------------------------------------ lista
    @property
    def raw_mode(self) -> bool:
        return self.mode.currentIndex() == 0

    def crops_of(self, raw: Path) -> list[tuple[Path, dict]]:
        out = []
        for j in CROPS.glob(f"*/{raw.stem}_*.json"):
            try:
                out.append((j, json.loads(j.read_text())))
            except (OSError, json.JSONDecodeError):
                pass
        return out

    def reload(self):
        self.files.blockSignals(True)
        self.files.clear()
        if self.raw_mode:
            paths = sorted(p for p in RAW.glob("*") if p.suffix.lower() in IMAGE_EXTS) if RAW.exists() else []
            for p in paths:
                n = len(self.crops_of(p))
                it = QListWidgetItem(f"{p.name}  ({n})" if n else p.name)
                it.setData(Qt.UserRole, str(p))
                self.files.addItem(it)
        else:
            paths = sorted(p for p in CROPS.glob("*/*") if p.suffix.lower() in IMAGE_EXTS)
            for p in paths:
                ok = gt_path(p).exists()
                it = QListWidgetItem(f"{'✔' if ok else '·'} {p.parent.name}/{p.name}")
                it.setData(Qt.UserRole, str(p))
                self.files.addItem(it)
        self.files.blockSignals(False)
        self.btn_del.setEnabled(not self.raw_mode)
        n_gt = sum(1 for p in CROPS.glob("*/*.gt.txt"))
        self.status.setText(f"{self.files.count()} archivos · {n_gt} recortes etiquetados en total.")
        if self.files.count():
            self.files.setCurrentRow(0)
        else:
            self.open(None)

    def step(self, d: int):
        r = self.files.currentRow() + d
        if 0 <= r < self.files.count():
            self.files.setCurrentRow(r)

    def open(self, item):
        self.text.clear()
        self.preview.clear()
        if item is None:
            self.current, self.image = None, None
            self.view.set_image(None, False)
            return
        self.current = Path(item.data(Qt.UserRole))
        self.image = QImage(str(self.current))
        self.view.set_image(QPixmap.fromImage(self.image), selectable=self.raw_mode)
        if self.raw_mode:
            self.refresh_marks()
        else:
            self.category.setCurrentText(self.current.parent.name)
            self.set_preview(self.image)
            gt = gt_path(self.current)
            if gt.exists():
                self.text.setPlainText(gt.read_text(encoding="utf-8").rstrip("\n"))
            else:
                self.run_ocr()

    def refresh_marks(self):
        self.view.marks = []
        for j, meta in self.crops_of(self.current):
            x, y, w, h = meta["box"]
            self.view.marks.append((QRectF(x, y, w, h), f"{j.parent.name}/{j.stem}"))
        self.view.update()

    # --------------------------------------------------------------- recorte
    def selected_image(self) -> QImage | None:
        if not self.image:
            return None
        if not self.raw_mode:
            return self.image
        if not self.view.sel:
            return None
        return self.image.copy(self.view.sel.toAlignedRect())

    def set_preview(self, img: QImage):
        pm = QPixmap.fromImage(img)
        w = self.preview.width() - 8
        if pm.width() > w:
            pm = pm.scaledToWidth(w, Qt.SmoothTransformation)
        self.preview.setPixmap(pm)

    def on_selection(self):
        img = self.selected_image()
        if img is None:
            return
        self.set_preview(img)
        self.run_ocr()

    def get_engine(self):
        name = self.engine.currentText()
        if name not in self._engines:
            from ocrbench import engines as E

            self._engines[name] = E.create(name)
        return self._engines[name]

    def run_ocr(self):
        img = self.selected_image()
        if img is None or not self.engine.count():
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            txt = self.get_engine().recognize(qimage_to_pil(img))
        finally:
            QApplication.restoreOverrideCursor()
        self.text.setPlainText(txt)
        self.status.setText(f"Borrador de {self.engine.currentText()}: revísalo antes de guardar.")
        self.text.setFocus()

    def save(self):
        img = self.selected_image()
        txt = self.text.toPlainText().strip()
        if img is None:
            self.status.setText("Primero selecciona una región.")
            return
        if not txt:
            self.status.setText("El texto está vacío.")
            return
        if self.raw_mode:
            cat = self.category.currentText()
            d = CROPS / cat
            d.mkdir(parents=True, exist_ok=True)
            used = {p.stem for p in CROPS.glob(f"*/{self.current.stem}_*.png")}
            n = 0
            while f"{self.current.stem}_{n:02d}" in used:
                n += 1
            stem = f"{self.current.stem}_{n:02d}"
            r = self.view.sel.toAlignedRect()
            img.save(str(d / f"{stem}.png"))
            (d / f"{stem}.json").write_text(json.dumps(
                {"source": self.current.name, "box": [r.x(), r.y(), r.width(), r.height()]}, indent=1))
            gt_path(d / f"{stem}.png").write_text(txt + "\n", encoding="utf-8")
            self.status.setText(f"Guardado {cat}/{stem}. Selecciona otra región o pasa a la siguiente captura.")
            self.view.sel = None
            self.refresh_marks()
            it = self.files.currentItem()
            it.setText(f"{self.current.name}  ({len(self.crops_of(self.current))})")
        else:
            gt_path(self.current).write_text(txt + "\n", encoding="utf-8")
            self.files.currentItem().setText(f"✔ {self.current.parent.name}/{self.current.name}")
            self.status.setText("Texto actualizado.")

    def delete(self):
        if self.raw_mode or not self.current or self.text.hasFocus():
            return
        if QMessageBox.question(self, "Borrar", f"¿Borrar {self.current.parent.name}/{self.current.name}?") != QMessageBox.Yes:
            return
        for p in (self.current, gt_path(self.current), self.current.with_suffix(".json")):
            p.unlink(missing_ok=True)
        row = self.files.currentRow()
        self.reload()
        self.files.setCurrentRow(min(row, self.files.count() - 1))

    def keyPressEvent(self, e):
        k = e.key()
        if Qt.Key_1 <= k <= Qt.Key_6 and not self.text.hasFocus():
            self.category.setCurrentIndex(k - Qt.Key_1)
        else:
            super().keyPressEvent(e)


def main() -> int:
    app = QApplication(sys.argv)
    # Qt aplica el locale del sistema (es_ES usa coma decimal) y eso rompe a
    # protobuf al cargar PaddlePaddle: "Invalid default '0.8'". Forzar el punto.
    import locale

    locale.setlocale(locale.LC_NUMERIC, "C")
    w = Labeler()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
