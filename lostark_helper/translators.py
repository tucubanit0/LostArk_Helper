"""Traductores con respaldo en cadena.

Por defecto todo es gratis y sin cuenta: `local` (modelo Opus-MT en tu PC, sin
internet ni tokens) y, si el modelo no está descargado, `google` (web, sin clave).
DeepL y Claude son opcionales: solo se usan si el jugador pone su propia clave.

Cada traductor declara si está disponible; la cadena salta los que no lo están
y, si uno falla, prueba el siguiente.
"""

from __future__ import annotations

import json
import os
import re
import threading
import urllib.parse
import urllib.request

from .config import MODELS_DIR, ROOT
from .glossary import Glossary


class TranslateError(RuntimeError):
    pass


class Translator:
    name = "base"

    def available(self) -> bool:
        return True

    def translate(self, text: str, context: list[str]) -> str:  # pragma: no cover
        raise NotImplementedError

    def translate_many(self, texts: list[str]) -> list[str]:
        """Varios textos sueltos (modo pantalla). Los motores que pueden, en lote."""
        return [self.translate(t, []) for t in texts]

    def warmup(self) -> None:
        """Carga lo pesado por adelantado (en segundo plano al arrancar)."""


def _http_json(url: str, data: dict | None = None, headers: dict | None = None, timeout: float = 8.0):
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"User-Agent": "lostark-traductor/0.1", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise TranslateError(f"HTTP {e.code}: {e.read()[:200]!r}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise TranslateError(str(e)) from e


# --------------------------------------------------------------------------- #

class DeepLTranslator(Translator):
    """API de DeepL (clave en DEEPL_API_KEY; las gratuitas terminan en ':fx').
    El glosario del proyecto se sube a DeepL la primera vez y cada vez que cambia
    (el id se guarda en data/deepl_glossary.json)."""

    name = "deepl"

    def __init__(self, source: str, target: str, glossary: Glossary | None = None):
        self.key = os.environ.get("DEEPL_API_KEY", "")
        self.source, self.target, self.glossary = source, target, glossary
        self._glossary_id: str | None = None
        self._glossary_tried = False

    def available(self) -> bool:
        return bool(self.key)

    @property
    def _host(self):
        return "api-free.deepl.com" if self.key.endswith(":fx") else "api.deepl.com"

    def _ensure_glossary(self) -> str | None:
        if self._glossary_tried or not self.glossary or not self.glossary.tsv():
            return self._glossary_id
        self._glossary_tried = True
        store = ROOT / "data" / "deepl_glossary.json"
        try:
            saved = json.loads(store.read_text()) if store.exists() else {}
        except ValueError:
            saved = {}
        if saved.get("digest") == self.glossary.digest and saved.get("id"):
            self._glossary_id = saved["id"]
            return self._glossary_id
        try:
            r = _http_json(f"https://{self._host}/v2/glossaries", {
                "name": f"lostark-{self.glossary.digest}", "source_lang": self.source.lower(),
                "target_lang": self.target.lower(), "entries": self.glossary.tsv(), "entries_format": "tsv"},
                {"Authorization": f"DeepL-Auth-Key {self.key}"})
            self._glossary_id = r["glossary_id"]
            store.parent.mkdir(exist_ok=True)
            store.write_text(json.dumps({"digest": self.glossary.digest, "id": self._glossary_id}))
            if saved.get("id"):   # borrar el glosario viejo (DeepL limita cuántos hay)
                try:
                    req = urllib.request.Request(f"https://{self._host}/v2/glossaries/{saved['id']}", method="DELETE",
                                                 headers={"Authorization": f"DeepL-Auth-Key {self.key}"})
                    urllib.request.urlopen(req, timeout=8).close()
                except Exception:  # noqa: BLE001
                    pass
        except Exception as e:  # noqa: BLE001 - sin glosario se traduce igual
            print("Aviso: no se pudo subir el glosario a DeepL:", e)
        return self._glossary_id

    def translate(self, text, context):
        data = {"text": text, "source_lang": self.source, "target_lang": self.target}
        if context:
            data["context"] = "\n".join(context)  # no se traduce ni se cobra
        gid = self._ensure_glossary()
        if gid:
            data["glossary_id"] = gid
        r = _http_json(f"https://{self._host}/v2/translate", data,
                       {"Authorization": f"DeepL-Auth-Key {self.key}"})
        return r["translations"][0]["text"]


class ClaudeTranslator(Translator):
    """Claude vía el SDK oficial (opcional, de pago). Credenciales: ANTHROPIC_API_KEY.

    Para gastar poco: modelo Haiku por defecto, sin razonamiento, y en cada
    petición solo los términos del glosario que aparecen en el texto. En el modo
    pantalla todos los bloques van en UNA petición (lista JSON de entrada y de
    salida); si la respuesta no se entiende o no cuadra, se traducen uno a uno."""

    name = "claude"

    def __init__(self, glossary: Glossary, target: str, model: str, effort: str, client=None):
        self.glossary, self.target, self.model, self.effort = glossary, target, model, effort
        self._client = client      # se crea al primer uso (las pruebas inyectan uno falso)

    def available(self) -> bool:
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))

    def _system(self) -> str:
        lang = {"ES": "Spanish (Spain)"}.get(self.target.upper(), self.target)
        return (
            f"You translate in-game text from the MMORPG Lost Ark from English into {lang} "
            "for a player who reads it in a live overlay.\n"
            "- Reply with the translation only: no quotes, notes or alternatives.\n"
            "- Keep the tone and register of the speaker (archaic, playful, formal...).\n"
            "- The text comes from OCR and may contain small recognition errors; "
            "translate what was clearly meant.\n"
            "- Keep numbers, item quantities and key names like [G] unchanged."
        )

    def _ask(self, content: str, max_tokens: int = 1000, timeout: float | None = None,
             output_format: dict | None = None):
        """Una petición a la API. Devuelve (texto de la respuesta, stop_reason)."""
        import anthropic

        if self._client is None:
            self._client = anthropic.Anthropic(timeout=20.0, max_retries=1)
        client = self._client
        if timeout and hasattr(client, "with_options"):
            client = client.with_options(timeout=timeout)
        output_config = {"effort": self.effort}
        if output_format:
            output_config["format"] = output_format
        params = dict(model=self.model, max_tokens=max_tokens, system=self._system(),
                      output_config=output_config, messages=[{"role": "user", "content": content}])
        try:
            if "haiku" in self.model:
                # Haiku: sin razonamiento (menos tokens de salida); no tiene respaldo en servidor.
                resp = client.messages.create(thinking={"type": "disabled"}, **params)
            else:
                resp = client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params)
        except anthropic.APIConnectionError as e:
            raise TranslateError(f"sin conexión: {e}") from e
        except anthropic.APIStatusError as e:
            raise TranslateError(f"API {e.status_code}: {e.message}") from e
        if resp.stop_reason == "refusal":
            raise TranslateError("el modelo rechazó la petición")
        return "".join(b.text for b in resp.content if b.type == "text").strip(), resp.stop_reason

    def translate(self, text, context):
        parts = []
        g = self.glossary.relevant(text).as_prompt()
        if g:
            parts.append(g)
        if context:
            parts.append("Previous lines (context only, do not translate):\n" + "\n".join(context))
        parts.append(("Translate:\n" if parts else "") + text)
        out, _ = self._ask("\n\n".join(parts))
        if not out:
            raise TranslateError("respuesta vacía")
        return out

    # Salida del lote: un objeto con la lista de traducciones (structured outputs).
    _BATCH_FORMAT = {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {"translations": {"type": "array", "items": {"type": "string"}}},
            "required": ["translations"],
            "additionalProperties": False,
        },
    }

    def translate_many(self, texts):
        """Todos los textos en una sola petición (modo pantalla: hasta ~60 bloques)."""
        if len(texts) <= 1:
            return [self.translate(t, []) for t in texts]
        parts = []
        g = self.glossary.relevant("\n".join(texts)).as_prompt()
        if g:
            parts.append(g)
        parts.append(
            f"Translate each of these {len(texts)} texts separately: they are independent labels, "
            "titles and paragraphs from one game screen (menus, quest windows, tooltips). "
            f'Reply with a JSON object {{"translations": [...]}} holding exactly {len(texts)} '
            "strings, one per text and in the same order.\n\n"
            + json.dumps(texts, ensure_ascii=False, indent=0))
        # Salida esperada: ~1/3 de token por carácter de entrada; se deja el triple (y el JSON).
        max_tokens = min(16000, 1024 + sum(len(t) for t in texts))
        out, stop = self._ask("\n\n".join(parts), max_tokens=max_tokens,
                              timeout=20.0 + 0.5 * len(texts), output_format=self._BATCH_FORMAT)
        res = _parse_batch(out, len(texts)) if stop in ("end_turn", "stop_sequence", None) else None
        if res is None:   # no se entiende, está cortada o no cuadra: uno a uno
            print(f"Aviso: Claude no devolvió las {len(texts)} traducciones del lote "
                  f"({stop}); se piden una a una")
            return [self.translate(t, []) for t in texts]
        # Alguna vacía: solo esa, aparte.
        return [r if r else self.translate(t, []) for t, r in zip(texts, res)]


