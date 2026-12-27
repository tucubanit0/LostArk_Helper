"""Descarga del traductor local (Opus-MT en→es, ~470 MB) la primera vez.

La versión «sin modelo» de la release no lo lleva, para que la descarga pese menos;
se baja una sola vez a models/opus-mt-en-es, reanudando si se corta, y cada
fichero se comprueba con su SHA-256 antes de usarlo.

Modelo: Helsinki-NLP/opus-mt-tc-big-en-es (CC-BY 4.0) convertido a CTranslate2.
TODO publicación: convertirlo nosotros y servirlo desde las releases del repositorio.
"""

from __future__ import annotations

import hashlib
import threading
import urllib.request
from pathlib import Path

# Versión fijada del repositorio: si cambiara, las huellas no coincidirían.
BASE_URL = ("https://huggingface.co/ooeoeo/opus-mt-tc-big-en-es-ct2-float16/resolve/"
            "685e28454c38f960d9cddc89e3a6881ec62dc765/")
FILES = {   # nombre: (bytes, sha256)
    "config.json": (223, "8f6496adfc930cbfecbe8281112197705c488fab47d34b4829b06d7f478909af"),
    "shared_vocabulary.json": (1003932, "4bb5db1d9067fd2d8fe0b1ed843bc338ebcc0d1840ac58acaad25e90495a98c7"),
    "source.spm": (804235, "b1763341d3a71262ed5aacc3f8287d3c3c2f2ae82295e11d03aea80879c98009"),
    "target.spm": (824118, "c70086dcac73d9c759cca0b5f195a073033906dcd29433d6c5fe74e66b2cc8da"),
    "model.bin": (467626539, "41a506698fff8d3ab572c8b9f4fc21db7c2fd76b8d7273aa1d8fc33ed560a1cb"),
}
TOTAL = sum(size for size, _ in FILES.values())
LICENSE_NOTE = ("Modelo Opus-MT tc-big en-es de Helsinki-NLP "
                "(https://huggingface.co/Helsinki-NLP/opus-mt-tc-big-en-es), licencia CC-BY 4.0. "
                "Convertido a CTranslate2.\n")


class Cancelled(Exception):
    pass


def missing(dest: Path) -> list[str]:
    """Ficheros que faltan o no tienen el tamaño esperado (comprobación rápida)."""
    return [n for n, (size, _) in FILES.items()
            if not (dest / n).exists() or (dest / n).stat().st_size != size]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(dest: Path, progress=None, cancel: threading.Event | None = None) -> None:
    """Descarga lo que falte. progress(bytes_hechos, bytes_totales, texto)."""
    dest.mkdir(parents=True, exist_ok=True)
    done_before = sum(FILES[n][0] for n in FILES if n not in missing(dest))
    done = done_before
    for name in missing(dest):
        size, sha = FILES[name]
        part = dest / (name + ".part")
        have = part.stat().st_size if part.exists() else 0
        if have > size:
            part.unlink()
            have = 0
        req = urllib.request.Request(BASE_URL + name, headers={"User-Agent": "lostark-helper"})
        if have:
            req.add_header("Range", f"bytes={have}-")     # reanudar
        with urllib.request.urlopen(req, timeout=30) as r:
            if have and r.status != 206:                  # el servidor no reanuda: empezar de cero
                have = 0
            with part.open("ab" if have else "wb") as f:
                got = have
                while True:
                    if cancel is not None and cancel.is_set():
                        raise Cancelled()
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if progress:
                        progress(done + got, TOTAL, name)
        if progress:
            progress(done + size, TOTAL, f"Comprobando {name}…")
        if part.stat().st_size != size or _sha256(part) != sha:
            part.unlink(missing_ok=True)
            raise IOError(f"{name} llegó dañado; vuelve a intentarlo")
        part.replace(dest / name)
        done += size
    (dest / "LEEME.txt").write_text(LICENSE_NOTE, encoding="utf-8")


def ensure_with_dialog(dest: Path) -> bool:
    """Si falta el modelo, lo descarga con una ventana de progreso (Qt).
    Devuelve True si el modelo está listo; False si se canceló o falló (el
    programa sigue con Google Translate, que necesita internet)."""
    if not missing(dest):
        return True
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

    app = QApplication.instance()

    class Relay(QObject):
        step = Signal(int, str)
        finished = Signal(str)

    relay = Relay()
    dlg = QProgressDialog("Descargando el traductor (470 MB, solo la primera vez)…", "Cancelar", 0, 1000)
    dlg.setWindowTitle("Lost Ark Helper")
    dlg.setWindowModality(Qt.ApplicationModal)
    dlg.setMinimumWidth(460)
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    cancel = threading.Event()
    result = {"error": None}

    def on_step(permille, text):
        dlg.setValue(permille)
        dlg.setLabelText(text)

    def on_finished(err):
        result["error"] = err
        dlg.close()
        app.exit(0)   # salir del bucle local de abajo

    relay.step.connect(on_step)
    relay.finished.connect(on_finished)
    dlg.canceled.connect(cancel.set)

    def work():
        def progress(done, total, name):
            relay.step.emit(int(done * 1000 / total),
                            f"Descargando el traductor (solo la primera vez)…\n{done / 1e6:.0f} de {total / 1e6:.0f} MB")
        try:
            download(dest, progress, cancel)
            relay.finished.emit("")
        except Cancelled:
            relay.finished.emit("cancelado")
        except Exception as e:  # noqa: BLE001
            relay.finished.emit(str(e))

    threading.Thread(target=work, daemon=True).start()
    dlg.show()
    app.exec()       # bucle hasta que termina la descarga
    err = result["error"]
    if err and err != "cancelado":
        QMessageBox.warning(None, "Lost Ark Helper",
                            f"No se pudo descargar el traductor:\n{err}\n\n"
                            "Mientras tanto se usará Google Translate (necesita internet). "
                            "Al volver a abrir el programa se reintentará (continúa donde se quedó).")
    print("Modelo:", "listo" if not err else f"no disponible ({err})")
    return not err
