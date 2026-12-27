"""glossary: carga del CSV, coincidencias exactas, marcas para traductores sin
glosario (términos, plurales, artículos, números) y exportación a DeepL."""

import re

import pytest

from lostark_helper.glossary import Glossary


def roundtrip(g: Glossary, text: str, translator=lambda s: s) -> str:
    """protect -> traductor (por defecto devuelve el texto con las marcas tal cual) -> restore."""
    prot, found = g.protect(text)
    return g.restore(translator(prot), found)


def mark_of(found, en):
    return next(ph for ph, _t, orig in found if orig == en)


# ------------------------------------------------------------------ carga
def test_load_del_csv_real(glossary):
    assert len(glossary.terms) > 100
    assert glossary.digest
    en = {t.en for t in glossary.terms}
    assert {"Una's Tasks", "South Vern", "Fate Ember", "Gold Owned"} <= en
    assert not any(t.en.startswith("#") for t in glossary.terms)   # comentarios fuera


def test_load_csv_temporal_comentarios_pendientes_y_nombres(tmp_path):
    p = tmp_path / "g.csv"
    p.write_text("en,es,tipo,genero,fuente,notas\n"
                 "# un comentario\n"
                 "Fate Ember,Ascua del destino,objeto,f,oficial,\n"
                 "Krissa,Krissa,nombre,,oficial,\n"
                 "Divine Power,,historia,,,pendiente\n"
                 ",Vacío,,,,\n", encoding="utf-8")
    g = Glossary.load(p)
    assert [t.en for t in g.terms] == ["Fate Ember", "Krissa", "Divine Power"]
    assert g.keep == ["Krissa"]
    assert [t.en for t in g.fixed] == ["Fate Ember"]
    assert g.exact("Divine Power") is None            # pendiente: decide el traductor
    assert g.exact("Krissa") == "Krissa"


def test_load_sin_fichero_da_glosario_vacio(tmp_path):
    g = Glossary.load(tmp_path / "no_existe.csv")
    assert g.terms == []
    assert g.exact("Gold") is None
    assert roundtrip(g, "Gold Owned: 4,235/99,999,999,999") == "Gold Owned: 4,235/99,999,999,999"


def test_digest_cambia_al_cambiar_el_fichero(tmp_path):
    p = tmp_path / "g.csv"
    p.write_text("en,es,tipo,genero,fuente,notas\nGold,Oro,moneda,m,oficial,\n", encoding="utf-8")
    d1 = Glossary.load(p).digest
    assert Glossary.load(p).digest == d1
    p.write_text("en,es,tipo,genero,fuente,notas\nGold,Oro,moneda,m,oficial,\nSilver,Plata,moneda,f,oficial,\n",
                 encoding="utf-8")
    assert Glossary.load(p).digest != d1


# ------------------------------------------------------------------ exact
@pytest.mark.parametrize("text, expected", [
    ("Una's Tasks", "Encargos de Una"),
    ("una's tasks", "Encargos de Una"),
    ("Una's Tasks:", "Encargos de Una:"),            # conserva la puntuación final
    ("South Vern", "Berna del Sur"),
    ("  South Vern.", "Berna del Sur."),
    ("Una's Tasks Board", "Tablón de encargos de Una"),
])
def test_exact(glossary, text, expected):
    assert glossary.exact(text) == expected


@pytest.mark.parametrize("text", ["Una's Tasks are done", "Go to South Vern", "Hello", ""])
def test_exact_solo_si_el_texto_entero_es_un_termino(glossary, text):
    assert glossary.exact(text) is None


# ------------------------------------------------------------------ protect / restore
def test_protect_sustituye_terminos_por_marcas(glossary):
    prot, found = glossary.protect("Go to South Vern and talk to Una.")
    assert "South Vern" not in prot
    assert re.search(r"\bZ[A-Z]{2}\b", prot)
    assert [orig for _ph, _t, orig in found] == ["South Vern"]
    assert roundtrip(glossary, "Go to South Vern and talk to Una.") == "Go to Berna del Sur and talk to Una."


def test_protect_mismo_termino_misma_marca(glossary):
    prot, found = glossary.protect("South Vern, always South Vern.")
    assert len(found) == 1
    assert prot.count(found[0][0]) == 2


def test_terminos_de_varias_palabras_sin_distinguir_mayusculas(glossary):
    # El original en minúscula -> la traducción también empieza en minúscula.
    assert roundtrip(glossary, "collect fate embers") == "collect ascuas del destino"


