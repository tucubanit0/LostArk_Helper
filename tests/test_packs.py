"""packs: paquetes comunitarios de traducciones (packs/*.jsonl)."""

import json

from lostark_helper.packs import Packs


def write(folder, name, *entries, raw=""):
    folder.mkdir(exist_ok=True)
    text = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries) + raw
    (folder / name).write_text(text, encoding="utf-8")


def test_carga_y_busca_con_la_clave_de_cache(tmp_path):
    write(tmp_path, "base.jsonl",
          {"en": "I have been waiting for you.", "es": "Te estaba esperando.", "engine": "claude", "reviewed": True},
          {"en": "Accept", "es": "Aceptar", "engine": "local"})
    p = Packs.load(tmp_path, "ES")
    assert len(p) == 2
    e = p.get("i have been waiting for you", "ES")
    assert (e.translation, e.engine, e.reviewed, e.source) == ("Te estaba esperando.", "claude", True, "base.jsonl")
    assert p.get("Accept", "ES").reviewed is False
    assert p.get("Accept", "FR") is None
    assert p.get("Decline", "ES") is None


def test_ignora_comentarios_lineas_rotas_y_otros_idiomas(tmp_path):
    write(tmp_path, "a.jsonl", {"en": "Yes.", "es": "Sí."}, {"en": "No.", "fr": "Non."},
          raw="# comentario\n\n{esto no es json\n{\"es\": \"sin inglés\"}\n")
    (tmp_path / "notas.txt").write_text('{"en": "Hello", "es": "Hola"}\n', encoding="utf-8")   # no es .jsonl
    p = Packs.load(tmp_path, "ES")
    assert len(p) == 1
    assert p.get("Yes.", "ES").translation == "Sí."


def test_carpeta_inexistente(tmp_path):
    assert len(Packs.load(tmp_path / "no_hay", "ES")) == 0


def test_revisada_gana_a_no_revisada_aunque_venga_antes(tmp_path):
    write(tmp_path, "a.jsonl", {"en": "Hello.", "es": "Hola (revisada).", "reviewed": True})
    write(tmp_path, "b.jsonl", {"en": "Hello.", "es": "Hola (automática)."})
    assert Packs.load(tmp_path, "ES").get("Hello.", "ES").translation == "Hola (revisada)."


def test_revisada_posterior_gana(tmp_path):
    write(tmp_path, "a.jsonl", {"en": "Hello.", "es": "Hola (automática)."})
    write(tmp_path, "b.jsonl", {"en": "Hello.", "es": "Hola (revisada).", "reviewed": True})
    assert Packs.load(tmp_path, "ES").get("Hello.", "ES").translation == "Hola (revisada)."


def test_a_igualdad_gana_el_ultimo_fichero(tmp_path):
    write(tmp_path, "a.jsonl", {"en": "Hello.", "es": "Hola A."}, {"en": "Bye.", "es": "Adiós A.", "reviewed": True})
    write(tmp_path, "zz_correcciones.jsonl", {"en": "Hello.", "es": "Hola Z."},
          {"en": "Bye.", "es": "Adiós Z.", "reviewed": True})
    write(tmp_path, "m.jsonl", {"en": "Hello.", "es": "Hola M."})
    p = Packs.load(tmp_path, "ES")
    assert p.get("Hello.", "ES").translation == "Hola Z."
    assert p.get("Hello.", "ES").source == "zz_correcciones.jsonl"
    assert p.get("Bye.", "ES").translation == "Adiós Z."