def _parse_batch(out: str, n: int) -> list[str] | None:
    """Lista de n traducciones a partir de la respuesta del lote, o None si no cuadra.
    Admite {"translations": [...]} o una lista JSON, con o sin bloque ```json."""
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", out.strip())
    data = None
    for cand in (s, s[s.find("{"):s.rfind("}") + 1], s[s.find("["):s.rfind("]") + 1]):
        try:
            data = json.loads(cand)
            break
        except ValueError:
            continue
    if isinstance(data, dict):
        data = data.get("translations")
    if not isinstance(data, list) or len(data) != n or not all(isinstance(x, str) for x in data):
        return None
    return [x.strip() for x in data]


class LocalTranslator(Translator):
    """Traducción en tu PC con un modelo Opus-MT (Helsinki-NLP, CC-BY 4.0) en
    formato CTranslate2. Gratis, sin internet, sin límites: el motor por defecto.

    Descarga: python -m lostark_helper modelo   (~470 MB, una sola vez)
    ~130 ms por frase de diálogo en CPU."""

    name = "local"

    def __init__(self, model: str, threads: int = 4):
        self.path = MODELS_DIR / model
        self.threads = threads
        self._tr = self._src = self._tgt = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        try:
            import ctranslate2  # noqa: F401
            import sentencepiece  # noqa: F401
        except ImportError:
            return False
        return (self.path / "model.bin").exists()

    def _load(self):
        import ctranslate2
        import sentencepiece as spm

        # Todo se carga desde memoria: en Windows SentencePiece/CTranslate2 no abren
        # rutas con acentos ("C:\\Users\\José\\…", "Vídeos").
        files = {n: (self.path / n).read_bytes() for n in ("config.json", "model.bin", "shared_vocabulary.json")
                 if (self.path / n).exists()}
        self._tr = ctranslate2.Translator(self.path.name, device="cpu", compute_type="int8",
                                          inter_threads=1, intra_threads=self.threads, files=files)
        del files
        self._src = spm.SentencePieceProcessor(model_proto=(self.path / "source.spm").read_bytes())
        self._tgt = spm.SentencePieceProcessor(model_proto=(self.path / "target.spm").read_bytes())

    def warmup(self) -> None:
        with self._lock:
            if self._tr is None:
                self._load()

    def translate(self, text, context):
        return self.translate_many([text])[0]

    _NORM = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})

    def translate_many(self, texts):
        # El vocabulario del modelo no tiene comillas tipográficas: "Beatrice’s" salía "⁇".
        texts = [t.translate(self._NORM) for t in texts]
        # Frase a frase: los modelos Marian se saltan o repiten frases si van juntas.
        # Las cadenas "A > B > C" (órdenes, rutas de menú) van por trozos: el modelo
        # se come los ">" si van juntas.
        split = []
        for t in texts:
            parts = []
            for seg in re.split(r"\s+[>→]\s+", t.strip()):
                parts += [x for x in re.split(r"(?<=[.!?…])\s+", seg) if x] or [seg]
                parts.append(None)          # marca de separador
            split.append(parts[:-1] or [t])
        flat = [x for sents in split for x in sents if x is not None]
        with self._lock:
            if self._tr is None:
                self._load()
            batch = [self._src.encode(x, out_type=str) + ["</s>"] for x in flat]
            res = self._tr.translate_batch(batch, beam_size=2, no_repeat_ngram_size=4, max_batch_size=32,
                                           max_decoding_length=min(256, 2 * max(map(len, batch)) + 10))
        outs = iter(self._tgt.decode(r.hypotheses[0]).replace("⁇", "").replace("  ", " ").strip() for r in res)
        result = []
        for sents in split:
            out = " ".join(" > " if x is None else next(outs) for x in sents)
            result.append(re.sub(r"\s*>\s*", " > ", out).strip() if None in sents else out)
        return result


