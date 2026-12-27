"""Motores de OCR intercambiables.

Cada motor recibe una imagen PIL (RGB) y devuelve el texto en orden de lectura,
con una línea por renglón. Se configuran con una "spec" de texto:

    tesseract                 -> valores por defecto
    tesseract:psm=11,scale=3  -> opciones separadas por comas
    rapidocr:cuda=1

Así el banco de pruebas puede comparar variantes del mismo motor sin tocar código.
Para añadir un motor (p. ej. Windows.Media.Ocr en el port a Windows) basta con
crear una subclase de Engine y registrarla en ENGINES.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps


# --------------------------------------------------------------------------- #
# Utilidades comunes
# --------------------------------------------------------------------------- #

@dataclass
class TextBox:
    text: str
    x: float
    y: float
    w: float
    h: float


def boxes_to_text(boxes: list[TextBox]) -> str:
    """Ordena cajas detectadas en orden de lectura (renglones de arriba abajo,
    y dentro de cada renglón de izquierda a derecha)."""
    boxes = [b for b in boxes if b.text.strip()]
    if not boxes:
        return ""
    med_h = float(np.median([b.h for b in boxes]))
    boxes.sort(key=lambda b: b.y + b.h / 2)
    lines: list[list[TextBox]] = []
    line_cy: list[float] = []
    for b in boxes:
        cy = b.y + b.h / 2
        if lines and abs(cy - line_cy[-1]) < 0.5 * med_h:
            lines[-1].append(b)
            n = len(lines[-1])
            line_cy[-1] = line_cy[-1] + (cy - line_cy[-1]) / n
        else:
            lines.append([b])
            line_cy.append(cy)
    return "\n".join(" ".join(b.text.strip() for b in sorted(ln, key=lambda b: b.x)) for ln in lines)


def poly_to_box(text: str, poly) -> TextBox:
    p = np.asarray(poly, dtype=float).reshape(-1, 2)
    x0, y0 = p.min(axis=0)
    x1, y1 = p.max(axis=0)
    return TextBox(text, x0, y0, x1 - x0, y1 - y0)


def upscale(img: Image.Image, scale: float) -> Image.Image:
    if scale == 1:
        return img
    return img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)


def otsu(gray: np.ndarray) -> np.ndarray:
    hist = np.bincount(gray.ravel(), minlength=256).astype(float)
    total = gray.size
    omega = np.cumsum(hist) / total
    mu = np.cumsum(hist * np.arange(256)) / total
    mu_t = mu[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        sigma_b = (mu_t * omega - mu) ** 2 / (omega * (1 - omega))
    t = int(np.nanargmax(sigma_b))
    return ((gray > t) * 255).astype(np.uint8)


def _installed(*modules: str) -> bool:
    """Comprueba si un paquete está instalado sin importarlo (importar Paddle tarda segundos)."""
    import importlib.util

    return all(importlib.util.find_spec(m) is not None for m in modules)


def _typed(v: str):
    """'0.3' -> 0.3, '2' -> 2, 'true' -> True; el resto queda como texto."""
    low = v.lower()
    if low in {"true", "false"}:
        return low == "true"
    for t in (int, float):
        try:
            return t(v)
        except ValueError:
            pass
    return v


def _bool(v) -> bool:
    return str(v).lower() in {"1", "true", "yes", "si", "sí", "on"}


# --------------------------------------------------------------------------- #
# Motores
# --------------------------------------------------------------------------- #

class Engine:
    name = "base"

    def __init__(self, **opts):
        self.opts = opts

    @classmethod
    def available(cls) -> tuple[bool, str]:
        return True, ""

    def recognize(self, img: Image.Image) -> str:  # pragma: no cover
        raise NotImplementedError


class TesseractEngine(Engine):
    """Tesseract (LSTM). Opciones:
    psm   modo de segmentación (6 = bloque uniforme, 4 = columnas, 11 = texto disperso)
    scale factor de ampliación previo (el texto del juego es pequeño)
    invert invertir si el fondo es oscuro: auto|1|0
    bin   binarizar con Otsu: 0|1
    lang  idioma de tessdata (eng)
    """

    name = "tesseract"

    def __init__(self, psm=6, scale=2, invert="auto", bin=0, lang="eng", **opts):
        super().__init__(**opts)
        import pytesseract

        self._tess = pytesseract
        self.psm = int(psm)
        self.scale = float(scale)
        self.invert = str(invert)
        self.bin = _bool(bin)
        self.lang = lang

    @classmethod
    def available(cls):
        if not shutil.which("tesseract"):
            return False, "binario 'tesseract' no encontrado"
        if not _installed("pytesseract"):
            return False, "falta el paquete pytesseract"
        return True, ""

    def preprocess(self, img: Image.Image) -> Image.Image:
        g = ImageOps.grayscale(upscale(img, self.scale))
        arr = np.asarray(g)
        inv = arr.mean() < 128 if self.invert == "auto" else _bool(self.invert)
        if inv:  # Tesseract rinde mejor con texto oscuro sobre fondo claro
            arr = 255 - arr
        if self.bin:
            arr = otsu(arr)
        return Image.fromarray(arr)

    def recognize(self, img: Image.Image) -> str:
        cfg = f"--oem 1 --psm {self.psm}"
        txt = self._tess.image_to_string(self.preprocess(img), lang=self.lang, config=cfg)
        return "\n".join(ln.strip() for ln in txt.splitlines() if ln.strip())


class RapidOCREngine(Engine):
    """RapidOCR: modelos PP-OCR de Paddle exportados a ONNX. Ligero, sin
    dependencia de PaddlePaddle; buen candidato para distribuir. Opciones:
    scale ampliación previa
    cls   clasificador de orientación (innecesario para texto horizontal): 0|1
    cuda  usar onnxruntime-gpu: 0|1
    score umbral mínimo de confianza (0.5)
    merge fusionar cajas solapadas del mismo renglón y releerlo entero: 1|0
          (el detector a veces parte un renglón en trozos que se pisan y
          duplica letras: "Accept t Quest")
    merge_gap  separación máxima (en alturas de renglón) para unir cajas (1.0);
          más baja separa columnas y pestañas en pantallas completas
    Det.* / Rec.* / Global.* / EngineConfig.*  cualquier parámetro de
          rapidocr/config.yaml, p. ej. Det.box_thresh=0.3, Det.model_type=medium,
          EngineConfig.onnxruntime.intra_op_num_threads=4 (hilos; por defecto,
          uno por núcleo físico: ver limit_threads)
    """

    name = "rapidocr"

    def __init__(self, scale=1, cls=0, cuda=0, score=0.5, merge=1, merge_gap=1.0, **opts):
        super().__init__(**opts)
        from rapidocr import RapidOCR

        self.merge_gap = float(merge_gap)
        self.scale = float(scale)
        self.merge = _bool(merge)
        self.score = float(score)
        self.use_cls = _bool(cls)
        params = {
            "Global.use_cls": _bool(cls),
            "Global.text_score": float(score),
            "Global.log_level": "error",  # sin avisos de "detection result is empty"
            "EngineConfig.onnxruntime.use_cuda": _bool(cuda),
        }
        # Cualquier clave de rapidocr/config.yaml con punto pasa tal cual:
        # rapidocr:Det.box_thresh=0.3,Det.model_type=medium
        import rapidocr as R

        enums = {"model_type": R.ModelType, "ocr_version": R.OCRVersion, "engine_type": R.EngineType}
        langs = {"Det": R.LangDet, "Rec": R.LangRec, "Cls": R.LangCls}
        for k, v in opts.items():
            if "." not in k:
                continue
            section, _, field = k.rpartition(".")
            if field in enums:
                params[k] = enums[field](v)
            elif field == "lang_type" and section in langs:
                params[k] = langs[section](v)
            else:
                params[k] = _typed(v)
        self.ocr = RapidOCR(params=params)

    @classmethod
    def available(cls):
        if not _installed("rapidocr", "onnxruntime"):
            return False, "falta el paquete rapidocr"
        return True, ""

    def recognize(self, img: Image.Image) -> str:
        return boxes_to_text(self.recognize_boxes(img))

    def recognize_boxes(self, img: Image.Image) -> list[TextBox]:
        """Renglones leídos con su caja, en píxeles de la imagen original."""
        # RapidOCR trata los ndarray como BGR (convención de OpenCV).
        arr = np.ascontiguousarray(np.asarray(upscale(img, self.scale))[:, :, ::-1])
        k = 1 / self.scale
        # Ojo: RapidOCR recuerda use_det/use_cls/use_rec entre llamadas; pasarlos siempre.
        if not self.merge:
            res = self.ocr(arr, use_det=True, use_cls=self.use_cls, use_rec=True)
            if not res.txts:
                return []
            out = [poly_to_box(t, b) for t, b in zip(res.txts, res.boxes)]
        else:
            det = self.ocr(arr, use_det=True, use_cls=False, use_rec=False)
            if det.boxes is None or len(det.boxes) == 0:
                return []
            lines = merge_line_boxes([poly_to_box("", b) for b in det.boxes], self.merge_gap)
            H, W = arr.shape[:2]
            crops = []
            for b in lines:  # sin margen extra: las cajas del detector ya vienen ampliadas
                x0, y0 = max(0, int(b.x)), max(0, int(b.y))
                x1, y1 = min(W, int(b.x + b.w + 1)), min(H, int(b.y + b.h + 1))
                crops.append(np.ascontiguousarray(arr[y0:y1, x0:x1]))
            rec = self.ocr.recognize_txt(crops)  # todos los renglones en un solo lote
            out = [TextBox(t, b.x, b.y, b.w, b.h)
                   for b, t, s in zip(lines, rec.txts, rec.scores) if s >= self.score and t.strip()]
        for b in out:
            b.x, b.y, b.w, b.h = b.x * k, b.y * k, b.w * k, b.h * k
        return out


def merge_line_boxes(boxes: list[TextBox], gap: float = 1.0) -> list[TextBox]:
    """Une cajas del mismo renglón que se solapan o están separadas menos de
    `gap` veces la altura del texto. Devuelve una caja por segmento de renglón."""
    if not boxes:
        return []
    boxes = sorted(boxes, key=lambda b: (b.y + b.h / 2, b.x))
    merged: list[TextBox] = []
    for b in sorted(boxes, key=lambda b: b.x):
        cy = b.y + b.h / 2
        for m in merged:
            mcy = m.y + m.h / 2
            h = max(m.h, b.h)
            # Alturas parecidas: un icono (45 px) junto a un texto (17 px) no es el mismo renglón.
            same_line = abs(cy - mcy) < 0.5 * min(m.h, b.h) and max(m.h, b.h) < 1.6 * min(m.h, b.h)
            close = b.x <= m.x + m.w + gap * h
            if same_line and close:
                x0, y0 = min(m.x, b.x), min(m.y, b.y)
                x1, y1 = max(m.x + m.w, b.x + b.w), max(m.y + m.h, b.y + b.h)
                m.x, m.y, m.w, m.h = x0, y0, x1 - x0, y1 - y0
                break
        else:
            merged.append(TextBox("", b.x, b.y, b.w, b.h))
    return merged


class PaddleOCREngine(Engine):
    """PaddleOCR 3.x (PaddlePaddle). Instalar con: uv sync --extra paddle
    Opciones:
    scale ampliación previa
    gpu   0|1 (requiere paddlepaddle-gpu)
    merge fusionar cajas del mismo renglón y releerlo entero: 1|0
          (el detector parte palabras: "Inve ntory")
    det   modelo de detección (PP-OCRv5_server_det | PP-OCRv5_mobile_det)
    rec   modelo de reconocimiento (en_PP-OCRv5_mobile_rec)
    """

    name = "paddleocr"

    def __init__(self, scale=1, gpu=0, merge=1, score=0.5,
                 det="PP-OCRv5_server_det", rec="en_PP-OCRv5_mobile_rec", **opts):
        super().__init__(**opts)
        import os

        os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        import paddleocr

        self.scale = float(scale)
        self.merge = _bool(merge)
        self.score = float(score)
        # oneDNN falla en CPU con los modelos PP-OCRv5 ("ConvertPirAttribute2RuntimeAttribute")
        common = dict(device="gpu" if _bool(gpu) else "cpu", enable_mkldnn=False)
        if self.merge:
            self.det = paddleocr.TextDetection(model_name=det, **common)
            self.rec = paddleocr.TextRecognition(model_name=rec, **common)
        else:
            self.ocr = paddleocr.PaddleOCR(
                text_detection_model_name=det,
                text_recognition_model_name=rec,
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=False,
                **common,
            )

    @classmethod
    def available(cls):
        if not _installed("paddleocr", "paddle"):
            return False, "no instalado (uv sync --extra paddle)"
        return True, ""

    def recognize(self, img: Image.Image) -> str:
        bgr = np.ascontiguousarray(np.asarray(upscale(img, self.scale))[:, :, ::-1])
        if not self.merge:
            boxes: list[TextBox] = []
            for r in self.ocr.predict(bgr):
                for t, poly in zip(r["rec_texts"], r["rec_polys"]):
                    boxes.append(poly_to_box(t, poly))
            return boxes_to_text(boxes)

        polys = [p for r in self.det.predict(bgr) for p in r["dt_polys"]]
        if not polys:
            return ""
        lines = merge_line_boxes([poly_to_box("", p) for p in polys])
        H, W = bgr.shape[:2]
        crops = [np.ascontiguousarray(bgr[max(0, int(b.y)):min(H, int(b.y + b.h + 1)),
                                          max(0, int(b.x)):min(W, int(b.x + b.w + 1))]) for b in lines]
        out = []
        for b, r in zip(lines, self.rec.predict(crops)):
            if r["rec_score"] >= self.score and r["rec_text"].strip():
                out.append(TextBox(r["rec_text"], b.x, b.y, b.w, b.h))
        return boxes_to_text(out)


ENGINES: dict[str, type[Engine]] = {
    e.name: e for e in (TesseractEngine, RapidOCREngine, PaddleOCREngine)
}


def parse_spec(spec: str) -> tuple[str, dict[str, str]]:
    name, _, rest = spec.partition(":")
    opts = {}
    for kv in filter(None, rest.split(",")):
        k, _, v = kv.partition("=")
        opts[k.strip()] = v.strip()
    return name.strip(), opts


def with_defaults(spec: str, defaults: dict) -> str:
    """Añade opciones a una spec sin pisar las que ya trae:
    with_defaults("rapidocr:score=0.6", {"score": 0.5, "cls": 0}) -> "rapidocr:score=0.6,cls=0"."""
    _name, opts = parse_spec(spec)
    extra = [f"{k}={v}" for k, v in defaults.items() if k not in opts]
    if not extra:
        return spec
    return spec + ("," if ":" in spec else ":") + ",".join(extra)


def limit_threads(spec: str, threads: int) -> str:
    """RapidOCR con `threads` hilos de onnxruntime en vez de uno por núcleo físico
    (su valor por defecto), que en cada lectura ocupan todo el procesador mientras
    dura y se lo quitan al juego. Otros motores: sin cambios."""
    if parse_spec(spec)[0] != "rapidocr" or threads <= 0:
        return spec
    return with_defaults(spec, {"EngineConfig.onnxruntime.intra_op_num_threads": int(threads),
                                "EngineConfig.onnxruntime.inter_op_num_threads": 1})


def create(spec: str) -> Engine:
    name, opts = parse_spec(spec)
    if name not in ENGINES:
        raise SystemExit(f"Motor desconocido: {name!r}. Disponibles: {', '.join(ENGINES)}")
    cls = ENGINES[name]
    ok, why = cls.available()
    if not ok:
        raise SystemExit(f"Motor {name!r} no disponible: {why}")
    return cls(**opts)
