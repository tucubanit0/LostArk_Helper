"""Pruebas del núcleo: modo diálogo (pipeline), caché, modo pantalla, glosario y
traductores. Las que necesitan el modelo local o las capturas reales se saltan
si no están."""

from __future__ import annotations

import sys
import threading
import time
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lostark_helper import config  # noqa: E402

PRUEBA = Path(__file__).resolve().parent / "fixtures" / "una_tasks.png"   # ventana de misiones con el HUD
FONT_CANDIDATES = [Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
                   Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                   Path("C:/Windows/Fonts/arial.ttf")]


def _font(size: int):
    from PIL import ImageFont

    for p in FONT_CANDIDATES:
        if p.exists():
            return ImageFont.truetype(str(p), size)
    pytest.skip("no hay ninguna fuente TrueType para dibujar el subtítulo")


# --------------------------------------------------------------------------- #
# 1. Modo diálogo: la franja de cinemática no debe dejar la traducción colgada
# --------------------------------------------------------------------------- #

class _FakeTranslator:
    """Traductor falso: no depende del modelo ni de internet."""
    name = "falso"

    def available(self):
        return True

    def warmup(self):
        pass

    def translate(self, text, context):
        return "ES:" + text

    def translate_many(self, texts):
        return ["ES:" + t for t in texts]


@pytest.fixture(scope="module")
def ocr_fast():
    from PIL import Image

    from lostark_helper import engines

    eng = engines.create(config.OCR_FAST)
    eng.recognize(Image.new("RGB", (256, 64)))   # precarga: la primera lectura tarda ~1 s
    return eng


def _subtitle_frame(path: Path):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (1920, 1080), "black")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 1919, 870), fill=(70, 95, 130))        # la escena; abajo, banda negra
    d.text((700, 745), "The only ending... will be yours.", fill="white", font=_font(30))
    img.save(path)


@pytest.mark.skipif(not PRUEBA.exists(), reason="falta la captura prueba.png")
def test_cinematica_y_vuelta_al_juego_borra_la_traduccion(tmp_path, ocr_fast):
    from lostark_helper.cache import TranslationCache
    from lostark_helper.capture import ReplayCapture
    from lostark_helper.pipeline import Watcher
    from lostark_helper.translators import TranslatorChain

    sub = tmp_path / "subtitulo.png"
    _subtitle_frame(sub)
    events = []
    got_clear = threading.Event()

    def emit(ev):
        events.append((time.monotonic(), ev))
        if ev.kind == "clear":
            got_clear.set()

    cache = TranslationCache(tmp_path / "cache.sqlite")
    # 3 s de cinemática y luego 6 s de juego con la barra de habilidades.
    replay = ReplayCapture([sub, PRUEBA, PRUEBA], seconds=3.0)
    w = Watcher(deepcopy(config.DEFAULTS), replay, ocr_fast, TranslatorChain([_FakeTranslator()]), cache, emit,
                tuple(config.PRESETS["dialogo"]), extra_regions=[tuple(config.PRESETS["cine_banda"])])
    th = threading.Thread(target=w.run, daemon=True)
    th.start()
    got_clear.wait(9.5)
    w.stop()
    th.join(3)
    cache.close()

    kinds = [ev.kind for _, ev in events]
    errors = [ev.message for _, ev in events if ev.kind == "error"]
    assert not errors, errors
    shows = [ev for _, ev in events if ev.kind == "show"]
    assert shows and "will be yours" in shows[0].original, kinds
    assert shows[0].translation.startswith("ES:")
    assert tuple(shows[0].region) == tuple(config.PRESETS["cine_banda"])
    assert "clear" in kinds[kinds.index("show"):], kinds


# --- Watcher con capturas y OCR falsos (rápido y determinista) ---------------- #

class _FakeOCR:
    """Lee "texto" donde la imagen es clara."""

    def __init__(self):
        self.calls = 0

    def recognize(self, img):
        import numpy as np

        self.calls += 1
        return "Hello there, traveler." if np.asarray(img).mean() > 100 else ""


