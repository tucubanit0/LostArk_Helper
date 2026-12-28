"""Configuración común de la batería de pruebas.

- Qt sin pantalla (QT_QPA_PLATFORM=offscreen, aunque el entorno diga otra cosa)
  antes de que nada importe PySide6.
- LOSTARK_MODELS apunta al modelo de traducción local si no está ya definida
  (config.MODELS_DIR se lee al importar lostark_helper.config). Las pruebas que
  necesitan el modelo se saltan si no está.
- Fixtures caras (motores de OCR, traductor local, QApplication) con alcance de
  sesión: se cargan una sola vez.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"      # siempre: las pruebas no abren ventanas

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
FIXTURES = TESTS_DIR / "fixtures"
DEFAULT_MODELS = ROOT / "models"             # el modelo no se versiona: models/opus-mt-en-es (python -m lostark_helper modelo)
os.environ.setdefault("LOSTARK_MODELS", str(DEFAULT_MODELS))
MODELS_DIR = Path(os.environ["LOSTARK_MODELS"])
LOCAL_MODEL = "opus-mt-en-es"

if str(ROOT) not in sys.path:      # por si se lanza `pytest` en vez de `python -m pytest`
    sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402


def model_available() -> bool:
    return (MODELS_DIR / LOCAL_MODEL / "model.bin").exists()


# --------------------------------------------------------------------- fixtures
@pytest.fixture(scope="session")
def glossary():
    """El glosario real del proyecto (glosario/glosario.csv)."""
    from lostark_helper.glossary import Glossary

    g = Glossary.load()
    assert g.terms, "no se pudo leer glosario/glosario.csv"
    return g


@pytest.fixture(scope="session")
def ocr_fast():
    """El OCR del modo diálogo (config.OCR_FAST)."""
    from lostark_helper import config, engines

    return engines.create(config.OCR_FAST)


@pytest.fixture(scope="session")
def ocr_screen():
    """El OCR del modo pantalla (config.OCR_SCREEN)."""
    from lostark_helper import config, engines

    return engines.create(config.OCR_SCREEN)


@pytest.fixture(scope="session")
def local_translator():
    """Traductor local real (Opus-MT). Se salta si el modelo no está."""
    if not model_available():
        pytest.skip(f"modelo de traducción no disponible en {MODELS_DIR / LOCAL_MODEL} (variable LOSTARK_MODELS)")
    from lostark_helper.translators import LocalTranslator

    t = LocalTranslator(LOCAL_MODEL)
    if not t.available():
        pytest.skip("faltan ctranslate2/sentencepiece o el modelo")
    t.warmup()
    return t


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])
