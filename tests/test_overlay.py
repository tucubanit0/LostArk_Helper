"""overlay.layout_blocks: dónde y con qué letra se pinta cada traducción del modo pantalla.

Los bloques salen de fixtures/una_tasks_bloques.json: geometría real del OCR del
modo pantalla sobre fixtures/una_tasks.png y traducción real del modelo local
(se guardaron para no depender del OCR ni del modelo en esta prueba)."""

import json

import pytest
from utiles import FIXTURES

from lostark_helper.screen import Block

W, H = 1920, 1080
OVERLAP_W, OVERLAP_H = 4, 2      # solape tolerado (bordes redondeados que se tocan)


@pytest.fixture(scope="module")
def layout(qapp):
    from lostark_helper.overlay import layout_blocks

    return layout_blocks


def una_blocks():
    rows = json.loads((FIXTURES / "una_tasks_bloques.json").read_text(encoding="utf-8"))
    return [Block(x, y, w, h, text, line_h, n=n, translation=tr) for x, y, w, h, n, line_h, text, tr in rows]


def overlaps(out):
    """Cajas que se pisan, salvo las de textos que ya se pisaban en el original
    (dos renglones apilados con cajas de OCR solapadas): ahí es inevitable."""
    from PySide6.QtCore import QRectF

    bad = []
    for i, (a, ra, _f, _fl) in enumerate(out):
        for b, rb, _f2, _fl2 in out[i + 1:]:
            if QRectF(a.x, a.y, a.w, a.h).intersects(QRectF(b.x, b.y, b.w, b.h)):
                continue
            if ra.intersects(rb):
                it = ra.intersected(rb)
                if it.width() > OVERLAP_W and it.height() > OVERLAP_H:
                    bad.append((a.text, b.text, it.width(), it.height()))
    return bad


def uncovered(out):
    from PySide6.QtCore import QRectF

    return [(b.text, (r.x(), r.y(), r.width(), r.height()))
            for b, r, _f, _fl in out if not r.adjusted(-1, -1, 1, 1).contains(QRectF(b.x, b.y, b.w, b.h))]


def description_pair():
    """La descripción de una misión partida en dos párrafos (así la entrega el modo
    pantalla con una_tasks.png): mismo recuadro, misma letra en el juego."""
    return [
        Block(1240, 393, 418, 129, "There is a rare Magick Crystal in Neilgarden Valley. ...", 20, n=7,
              translation="Hay un raro Cristal Mágico en Neilgarden Valley. El cristal es de gran pureza, y "
                          "esperaba que pudieras recogerlo para mí. El problema es que hay construcciones "
                          "centinela y torres centinela cerca. Alguien puso una piedra ley cerca de Neilgarden "
                          "Valley, ¡así que deberías poder usarla!"),
        Block(1240, 522, 424, 111, "I made some improvements so that you could move more quickly, ...", 19, n=6,
              translation="Hice algunas mejoras para que pudieras moverte más rápido, y grabé especialmente magia "
                          "para que resonara con el cristal. Si la magia del túnel se disipa, experimentarás "
                          "algunas dificultades con los Constructos. Si eso sucede, coloca tu mano sobre la "
                          "piedra ley con infusión mágica"),
    ]


def test_cajas_sin_solaparse_con_la_pantalla_real(layout):
    out = layout(una_blocks(), W, H)
    assert len(out) == len(una_blocks())
    assert overlaps(out) == []


def test_cajas_dentro_de_la_pantalla(layout):
    for b, r, _f, _fl in layout(una_blocks(), W, H):
        assert r.left() >= -6 and r.right() <= W + 6, b.text
        assert r.bottom() <= H, b.text


def test_cajas_cubren_el_texto_original(layout):
    assert uncovered(layout(una_blocks(), W, H)) == []


def test_cajas_aisladas_cubren_el_original(layout):
    """Sin vecinos que empujen, cada caja tapa su texto original (aunque la
    traducción sea más larga)."""
    blocks = [Block(100, 100, 58, 24, "Accept", 24, translation="Aceptar"),
              Block(400, 100, 104, 23, "Una's Tasks", 23, translation="Encargos de Una"),
              Block(800, 300, 300, 60, "A short paragraph that spans three lines of text.", 20, n=3,
                    translation="Un párrafo corto que ocupa tres renglones de texto y en español es bastante "
                                "más largo que en inglés, así que la caja tiene que crecer.")]
    out = layout(blocks, W, H)
    assert uncovered(out) == []
    assert overlaps(out) == []


def test_letra_uniforme_en_los_parrafos_de_un_recuadro(layout):
    out = layout(description_pair(), W, H)
    sizes = [f.pixelSize() for _b, _r, f, _fl in out]
    assert sizes[0] == sizes[1], sizes
    assert overlaps(out) == []


def test_letra_uniforme_en_la_descripcion_de_la_pantalla_real(layout):
    out = layout(una_blocks(), W, H)
    paras = [(b, f.pixelSize()) for b, _r, f, _fl in out if b.n >= 2 and b.x == 1240]
    assert len(paras) == 2
    assert paras[0][1] == paras[1][1], [(b.text[:30], s) for b, s in paras]


def test_letra_legible(layout):
    for b, _r, f, _fl in layout(una_blocks(), W, H):
        assert f.pixelSize() >= 9, b.text


def test_parrafo_con_ajuste_de_linea_y_etiqueta_en_un_renglon(layout):
    from PySide6.QtCore import Qt

    out = layout(description_pair()[:1] + [Block(100, 100, 58, 24, "Accept", 24, translation="Aceptar")], W, H)
    flags = {b.text: fl for b, _r, _f, fl in out}
    assert flags["Accept"] & int(Qt.TextWordWrap) == 0
    assert flags[description_pair()[0].text] & int(Qt.TextWordWrap)
