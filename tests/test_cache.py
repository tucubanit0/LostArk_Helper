"""cache: caché SQLite de traducciones."""

import threading

import pytest
from utiles import insert_reviewed

from lostark_helper.cache import TranslationCache
from lostark_helper.glossary import Glossary


@pytest.fixture
def cache(tmp_path):
    c = TranslationCache(tmp_path / "sub" / "cache.sqlite")   # crea la carpeta
    yield c
    c.close()


def test_put_get(cache):
    assert cache.get("Hello there.", "ES") is None
    cache.put("Hello there.", "ES", "Hola.", "local")
    assert cache.get("Hello there.", "ES") == ("Hola.", "local", False)
    assert cache.get("hello  there", "ES") == ("Hola.", "local", False)   # misma clave
    assert cache.get("Hello there.", "FR") is None                        # otro idioma


def test_put_actualiza_las_automaticas(cache):
    cache.put("Hello there.", "ES", "Hola.", "google")
    cache.put("Hello there.", "ES", "Hola, ¿qué tal?", "local")
    assert cache.get("Hello there.", "ES") == ("Hola, ¿qué tal?", "local", False)


def test_no_pisa_las_revisadas(tmp_path):
    path = tmp_path / "cache.sqlite"
    c = TranslationCache(path)
    c.put("Una's Tasks", "ES", "Tareas de Una", "local")
    insert_reviewed(path, "Una's Tasks", "Encargos de Una")
    c.put("Una's Tasks", "ES", "Las tareas de Una", "local")
    assert c.get("Una's Tasks", "ES") == ("Encargos de Una", "manual", True)
    c.close()


def test_rows_para_exportar(tmp_path):
    path = tmp_path / "cache.sqlite"
    c = TranslationCache(path)
    c.put("One.", "ES", "Uno.", "local")
    c.put("Two.", "ES", "Dos.", "local")
    insert_reviewed(path, "Three.", "Tres.")
    assert c.rows("ES") == [("One.", "Uno.", "local", 0), ("Two.", "Dos.", "local", 0), ("Three.", "Tres.", "manual", 1)]
    assert c.rows("ES", reviewed_only=True) == [("Three.", "Tres.", "manual", 1)]
    c.close()


def test_purge_terms_borra_solo_automaticas_con_el_termino(tmp_path):
    path = tmp_path / "cache.sqlite"
    c = TranslationCache(path)
    c.put("Go to South Vern.", "ES", "Ve a Vern del Sur.", "local")
    c.put("SOUTH VERN is far.", "ES", "Vern del Sur está lejos.", "local")
    c.put("Hello there.", "ES", "Hola.", "local")
    insert_reviewed(path, "South Vern awaits.", "Berna del Sur te espera.")
    assert c.purge_terms(["South Vern"]) == 2
    assert c.get("Go to South Vern.", "ES") is None
    assert c.get("SOUTH VERN is far.", "ES") is None
    assert c.get("Hello there.", "ES") is not None
    assert c.get("South Vern awaits.", "ES")[2] is True
    c.close()


def write_csv(path, rows):
    path.write_text("en,es,tipo,genero,fuente,notas\n" + "".join(f"{en},{es},,,,\n" for en, es in rows),
                    encoding="utf-8")
    return Glossary.load(path)


def test_sync_glossary_purga_al_cambiar_el_digest(tmp_path, cache):
    csv = tmp_path / "g.csv"
    g1 = write_csv(csv, [("South Vern", "Berna del Sur")])
    cache.sync_glossary(g1)
    cache.put("Go to South Vern.", "ES", "Ve a Berna del Sur.", "local")
    cache.put("Go to Arthetine.", "ES", "Ve a Arthetine.", "local")
    assert cache.sync_glossary(g1) == 0                  # mismo glosario: no se toca nada
    assert cache.get("Go to South Vern.", "ES") is not None

    g2 = write_csv(csv, [("South Vern", "Vern del Sur"), ("Gold", "Oro")])
    assert g2.digest != g1.digest
    assert cache.sync_glossary(g2) == 1
    assert cache.get("Go to South Vern.", "ES") is None   # afectada: se volverá a traducir
    assert cache.get("Go to Arthetine.", "ES") is not None
    assert cache.sync_glossary(g2) == 0


def test_sync_glossary_persiste_entre_sesiones(tmp_path):
    csv = tmp_path / "g.csv"
    g = write_csv(csv, [("South Vern", "Berna del Sur")])
    c = TranslationCache(tmp_path / "cache.sqlite")
    c.sync_glossary(g)
    c.put("Go to South Vern.", "ES", "Ve a Berna del Sur.", "local")
    c.close()
    c = TranslationCache(tmp_path / "cache.sqlite")
    assert c.sync_glossary(g) == 0
    assert c.get("Go to South Vern.", "ES") is not None
    c.close()


def test_uso_desde_varios_hilos(cache):
    errors = []

    def work(n):
        try:
            for i in range(60):
                cache.put(f"Sentence {n}-{i}.", "ES", f"Frase {n}-{i}.", "local")
                cache.put("Shared line.", "ES", f"Común {n}", "local")
                assert cache.get(f"Sentence {n}-{i}.", "ES")[0] == f"Frase {n}-{i}."
                assert cache.get("Shared line.", "ES") is not None
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not errors
    assert len(cache.rows("ES")) == 8 * 60 + 1
