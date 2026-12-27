"""screen: agrupación de renglones en bloques, traducción de la pantalla y sesión en vivo."""

import threading
import time

import numpy as np
import pytest
from PIL import Image
from utiles import FIXTURES, FakeCache, FakeChain

from lostark_helper import screen
from lostark_helper.engines import TextBox
from lostark_helper.screen import Block, ScreenSession, group_blocks, translate_screen, worth_translating


# ------------------------------------------------------------------ filtros
@pytest.mark.parametrize("text, ok", [
    ("Accept", True),
    ("Feel the Fresh Magick!", True),
    ("Rep. Info", True),
    ("240", False),
    ("0/30", False),
    ("1/6", False),
    ("11 AM", False),
    ("(3)", False),
    ("Thmb2", False),
    ("", False),
    ("   ", False),
])
def test_worth_translating(text, ok):
    assert worth_translating(text) is ok


@pytest.mark.parametrize("line, ok", [
    ("Objective", True),
    ("Start Requirements", True),
    ("Candaria Merchant Group", True),
    ("Feel the Fresh Magick!", False),                       # punto final: frase
    ("The crystal is of high purity, and I was hoping you could gather it", False),
    ("for me.", False),
])
def test_title_like(line, ok):
    assert screen.title_like(line) is ok


# ------------------------------------------------------------------ group_blocks
def tb(text, x, y, w, h=20):
    return TextBox(text, x, y, w, h)


DESCRIPTION = [   # geometría real de fixtures/una_tasks.png (OCR del modo pantalla)
    tb("Objective", 1221, 279, 90, 27),
    tb("• Place your hands on the magick-infused leystone", 1239, 313, 333, 22),
    tb("Description", 1221, 359, 108, 24),
    tb("There is a rare Magick Crystal in Neilgarden Valley.", 1240, 393, 330, 20),
    tb("The crystal is of high purity, and I was hoping you could gather it", 1240, 410, 418, 22),
    tb("for me.", 1240, 430, 54, 21),
    tb("The issue is that there are sentry constructs and sentry towers", 1240, 447, 407, 22),
    tb("nearby.", 1240, 467, 56, 20),
]


def test_group_blocks_une_un_parrafo_y_separa_los_titulos():
    blocks = group_blocks(DESCRIPTION)
    assert [b.text for b in blocks] == [
        "Objective",
        "Place your hands on the magick-infused leystone",       # sin la viñeta
        "Description",
        "There is a rare Magick Crystal in Neilgarden Valley. The crystal is of high purity, and I was "
        "hoping you could gather it for me. The issue is that there are sentry constructs and sentry "
        "towers nearby.",
    ]
    para = blocks[-1]
    assert para.n == 5
    assert (para.x, para.y) == (1240, 393)
    assert para.w == pytest.approx(418) and para.h == pytest.approx(487 - 393)
    assert para.line_h == 20


def test_group_blocks_no_une_un_icono_alto_con_el_texto():
    lines = [tb("loot", 1240, 340, 45, 45),                     # icono que el OCR lee como texto
             tb("There is a rare Magick Crystal in Neilgarden Valley.", 1240, 390, 330, 20),
             tb("The crystal is of high purity, and I was hoping", 1240, 410, 330, 20),
             tb("menu", 1240, 432, 44, 44)]
    texts = [b.text for b in group_blocks(lines)]
    assert texts == ["loot",
                     "There is a rare Magick Crystal in Neilgarden Valley. The crystal is of high purity, "
                     "and I was hoping",
                     "menu"]


def test_group_blocks_columnas_y_filas_separadas():
    # Filas de la lista de misiones: título a la izquierda, zona y botón en otras columnas.
    lines = [tb("Some More Inspiration!", 261, 501, 158, 21), tb("Pleccia", 866, 492, 48, 23),
             tb("Accept", 1105, 499, 58, 24), tb("240", 598, 530, 33, 19),
             tb("Follow the Hiliaberry Thief!", 261, 581, 180, 20), tb("Accept", 1105, 578, 58, 24)]
    texts = sorted(b.text for b in group_blocks(lines))
    assert texts == ["Accept", "Accept", "Follow the Hiliaberry Thief!", "Pleccia", "Some More Inspiration!"]


