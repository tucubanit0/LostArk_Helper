"""model_download: comprobación rápida, descarga completa, reanudación con Range y
rechazo de ficheros dañados. Todo contra un servidor HTTP local (sin internet)."""

import hashlib
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from lostark_helper import model_download as MD

BIG = os.urandom(300_000)
SMALL = b'{"add_source_bos": false, "add_source_eos": false}'


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Server:
    """Servidor de ficheros en memoria que entiende (o no) la cabecera Range."""

    def __init__(self, files: dict[str, bytes]):
        self.files = files
        self.support_range = True
        self.requests: list[tuple[str, str | None]] = []
        self.sent: dict[str, int] = {}
        srv = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                name = self.path.lstrip("/")
                rng = self.headers.get("Range")
                srv.requests.append((name, rng))
                data = srv.files.get(name)
                if data is None:
                    self.send_error(404)
                    return
                start = 0
                if rng and srv.support_range:
                    start = int(rng.split("=")[1].split("-")[0])
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                else:
                    self.send_response(200)
                body = data[start:]
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                srv.sent[name] = srv.sent.get(name, 0) + len(body)

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def server(monkeypatch):
    for k in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(k, raising=False)
    s = Server({"model.bin": BIG, "config.json": SMALL})
    files = {"config.json": (len(SMALL), sha(SMALL)), "model.bin": (len(BIG), sha(BIG))}
    monkeypatch.setattr(MD, "BASE_URL", s.url)
    monkeypatch.setattr(MD, "FILES", files)
    monkeypatch.setattr(MD, "TOTAL", sum(size for size, _ in files.values()))
    monkeypatch.setattr(MD, "FALLBACK_URL", None)       # sin respaldo: nada de internet
    yield s
    s.close()


def test_missing_segun_el_tamano(tmp_path, server):
    assert MD.missing(tmp_path) == ["config.json", "model.bin"]
    (tmp_path / "model.bin").write_bytes(BIG)
    assert MD.missing(tmp_path) == ["config.json"]
    (tmp_path / "config.json").write_bytes(SMALL + b" ")        # tamaño incorrecto
    assert MD.missing(tmp_path) == ["config.json"]
    (tmp_path / "config.json").write_bytes(SMALL)
    assert MD.missing(tmp_path) == []


def test_descarga_completa(tmp_path, server):
    dest = tmp_path / "models" / "opus-mt-en-es"
    progress = []
    MD.download(dest, lambda done, total, name: progress.append((done, total, name)))
    assert (dest / "model.bin").read_bytes() == BIG
    assert (dest / "config.json").read_bytes() == SMALL
    assert not list(dest.glob("*.part"))
    assert "CC-BY" in (dest / "LEEME.txt").read_text(encoding="utf-8")
    assert MD.missing(dest) == []
    assert progress[-1][0] == progress[-1][1] == MD.TOTAL
    assert all(a[0] <= b[0] for a, b in zip(progress, progress[1:]))     # avanza siempre
    # Una segunda llamada no descarga nada.
    n = len(server.requests)
    MD.download(dest)
    assert len(server.requests) == n


def test_reanuda_con_un_part_parcial(tmp_path, server):
    (tmp_path / "config.json").write_bytes(SMALL)                  # ya estaba
    (tmp_path / "model.bin.part").write_bytes(BIG[:100_000])       # descarga cortada
    MD.download(tmp_path)
    assert server.requests == [("model.bin", "bytes=100000-")]
    assert server.sent["model.bin"] == len(BIG) - 100_000          # solo lo que faltaba
    assert (tmp_path / "model.bin").read_bytes() == BIG


def test_servidor_sin_range_empieza_de_cero(tmp_path, server):
    server.support_range = False
    (tmp_path / "config.json").write_bytes(SMALL)
    (tmp_path / "model.bin.part").write_bytes(BIG[:100_000])
    MD.download(tmp_path)
    assert server.sent["model.bin"] == len(BIG)
    assert (tmp_path / "model.bin").read_bytes() == BIG            # sin trozos repetidos


def test_part_mas_grande_de_lo_esperado_se_descarta(tmp_path, server):
    (tmp_path / "config.json").write_bytes(SMALL)
    (tmp_path / "model.bin.part").write_bytes(b"x" * (len(BIG) + 10))
    MD.download(tmp_path)
    assert server.requests == [("model.bin", None)]
    assert (tmp_path / "model.bin").read_bytes() == BIG


def test_rechaza_si_el_sha256_no_cuadra(tmp_path, server, monkeypatch):
    files = dict(MD.FILES)
    files["model.bin"] = (len(BIG), "0" * 64)
    monkeypatch.setattr(MD, "FILES", files)
    with pytest.raises(OSError, match="model.bin"):
        MD.download(tmp_path)
    assert not (tmp_path / "model.bin").exists()
    assert not (tmp_path / "model.bin.part").exists()            # el próximo intento empieza de cero


def test_rechaza_un_part_dañado_al_reanudar(tmp_path, server):
    (tmp_path / "config.json").write_bytes(SMALL)
    (tmp_path / "model.bin.part").write_bytes(b"\0" * 100_000)    # el tamaño cuadra, el contenido no
    with pytest.raises(OSError):
        MD.download(tmp_path)
    assert not (tmp_path / "model.bin").exists()
    assert not (tmp_path / "model.bin.part").exists()


def test_cancelar(tmp_path, server):
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(MD.Cancelled):
        MD.download(tmp_path, cancel=cancel)
    assert MD.missing(tmp_path) == ["config.json", "model.bin"]


def test_si_el_origen_principal_no_esta_usa_el_respaldo(tmp_path, monkeypatch):
    """La release del modelo propio aún no existe (404): se descarga del respaldo,
    con sus propias huellas, y el modelo cuenta como completo."""
    for k in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(k, raising=False)
    principal = Server({})                                  # todo da 404
    respaldo = Server({"model.bin": BIG[::-1], "config.json": SMALL})
    try:
        monkeypatch.setattr(MD, "BASE_URL", principal.url)
        monkeypatch.setattr(MD, "FILES", {"config.json": (len(SMALL) + 1, "0" * 64), "model.bin": (len(BIG), sha(BIG))})
        monkeypatch.setattr(MD, "FALLBACK_URL", respaldo.url)
        monkeypatch.setattr(MD, "FALLBACK_FILES", {"config.json": (len(SMALL), sha(SMALL)),
                                                   "model.bin": (len(BIG), sha(BIG[::-1]))})
        MD.download(tmp_path)
        assert (tmp_path / "model.bin").read_bytes() == BIG[::-1]
        assert MD.missing(tmp_path) == []
        assert not list(tmp_path.glob("*.part"))
    finally:
        principal.close()
        respaldo.close()