class _FakeCapture:
    name = "falsa"

    def __init__(self):
        import numpy as np

        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.hidden = False
        self.broken = False
        self.grabs = 0

    def grab(self, region):
        from lostark_helper.capture import GameHidden

        self.grabs += 1
        if self.hidden:
            raise GameHidden("el juego no se ve")
        if self.broken:
            raise RuntimeError("se rompió")
        x, y, w, h = region
        return self.frame[y:y + h, x:x + w].copy()

    def close(self):
        pass


def _fast_cfg():
    cfg = deepcopy(config.DEFAULTS)
    cfg["watch"].update(poll_ms=20, stable_ms=40, max_wait_ms=100, clear_after_ms=200)
    return cfg


class _Events:
    def __init__(self):
        self.items = []
        self._cv = threading.Condition()

    def __call__(self, ev):
        with self._cv:
            self.items.append(ev)
            self._cv.notify_all()

    def kinds(self):
        return [e.kind for e in self.items]

    def wait(self, kind, n=1, timeout=3.0):
        """Espera a que haya `n` eventos de este tipo."""
        with self._cv:
            return self._cv.wait_for(lambda: self.kinds().count(kind) >= n, timeout)


def _watcher(tmp_path, cap, events, ocr=None):
    from lostark_helper.cache import TranslationCache
    from lostark_helper.pipeline import Watcher
    from lostark_helper.translators import TranslatorChain

    cache = TranslationCache(tmp_path / "cache.sqlite")
    w = Watcher(_fast_cfg(), cap, ocr or _FakeOCR(), TranslatorChain([_FakeTranslator()]), cache, events,
                tuple(config.PRESETS["dialogo"]))
    th = threading.Thread(target=w.run, daemon=True)
    th.start()
    return w, th, cache


def test_tras_ocultar_o_pausar_se_vuelve_a_leer_el_mismo_dialogo(tmp_path):
    cap, ev = _FakeCapture(), _Events()
    w, th, cache = _watcher(tmp_path, cap, ev)
    try:
        x, y, ww, hh = config.PRESETS["dialogo"]
        cap.frame[y:y + hh, x:x + ww] = 255                 # aparece un diálogo
        assert ev.wait("show", 1)
        cap.hidden = True                                   # Alt+Tab: se borra
        assert ev.wait("clear", 1)
        cap.hidden = False                                  # vuelve con el MISMO diálogo
        assert ev.wait("show", 2), ev.kinds()
        w.paused = True                                     # pausa (la app borra la traducción)
        time.sleep(0.15)
        w.paused = False
        assert ev.wait("show", 3), ev.kinds()
        cap.frame[:] = 0                                    # se cierra el diálogo
        assert ev.wait("clear", 2), ev.kinds()
    finally:
        w.stop()
        th.join(2)
        cache.close()


def test_set_regions_no_deja_la_traduccion_colgada(tmp_path):
    cap, ev = _FakeCapture(), _Events()
    w, th, cache = _watcher(tmp_path, cap, ev)
    try:
        x, y, ww, hh = config.PRESETS["dialogo"]
        cap.frame[y:y + hh, x:x + ww] = 255
        assert ev.wait("show", 1)
        # La ventana del juego "se mueve": la caja nueva cae donde no hay texto.
        w.set_regions((0, 0, ww, hh), [(0, 200, ww, hh)])
        assert ev.wait("clear", 1), ev.kinds()
    finally:
        w.stop()
        th.join(2)
        cache.close()


def test_errores_repetidos_no_inundan_el_registro(tmp_path, capsys):
    cap, ev = _FakeCapture(), _Events()
    cap.broken = True
    from lostark_helper.cache import TranslationCache
    from lostark_helper.pipeline import Watcher
    from lostark_helper.translators import TranslatorChain

    cache = TranslationCache(tmp_path / "cache.sqlite")
    w = Watcher(_fast_cfg(), cap, _FakeOCR(), TranslatorChain([_FakeTranslator()]), cache, ev,
                tuple(config.PRESETS["dialogo"]))
    w.ERROR_PAUSE = 0.1
    w.ERROR_EVERY = 0.5
    th = threading.Thread(target=w.run, daemon=True)
    th.start()
    time.sleep(0.8)
    w.stop()
    th.join(2)
    cache.close()
    errors = [e.message for e in ev.items if e.kind == "error"]
    assert errors[0] == "RuntimeError: se rompió"
    assert 1 <= len(errors) <= 3, errors                    # sin límite, uno por vuelta
    assert all("repetido" in m for m in errors[1:]), errors
    assert cap.grabs > len(errors)
    assert cap.grabs <= 0.8 / 0.1 + 2                      # espera tras cada error (sin ella, ~40)
    assert capsys.readouterr().err.count("Traceback") == 1  # la traza, solo la primera vez