# Renglones reales de una_tasks.png entre y=393 y y=560: la descripción (columna
# derecha) intercalada con las filas de la lista de misiones al ordenar por altura.
INTERLEAVED = [
    tb("There is a rare Magick Crystal in Neilgarden Valley.", 1240, 393, 330, 20),
    tb("The crystal is of high purity, and I was hoping you could gather it", 1240, 410, 418, 22),
    tb("Candaria Territory", 834, 416, 111, 22), tb("Accept", 1106, 423, 56, 21),
    tb("From the North to the South", 263, 426, 187, 17), tb("for me.", 1240, 430, 54, 21),
    tb("South Vern", 854, 434, 72, 20),
    tb("The issue is that there are sentry constructs and sentry towers", 1240, 447, 407, 22),
    tb("240", 598, 452, 33, 19), tb("10", 644, 453, 22, 17), tb("nearby.", 1240, 467, 56, 20),
    tb("Someone put a leystone near Neilgarden Valley,", 1240, 484, 314, 20),
    tb("Pleccia", 866, 492, 48, 23), tb("Accept", 1105, 499, 58, 24),
    tb("Some More Inspiration!", 261, 501, 158, 21), tb("so you should be able to use it!", 1239, 502, 204, 20),
    tb("Pleccia", 865, 509, 49, 23),
    tb("I made some improvements so that you could move more quickly,", 1240, 522, 424, 19),
    tb("240", 598, 530, 33, 19), tb("10", 644, 531, 24, 18),
    tb("and I specially engraved magick so it would resonate with the", 1240, 539, 398, 20),
    tb("crystal.", 1240, 558, 54, 21),
]


def test_group_blocks_filas_de_otras_columnas_no_se_unen_a_la_descripcion():
    texts = [b.text for b in group_blocks(INTERLEAVED)]
    assert texts.count("Accept") == 2 and texts.count("Pleccia") == 2
    assert "Some More Inspiration!" in texts and "South Vern" in texts
    assert not any("Accept" in t and len(t) > 6 for t in texts)


@pytest.mark.xfail(reason="group_blocks solo mira los 8 últimos bloques creados: con la lista de misiones "
                          "intercalada (10 bloques, contando '240' y '10'), la descripción de una_tasks.png "
                          "se parte en dos bloques en 'so you should be able to use it!' / 'I made some "
                          "improvements' (dos cajas en el overlay, que además se empujan)", strict=False)
def test_group_blocks_descripcion_entera_aunque_haya_otras_columnas():
    paras = [b for b in group_blocks(INTERLEAVED) if b.x == 1240]
    assert len(paras) == 1, [b.text[:40] for b in paras]
    assert paras[0].text.startswith("There is a rare Magick Crystal") and paras[0].text.endswith("crystal.")


def test_group_blocks_no_continua_tras_dos_puntos_y_quita_restos_no_ascii():
    lines = [tb("Rewards:", 100, 100, 80), tb("èSome More Inspiration", 100, 120, 160)]
    assert [b.text for b in group_blocks(lines)] == ["Rewards:", "Some More Inspiration"]


# ------------------------------------------------------------------ translate_screen (OCR falso)
class FakeOCR:
    def __init__(self, boxes):
        self.boxes = boxes
        self.images = []

    def recognize_boxes(self, img):
        self.images.append(img.size)
        return [TextBox(b.text, b.x, b.y, b.w, b.h) for b in self.boxes]


def test_translate_screen_con_ocr_falso_area_cache_y_progreso():
    img = Image.new("RGB", (1920, 1080))
    ocr = FakeOCR([tb("Accept", 10, 10, 58, 24), tb("Una's Tasks", 100, 40, 104, 23),
                   tb("Krissa", 100, 80, 50, 20),                # su "traducción" es igual: no se enseña
                   tb("Completed", 370, 100, 30, 20)])           # cortado por el borde derecho del área
    known = {"Accept": ("Aceptar", "paquete"), "Krissa": ("Krissa", "glosario")}
    chain, cache, shown = FakeChain(), FakeCache(), []
    blocks = translate_screen(img, ocr, known.get, chain, cache, "ES", log=lambda m: None,
                              area=(500, 300, 400, 200), progress=lambda bl: shown.append([b.text for b in bl]))
    assert ocr.images == [(400, 200)]                            # solo el área
    by_text = {b.text: b for b in blocks}
    assert set(by_text) == {"Accept", "Una's Tasks"}
    assert (by_text["Accept"].x, by_text["Accept"].y) == (510, 310)   # coordenadas de la imagen completa
    assert by_text["Accept"].translation == "Aceptar"
    assert by_text["Una's Tasks"].translation == "ES:Una's Tasks"
    assert chain.batches == [["Una's Tasks"]]                   # lo conocido no se traduce otra vez
    assert cache.puts == [("Una's Tasks", "ES", "ES:Una's Tasks", "falso")]
    assert shown and shown[0] == ["Accept"]                      # primero lo que ya estaba traducido


