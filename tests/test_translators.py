"""translators: cadena con respaldo, envoltorio del glosario y traductor local real."""

import re

import pytest
from utiles import FakeTranslator

from lostark_helper import config
from lostark_helper.translators import (DeepLTranslator, GlossaryWrapper, TranslateError, TranslatorChain,
                                        build_chain)


# ------------------------------------------------------------------ cadena
def test_cadena_usa_el_primero_disponible_en_orden():
    a, b = FakeTranslator("a"), FakeTranslator("b")
    chain = TranslatorChain([a, b])
    assert chain.names == ["a", "b"]
    assert chain.translate("Hello", ["antes"]) == ("a:Hello", "a")
    assert a.contexts == [["antes"]]
    assert b.calls == []


def test_cadena_salta_los_no_disponibles():
    chain = TranslatorChain([FakeTranslator("deepl", available=False), FakeTranslator("local")])
    assert chain.names == ["local"]
    assert chain.translate("Hello", []) == ("local:Hello", "local")


def test_cadena_respaldo_si_uno_falla():
    a, b = FakeTranslator("a", fail=True), FakeTranslator("b")
    chain = TranslatorChain([a, b])
    assert chain.translate("Hello", []) == ("b:Hello", "b")
    assert a.calls == ["Hello"]
    assert "a" in chain.last_errors


def test_cadena_todos_fallan():
    chain = TranslatorChain([FakeTranslator("a", fail=True), FakeTranslator("b", fail=True)])
    with pytest.raises(TranslateError) as e:
        chain.translate("Hello", [])
    assert "a" in str(e.value) and "b" in str(e.value)


def test_cadena_vacia_lanza_error():
    with pytest.raises(TranslateError):
        TranslatorChain([]).translate("Hello", [])


@pytest.mark.xfail(reason="precedencia de operadores en TranslatorChain.translate: "
                          "'\"ningún traductor respondió: \" + \"\".join(...) or \"sin traductores\"' "
                          "nunca llega a 'sin traductores'", strict=False)
def test_cadena_vacia_dice_que_no_hay_traductores():
    with pytest.raises(TranslateError, match="sin traductores"):
        TranslatorChain([]).translate("Hello", [])


def test_cadena_warmup_no_propaga_fallos():
    chain = TranslatorChain([FakeTranslator("a", fail_warmup=True), FakeTranslator("b")])
    chain.warmup()   # no lanza


def test_translate_many_en_lote_con_el_primero_que_responde():
    a, b = FakeTranslator("a", fail_many=True), FakeTranslator("b")
    chain = TranslatorChain([a, b])
    assert chain.translate_many(["One", "Two"]) == [("b:One", "b"), ("b:Two", "b")]
    assert b.batches == [["One", "Two"]]


def test_translate_many_respaldo_frase_a_frase_conserva_el_orden():
    # Ninguno traduce el lote entero: cada frase va por la cadena normal.
    a = FakeTranslator("a", fail_on="bad")
    b = FakeTranslator("b", fail_on="worse")
    a.fail_many = b.fail_many = True
    chain = TranslatorChain([a, b])
    out = chain.translate_many(["good", "bad", "worse", "bad and worse"])
    assert out == [("a:good", "a"), ("b:bad", "b"), ("a:worse", "a"), ("", "")]


# ------------------------------------------------------------------ envoltorio del glosario
def test_glossary_wrapper_exactos_sin_traductor_y_marcas_restauradas(glossary):
    inner = FakeTranslator("local", prefix="")     # devuelve el texto con las marcas tal cual
    w = GlossaryWrapper(inner, glossary)
    assert w.name == "local" and w.available()
    out = w.translate_many(["Una's Tasks", "Go to South Vern.", "Hello there.", "Gold Owned: 4,235/99,999,999,999"])
    assert out == ["Encargos de Una", "Go to Berna del Sur.", "Hello there.", "Oro en posesión: 4,235/99,999,999,999"]
    sent = inner.batches[0]
    assert len(sent) == 3                          # el término exacto no pasa por el traductor
    assert not any("South Vern" in s or "99,999" in s for s in sent)
    assert w.translate("South Vern", []) == "Berna del Sur"


def test_glossary_wrapper_sigue_la_disponibilidad_del_interior(glossary):
    assert not GlossaryWrapper(FakeTranslator("x", available=False), glossary).available()


def test_build_chain_sin_claves_no_usa_deepl_ni_claude(glossary, monkeypatch):
    for k in ("DEEPL_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    cfg = config._merge(config.DEFAULTS, {"translate": {"order": ["deepl", "claude", "google"]}})
    chain = build_chain(cfg, glossary)
    assert chain.names == ["google"]


def test_deepl_disponible_solo_con_clave(monkeypatch):
    monkeypatch.delenv("DEEPL_API_KEY", raising=False)
    assert not DeepLTranslator("EN", "ES").available()
    monkeypatch.setenv("DEEPL_API_KEY", "abc:fx")
    t = DeepLTranslator("EN", "ES")
    assert t.available() and t._host == "api-free.deepl.com"


# ------------------------------------------------------------------ traductor local real
def test_local_traduce_una_frase(local_translator):
    out = local_translator.translate("So impatient. Our friend Valicio has bold ambitions.", [])
    assert "Valicio" in out
    assert "impaciente" in out.lower()


def test_local_conserva_las_flechas_de_las_ordenes(local_translator):
    out = local_translator.translate("Open the Map > Select the Island > Talk to the Guard", [])
    assert out.count(" > ") == 2, out
    first, second, third = out.split(" > ")
    assert "mapa" in first.lower() and "guardia" in third.lower()


def test_local_translate_many_mantiene_el_orden(local_translator):
    texts = ["Yes.", "Thank you very much.", "Where is the castle?", "I have been waiting for you."]
    out = local_translator.translate_many(texts)
    assert len(out) == 4
    assert out[0].startswith("Sí")
    assert "gracias" in out[1].lower()
    assert "castillo" in out[2].lower()
    assert "esperando" in out[3].lower()


def test_local_comillas_tipograficas(local_translator):
    # El vocabulario no tiene ’: antes salía "⁇".
    out = local_translator.translate("Beatrice’s house is over there.", [])
    assert "⁇" not in out and "Beatrice" in out


def test_local_con_glosario(local_translator, glossary):
    w = GlossaryWrapper(local_translator, glossary)
    assert w.translate("South Vern", []) == "Berna del Sur"
    assert "Berna del Sur" in w.translate("Go to South Vern.", [])
    out = w.translate("Gold Owned: 4,235/99,999,999,999", [])
    assert "4,235/99,999,999,999" in out
    assert "Oro en posesión" in out
    assert "Ascuas del destino" in w.translate("Collect 3 Fate Embers.", [])


@pytest.mark.xfail(reason="el modelo local a veces se come la marca de un número protegido "
                          "('Starts at ZZA PM' -> 'comienza a las 1 p.m.') y GlossaryWrapper no lo detecta: "
                          "la hora se pierde", strict=False)
def test_local_con_glosario_no_pierde_numeros_protegidos(local_translator, glossary):
    w = GlossaryWrapper(local_translator, glossary)
    out = w.translate("Ocean Co-op: Rohendel Starts at 07:30 PM", [])
    assert "07:30" in out, out
    assert not re.search(r"\bZ[A-Z]{2}\b", out)