# --------------------------------------------------------------------------- #
# 2. Caché: un acierto no escribe en el disco
# --------------------------------------------------------------------------- #

def test_cache_aciertos_sin_escrituras_y_volcado_al_cerrar(tmp_path):
    import sqlite3

    from lostark_helper.cache import TranslationCache

    db = tmp_path / "cache.sqlite"
    c = TranslationCache(db)
    assert c._db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    c.put("Accept", "ES", "Aceptar", "local")
    c.put("Abandon", "ES", "Abandonar", "local")
    before = c._db.total_changes
    for _ in range(60):
        assert c.get("Accept", "ES") == ("Aceptar", "local", False)
    assert c.get("Desconocido", "ES") is None
    assert c._db.total_changes == before                    # ni UPDATE ni commit por acierto
    assert not c._db.in_transaction
    c.get("Abandon", "ES")
    c.put("Locate", "ES", "Localizar", "local")              # la siguiente escritura vuelca los contadores
    hits = dict(c._db.execute("SELECT source_text, hits FROM translations").fetchall())
    assert hits == {"Accept": 60, "Abandon": 1, "Locate": 0}
    c.get("Locate", "ES")
    c.close()
    c.close()                                               # dos veces: no falla
    con = sqlite3.connect(db)
    assert dict(con.execute("SELECT source_text, hits FROM translations").fetchall())["Locate"] == 1
    con.close()