@pytest.mark.slow
def test_translate_screen_real_una_tasks(ocr_screen):
    img = Image.open(FIXTURES / "una_tasks.png").convert("RGB")
    blocks = translate_screen(img, ocr_screen, lambda t: None, FakeChain(), FakeCache(), "ES", log=lambda m: None)
    texts = [b.text for b in blocks]
    for expected in ("Una's Tasks", "Daily", "Objective", "Description"):
        assert expected in texts
    assert texts.count("Accept") == 6
    assert texts.count("South Vern") == 2
    assert "Some More Inspiration!" in texts
    assert "Follow the Hiliaberry Thief!" in texts
    assert not any("Inspiration" in t and "Hiliaberry" in t for t in texts)
    assert not any(t in ("240", "10", "1/6") for t in texts)
    assert any(t.startswith("There is a rare Magick Crystal in Neilgarden Valley. The crystal is of high purity")
               for t in texts)
    assert all(b.translation == "ES:" + b.text for b in blocks)
    # Solo una zona: el título de la ventana y nada de la lista de misiones.
    part = translate_screen(img, ocr_screen, lambda t: None, FakeChain(), FakeCache(), "ES", log=lambda m: None,
                            area=(800, 120, 300, 60))
    assert [b.text for b in part] == ["Una's Tasks"]
    assert 895 <= part[0].x <= 905 and 135 <= part[0].y <= 145


# ------------------------------------------------------------------ ScreenSession (todo falso)
def shifted(frame, box, dy):
    """La zona box=(x, y, w, h) desplazada dy píxeles hacia arriba (rueda del ratón)."""
    x, y, w, h = box
    out = frame.copy()
    out[y:y + h - dy, x:x + w] = frame[y + dy:y + h, x:x + w]
    out[y + h - dy:y + h, x:x + w] = frame[y + h - 1, x:x + w]
    return out


DESC = (1236, 388, 432, 250)        # zona de la descripción en una_tasks.png


class FakeScreen:
    """Hace de OCR + traducción: los bloques dependen de si la descripción
    está desplazada en la imagen que recibe."""

    def __init__(self, base):
        self.base = base
        self.calls = []     # áreas pedidas (None = pantalla completa)

    def blocks_for(self, frame):
        x, y, w, h = DESC
        moved = not np.array_equal(frame[y:y + h, x:x + w], self.base[y:y + h, x:x + w])
        dy = -18 if moved else 0
        return [Block(901, 139, 104, 23, "Una's Tasks", 23, translation="Encargos de Una"),
                Block(1240, 393 + dy, 418, 129, "There is a rare Magick Crystal...", 20, n=7,
                      translation="Hay un raro cristal mágico..."),
                Block(1240, 522 + dy, 424, 111, "I made some improvements...", 19, n=6,
                      translation="Hice algunas mejoras...")]

    def __call__(self, frame, area=None, progress=None):
        self.calls.append(area)
        bl = self.blocks_for(frame)
        if area:
            ax, ay, aw, ah = area
            bl = [b for b in bl if ax <= b.x + b.w / 2 <= ax + aw and ay <= b.y + b.h / 2 <= ay + ah]
        return bl


class Frames:
    """grab() falso: devuelve la imagen que diga la prueba en cada momento."""

    def __init__(self, frame):
        self.frame = frame
        self.n = 0
        self.lock = threading.Lock()

    def __call__(self):
        with self.lock:
            self.n += 1
            f = self.frame
        return f() if callable(f) else f


def run_session(sess):
    t = threading.Thread(target=sess.run, daemon=True)
    t.start()
    return t


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture(scope="module")
def una_array():
    return np.asarray(Image.open(FIXTURES / "una_tasks.png").convert("RGB")).copy()


def test_sesion_oculta_lo_desplazado_y_relee_la_zona(una_array):
    fake = FakeScreen(una_array)
    grab = Frames(una_array)
    emitted = []
    sess = ScreenSession(grab, fake, lambda bl: emitted.append(None if bl is None else [(b.text, b.y) for b in bl]),
                         poll=0.02, stable=0.08)
    t = run_session(sess)
    try:
        assert wait_for(lambda: len(emitted) >= 1)
        assert fake.calls == [None]
        assert len(emitted[0]) == 3
        n0 = len(emitted)
        time.sleep(0.2)                                   # imagen quieta: nada nuevo
        assert fake.calls == [None] and len(emitted) == n0

        grab.frame = shifted(una_array, DESC, 18)         # desplazamiento de la descripción
        # 1) Se ocultan al instante las traducciones desfasadas; la del título sigue.
        assert wait_for(lambda: any(e is not None and [x for x, _ in e] == ["Una's Tasks"] for e in emitted[n0:]))
        # 2) Cuando se queda quieta, se relee SOLO esa zona y aparecen en su nuevo sitio.
        assert wait_for(lambda: len(fake.calls) >= 2)
        assert wait_for(lambda: emitted[-1] is not None and len(emitted[-1]) == 3)
        area = fake.calls[1]
        assert area is not None
        ax, ay, aw, ah = area
        assert ax <= 1240 and ay <= 393 - 18 and ax + aw >= 1660 and ay + ah >= 610
        assert ay > 139 + 23                              # el título no estaba en la zona releída
        final = dict(emitted[-1])
        assert final["Una's Tasks"] == 139
        assert final["There is a rare Magick Crystal..."] == 393 - 18
        assert final["I made some improvements..."] == 522 - 18
        # 3) Ya no hay más relecturas.
        calls = len(fake.calls)
        time.sleep(0.4)
        assert len(fake.calls) == calls
    finally:
        sess.stop()
        t.join(2)
    assert not t.is_alive()


