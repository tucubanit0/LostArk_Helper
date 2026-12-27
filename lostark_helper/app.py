"""Aplicación (Linux y Windows): overlay + icono en la bandeja + atajos.

    Diálogos de NPC y subtítulos: automáticos.
    pantalla  traducir todo lo visible y seguir lo que cambie (otra vez: ocultar)
    zona      arrastrar un rectángulo y traducir solo eso
    toggle    ocultar / mostrar la traducción de diálogos

Windows: atajos globales propios (config.json → hotkeys, Ctrl+Alt+Z/X/C).
Linux (Wayland): atajos de KDE que envían la orden por un socket (ver README).
"""

from __future__ import annotations

import locale
import os
import sys
import threading
import time

from .platform import current as _platform

P = _platform()


class _Log:
    """Copia la salida a data/traductor.log (el .exe no tiene consola) y lo rota
    al pasar de max_mb: se guarda una copia anterior (traductor.log.1)."""

    def __init__(self, stream, path, max_mb: float = 5):
        self.stream, self.path = stream, path
        self.max_bytes = int(max_mb * 1024 * 1024)
        self._lock = threading.Lock()
        self.f = None
        self._open()

    def _open(self):
        try:
            if self.path.exists() and self.path.stat().st_size > self.max_bytes:
                old = self.path.with_suffix(".log.1")
                old.unlink(missing_ok=True)
                self.path.rename(old)
        except OSError:
            pass
        self.f = open(self.path, "a", encoding="utf-8", buffering=1)

    def write(self, s):
        if self.stream:
            try:
                self.stream.write(s)
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            try:
                self.f.write(s)
                if self.f.tell() > self.max_bytes:
                    self.f.close()
                    self._open()
            except Exception:  # noqa: BLE001
                pass

    def flush(self):
        for s in (self.stream, self.f):
            try:
                s and s.flush()
            except Exception:  # noqa: BLE001
                pass


def send_command(cmd: str) -> bool:
    return P.send_command(cmd)


