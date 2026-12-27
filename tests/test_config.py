"""config: valores por defecto, config.json con solo las diferencias, .env y escalado de zonas.

config.ROOT es la raíz del proyecto: las rutas se redirigen a tmp_path para no
escribir en el repositorio."""

import json
from copy import deepcopy

import pytest

from lostark_helper import config


@pytest.fixture
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(config, "EXAMPLE_PATH", tmp_path / "config.ejemplo.json")
    monkeypatch.setattr(config, "ENV_PATH", tmp_path / ".env")
    return tmp_path


def test_load_sin_config_da_los_valores_por_defecto(paths):
    cfg = config.load()
    assert cfg == config.DEFAULTS
    cfg["overlay"]["font_size"] = 99                     # es una copia
    assert config.DEFAULTS["overlay"]["font_size"] != 99


def test_load_escribe_el_ejemplo_con_todas_las_opciones(paths):
    config.load()
    assert json.loads((paths / "config.ejemplo.json").read_text(encoding="utf-8")) == config.DEFAULTS


def test_save_guarda_solo_las_diferencias_y_load_las_fusiona(paths):
    cfg = config.load()
    cfg["overlay"]["font_size"] = 30
    cfg["region"] = [10, 20, 300, 100]
    cfg["translate"]["order"] = ["local"]
    config.save(cfg)
    saved = json.loads((paths / "config.json").read_text(encoding="utf-8"))
    assert saved == {"overlay": {"font_size": 30}, "region": [10, 20, 300, 100], "translate": {"order": ["local"]}}
    assert config.load() == cfg


def test_load_fusiona_valores_nuevos_por_defecto(paths):
    """Un config.json viejo solo con un cambio recibe el resto de opciones por defecto."""
    (paths / "config.json").write_text('{"watch": {"poll_ms": 100}}', encoding="utf-8")
    cfg = config.load()
    assert cfg["watch"]["poll_ms"] == 100
    assert cfg["watch"]["stable_ms"] == config.DEFAULTS["watch"]["stable_ms"]
    assert cfg["overlay"] == config.DEFAULTS["overlay"]


def test_save_sin_cambios_borra_config_json(paths):
    (paths / "config.json").write_text('{"overlay": {"font_size": 30}}', encoding="utf-8")
    config.save(deepcopy(config.DEFAULTS))
    assert not (paths / "config.json").exists()


def test_config_json_invalido_usa_los_valores_por_defecto(paths, capsys):
    (paths / "config.json").write_text("{esto no es json", encoding="utf-8")
    assert config.load() == config.DEFAULTS
    assert "config.json" in capsys.readouterr().out


def test_load_env_no_pisa_variables_ya_definidas(paths, monkeypatch):
    for k in ("LOSTARK_PRUEBA_A", "LOSTARK_PRUEBA_B"):
        monkeypatch.setenv(k, "")
        monkeypatch.delenv(k)        # así monkeypatch la borra al terminar
    monkeypatch.setenv("LOSTARK_PRUEBA_B", "ya estaba")
    (paths / ".env").write_text('# comentario\nLOSTARK_PRUEBA_A="valor a"\nLOSTARK_PRUEBA_B=otro\nbasura\n',
                                encoding="utf-8")
    config.load_env()
    import os
    assert os.environ["LOSTARK_PRUEBA_A"] == "valor a"
    assert os.environ["LOSTARK_PRUEBA_B"] == "ya estaba"


@pytest.mark.parametrize("game, expected", [
    ((0, 0, 1920, 1080), (450, 920, 1030, 150)),
    ((0, 0, 2560, 1440), (600, 1227, 1373, 200)),
    ((1920, 0, 2560, 1440), (2520, 1227, 1373, 200)),      # segundo monitor
    ((100, 50, 1920, 1080), (550, 970, 1030, 150)),         # ventana desplazada
])
def test_scaled_dialogo(game, expected):
    assert config.scaled(config.PRESETS["dialogo"], game) == expected


def test_scaled_franja_de_cinematica_2560():
    assert config.scaled(config.PRESETS["cine_banda"], (0, 0, 2560, 1440)) == (320, 920, 1920, 200)