class GoogleTranslator(Translator):
    """Endpoint web gratuito de Google Translate (no oficial; sin clave).
    Puede limitar o cambiar sin aviso: último recurso."""

    name = "google"

    def __init__(self, source: str, target: str):
        self.source, self.target = source.lower(), target.lower()

    def translate(self, text, context):
        q = urllib.parse.urlencode({"client": "gtx", "sl": self.source, "tl": self.target,
                                    "dt": "t", "q": text})
        r = _http_json(f"https://translate.googleapis.com/translate_a/single?{q}")
        return "".join(seg[0] for seg in r[0] if seg and seg[0])


# --------------------------------------------------------------------------- #

class GlossaryWrapper(Translator):
    """Aplica el glosario a un traductor que no lo admite (local, Google)."""

    def __init__(self, inner: Translator, glossary: Glossary):
        self.inner, self.glossary = inner, glossary
        self.name = inner.name

    def available(self) -> bool:
        return self.inner.available()

    def warmup(self) -> None:
        self.inner.warmup()

    def translate(self, text, context):
        return self.translate_many([text])[0]

    def translate_many(self, texts):
        out: list[str | None] = [self.glossary.exact(t) for t in texts]
        todo = [i for i, o in enumerate(out) if o is None]
        # Hasta tres intentos por frase: con términos y números protegidos; si el
        # traductor se come alguna marca, solo con los términos; y si aún falta
        # alguna, sin marcas (mejor una traducción sin glosario que un dato perdido).
        for numbers, marks in ((True, True), (False, True), (False, False)):
            if not todo:
                break
            prot = [self.glossary.protect(texts[i], numbers=numbers) if marks else (texts[i], [])
                    for i in todo]
            res = self.inner.translate_many([p for p, _ in prot])
            retry = []
            for i, (_, found), r in zip(todo, prot, res):
                if found and self.glossary.missing_marks(r, found):
                    retry.append(i)
                    continue
                out[i] = self.glossary.restore(r, found)
            todo = retry
        return out


