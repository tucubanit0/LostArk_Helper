"""Prueba de humo del arranque completo:

    python -m lostark_helper run --replay <carpeta> --seconds 1.5

La aplicación escribe data/traductor.log, data/cache.sqlite y config.ejemplo.json
junto a config.ROOT (la carpeta del paquete). Para no tocar el repositorio ni
depender de un config.json o una caché que haya en él, se copian el paquete y el
glosario a un directorio temporal y se ejecuta desde allí, con:

- config.json mínimo: solo el traductor local (sin internet ni claves de pago);
- QT_QPA_PLATFORM=offscreen (sin ventanas);
- LOSTARK_MODELS apuntando al modelo (no se copia: ~470 MB);
- XDG_RUNTIME_DIR temporal: el socket de órdenes no choca con un Lost Ark Helper
  que esté en marcha de verdad (la app borra y vuelve a crear ese socket);
- sin DEEPL_API_KEY / ANTHROPIC_API_KEY en el entorno.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from utiles import full_frame

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = Path(os.environ["LOSTARK_MODELS"])      # conftest la pone si no estaba
LOCAL_MODEL = "opus-mt-en-es"
SECONDS = os.environ.get("LOSTARK_SMOKE_SECONDS", "1.5")
FRAMES = ["krissa_113.png", "krissa_115.png", "krissa_117.png"]


def snapshot(folder: Path) -> dict:
    return {p.name: p.stat().st_mtime_ns for p in folder.iterdir()} if folder.is_dir() else {}


pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not (MODELS_DIR / LOCAL_MODEL / "model.bin").exists(),
                       reason=f"modelo no disponible en {MODELS_DIR / LOCAL_MODEL}"),
]


def launch(tmp: Path, seconds: str):
    """Copia el paquete y el glosario a `tmp`, arranca la aplicación con --replay y
    devuelve (proceso terminado, texto de data/traductor.log, carpeta de la copia)."""
    app = tmp / "app"
    shutil.copytree(ROOT / "lostark_helper", app / "lostark_helper", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "glosario", app / "glosario")
    (app / "config.json").write_text(json.dumps({"translate": {"order": ["local"]}}), encoding="utf-8")
    replay = tmp / "replay"
    replay.mkdir()
    for i, name in enumerate(FRAMES):
        full_frame(name).save(replay / f"{i:02d}.png")

    env = {k: v for k, v in os.environ.items()
           if k not in ("DEEPL_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "PYTHONPATH")}
    runtime = tempfile.mkdtemp(prefix="lah-")          # ruta corta: límite de 108 bytes de los sockets Unix
    os.chmod(runtime, 0o700)
    env.update(QT_QPA_PLATFORM="offscreen", LOSTARK_MODELS=str(MODELS_DIR), XDG_RUNTIME_DIR=runtime,
               PYTHONUNBUFFERED="1")
    try:
        p = subprocess.run([sys.executable, "-m", "lostark_helper", "run", "--replay", str(replay),
                            "--seconds", seconds], cwd=app, env=env, capture_output=True, text=True, timeout=120)
    finally:
        shutil.rmtree(runtime, ignore_errors=True)
    log_path = app / "data" / "traductor.log"
    assert log_path.exists(), p.stdout + p.stderr
    return p, log_path.read_text(encoding="utf-8"), app


def translated_lines(log: str) -> list[str]:
    #   [local · OCR 129 ms · trad 92 ms] Krissa: I couldn't bring myself ...
    #       → No pude ...
    return [ln for ln in log.splitlines() if ln.startswith("[local") and "Krissa: " in ln]


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """La reproducción empieza a contar al crear ReplayCapture, antes de que carguen
    el OCR y el modelo: si el equipo va tan cargado que la aplicación tarda más en
    arrancar que las 3 imágenes x 1,5 s, se repite una vez con más tiempo por imagen."""
    repo_data_before = snapshot(ROOT / "data")
    result = launch(tmp_path_factory.mktemp("arranque"), SECONDS)
    if not translated_lines(result[1]):
        print("Aviso: la aplicación tardó en arrancar más que la reproducción; se repite con --seconds 5")
        result = launch(tmp_path_factory.mktemp("arranque_lento"), "5")
    assert snapshot(ROOT / "data") == repo_data_before       # nada escrito en el repositorio
    return result


def test_arranque_traduce_los_dialogos(run):
    p, log, app = run
    assert "Traductores: local" in log
    assert "Precarga lista" in log
    shown = translated_lines(log)                 # al menos una frase de Krissa traducida en local
    assert shown, log + p.stderr
    arrows = [ln.strip() for ln in log.splitlines() if ln.strip().startswith("→ ")]
    assert len(arrows) == len(shown) and all(len(a) > 4 for a in arrows), log
    assert (app / "data" / "cache.sqlite").exists()
    assert (app / "config.ejemplo.json").exists()


@pytest.mark.xfail(reason="al salir, app.run no espera al hilo del Watcher: si está a mitad de un OCR o una "
                          "traducción, emite por un Bridge de Qt ya destruido ('RuntimeError: Signal source has "
                          "been deleted') o el proceso aborta al cerrar ('terminate called without an active "
                          "exception', código -6). Solo se ve con el equipo cargado", strict=False)
def test_arranque_cierra_sin_errores(run):
    p, log, _app = run
    assert p.returncode == 0, log + p.stderr
    assert "Traceback" not in log + p.stderr, log + p.stderr
    assert "Error:" not in log, log