def test_cache_varios_hilos(tmp_path):
    from lostark_helper.cache import TranslationCache

    c = TranslationCache(tmp_path / "cache.sqlite")
    for i in range(20):
        c.put(f"text {i}", "ES", f"texto {i}", "local")
    errors = []

    def worker(k):
        try:
            for j in range(200):
                i = (j + k) % 20
                assert c.get(f"text {i}", "ES")[0] == f"texto {i}"
                if j % 50 == 0:
                    c.put(f"new {k} {j}", "ES", "nuevo", "local")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ths = [threading.Thread(target=worker, args=(k,)) for k in range(4)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    c.close()
    assert not errors
    c2 = TranslationCache(tmp_path / "cache.sqlite")
    total = c2._db.execute("SELECT sum(hits) FROM translations").fetchone()[0]
    c2.close()
    assert total == 800


# --------------------------------------------------------------------------- #
# 3. Modo pantalla: registro sin ruido; bloques por identidad
# --------------------------------------------------------------------------- #

class _BoxOCR:
    def __init__(self, boxes, delay=0.0):
        self.boxes, self.delay = boxes, delay

    def recognize_boxes(self, img):
        time.sleep(self.delay)
        from lostark_helper.engines import TextBox
        return [TextBox(*b) for b in self.boxes]


def _screen(ocr, area):
    from PIL import Image

    from lostark_helper.screen import translate_screen
    from lostark_helper.translators import TranslatorChain

    class _Cache:
        def put(self, *a):
            pass

    logs = []
    out = translate_screen(Image.new("RGB", (800, 600)), ocr, lambda t: None,
                           TranslatorChain([_FakeTranslator()]), _Cache(), "ES", log=logs.append, area=area)
    return out, logs


def test_relecturas_parciales_vacias_no_se_registran():
    out, logs = _screen(_BoxOCR([]), (100, 100, 200, 100))
    assert out == [] and logs == []
    out, logs = _screen(_BoxOCR([("Accept the quest", 50, 50, 120, 20)]), (100, 100, 300, 200))
    assert len(out) == 1 and len(logs) == 1 and "parcial" in logs[0]
    out, logs = _screen(_BoxOCR([]), None)                  # la lectura completa sí se registra
    assert len(logs) == 1
    out, logs = _screen(_BoxOCR([], delay=1.05), (100, 100, 200, 100))   # vacía pero lenta: sí
    assert len(logs) == 1


def test_sesion_pantalla_fallos_de_captura_sin_inundar(monkeypatch):
    import numpy as np

    from lostark_helper import screen

    logs = []
    monkeypatch.setattr(screen, "log", logs.append)
    frames = iter([np.zeros((64, 64, 3), np.uint8)])

    def grab():
        f = next(frames, None)
        if f is None:
            raise RuntimeError("captura rota")
        return f

    sess = screen.ScreenSession(grab, lambda frame, area, progress=None: [], lambda blocks: None, poll=0.01)
    th = threading.Thread(target=sess.run, daemon=True)
    th.start()
    time.sleep(1.3)                                         # ~3 fallos seguidos
    sess.stop()
    th.join(2)
    assert logs == ["[pantalla] fallo de captura: captura rota"]


def test_bloques_por_identidad():
    from lostark_helper.screen import Block

    a, b = Block(1, 2, 3, 4, "Accept", 20), Block(1, 2, 3, 4, "Accept", 20)
    assert a != b and len({a, b}) == 2 and a in {a}


# --------------------------------------------------------------------------- #
# 4. Glosario: términos de una palabra dentro de nombres propios
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def glossary():
    from lostark_helper.glossary import Glossary

    return Glossary.load()


@pytest.mark.parametrize("text", ["Mount Zagoras", "Head to Mount Zagoras to find the relic.", "Gold Coast",
                                  "Guild Hall", "Talk to Guild Master Kyle."])
def test_glosario_no_toca_nombres_propios(glossary, text):
    prot, found = glossary.protect(text)
    assert prot == text and found == []


@pytest.mark.parametrize("text, prot, orig", [
    ("You can ride your Mount here.", "You can ride your ZZA here.", ["Mount"]),
    ("Earn Gold", "Earn ZZA", ["Gold"]),                      # primera palabra de la frase: no es un nombre
    ("Use Gold to buy items.", "Use ZZA to buy items.", ["Gold"]),
    ("Gold is consumed.", "ZZA is consumed.", ["Gold"]),
    ("The Raid. Gold is shared.", "The ZZA. ZZB is shared.", ["Raid", "Gold"]),
    ("Archdemon Kazeros", "ZZA ZZB", ["Archdemon", "Kazeros"]),   # vecinos que son términos
    ("Lord Kazeros awaits.", "Lord ZZA awaits.", ["Kazeros"]),    # los nombres se protegen siempre
    ("Roster Lv. 318", "ZZA Lv. 318", ["Roster"]),              # abreviatura, no un nombre
    ("I'll take the Gold.", "I'll take the ZZA.", ["Gold"]),
    ("Roster Character Adventure Guide Community Services",       # hilera de botones juntada por el OCR
     "ZZA Character Adventure Guide Community Services", ["Roster"]),
    ("Una's Tasks", "ZZA", ["Una's Tasks"]),
    ("Bound Gold cannot be used to make certain purchases.",
     "ZZA cannot be used to make certain purchases.", ["Bound Gold"]),
    ("Character-bound Gold > Roster-bound Gold > Deposit Gold.", "ZZA > ZZB > ZZC.",
     ["Character-bound Gold", "Roster-bound Gold", "Deposit Gold"]),
    ("Gold Owned: 4,235/99,999,999,999", "ZZA: ZZB", ["Gold Owned", "4,235/99,999,999,999"]),
    ("Complete the Chaos Dungeon and the Guardian Raid to earn Fate Embers.",
     "Complete the ZZA and the ZZB to earn ZZC.", ["Chaos Dungeon", "Guardian Raid", "Fate Embers"]),
    ("South Vern", "ZZA", ["South Vern"]),
    ("Clear the Kazeros Raid with your Roster.", "Clear the ZZA with your ZZB.", ["Kazeros Raid", "Roster"]),
    ("There are two types of Gold: regular and Bound.", "There are two types of ZZA: regular and ZZB.",
     ["Gold", "Bound"]),
])
def test_glosario_protect(glossary, text, prot, orig):
    p, found = glossary.protect(text)
    assert p == prot
    assert [o for _, _, o in found] == orig


@pytest.mark.parametrize("text, model_out, expected", [
    ("There are two types of Gold: regular and Bound.", "Hay dos tipos de ZZA: regular y ZZB.",
     "Hay dos tipos de Oro: regular y vinculado."),
    ("Clear the Kazeros Raid with your Roster.", "Despeje el ZZA con su ZZB.",
     "Despeje el Asalto de Kazeros con su Elenco."),
    ("Complete the Chaos Dungeon and the Guardian Raid to earn Fate Embers.",
     "Completa el ZZA y la ZZB para ganar ZZC.",        # artículos mal: se corrigen por género
     "Completa la Mazmorra del Caos y el Asalto de guardianes para ganar Ascuas del destino."),
    ("Gold Owned: 4,235/99,999,999,999", "ZZA: ZZB", "Oro en posesión: 4,235/99,999,999,999"),
])
def test_glosario_restore(glossary, text, model_out, expected):
    _, found = glossary.protect(text)
    assert glossary.restore(model_out, found) == expected


MODEL_OK = (config.MODELS_DIR / "opus-mt-en-es" / "model.bin").exists()


@pytest.fixture(scope="module")
def chain_local(glossary):
    from lostark_helper.translators import build_chain

    cfg = deepcopy(config.DEFAULTS)
    cfg["translate"]["order"] = ["local"]
    chain = build_chain(cfg, glossary)
    if not chain.translators:
        pytest.skip("traductor local no disponible")
    return chain


@pytest.mark.skipif(not MODEL_OK, reason="falta el modelo local (LOSTARK_MODELS)")
@pytest.mark.parametrize("text, how, expected", [
    ("Una's Tasks", "==", "Encargos de Una"),
    ("Bound Gold cannot be used to make certain purchases.", "starts", "Oro vinculado no se puede utilizar"),
    ("Character-bound Gold > Roster-bound Gold > Deposit Gold.", "==",
     "Oro ligado al personaje > Oro ligado al elenco > Oro de depósito."),
    ("Gold Owned: 4,235/99,999,999,999", "==", "Oro en posesión: 4,235/99,999,999,999"),
    ("Complete the Chaos Dungeon and the Guardian Raid to earn Fate Embers.", "ends",
     "Mazmorra del Caos y el Asalto de guardianes para ganar Ascuas del destino."),
    ("South Vern", "==", "Berna del Sur"),
    ("Clear the Kazeros Raid with your Roster.", "ends", "Asalto de Kazeros con su Elenco."),
    ("There are two types of Gold: regular and Bound.", "ends", "regular y vinculado."),
    ("Mount Zagoras", "==", "Monte Zagoras"),               # antes: "Montura Zagoras"
])
def test_glosario_con_modelo_local(chain_local, text, how, expected):
    tr, engine = chain_local.translate(text, [])
    assert engine == "local"
    ok = {"==": tr == expected, "starts": tr.startswith(expected), "ends": tr.endswith(expected)}[how]
    assert ok, tr


@pytest.mark.skipif(not (MODEL_OK and PRUEBA.exists()), reason="falta el modelo local o prueba.png")
def test_modo_pantalla_prueba_png(chain_local, tmp_path):
    from PIL import Image

    from lostark_helper import engines
    from lostark_helper.cache import TranslationCache
    from lostark_helper.screen import translate_screen

    cache = TranslationCache(tmp_path / "cache.sqlite")
    blocks = translate_screen(Image.open(PRUEBA).convert("RGB"), engines.create(config.OCR_SCREEN),
                              lambda t: None, chain_local, cache, "ES", log=lambda m: None)
    cache.close()
    got = {b.text: b.translation for b in blocks}
    assert got.get("Una's Tasks") == "Encargos de Una", got
    assert got.get("Accept") == "Aceptar", got
    assert got.get("South Vern") == "Berna del Sur", got


# --------------------------------------------------------------------------- #
# 5. Claude: un lote = una petición
# --------------------------------------------------------------------------- #

class _FakeClaudeClient:
    """Imita anthropic.Anthropic: .messages.create(**params) -> respuesta."""

    def __init__(self, reply):
        from types import SimpleNamespace

        self.calls = []
        self.options = []
        self.messages = SimpleNamespace(create=self._create)
        self._reply = reply

    def with_options(self, **kw):
        self.options.append(kw)
        return self

    def _create(self, **params):
        from types import SimpleNamespace

        self.calls.append(params)
        text, stop = self._reply(params)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop)


