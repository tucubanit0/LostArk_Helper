"""Aplicación (Linux y Windows): overlay + icono en la bandeja + atajos.

    Diálogos de NPC y subtítulos: automáticos.
    pantalla  traducir todo lo visible y seguir lo que cambie (otra vez: ocultar)
    zona      arrastrar un rectángulo y traducir solo eso
    toggle    ocultar / mostrar la traducción de diálogos

Windows: atajos globales propios (config.json → hotkeys, Ctrl+Alt+Z/X/C) y la
opción «Mostrar traducciones en capturas» en el menú de la bandeja.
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
    locale.setlocale(locale.LC_NUMERIC, "C")
    try:   # botones de los diálogos estándar de Qt en español
        from PySide6.QtCore import QLibraryInfo, QTranslator
        _tr = QTranslator(app)
        if _tr.load("qtbase_es", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
            app.installTranslator(_tr)
    except Exception:  # noqa: BLE001
        pass  # Qt aplica es_ES; algunas libs esperan punto decimal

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

    # Hilos del OCR y del traductor: 0 = automático (la mitad de los núcleos, entre 2
    # y 6), para dejar procesador al juego. Lo resuelto no va a config.json: se pasa
    # en una copia de la configuración.
    ocr_threads = C.resolve_threads(cfg["ocr"].get("threads"))
    tr_threads = C.resolve_threads(cfg["translate"].get("threads"))
    print(f"Hilos: OCR {ocr_threads}, traductor {tr_threads} (de {os.cpu_count()} núcleos lógicos)")

    def ocr_spec(spec: str) -> str:
        return engines.limit_threads(spec, ocr_threads)

    glossary = Glossary.load()
    chain = build_chain({**cfg, "translate": {**cfg["translate"], "threads": tr_threads}}, glossary)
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
    ocr = engines.create(ocr_spec(cfg["ocr"]["engine"]))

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

    # «Mostrar traducciones en capturas» (solo Windows: en Linux la captura de KWin es
    # de la ventana del juego y nunca incluye las nuestras). Va antes de crear ventanas.
    has_capture_option = hasattr(P, "set_visible_in_captures")

    def in_captures_option() -> bool:
        return has_capture_option and bool(cfg["overlay"].get("visible_in_captures"))

    if has_capture_option:
        P.set_visible_in_captures(in_captures_option())

    def captures_see_us() -> bool:
        """¿Nuestra propia captura vería las traducciones? Sí si el sistema no sabe
        excluirlas (Windows antiguo) o si el usuario quiere verlas en sus capturas.
        Entonces el modo pantalla no sigue en vivo, se ocultan al capturar y ninguna
        traducción tapa otra zona que se lea."""
        return not P.capture_exclusion_supported() or in_captures_option()

    class Bridge(QObject):
        event = Signal(object)
        screen_done = Signal(object, object)   # (geometría del juego, bloques o None)
        hotkey = Signal(str)
        call = Signal(object)                  # ejecutar una función en el hilo de Qt

    bridge = Bridge()
    bridge.call.connect(lambda f: f())
    closing = {"on": False}

    def safe(signal):
        """Emitir desde otro hilo solo mientras la aplicación sigue viva."""
        def emit(*args):
            if not closing["on"]:
                try:
                    signal.emit(*args)
                except RuntimeError:   # objeto Qt ya destruido
                    pass
        return emit
    overlay = Overlay(cfg)
    current_geom = {"g": game_geometry()}
    main_region, extra = regions_for(current_geom["g"])
    zones = {"main": main_region, "extra": extra}      # lo que vigila el modo diálogo
    overlay.set_region(main_region)
    watcher = Watcher(cfg, capture, ocr, chain, cache, safe(bridge.event), main_region, packs, extra_regions=extra)

    def watched_zones(main_only=False):
        """Zonas que lee el modo diálogo, si las capturas ven nuestras traducciones
        (si no, una traducción encima de ellas no molesta)."""
        if not captures_see_us():
            return []
        return [zones["main"]] if main_only else [zones["main"], *zones["extra"]]

    def on_event(ev: Event):
        t = ev.timings
        if ev.kind in ("pending", "show"):
            # La traducción de la caja de diálogo no puede tapar la franja de
            # cinemática si la captura la ve: la leería como subtítulo.
            overlay.avoid = watched_zones()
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

    # Precarga en segundo plano: el modelo de traducción (240 MB) y el OCR, para que
    # el primer diálogo de la partida no espere 1–2 s.
    screen_state = {"session": None, "ocr": None, "selector": None}
    ocr_lock = threading.Lock()

    def screen_engine():
        with ocr_lock:
            if screen_state["ocr"] is None:
                spec = ocr_spec(cfg["ocr"]["screen_engine"])
                if cfg["ocr"].get("gpu", True) and P.NAME == "windows":
                    # DirectML si hay; si no, procesador
                    spec = engines.with_defaults(spec, {"EngineConfig.onnxruntime.use_dml": 1})
                try:
                    screen_state["ocr"] = engines.create(spec)
                except Exception as e:  # noqa: BLE001
                    print("Aviso: OCR acelerado no disponible, uso el procesador:", e)
                    screen_state["ocr"] = engines.create(ocr_spec(cfg["ocr"]["screen_engine"]))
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

    threads: list[threading.Thread] = []

    def start_thread(target):
        t = threading.Thread(target=target, daemon=True)
        t.start()
        threads.append(t)
        return t

    start_thread(warmup)
    start_thread(watcher.run)

    # Si el juego se mueve de monitor o cambia de resolución, las zonas lo siguen.
    def follow_game():
        g = game_geometry()
        if g != current_geom["g"]:
            current_geom["g"] = g
            m, e = regions_for(g)
            zones["main"], zones["extra"] = m, e
            watcher.set_regions(m, e)
            overlay.avoid = watched_zones()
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
    act_captures = None
    if has_capture_option:
        act_captures = QAction(label("Mostrar traducciones en capturas", "capturas"), menu)
        act_captures.setCheckable(True)
        act_captures.setChecked(in_captures_option())
        act_captures.setToolTip("Para capturas de pantalla, OBS o Discord. Mientras está activada, "
                                "«Traducir pantalla» traduce una vez, sin seguir los cambios.")
        menu.setToolTipsVisible(True)
    act_folder = QAction("Abrir carpeta del programa", menu)
    act_about = QAction("Acerca de…", menu)
    act_quit = QAction("Salir", menu)
    for a in (act_screen, act_zone, act_toggle, act_pause, act_region, act_captures, act_folder, act_about,
              act_quit):
        if a is not None:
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
    screen_ov = ScreenOverlay()

    def with_clean_capture(fn, keep_hidden=()):
        """fn() captura la pantalla para un selector. Si la captura vería nuestras
        traducciones, se ocultan antes un momento (en el hilo de Qt, sin bloquearlo)
        y vuelven después, salvo las de keep_hidden."""
        shown = [w for w in (screen_ov, overlay) if w.isVisible()]
        for w in keep_hidden:
            w.hide()
        if not shown or not captures_see_us():
            fn()
            return
        for w in shown:
            w.hide()

        def go():
            try:
                fn()
            finally:
                for w in shown:
                    if w not in keep_hidden:
                        w.show()
        QTimer.singleShot(80, go)     # que Windows recomponga la pantalla sin ellas

    def do_region():
        """Fijar la caja de diálogo a mano (si la automática no cuadra con tu interfaz)."""
        g = QRect(*game_geometry())
        was = watcher.paused
        watcher.paused = True

        def pick():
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
                zones["main"] = tuple(r)
                overlay.avoid = watched_zones()
                overlay.set_region(r)
                watcher.set_region(r)
                watcher.paused = was
                print("Caja de diálogo fijada:", r)

            sel.selected.connect(chosen)
            sel.cancelled.connect(lambda: setattr(watcher, "paused", was))
            selector_ref["w"] = sel
            sel.show()

        with_clean_capture(pick, keep_hidden=(overlay,))

    # ------------------------------------------------- modo pantalla

    def stop_screen():
        sess = screen_state["session"]
        if sess:
            sess.stop()
        screen_state["session"] = None
        screen_ov.hide()

    def grab_hidden(g):
        """Captura con nuestras ventanas ocultas, para cuando la captura las vería
        (captures_see_us). Se llama desde otro hilo: ocultarlas va en el de Qt. Si el
        juego no se ve, GameHidden (el modo pantalla espera y lo reintenta)."""
        done = threading.Event()
        out = {}

        def hide_and_grab():
            vis = [w for w in (screen_ov, overlay) if w.isVisible()]
            for w in vis:
                w.hide()
            app.processEvents()

            def take():
                try:
                    img = game.grab() if game else None
                    out["img"] = img if img is not None else base.grab(g)
                except Exception as e:  # noqa: BLE001 - se relanza en el hilo que capturaba
                    out["exc"] = e
                finally:
                    for w in vis:
                        w.show()
                    done.set()
            QTimer.singleShot(80 if vis else 0, take)
        bridge.call.emit(hide_and_grab)
        done.wait(3)
        if "exc" in out:
            raise out["exc"]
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

        live = {"first": first, "fixed": False, "said": False}

        def grab():
            if live["first"] is not None:
                f, live["first"] = live["first"], None
                if captures_see_us():
                    sess.stop()          # sin seguimiento en vivo: solo esta imagen
                return f
            if captures_see_us():
                # La captura vería nuestras traducciones: una sola traducción fija,
                # con el overlay oculto mientras se captura.
                if live["fixed"]:
                    return None
                if not live["said"]:
                    live["said"] = True
                    why = ("opción «Mostrar traducciones en capturas»" if in_captures_option()
                           else "el sistema no permite excluir el overlay de las capturas")
                    print(f"Modo pantalla sin seguimiento en vivo ({why})")
                img = grab_hidden(g)     # GameHidden si el juego no se ve: se reintenta
                live["fixed"] = True
                sess.stop()
                return img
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
        sess = ScreenSession(grab, translate, lambda blocks: safe(bridge.screen_done)(g, blocks),
                             area=area, exclude=exclude, hidden_exc=Cap.GameHidden)
        screen_state["session"] = sess
        start_thread(sess.run)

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

        def pick():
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

        with_clean_capture(pick)

    def on_screen_done(g, blocks):
        if screen_state["session"] is None:
            return
        if blocks is None:
            stop_screen()
            return
        screen_ov.avoid = watched_zones(main_only=True)   # no pintar sobre la caja de diálogo
        screen_ov.show_blocks(QRect(*g), blocks)

    bridge.screen_done.connect(on_screen_done)

    def do_captures(checked=None):
        """«Mostrar traducciones en capturas» (menú, o la orden/atajo "capturas")."""
        on = (not in_captures_option()) if checked is None else bool(checked)
        if screen_state["session"]:
            stop_screen()        # en vivo se leería a sí mismo; al pedirla otra vez elige el modo
        cfg["overlay"]["visible_in_captures"] = on
        P.set_visible_in_captures(on)
        if act_captures.isChecked() != on:
            act_captures.setChecked(on)
        if replay is None:
            C.save(cfg)
        overlay.set_avoid(watched_zones())
        print("Traducciones en capturas:", "visibles (el modo pantalla traduce una vez, sin seguir los cambios)"
              if on else "ocultas")

    hotkeys = None

    def do_quit():
        if screen_state["session"]:
            screen_state["session"].stop()
        watcher.stop()
        if hotkeys:
            hotkeys.stop()
        app.quit()

    def do_about():
        from .about import show_about
        show_about()

    act_about.triggered.connect(do_about)
    act_screen.triggered.connect(do_screen)
    act_zone.triggered.connect(do_zone)
    act_toggle.triggered.connect(do_toggle)
    act_pause.triggered.connect(do_pause)
    act_region.triggered.connect(do_region)
    act_folder.triggered.connect(do_open_folder)
    act_quit.triggered.connect(do_quit)

    commands = {"pantalla": do_screen, "zona": do_zone, "toggle": do_toggle, "pause": do_pause,
                "region": do_region, "quit": do_quit, "ping": lambda: None}
    if act_captures is not None:
        act_captures.triggered.connect(do_captures)
        commands["capturas"] = do_captures

    def run_command(name: str):
        if name in commands:
            if name != "ping":
                print(time.strftime("%H:%M:%S"), "[orden]", name)
            commands[name]()

    # ------------------------------------------------- atajos globales (Windows)
    bridge.hotkey.connect(run_command)
    if P.HAS_HOTKEYS and replay is None:
        hotkeys = P.Hotkeys({k: v for k, v in hk.items() if k in commands}, safe(bridge.hotkey)).start()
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
    # Cierre limpio: parar y esperar a los hilos antes de que Qt destruya los objetos
    # (si no, un hilo a mitad de un OCR emitía sobre una señal ya borrada o el
    # proceso abortaba con "terminate called without an active exception").
    if screen_state["session"]:
        screen_state["session"].stop()
    watcher.stop()
    closing["on"] = True
    deadline = time.monotonic() + 6
    for t in threads:
        t.join(max(0.1, deadline - time.monotonic()))
    alive = [t for t in threads if t.is_alive()]
    if alive:
        print(f"Aviso: {len(alive)} hilo(s) no terminaron a tiempo al cerrar")
    cache.close()
    capture.close()
    return code
