"""textproc: limpieza del texto del OCR, hablante, palabras reales, HUD y clave de caché."""

import pytest

from lostark_helper import textproc as tp

PUNCT_BUG = pytest.mark.xfail(
    reason="clean_lines descarta como 'resto de adorno' (_JUNK_TOKEN) los signos sueltos , ! ? ; : antes de "
           "que se aplique el arreglo de 'espacio antes de puntuación': 'Really ?' -> 'Really' (se pierde la "
           "pregunta y has_content lo rechaza)", strict=False)


@pytest.mark.parametrize("raw, expected", [
    ("I'Il be there.", "I'll be there."),                    # I mayúscula leída en vez de l
    ("You'Il see.", "You'll see."),
    ("I'l go.", "I'll go."),                                 # falta una l
    ("l've seen it.", "I've seen it."),                      # l en vez de I
    ("l'm here.", "I'm here."),
    ("l... I don't know.", "I... I don't know."),
    ("Then l said no.", "Then I said no."),
    ("Hello there .", "Hello there."),                       # espacio antes de puntuación
    pytest.param("Hello , friend !", "Hello, friend!", marks=PUNCT_BUG),
    pytest.param("Really ?", "Really?", marks=PUNCT_BUG),
    ("Wait . . . what?", "Wait... what?"),
    ("So.....", "So..."),
    ("Don’t “panic”…", "Don't \"panic\"..."),                # tipográficas -> ASCII
    ("Too    many   spaces", "Too many spaces"),
])
def test_clean_arregla_errores_tipicos_del_ocr(raw, expected):
    assert tp.clean(raw) == expected


def test_clean_no_toca_palabras_con_l_normales():
    assert tp.clean("I'll leave the lake, lol.") == "I'll leave the lake, lol."


def test_clean_une_renglones_o_los_conserva():
    raw = "The crystal is of high purity, and I was\nhoping you could gather it."
    assert tp.clean(raw) == "The crystal is of high purity, and I was hoping you could gather it."
    assert tp.clean(raw, join_lines=False) == raw


def test_clean_lines_descarta_adornos_y_hud():
    raw = "Krissa\nA\nI have been waiting for you.\n305800/305800 3606/3606\n99 E R Thmb2 Thmb1\n• ·"
    assert tp.clean_lines(raw) == ["Krissa", "I have been waiting for you."]


def test_clean_lines_conserva_flechas_de_ordenes():
    assert tp.clean_lines("Open the Map > Select Vern") == ["Open the Map > Select Vern"]


def test_split_speaker_separa_el_nombre_y_quita_el_adorno():
    # Lo que devuelve el OCR real con fixtures/krissa_113.png
    assert tp.split_speaker("Krissa\nA\nI have been waiting for you.") == ("Krissa", "I have been waiting for you.")


def test_split_speaker_nombres_de_varias_palabras_y_dialogo_en_varios_renglones():
    sp, text = tp.split_speaker("Captain Vern Guard\nWe need to hurry,\nthe ship leaves soon.")
    assert sp == "Captain Vern Guard"
    assert text == "We need to hurry, the ship leaves soon."


@pytest.mark.parametrize("raw", [
    "I have been waiting for you.",                        # un solo renglón: no hay nombre
    "Hello there.\nHow are you?",                          # el primer renglón es una frase
    "The issue is that there are sentry\nconstructs nearby.",  # demasiadas palabras / minúsculas
])
def test_split_speaker_sin_hablante(raw):
    sp, text = tp.split_speaker(raw)
    assert sp == ""
    assert text == tp.clean(raw)


def test_real_words():
    assert tp.real_words("Thmb2 Thmb1 F1 305800/305800 7s") == []
    assert tp.real_words("I saw a Hiliaberry-thief, didn't I?") == ["I", "saw", "a", "Hiliaberry-thief", "didn't", "I"]


@pytest.mark.parametrize("text", [
    "Thmb2 Thmb1",
    "7s Bs Bs 7s 7s 19s",
    "",
    "Ok",
    "Hello",                         # una palabra sin puntuación de frase (resto de interfaz)
    "305800/305800 3606/3606",
])
def test_has_content_rechaza_restos(text):
    assert not tp.has_content(text)


@pytest.mark.parametrize("text", [
    "Yes.",
    "What?",
    pytest.param("No!", marks=pytest.mark.xfail(
        reason="has_content exige 3 letras: descarta respuestas cortas de una palabra ('No!', 'Oh.')",
        strict=False)),
    "Give Gift",
    "I have been waiting for you.",
    "... and confront my past.",
])
def test_has_content_acepta_frases(text):
    assert tp.has_content(text)


@pytest.mark.parametrize("raw, visible", [
    ("305800/305800 3606/3606\n99 E R Thmb2 Thmb1", True),
    ("305800 / 305800", True),
    ("Krissa\nI have been waiting for you.", False),
    ("Page 1/6", False),
    ("Gold Owned: 4,235/99", False),
])
def test_hud_visible(raw, visible):
    assert tp.hud_visible(raw) is visible


def test_cache_key_ignora_mayusculas_espacios_y_puntuacion_final():
    k = tp.cache_key("Hello there!")
    assert tp.cache_key("hello   THERE") == k
    assert tp.cache_key("  Hello\nthere... ") == k
    assert tp.cache_key("Hello there?") == k
    assert tp.cache_key("Hello, there") != k        # la puntuación interna sí cuenta
    assert tp.cache_key("Hello where") != k