def _icon():
    """Icono de la bandeja dibujado aquí (en Windows no hay iconos del tema)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(200, 150, 60))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(2, 2, 60, 60, 14, 14)
    f = QFont()
    f.setPixelSize(30)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(20, 20, 24))
    p.drawText(pm.rect(), Qt.AlignCenter, "ES")
    p.end()
    return QIcon(pm)


def run(cfg: dict, replay=None) -> int:
    """Arranca el traductor. replay: ReplayCapture para probar sin el juego."""
    from . import config as C

    # Una sola copia en marcha: si ya hay otra, se avisa y se sale (el arranque tarda
    # unos segundos y es fácil hacer doble clic dos veces).
    if replay is None and P.send_command("ping"):
        P.prepare_qt()
        from PySide6.QtWidgets import QApplication, QMessageBox
        _app = QApplication.instance() or QApplication(sys.argv[:1])
        QMessageBox.information(None, "Lost Ark Helper",
                                "Lost Ark Helper ya está en marcha.\n\n"
                                "Busca el icono dorado «ES» junto al reloj.")
        return 0

    C.DATA_DIR.mkdir(exist_ok=True)
    log_mb = cfg.get("log", {}).get("max_mb", 5)
    sys.stdout = _Log(sys.stdout, C.DATA_DIR / "traductor.log", log_mb)
    sys.stderr = _Log(sys.stderr, C.DATA_DIR / "traductor.log", log_mb)
    print(f"\n=== Lost Ark Helper · {P.NAME} · {time.strftime('%Y-%m-%d %H:%M:%S')} ===")

    P.prepare_qt()
    from PySide6.QtCore import QObject, QPoint, QRect, QTimer, QUrl, Signal
    from PySide6.QtGui import QAction, QDesktopServices
    from PySide6.QtNetwork import QLocalServer
    from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    locale.setlocale(locale.LC_NUMERIC, "C")  # Qt aplica es_ES; algunas libs esperan punto decimal

    # Icono en cuanto arranca: el resto (OCR, traductor) tarda unos segundos.
    tray = QSystemTrayIcon(_icon())
    tray.setToolTip("Lost Ark Helper — cargando…")
    tray.show()
    app.processEvents()

    from . import capture as Cap
    from . import engines
    from .cache import TranslationCache
    from .glossary import Glossary
    from .overlay import Overlay, RegionSelector, ScreenOverlay
    from .packs import Packs
    from .pipeline import Event, Watcher
    from .screen import ScreenSession, translate_screen
    from .translators import build_chain

    # Primer arranque de la versión sin modelo: descargarlo (con barra de progreso).
    if "local" in cfg["translate"]["order"] and replay is None:
        from .model_download import ensure_with_dialog
        ensure_with_dialog(C.MODELS_DIR / cfg["translate"]["local_model"])

    glossary = Glossary.load()
    chain = build_chain(cfg, glossary)
    if not chain.translators:
        print("No hay ningún traductor disponible.")
        return 1
    print("Traductores:", " → ".join(chain.names))
    cache = TranslationCache(C.DATA_DIR / "cache.sqlite")
    purged = cache.sync_glossary(glossary)
    print(f"Glosario: {len(glossary.terms)} términos (versión {glossary.digest})"
          + (f"; {purged} traducciones guardadas se rehacen con el glosario nuevo" if purged else ""))
    packs = Packs.load(target=cfg["translate"]["target"])
    if len(packs):
        print(f"Paquetes comunitarios: {len(packs)} frases")
    ocr = engines.create(cfg["ocr"]["engine"])

    # ----------------------------------------------------------- captura
    if replay is not None:
        base, game = replay, Cap.ReplayGame(replay)
        capture = Cap.GameAwareCapture(replay, game)
    else:
        base, game = P.create_capture(cfg)
        print("Captura:", base.name)
        # Sin ventana del juego no se lee nada (si no, se traduciría el escritorio),
        # salvo que se haya fijado la caja de diálogo a mano en config.json.
        capture = Cap.GameAwareCapture(base, game, fallback_desktop=bool(cfg.get("region"))) if game else base

    def game_geometry() -> tuple[int, int, int, int]:
        g = game.geometry() if game else None
        if g:
            return tuple(int(v) for v in g)
        sg = app.primaryScreen().geometry()
        return sg.x(), sg.y(), sg.width(), sg.height()

    def regions_for(g):
        main = tuple(cfg["region"]) if cfg.get("region") else C.scaled(C.PRESETS["dialogo"], g)
        extra = [C.scaled(C.PRESETS["cine_banda"], g)] if cfg.get("cinematic_band", True) else []
        return main, extra

    class Bridge(QObject):
        event = Signal(object)
        screen_done = Signal(object, object)   # (geometría del juego, bloques o None)
        hotkey = Signal(str)
        call = Signal(object)                  # ejecutar una función en el hilo de Qt

    bridge = Bridge()
    bridge.call.connect(lambda f: f())
    overlay = Overlay(cfg)
    current_geom = {"g": game_geometry()}
    main_region, extra = regions_for(current_geom["g"])
    overlay.set_region(main_region)
    watcher = Watcher(cfg, capture, ocr, chain, cache, bridge.event.emit, main_region, packs, extra_regions=extra)

    def on_event(ev: Event):
        t = ev.timings
        if ev.region and ev.kind in ("pending", "show") and tuple(ev.region) != tuple(overlay.region or ()):
            overlay.set_region(ev.region)
        if ev.kind == "pending":
            overlay.show_text("", ev.speaker, ev.original, pending=True)
        elif ev.kind == "show":
            overlay.show_text(ev.translation, ev.speaker, ev.original, ev.engine)
            print(f"[{ev.engine} · OCR {t.get('ocr_ms', 0):.0f} ms · trad {t.get('translate_ms', 0):.0f} ms] "
                  f"{ev.speaker + ': ' if ev.speaker else ''}{ev.original}\n    → {ev.translation}")
        elif ev.kind == "clear":
            overlay.clear()
        elif ev.kind == "error":
            print("Error:", ev.message, file=sys.stderr)

    bridge.event.connect(on_event)

    # Precarga en segundo plano: el modelo de traducción (470 MB) y el OCR, para que
    # el primer diálogo de la partida no espere 1–2 s.
    screen_state = {"session": None, "ocr": None, "selector": None}
    ocr_lock = threading.Lock()

    def screen_engine():
        with ocr_lock:
            if screen_state["ocr"] is None:
                spec = cfg["ocr"]["screen_engine"]
                if cfg["ocr"].get("gpu", True) and P.NAME == "windows":
                    spec += ",EngineConfig.onnxruntime.use_dml=1"   # DirectML si hay; si no, procesador
                try:
                    screen_state["ocr"] = engines.create(spec)
                except Exception as e:  # noqa: BLE001
                    print("Aviso: OCR acelerado no disponible, uso el procesador:", e)
                    screen_state["ocr"] = engines.create(cfg["ocr"]["screen_engine"])
            return screen_state["ocr"]

    def warmup():
        import numpy as np
        from PIL import Image
        t0 = time.perf_counter()
        chain.warmup()
        dummy = Image.fromarray(np.zeros((64, 256, 3), np.uint8))
        for eng in (ocr, screen_engine()):
            try:
                eng.recognize_boxes(dummy) if hasattr(eng, "recognize_boxes") else eng.recognize(dummy)
            except Exception:  # noqa: BLE001
                pass
        print(f"Precarga lista en {time.perf_counter() - t0:.1f} s")

    threading.Thread(target=warmup, daemon=True).start()
    threading.Thread(target=watcher.run, daemon=True).start()

    # Si el juego se mueve de monitor o cambia de resolución, las zonas lo siguen.
    def follow_game():
        g = game_geometry()
        if g != current_geom["g"]:
            current_geom["g"] = g
            m, e = regions_for(g)
            watcher.set_regions(m, e)
            overlay.set_region(m)
            print("Ventana del juego:", g)

    geom_timer = QTimer()
    geom_timer.timeout.connect(follow_game)
    geom_timer.start(2000)

    # ---------------------------------------------------------- bandeja
    hk = cfg.get("hotkeys", {}) if P.HAS_HOTKEYS else {}

    def label(text, key):
        return f"{text} ({hk[key]})" if hk.get(key) else text

    menu = QMenu()
    act_screen = QAction(label("Traducir pantalla", "pantalla"), menu)
    act_zone = QAction(label("Traducir zona…", "zona"), menu)
    act_toggle = QAction(label("Ocultar diálogos", "toggle"), menu)
    act_pause = QAction("Pausar", menu)
    act_region = QAction("Fijar la caja de diálogo a mano…", menu)
    act_folder = QAction("Abrir carpeta del programa", menu)
    act_quit = QAction("Salir", menu)
    for a in (act_screen, act_zone, act_toggle, act_pause, act_region, act_folder, act_quit):
        menu.addAction(a)
    tray.setContextMenu(menu)
    tray.setToolTip("Lost Ark Helper — traductor")

    def do_toggle():
        visible = overlay.toggle()
        act_toggle.setText(label("Ocultar diálogos" if visible else "Mostrar diálogos", "toggle"))

    def do_pause():
        watcher.paused = not watcher.paused
        act_pause.setText("Reanudar" if watcher.paused else "Pausar")
        if watcher.paused:
            overlay.clear()

    def do_open_folder():
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(C.ROOT)))

    selector_ref = {}

    def do_region():
        """Fijar la caja de diálogo a mano (si la automática no cuadra con tu interfaz)."""
        g = QRect(*game_geometry())
        was = watcher.paused
        watcher.paused = True
        overlay.hide()
        try:
            img = game.grab() if game else None
        except Cap.GameHidden:
            img = None
        if img is None:
            img = base.grab((g.x(), g.y(), g.width(), g.height()))
        sel = RegionSelector(img, g)

        def chosen(r):
            cfg["region"] = list(r)
            if replay is None:
                C.save(cfg)
            overlay.set_region(r)
            watcher.set_region(r)
            watcher.paused = was
            print("Caja de diálogo fijada:", r)

        sel.selected.connect(chosen)
        sel.cancelled.connect(lambda: setattr(watcher, "paused", was))
        selector_ref["w"] = sel
        sel.show()

    # ------------------------------------------------- modo pantalla
    screen_ov = ScreenOverlay()

    def stop_screen():
        sess = screen_state["session"]
        if sess:
            sess.stop()
        screen_state["session"] = None
        screen_ov.hide()

    def grab_hidden(g):
        """Captura con nuestras ventanas ocultas (solo si el sistema no puede excluirlas)."""
        done = threading.Event()
        out = {}

        def hide_and_grab():
            vis = [w for w in (screen_ov, overlay) if w.isVisible()]
            for w in vis:
                w.hide()
            app.processEvents()

            def take():
                try:
                    out["img"] = base.grab(g)
                finally:
                    for w in vis:
                        w.show()
                    done.set()
            QTimer.singleShot(80, take)
        bridge.call.emit(hide_and_grab)
        done.wait(3)
        return out.get("img")

    def start_session(g, area=None, first=None):
        """Traduce el área del juego (o solo `area`, relativa a ella) y sigue
        traduciendo lo que cambie. La caja de diálogo queda fuera: de ella se
        encarga el modo diálogo."""
        target = cfg["translate"]["target"]

        def translate(frame, a, progress=None):
            from PIL import Image
            return translate_screen(Image.fromarray(frame), screen_engine(), watcher.lookup,
                                    chain, cache, target, area=a, progress=progress)

        live = {"first": first, "fixed": False}

        def grab():
            if live["first"] is not None:
                f, live["first"] = live["first"], None
                return f
            if not P.capture_exclusion_supported():
                # La captura vería nuestras traducciones: una sola traducción fija,
                # con el overlay oculto mientras se captura.
                if live["fixed"]:
                    return None
                live["fixed"] = True
                print("Modo pantalla sin seguimiento en vivo (el sistema no permite excluir el overlay de las capturas)")
                sess.stop()
                return grab_hidden(g)
            img = game.grab() if game else None
            if img is None:   # juego no localizado: una traducción fija de la pantalla
                if live["fixed"]:
                    return None
                live["fixed"] = True
                print("Modo pantalla sin seguimiento en vivo (no se encontró la ventana del juego)")
                sess.stop()
                return base.grab(g)
            return img

        x, y, w, h = watcher.region
        exclude = [(x - g[0], y - g[1], w, h)]
        sess = ScreenSession(grab, translate, lambda blocks: bridge.screen_done.emit(g, blocks),
                             area=area, exclude=exclude, hidden_exc=Cap.GameHidden)
        screen_state["session"] = sess
        threading.Thread(target=sess.run, daemon=True).start()

    def do_screen():
        if screen_state["session"]:
            stop_screen()
            return
        start_session(game_geometry())

    def do_zone():
        sel = screen_state.get("selector")
        if sel:
            sel.cancel()
            return
        if screen_state["session"]:
            stop_screen()
        g = game_geometry()
        try:
            img = game.grab() if game else None
        except Cap.GameHidden:
            return
        if img is None:
            overlay.hide()
            img = base.grab(g)
        sel = RegionSelector(img, QRect(*g), accept_on_release=True,
                             hint="Arrastra sobre el texto que quieres traducir\nEsc o clic derecho: cancelar")
        screen_state["selector"] = sel

        def chosen(r):
            screen_state["selector"] = None
            x, y, w, h = r
            start_session(g, area=(x - g[0], y - g[1], w, h), first=img)

        def cancelled():
            screen_state["selector"] = None

        sel.selected.connect(chosen)
        sel.cancelled.connect(cancelled)
        sel.show()

    def on_screen_done(g, blocks):
        if screen_state["session"] is None:
            return
        if blocks is None:
            stop_screen()
            return
        screen_ov.show_blocks(QRect(*g), blocks)

    bridge.screen_done.connect(on_screen_done)

    hotkeys = None

    def do_quit():
        if screen_state["session"]:
            screen_state["session"].stop()
        watcher.stop()
        if hotkeys:
            hotkeys.stop()
        app.quit()

    act_screen.triggered.connect(do_screen)
    act_zone.triggered.connect(do_zone)
    act_toggle.triggered.connect(do_toggle)
    act_pause.triggered.connect(do_pause)
    act_region.triggered.connect(do_region)
    act_folder.triggered.connect(do_open_folder)
    act_quit.triggered.connect(do_quit)

    commands = {"pantalla": do_screen, "zona": do_zone, "toggle": do_toggle, "pause": do_pause,
                "region": do_region, "quit": do_quit, "ping": lambda: None}

    def run_command(name: str):
        if name in commands:
            if name != "ping":
                print(time.strftime("%H:%M:%S"), "[orden]", name)
            commands[name]()

    # ------------------------------------------------- atajos globales (Windows)
    bridge.hotkey.connect(run_command)
    if P.HAS_HOTKEYS and replay is None:
        hotkeys = P.Hotkeys({k: v for k, v in hk.items() if k in commands}, bridge.hotkey.emit).start()
        for f in hotkeys.failed:
            print("Aviso: atajo no disponible:", f)

    # ---------------------------------------- control externo (atajos de KDE, línea de órdenes)
    server = QLocalServer()
    name = P.server_name()
    QLocalServer.removeServer(name)
    if not server.listen(name):
        print("Aviso: no se pudo abrir el canal de órdenes:", server.errorString())

    def on_conn():
        sock = server.nextPendingConnection()
        sock.readyRead.connect(lambda: [run_command(c) for c in bytes(sock.readAll()).decode(errors="ignore").split()])

    server.newConnection.connect(on_conn)

    if replay is not None:  # pruebas: termina solo cuando se acaban las imágenes
        end_timer = QTimer()
        end_timer.timeout.connect(lambda: replay.finished and QTimer.singleShot(1500, do_quit))
        end_timer.start(500)

    if hk:
        msg = (f"Diálogos: automáticos · Pantalla: {hk.get('pantalla')} · Zona: {hk.get('zona')} · "
               f"Ocultar: {hk.get('toggle')}")
    else:
        msg = "Diálogos: automáticos · Pantalla, zona y ocultar: icono de la bandeja o atajos de KDE"
    if game and replay is None and not game.find():
        msg += "\nEsperando a que abras Lost Ark (ventana sin bordes)."
    tray.showMessage("Lost Ark Helper en marcha", msg, QSystemTrayIcon.Information, 6000)
    print(msg)

    code = app.exec()
    watcher.stop()
    cache.close()
    capture.close()
    return code
