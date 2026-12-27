"""pipeline.Watcher con capturas reales del juego (ReplayCapture), OCR real y
traductor falso. El tiempo lo lleva la prueba (reloj falso para ReplayCapture y
para step()), así que no hay esperas ni dependencia de la velocidad del equipo."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from utiles import CROP_ORIGIN, FIXTURES, KRISSA, FakeClock, FakeTranslator, cinematic_frame, full_frame, \
    insert_reviewed

from lostark_helper import capture as Cap
from lostark_helper import config
from lostark_helper.cache import TranslationCache
from lostark_helper.packs import PackEntry, Packs
from lostark_helper.pipeline import Watcher
from lostark_helper.translators import TranslatorChain

GAME = (0, 0, 1920, 1080)
DIALOG = config.scaled(config.PRESETS["dialogo"], GAME)
CINE = config.scaled(config.PRESETS["cine_banda"], GAME)
STEP = config.DEFAULTS["watch"]["poll_ms"] / 1000


@pytest.fixture
def clock(monkeypatch):
    c = FakeClock()
    monkeypatch.setattr(Cap, "time", SimpleNamespace(monotonic=c))
    return c


@pytest.fixture
def cache_path(tmp_path):
    return tmp_path / "cache.sqlite"


@pytest.fixture
def cache(cache_path):
    c = TranslationCache(cache_path)
    yield c
    c.close()


def make_watcher(capture, ocr, cache, events, translator=None, extra=None, packs=None):
    chain = TranslatorChain([translator or FakeTranslator("falso", prefix="ES: ")])
    return Watcher(deepcopy(config.DEFAULTS), capture, ocr, chain, cache, events.append, DIALOG, packs,
                   extra_regions=extra)


def play(watcher, clock, seconds):
    """Llama a step() cada poll_ms durante `seconds` segundos (de reloj falso)."""
    end = clock.t + seconds
    while clock.t < end:
        watcher.step(clock.t)
        clock.advance(STEP)


def kinds(events):
    return [e.kind for e in events]


# ------------------------------------------------------------------ diálogos
def test_dialogos_de_krissa(ocr_fast, cache, clock):
    names = list(KRISSA)
    replay = Cap.ReplayCapture([FIXTURES / n for n in names], seconds=1.0, origin=CROP_ORIGIN)
    events = []
    tr = FakeTranslator("falso", prefix="ES: ")
    w = make_watcher(replay, ocr_fast, cache, events, tr)
    play(w, clock, len(names) + 2)

    shows = [e for e in events if e.kind == "show"]
    expected = list(dict.fromkeys(KRISSA.values()))     # la frase repetida, una sola vez
    assert [e.original for e in shows] == expected
    assert all(e.speaker == "Krissa" for e in shows)
    assert all(e.translation == "ES: " + e.original for e in shows)
    assert all(tuple(e.region) == DIALOG for e in shows)
    # Antes de cada traducción, el aviso "pending" con el original.
    assert [e.original for e in events if e.kind == "pending"] == expected
    assert "error" not in kinds(events)
    # Cada frase se tradujo una vez, con las anteriores (como mucho 3) de contexto.
    assert tr.calls == expected
    assert tr.contexts[0] == []
    assert tr.contexts[-1] == expected[:-1][-3:]
    assert cache.get(expected[0], "ES")[0] == "ES: " + expected[0]


def test_frase_conocida_sale_de_la_cache_o_del_paquete(ocr_fast, cache, clock):
    cache.put(KRISSA["krissa_113.png"], "ES", "Te estaba esperando.", "claude")
    packs = Packs({("now i think i can finally move forward", "ES"):
                   PackEntry("Por fin puedo seguir.", "claude", True, "base.jsonl")})
    replay = Cap.ReplayCapture([FIXTURES / "krissa_113.png", FIXTURES / "krissa_114.png"], seconds=1.0,
                               origin=CROP_ORIGIN)
    events, tr = [], FakeTranslator("falso")
    w = make_watcher(replay, ocr_fast, cache, events, tr, packs=packs)
    play(w, clock, 3)
    shows = [(e.translation, e.engine) for e in events if e.kind == "show"]
    assert shows == [("Te estaba esperando.", "claude (caché)"),
                     ("Por fin puedo seguir.", "claude (paquete, revisada)")]
    assert tr.calls == []


def test_se_borra_al_terminar_el_dialogo(ocr_fast, cache, clock, tmp_path):
    """Tras el diálogo vuelve el juego (barra de habilidades): se oculta la traducción."""
    full = tmp_path / "krissa_113_completa.png"
    full_frame("krissa_113.png").save(full)
    replay = Cap.ReplayCapture([full, FIXTURES / "una_tasks.png"], seconds=1.0)
    events = []
    w = make_watcher(replay, ocr_fast, cache, events, extra=[CINE])
    play(w, clock, 2 + 3)
    assert kinds(events) == ["pending", "show", "clear"]


def test_con_la_barra_de_habilidades_no_hay_dialogo(ocr_fast, cache, clock):
    """Jugando (barra de habilidades a la vista: "305800/305800") no se traduce nada."""
    replay = Cap.ReplayCapture([FIXTURES / "una_tasks.png"], seconds=3.0)
    events = []
    w = make_watcher(replay, ocr_fast, cache, events, extra=[CINE])
    play(w, clock, 3)
    assert events == []


def test_lookup_prioridades(cache, cache_path):
    """Tu corrección a mano > paquete revisado > tu caché > paquete sin revisar."""
    packs = Packs({
        ("a", "ES"): PackEntry("A paquete revisado", "claude", True, "p.jsonl"),
        ("b", "ES"): PackEntry("B paquete", "local", False, "p.jsonl"),
        ("c", "ES"): PackEntry("C paquete revisado", "claude", True, "p.jsonl"),
        ("d", "ES"): PackEntry("D paquete", "local", False, "p.jsonl"),
    })
    cache.put("A", "ES", "A caché", "local")
    cache.put("B", "ES", "B caché", "local")
    insert_reviewed(cache_path, "C", "C revisada a mano")
    w = Watcher(deepcopy(config.DEFAULTS), None, None, TranslatorChain([]), cache, lambda e: None, DIALOG, packs)
    assert w.lookup("A") == ("A paquete revisado", "claude (paquete, revisada)")
    assert w.lookup("B") == ("B caché", "local (caché)")
    assert w.lookup("C") == ("C revisada a mano", "manual (caché)")
    assert w.lookup("D") == ("D paquete", "local (paquete)")
    assert w.lookup("E") is None


# ------------------------------------------------------------------ cinemáticas
SUBTITLES = ["We have to leave this place before the storm arrives.", "Then we shall meet again at the harbor."]


@pytest.fixture
def cinematic(tmp_path):
    """Dos subtítulos de cinemática con bandas negras (2 s cada uno) y luego, el juego."""
    paths = []
    for i, text in enumerate(SUBTITLES):
        p = tmp_path / f"cine_{i}.png"
        cinematic_frame(text, seed=i).save(p)
        paths.append(p)
    return paths + [FIXTURES / "una_tasks.png"]


def test_cinematica_traduce_el_subtitulo(ocr_fast, cache, clock, cinematic):
    replay = Cap.ReplayCapture(cinematic[:2], seconds=2.0)
    events = []
    w = make_watcher(replay, ocr_fast, cache, events, extra=[CINE])
    play(w, clock, 4.6)
    shows = [e for e in events if e.kind == "show"]
    assert [e.original for e in shows] == SUBTITLES
    assert all(e.speaker == "" and tuple(e.region) == CINE for e in shows)


def test_cinematica_sin_bandas_no_lee_la_franja(ocr_fast, cache, clock):
    """Sin banda negra abajo (jugando, menús) la franja de cinemática no se lee."""
    replay = Cap.ReplayCapture([FIXTURES / "una_tasks.png"], seconds=3.0)
    reads = []

    class SpyOCR:
        def recognize(self, img):
            reads.append(img.size)
            return ocr_fast.recognize(img)

    w = make_watcher(replay, SpyOCR(), cache, [], extra=[CINE])
    play(w, clock, 3)
    assert reads and all(size == DIALOG[2:] for size in reads)


@pytest.mark.xfail(reason="fallo conocido (a): Watcher no borra la traducción del subtítulo de cinemática "
                          "al volver al juego (la franja de cinemática deja de leerse y conserva has_text)",
                   strict=False)
def test_cinematica_se_borra_al_volver_al_juego(ocr_fast, cache, clock, cinematic):
    replay = Cap.ReplayCapture(cinematic, seconds=2.0)
    events = []
    w = make_watcher(replay, ocr_fast, cache, events, extra=[CINE])
    play(w, clock, 6 + 3)
    k = kinds(events)
    assert k.count("show") == 2
    assert k[-1] == "clear", k