NOISE = (slice(880, 960), slice(100, 260))      # zona sin texto (el mundo del juego detrás)


def test_sesion_ruido_constante_no_provoca_relecturas(una_array):
    """Una zona que cambia mucho en cada captura (animación del mundo) nunca se
    queda quieta: no se lee nunca, y lo demás no se toca."""
    fake = FakeScreen(una_array)
    base = np.random.default_rng(0).integers(0, 255, (10, 20, 3)).astype(np.int64)
    k = [0]

    def noisy():
        k[0] += 1                                   # cada cuadro de 8x8 cambia ≥ 97 de brillo
        f = una_array.copy()
        cells = ((base + 97 * k[0]) % 256).astype(np.uint8)
        f[NOISE] = np.repeat(np.repeat(cells, 8, 0), 8, 1)
        return f

    grab = Frames(noisy)
    emitted = []
    sess = ScreenSession(grab, fake, lambda bl: emitted.append(bl), poll=0.02, stable=0.08)
    t = run_session(sess)
    try:
        assert wait_for(lambda: len(emitted) >= 1)
        assert wait_for(lambda: grab.n >= 40)             # ~1 s vigilando
        assert fake.calls == [None]
        assert len(emitted) == 1
    finally:
        sess.stop()
        t.join(2)


def rereads(fake):
    return len([a for a in fake.calls if a is not None])


@pytest.mark.xfail(reason="ruido fino (el brillo medio de cada cuadro de 8x8 cambia cerca del umbral DIFF) "
                          "hace que ScreenSession relea la zona sin texto en bucle (~5-8 lecturas por segundo): "
                          "quiet_until solo silencia los cuadros que estaban 'listos' en esa vuelta", strict=False)
def test_sesion_ruido_fino_no_relee_en_bucle(una_array):
    fake = FakeScreen(una_array)
    rng = np.random.default_rng(0)

    def noisy():
        f = una_array.copy()
        f[NOISE] = rng.integers(0, 255, (80, 160, 3), dtype=np.uint8)
        return f

    sess = ScreenSession(Frames(noisy), fake, lambda bl: None, poll=0.02, stable=0.08)
    t = run_session(sess)
    try:
        time.sleep(1.0)                                   # se admite una primera lectura
        before = rereads(fake)
        time.sleep(1.5)
        assert rereads(fake) - before <= 2, fake.calls
    finally:
        sess.stop()
        t.join(2)


def test_sesion_parpadeo_sin_texto_se_ignora_un_rato(una_array):
    """Algo que cambia y se queda quieto a ratos (un efecto que parpadea) se lee
    una vez; si no hay texto, se deja de mirar un tiempo en vez de releerlo en bucle."""
    fake = FakeScreen(una_array)
    on = una_array.copy()
    on[NOISE] = 255
    start = time.monotonic()

    def blinking():
        return on if int((time.monotonic() - start) / 0.15) % 2 else una_array

    grab = Frames(blinking)
    sess = ScreenSession(grab, fake, lambda bl: None, poll=0.02, stable=0.08)
    t = run_session(sess)
    try:
        time.sleep(1.2)
        assert rereads(fake) <= 2, fake.calls
    finally:
        sess.stop()
        t.join(2)


def test_sesion_zona_excluida_y_fin_de_captura(una_array):
    """La caja de diálogo (exclude) no se traduce aquí; grab() -> None termina la sesión."""
    fake = FakeScreen(una_array)
    seq = [una_array, una_array, None]
    grab = Frames(lambda: seq.pop(0) if len(seq) > 1 else seq[0])
    emitted = []
    sess = ScreenSession(grab, fake, lambda bl: emitted.append(bl), poll=0.02, stable=0.08,
                         exclude=[(850, 100, 300, 100)])     # tapa el título
    t = run_session(sess)
    t.join(3)
    assert not t.is_alive()
    assert [b.text for b in emitted[0]] == ["There is a rare Magick Crystal...", "I made some improvements..."]
    assert emitted[-1] is None
