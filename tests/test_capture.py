"""capture: ReplayCapture, GameAwareCapture y ReplayGame (sin pantalla real)."""

from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from utiles import FakeClock

from lostark_helper import capture as Cap


@pytest.fixture
def clock(monkeypatch):
    c = FakeClock()
    monkeypatch.setattr(Cap, "time", SimpleNamespace(monotonic=c))
    return c


def numbered_image(w, h, k):
    """Imagen donde cada píxel dice su posición y la imagen a la que pertenece."""
    yy, xx = np.mgrid[0:h, 0:w]
    return np.stack([xx % 256, yy % 256, np.full_like(xx, k)], axis=-1).astype(np.uint8)


@pytest.fixture
def frames(tmp_path):
    paths = []
    for k in range(3):
        p = tmp_path / f"{k:02d}.png"
        Image.fromarray(numbered_image(200, 120, 10 * (k + 1))).save(p)
        paths.append(p)
    return paths


# ------------------------------------------------------------------ ReplayCapture
def test_replay_avanza_con_el_tiempo_y_termina(frames, clock):
    r = Cap.ReplayCapture(frames, seconds=2.0)
    assert r.size == (200, 120)
    seen = []
    for t in (0, 1.9, 2.1, 4.5, 5.9, 6.1, 50):
        clock.t = 1000 + t
        seen.append((int(r.grab((0, 0, 5, 5))[0, 0, 2]), r.index, r.finished))
    assert seen == [(10, 0, False), (10, 0, False), (20, 1, False), (30, 2, False), (30, 2, False),
                    (30, 2, True), (30, 2, True)]          # tras la última, se queda en ella


def test_replay_recorta_regiones(frames, clock):
    r = Cap.ReplayCapture(frames, seconds=1.0)
    crop = r.grab((30, 40, 50, 20))
    assert crop.shape == (20, 50, 3)
    assert crop[0, 0, 0] == 30 and crop[0, 0, 1] == 40
    assert crop[-1, -1, 0] == 79 and crop[-1, -1, 1] == 59
    # Una región que se sale de la imagen se recorta por el borde.
    assert r.grab((180, 100, 50, 50)).shape == (20, 20, 3)


def test_replay_con_origen(frames, clock):
    """origin: la imagen es un trozo de la pantalla que empieza en ese punto."""
    r = Cap.ReplayCapture(frames, seconds=1.0, origin=(100, 500))
    crop = r.grab((130, 540, 10, 10))
    assert crop[0, 0, 0] == 30 and crop[0, 0, 1] == 40


def test_replay_sin_imagenes():
    with pytest.raises(Cap.CaptureError):
        Cap.ReplayCapture([])


def test_replay_game(frames, clock):
    r = Cap.ReplayCapture(frames, seconds=1.0)
    g = Cap.ReplayGame(r)
    assert g.find()
    assert g.geometry() == (0, 0, 200, 120)
    img = g.grab()
    assert img.shape == (120, 200, 3) and img[0, 0, 2] == 10


# ------------------------------------------------------------------ GameAwareCapture
class FakeDesktop(Cap.Capture):
    name = "escritorio"

    def __init__(self):
        self.regions = []
        self.closed = False

    def grab(self, region):
        self.regions.append(region)
        x, y, w, h = region
        return np.full((h, w, 3), 7, np.uint8)

    def close(self):
        self.closed = True


class FakeGame:
    def __init__(self, img=None, geom=None):
        self.img, self.geom = img, geom

    def grab(self):
        return self.img

    def geometry(self):
        return self.geom


def test_sin_juego_lanza_gamehidden_y_no_lee_el_escritorio():
    desk = FakeDesktop()
    cap = Cap.GameAwareCapture(desk, FakeGame(None, None))
    with pytest.raises(Cap.GameHidden):
        cap.grab((0, 0, 10, 10))
    assert desk.regions == []


def test_sin_juego_con_fallback_lee_el_escritorio():
    desk = FakeDesktop()
    cap = Cap.GameAwareCapture(desk, FakeGame(None, None), fallback_desktop=True)
    out = cap.grab_many([(0, 0, 10, 5), (5, 5, 4, 4)])
    assert [o.shape for o in out] == [(5, 10, 3), (4, 4, 3)]
    assert desk.regions == [(0, 0, 10, 5), (5, 5, 4, 4)]


def test_juego_con_imagen_pero_sin_geometria():
    cap = Cap.GameAwareCapture(FakeDesktop(), FakeGame(numbered_image(200, 120, 1), None))
    with pytest.raises(Cap.GameHidden):
        cap.grab((0, 0, 10, 10))


def test_recorta_regiones_de_la_ventana_del_juego_desplazada():
    """Las regiones van en coordenadas de pantalla; la ventana del juego empieza en (1920, 100)."""
    desk = FakeDesktop()
    cap = Cap.GameAwareCapture(desk, FakeGame(numbered_image(200, 120, 1), (1920, 100, 200, 120)))
    a, b = cap.grab_many([(1950, 140, 50, 20), (2100, 200, 50, 50)])
    assert a.shape == (20, 50, 3) and (a[0, 0, 0], a[0, 0, 1]) == (30, 40)
    assert b.shape == (20, 20, 3) and (b[0, 0, 0], b[0, 0, 1]) == (180, 100)   # cortada por el borde
    assert desk.regions == []                                                 # nada del escritorio
    assert cap.grab((1920, 100, 1, 1))[0, 0, 0] == 0


def test_plataforma_que_captura_solo_las_regiones():
    class RegionGame(FakeGame):
        def __init__(self, result):
            super().__init__()
            self.result, self.asked = result, []

        def grab_regions(self, regions):
            self.asked.append(list(regions))
            return self.result

    marker = [np.zeros((1, 1, 3), np.uint8)]
    g = RegionGame(marker)
    assert Cap.GameAwareCapture(FakeDesktop(), g).grab_many([(1, 2, 3, 4)]) is marker
    assert g.asked == [[(1, 2, 3, 4)]]
    with pytest.raises(Cap.GameHidden):
        Cap.GameAwareCapture(FakeDesktop(), RegionGame(None)).grab((0, 0, 1, 1))


def test_close_cierra_la_captura_base():
    desk = FakeDesktop()
    Cap.GameAwareCapture(desk, FakeGame()).close()
    assert desk.closed