class TranslatorChain:
    def __init__(self, translators: list[Translator]):
        self.translators = [t for t in translators if t.available()]
        self.last_errors: dict[str, str] = {}

    @property
    def names(self) -> list[str]:
        return [t.name for t in self.translators]

    def warmup(self) -> None:
        for t in self.translators:
            try:
                t.warmup()
            except Exception as e:  # noqa: BLE001
                print(f"Aviso: no se pudo precargar {t.name}: {e}")

    def translate(self, text: str, context: list[str]) -> tuple[str, str]:
        self.last_errors = {}
        for t in self.translators:
            try:
                return t.translate(text, context), t.name
            except Exception as e:  # noqa: BLE001 - cualquier fallo -> siguiente motor
                self.last_errors[t.name] = str(e)
        detail = "; ".join(f"{k}: {v}" for k, v in self.last_errors.items())
        raise TranslateError(f"ningún traductor respondió: {detail}" if detail else "no hay ningún traductor disponible")

    def translate_many(self, texts: list[str]) -> list[tuple[str, str]]:
        """Lote para el modo pantalla: el primer motor que responda al lote entero;
        si todos fallan en lote, frase a frase por la cadena normal."""
        self.last_errors = {}
        for t in self.translators:
            try:
                res = t.translate_many(texts)
                if len(res) != len(texts):
                    raise TranslateError(f"{len(res)} traducciones para {len(texts)} textos")
                return [(x, t.name) for x in res]
            except Exception as e:  # noqa: BLE001
                self.last_errors[t.name] = str(e)
        out = []
        for x in texts:
            try:
                out.append(self.translate(x, []))
            except TranslateError:
                out.append(("", ""))
        return out


def build_chain(cfg: dict, glossary: Glossary) -> TranslatorChain:
    tc = cfg["translate"]
    makers = {
        "deepl": lambda: DeepLTranslator(tc["source"], tc["target"], glossary),
        "claude": lambda: ClaudeTranslator(glossary, tc["target"], tc["claude_model"], tc["claude_effort"]),
        "local": lambda: GlossaryWrapper(LocalTranslator(tc["local_model"], threads=tc.get("threads") or 4), glossary),
        "google": lambda: GlossaryWrapper(GoogleTranslator(tc["source"], tc["target"]), glossary),
    }
    return TranslatorChain([makers[n]() for n in tc["order"] if n in makers])
