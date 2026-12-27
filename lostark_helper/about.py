"""Ventana «Acerca de»: versión, qué hace, seguridad, licencia y atribuciones.

La atribución del modelo de traducción (CC-BY 4.0) es obligatoria: tiene que verse
en el programa. El resto de licencias está en THIRD_PARTY.md y en licencias\\, que
build.sh copia junto al .exe.

    from .about import show_about
    act_about.triggered.connect(lambda: show_about())
"""

from __future__ import annotations

import html

from . import config as C

APP_NAME = "Lost Ark Helper"
REPO_URL = "https://github.com/tucubanit0/LostArk_Helper"
MODEL_URL = "https://huggingface.co/Helsinki-NLP/opus-mt-tc-big-en-es"
CC_BY_URL = "https://creativecommons.org/licenses/by/4.0/deed.es"


def version() -> str:
    """Contenido del fichero VERSION (junto al .exe o en la raíz del proyecto)."""
    try:
        v = (C.ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        v = ""
    return v or "desarrollo"


def third_party_path():
    """THIRD_PARTY.md si está junto al programa (None si no)."""
    p = C.ROOT / "THIRD_PARTY.md"
    return p if p.exists() else None


def _a(url: str, text: str | None = None) -> str:
    return f'<a href="{html.escape(url)}">{html.escape(text or url)}</a>'


def about_html() -> str:
    """Texto de la ventana (HTML sencillo de Qt). Sin Qt: se puede probar aparte."""
    paras = [
        "Traductor en pantalla para Lost Ark (inglés → español): lee el texto del juego "
        "con OCR y muestra la traducción encima. Gratis y sin internet: traduce en tu PC.",

        "<b>Seguridad:</b> no toca el juego. No lee ni modifica su memoria, no inyecta código "
        "y no pulsa teclas por ti: solo lee la pantalla, como un programa de capturas.",

        f"<b>Licencia:</b> MIT © 2026 tucubanit0 (fichero LICENSE). Código fuente: {_a(REPO_URL)}",

        "<b>Traducción:</b> modelo Opus-MT tc-big en-es de Helsinki-NLP (Universidad de "
        f"Helsinki), {_a(MODEL_URL, 'opus-mt-tc-big-en-es')}, con licencia "
        f"{_a(CC_BY_URL, 'CC-BY 4.0')}. Convertido al formato CTranslate2; se ofrece tal "
        "cual, sin garantías. J. Tiedemann y S. Thottingal, «OPUS-MT — Building open "
        "translation services for the World», EAMT 2020.",

        "<b>Otros componentes:</b> RapidOCR y modelos PP-OCR de PaddleOCR (Apache-2.0), "
        "ONNX Runtime y CTranslate2 (MIT), Qt y PySide6 (LGPLv3), OpenCV, NumPy, Pillow, "
        "RapidFuzz, mss y Python. Sus licencias y avisos están en THIRD_PARTY.md y en la "
        "carpeta «licencias», junto al programa.",

        "<small>Proyecto no oficial, sin relación con Smilegate ni con Amazon Games. "
        "«Lost Ark» es una marca de sus respectivos titulares. La terminología del glosario "
        "procede de materiales oficiales públicos en español (notas de parche y guías de "
        "playlostark.com).</small>",
    ]
    return "".join(f"<p>{p}</p>" for p in paras)


def build_about(parent=None):
    """Crea el QMessageBox (sin mostrarlo). Devuelve (ventana, botón de licencias o None)."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox(parent)
    box.setWindowTitle(f"Acerca de {APP_NAME}")
    box.setIcon(QMessageBox.Information)
    box.setTextFormat(Qt.RichText)
    # Todo en una sola etiqueta y con ancho mínimo: con setInformativeText Qt calcula
    # mal la altura del texto largo y corta el último párrafo.
    box.setText(f"<h3>{APP_NAME} {html.escape(version())}</h3>{about_html()}")
    box.setStyleSheet("QLabel#qt_msgbox_label { min-width: 520px; }")
    box.setTextInteractionFlags(Qt.TextBrowserInteraction)   # enlaces que se pueden pulsar
    lic_btn = box.addButton("Ver licencias…", QMessageBox.ActionRole) if third_party_path() else None
    close_btn = box.addButton("Cerrar", QMessageBox.AcceptRole)   # sin traducciones de Qt saldría "Close"
    box.setDefaultButton(close_btn)
    box.setEscapeButton(close_btn)
    return box, lic_btn


def build_licenses(parent=None):
    """Ventana con THIRD_PARTY.md (Markdown con formato). None si no está el fichero.
    Se muestra dentro del programa: en Windows los .md no suelen tener programa asociado."""
    path = third_party_path()
    if path is None:
        return None
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout

    dlg = QDialog(parent)
    dlg.setWindowTitle(f"Licencias de {APP_NAME}")
    dlg.resize(820, 640)
    view = QTextBrowser(dlg)
    # Solo los enlaces web se abren (en el navegador); los relativos del repositorio
    # (LICENSE, docs/…) no llevarían a ningún sitio dentro de la ventana.
    view.setOpenLinks(False)
    view.anchorClicked.connect(lambda url: url.scheme() in ("http", "https") and QDesktopServices.openUrl(url))
    view.setMarkdown(path.read_text(encoding="utf-8", errors="replace"))
    buttons = QDialogButtonBox(dlg)
    buttons.addButton("Cerrar", QDialogButtonBox.RejectRole)
    buttons.rejected.connect(dlg.reject)
    lay = QVBoxLayout(dlg)
    lay.addWidget(view)
    lay.addWidget(buttons)
    return dlg


def show_about(parent=None) -> None:
    """Muestra la ventana y espera a que se cierre. «Ver licencias…» abre THIRD_PARTY.md."""
    box, lic_btn = build_about(parent)
    box.exec()
    if lic_btn is not None and box.clickedButton() is lic_btn:
        dlg = build_licenses(parent)
        if dlg is not None:
            dlg.exec()
            dlg.deleteLater()
    box.deleteLater()
