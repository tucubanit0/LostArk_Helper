"""Descarga del traductor local (Opus-MT en→es) la primera vez.

La versión «sin modelo» de la release no lo lleva, para que la descarga pese menos;
se baja una sola vez a models/opus-mt-en-es, reanudando si se corta, y cada
fichero se comprueba con su SHA-256 antes de usarlo.

Modelo: Helsinki-NLP/opus-mt-tc-big-en-es (CC-BY 4.0), convertido por nosotros a
CTranslate2 con cuantización int8 (236 MB; mismas traducciones que la versión float16
y la mitad de tamaño). Se sirve desde las releases del repositorio; si esa descarga no
está disponible, se usa como respaldo una conversión float16 de terceros en Hugging Face
(otras huellas, otro tamaño: el traductor carga cualquiera de las dos).
"""

from __future__ import annotations

import hashlib
import threading
import urllib.error
import urllib.request
from pathlib import Path

# Conversión propia (int8), adjunta a la release «modelo-opus-mt-en-es-1» del repositorio.
BASE_URL = "https://github.com/tucubanit0/LostArk_Helper/releases/download/modelo-opus-mt-en-es-1/"
FILES = {   # nombre: (bytes, sha256)
    "config.json": (287, "8aea4e5df7a25e824bdeb73b97f969c56ef13e1cd6ff74cd64f886311099daa8"),
    "shared_vocabulary.json": (1003932, "4bb5db1d9067fd2d8fe0b1ed843bc338ebcc0d1840ac58acaad25e90495a98c7"),
    "source.spm": (804235, "b1763341d3a71262ed5aacc3f8287d3c3c2f2ae82295e11d03aea80879c98009"),
    "target.spm": (824118, "c70086dcac73d9c759cca0b5f195a073033906dcd29433d6c5fe74e66b2cc8da"),
    "model.bin": (235883903, "9332e2dd98f10fba1c3cf762d366c76f5f514122e630b074f2e7b9b1cc2072ea"),
}
# Respaldo: conversión float16 de terceros, fijada a una revisión (si cambiara, las
# huellas no coincidirían). None = sin respaldo.
FALLBACK_URL: str | None = ("https://huggingface.co/ooeoeo/opus-mt-tc-big-en-es-ct2-float16/resolve/"
                            "685e28454c38f960d9cddc89e3a6881ec62dc765/")
FALLBACK_FILES = {
    "config.json": (223, "8f6496adfc930cbfecbe8281112197705c488fab47d34b4829b06d7f478909af"),
    "shared_vocabulary.json": (1003932, "4bb5db1d9067fd2d8fe0b1ed843bc338ebcc0d1840ac58acaad25e90495a98c7"),
    "source.spm": (804235, "b1763341d3a71262ed5aacc3f8287d3c3c2f2ae82295e11d03aea80879c98009"),
    "target.spm": (824118, "c70086dcac73d9c759cca0b5f195a073033906dcd29433d6c5fe74e66b2cc8da"),
    "model.bin": (467626539, "41a506698fff8d3ab572c8b9f4fc21db7c2fd76b8d7273aa1d8fc33ed560a1cb"),
}
TOTAL = sum(size for size, _ in FILES.values())
LICENSE_NOTE = ("Modelo Opus-MT tc-big en-es de Helsinki-NLP "
                "(https://huggingface.co/Helsinki-NLP/opus-mt-tc-big-en-es), licencia CC-BY 4.0 "
                "(https://creativecommons.org/licenses/by/4.0/). Modificado: convertido a CTranslate2 "
                "(int8) para Lost Ark Helper. Cita: Tiedemann & Thottingal (2020), OPUS-MT.\n")


def _variants():
    """Orígenes en orden de preferencia: (url base, ficheros). Se leen al llamar
    (las pruebas los cambian)."""
    out = [(BASE_URL, FILES)]
    if FALLBACK_URL:
        out.append((FALLBACK_URL, FALLBACK_FILES))
    return out


class Cancelled(Exception):
    pass


def _missing(dest: Path, files: dict) -> list[str]:
    return [n for n, (size, _) in files.items()
            if not (dest / n).exists() or (dest / n).stat().st_size != size]


def missing(dest: Path) -> list[str]:
    """Ficheros que faltan o no tienen el tamaño esperado (comprobación rápida).
    Vacío si está completa cualquiera de las versiones del modelo."""
    first = None
    for _url, files in _variants():
        m = _missing(dest, files)
        if not m:
            return []
        first = m if first is None else first
    return first or []


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(dest: Path, progress=None, cancel: threading.Event | None = None) -> None:
    """Descarga lo que falte. progress(bytes_hechos, bytes_totales, texto).
    Prueba el origen principal y, si no responde (p. ej. la release aún no existe),
    el de respaldo."""
    if not missing(dest):
        return
    errors = []
    for i, (url, files) in enumerate(_variants()):
        if i:   # otro origen: los .part del anterior no sirven
            for part in dest.glob("*.part"):
                part.unlink(missing_ok=True)
        try:
            _download(dest, url, files, progress, cancel)
            return
        except Cancelled:
            raise
        except (urllib.error.URLError, OSError) as e:
            errors.append(f"{url}: {e}")
    raise IOError("; ".join(errors) if len(errors) > 1 else (errors[0].split(": ", 1)[-1] if errors else "sin orígenes"))


def _download(dest: Path, base_url: str, files: dict, progress, cancel) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    total = sum(size for size, _ in files.values())
    todo = _missing(dest, files)
    done = sum(files[n][0] for n in files if n not in todo)
    for name in todo:
        size, sha = files[name]
        part = dest / (name + ".part")
        have = part.stat().st_size if part.exists() else 0
        if have > size:
            part.unlink()
            have = 0
        req = urllib.request.Request(base_url + name, headers={"User-Agent": "lostark-helper"})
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
                        progress(done + got, total, name)
        if progress:
            progress(done + size, total, f"Comprobando {name}…")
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
    dlg = QProgressDialog(f"Descargando el traductor ({TOTAL / 1e6:.0f} MB, solo la primera vez)…", "Cancelar", 0, 1000)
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