def _batch_texts(params):
    import json

    content = params["messages"][0]["content"]
    return json.loads(content[content.index("\n["):])


def _good_reply(params):
    import json

    if "format" in params["output_config"]:
        return json.dumps({"translations": ["ES:" + t for t in _batch_texts(params)]}), "end_turn"
    return "ES:" + params["messages"][0]["content"].split("\n")[-1], "end_turn"


def _claude(glossary, reply):
    from lostark_helper.translators import ClaudeTranslator

    client = _FakeClaudeClient(reply)
    return ClaudeTranslator(glossary, "ES", "claude-haiku-5-5", "low", client=client), client


TEXTS = ["Una's Tasks", "Accept", "Bound Gold cannot be used to make certain purchases.",
         "Clear the Kazeros Raid with your Roster.", "Line one\nline two"]


def test_claude_lote_en_una_peticion(glossary):
    tr, client = _claude(glossary, _good_reply)
    out = tr.translate_many(TEXTS)
    assert out == ["ES:" + t for t in TEXTS]
    assert len(client.calls) == 1
    p = client.calls[0]
    assert p["thinking"] == {"type": "disabled"} and p["output_config"]["effort"] == "low"
    assert p["output_config"]["format"]["type"] == "json_schema"
    prompt = p["messages"][0]["content"]
    for term in ("Una's Tasks -> Encargos de Una", "Bound Gold -> Oro vinculado", "Kazeros Raid -> Asalto de Kazeros",
                 "Roster -> Elenco"):
        assert term in prompt                               # glosario de todos los textos
    assert _batch_texts(p) == TEXTS
    assert client.options and client.options[0]["timeout"] > 20