def test_terminos_de_una_palabra_solo_con_mayuscula(glossary):
    # "Gold" con mayúscula es el término del juego; "gold" en una frase lo traduce el modelo.
    assert roundtrip(glossary, "Earn Gold.") == "Earn Oro."
    assert roundtrip(glossary, "Some gold is consumed.") == "Some gold is consumed."


def test_plural_ingles_da_plural_espanol(glossary):
    assert roundtrip(glossary, "Collect 3 Fate Embers.") == "Collect 3 Ascuas del destino."
    assert roundtrip(glossary, "Collect 1 Fate Ember.") == "Collect 1 Ascua del destino."


@pytest.mark.parametrize("en, model_output, expected", [
    # El traductor no sabe el género de la marca y pone el artículo que le parece.
    ("You need Silver.", "Necesitas el {ph}.", "Necesitas la Plata."),               # f
    ("You need Silver.", "Te falta un poco del {ph}.", "Te falta un poco de la Plata."),
    ("Check your Roster.", "Revisa la {ph}.", "Revisa el Elenco."),                   # m
    ("Check your Roster.", "Una {ph} nueva.", "Un Elenco nueva."),                    # mayúscula inicial
    ("Open Una's Tasks.", "Abre las {ph}.", "Abre los Encargos de Una."),            # mp
    ("Collect Fate Embers.", "Recoge los {ph}.", "Recoge las Ascuas del destino."),  # fp (plural derivado)
])
def test_restore_corrige_el_articulo_segun_el_genero(glossary, en, model_output, expected):
    prot, found = glossary.protect(en)
    ph = found[0][0]
    assert glossary.restore(model_output.format(ph=ph), found) == expected


def test_numeros_largos_protegidos(glossary):
    """Los números con separadores o de 5+ cifras vuelven intactos aunque el
    traductor estropee los números que ve ("99,999,999,999" -> "99.999.999.999")."""
    def mangle(s):
        return re.sub(r"(\d),(\d)", r"\1.\2", s)

    out = roundtrip(glossary, "Gold Owned: 4,235/99,999,999,999", mangle)
    assert out == "Oro en posesión: 4,235/99,999,999,999"
    prot, _ = glossary.protect("You have 99,999,999,999 and 123456 coins.")
    assert "99,999,999,999" not in prot and "123456" not in prot
    assert roundtrip(glossary, "You have 99,999,999,999 and 123456 coins.", mangle) == \
        "You have 99,999,999,999 and 123456 coins."


def test_numeros_cortos_sin_proteger(glossary):
    """Los cortos los traduce bien el modelo: se dejan en la frase (queda más natural)."""
    prot, found = glossary.protect("Defeat 30 monsters to earn 240 points (25.5%).")
    assert "30" in prot and "240" in prot and "25.5" in prot
    assert not any(t.tipo == "numero" for _ph, t, _o in found)


def test_marcas_distintas_para_muchos_terminos(glossary):
    text = "Gold, Silver, Roster, Rapport, Pheon, Market, Mount, South Vern, Fate Ember, 12,345, 67,890"
    prot, found = glossary.protect(text)
    marks = [ph for ph, _t, _o in found]
    assert len(marks) == len(set(marks)) == 11
    assert all(re.fullmatch(r"Z[A-Z]{2}", m) for m in marks)


@pytest.mark.xfail(reason="fallo conocido (b): el glosario sustituye palabras sueltas dentro de nombres "
                          "propios ('Mount Zagoras' -> 'Montura Zagoras')", strict=False)
def test_no_traduce_palabras_dentro_de_nombres_propios(glossary):
    assert roundtrip(glossary, "Travel to Mount Zagoras.") == "Travel to Mount Zagoras."


# ------------------------------------------------------------------ DeepL / Claude
def test_tsv_sin_duplicados(glossary):
    lines = glossary.tsv().splitlines()
    keys = [ln.split("\t")[0].lower() for ln in lines]
    assert len(keys) == len(set(keys))
    assert all(ln.count("\t") == 1 for ln in lines)
    assert "Una's Tasks\tEncargos de Una" in lines
    assert "South Vern\tBerna del Sur" in lines
    assert not any(ln.startswith("Divine Power\t") for ln in lines)   # pendiente: fuera
    usable = {t.en.lower() for t in glossary.terms if t.es}
    assert set(keys) == usable


def test_relevant_y_prompt(glossary):
    rel = glossary.relevant("Bring the Fate Ember to South Vern, Krissa.")
    assert {"Fate Ember", "South Vern"} <= {t.en for t in rel.terms}
    assert "Una's Tasks" not in {t.en for t in rel.terms}
    prompt = rel.as_prompt()
    assert "South Vern -> Berna del Sur" in prompt
    assert "Fate Ember -> Ascua del destino" in prompt