@pytest.mark.parametrize("bad", [
    ('{"translations": ["solo una"]}', "end_turn"),         # no cuadra el número
    ("Lo siento, no puedo.", "end_turn"),                   # no es JSON
    ('{"translations": ["ES:a", "ES:b"', "max_tokens"),     # cortada
])
def test_claude_lote_ilegible_va_uno_a_uno(glossary, bad):
    def reply(params):
        return bad if "format" in params["output_config"] else _good_reply(params)

    tr, client = _claude(glossary, reply)
    out = tr.translate_many(TEXTS[:4])
    assert out == ["ES:" + t for t in TEXTS[:4]]
    assert len(client.calls) == 1 + 4


def test_claude_lote_con_bloque_de_codigo(glossary):
    import json

    def reply(params):
        if "format" in params["output_config"]:
            return "```json\n" + json.dumps(["ES:" + t for t in _batch_texts(params)]) + "\n```", "end_turn"
        return _good_reply(params)

    tr, client = _claude(glossary, reply)
    assert tr.translate_many(TEXTS[:3]) == ["ES:" + t for t in TEXTS[:3]]
    assert len(client.calls) == 1


def test_claude_un_texto_sin_json(glossary):
    tr, client = _claude(glossary, _good_reply)
    assert tr.translate_many(["Accept"]) == ["ES:Accept"]
    assert "format" not in client.calls[0]["output_config"]


# --------------------------------------------------------------------------- #
# 6 y 7. build_chain (hilos) y mensajes de error de la cadena
# --------------------------------------------------------------------------- #

def test_build_chain_hilos(monkeypatch, glossary):
    from lostark_helper import translators as T

    monkeypatch.setattr(T.LocalTranslator, "available", lambda self: True)
    cfg = deepcopy(config.DEFAULTS)
    cfg["translate"]["order"] = ["local"]
    cfg["translate"]["threads"] = 2
    assert T.build_chain(cfg, glossary).translators[0].inner.threads == 2
    cfg["translate"].pop("threads")
    assert T.build_chain(cfg, glossary).translators[0].inner.threads == 4


def test_cadena_mensajes_de_error():
    from lostark_helper.translators import TranslateError, TranslatorChain

    with pytest.raises(TranslateError, match="no hay ningún traductor disponible"):
        TranslatorChain([]).translate("Hello", [])

    class Broken(_FakeTranslator):
        name = "roto"

        def translate(self, text, context):
            raise RuntimeError("boom")

    with pytest.raises(TranslateError, match="ningún traductor respondió: roto: boom"):
        TranslatorChain([Broken()]).translate("Hello", [])
