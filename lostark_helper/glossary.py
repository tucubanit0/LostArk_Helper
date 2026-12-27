"""Glosario de Lost Ark (glosario/glosario.csv).

Columnas: en, es, tipo, genero, fuente, notas  (las líneas que empiezan por # son comentarios)
- es == en  -> término que no se traduce (nombres de NPC, zonas...).
- es vacío  -> pendiente: aún no hay traducción fija; el traductor decide.
- es != en  -> traducción obligatoria.
- genero    -> m / f / mp / fp: sirve para corregir el artículo que pone el
               traductor automático ("un elenco", "una afinidad").

Cómo se aplica:
- Claude: los términos que aparecen en la frase van en la petición.
- DeepL: glosario propio de DeepL (se sube solo cuando cambia el CSV).
- Traductor local y Google (no admiten glosario): cada término se sustituye por
  una marca que el modelo copia tal cual ("ZZA") y después por la traducción
  oficial. Si el texto entero es un término (un botón, un título), se usa la
  traducción directamente.
  Un término de una sola palabra pegado a otra palabra con mayúscula que no está
  en el glosario no se sustituye: forma parte de un nombre propio o de un
  compuesto ("Mount Zagoras", "Guild Hall") que el traductor ordena mejor solo
  (con la marca salían "Montura Zagoras", "Sala Gremio").
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from .config import ROOT

GLOSSARY_PATH = ROOT / "glosario" / "glosario.csv"


@dataclass
class Term:
    en: str
    es: str
    tipo: str = ""
    notas: str = ""
    genero: str = ""
    fuente: str = ""


# Artículos y contracciones que el traductor pone delante de la marca, por género.
_ARTICLES = {
    "m": [("la", "el"), ("una", "un"), ("de la", "del"), ("a la", "al"), ("esta", "este"), ("esa", "ese")],
    "f": [("el", "la"), ("un", "una"), ("del", "de la"), ("al", "a la"), ("este", "esta"), ("ese", "esa")],
    "mp": [("las", "los"), ("unas", "unos"), ("estas", "estos")],
    "fp": [("los", "las"), ("unos", "unas"), ("estos", "estas")],
}


def _plural_word(w: str) -> str:
    if w[-1:] in "aeiouáéó":
        return w + "s"
    if w.endswith("z"):
        return w[:-1] + "ces"
    if w.endswith(("ón", "ín", "ás", "és")):
        w = w[:-2] + {"ó": "o", "í": "i", "á": "a", "é": "e"}[w[-2]] + w[-1]
    return w + "es"


def _plural(t: Term) -> Term:
    """Plural español de un término: el núcleo es la primera palabra
    ("Ascua del destino" -> "Ascuas del destino"). Los nombres no cambian."""
    if t.es == t.en or t.tipo in ("nombre", "zona", "moneda") or not t.es:
        return t
    head, _, rest = t.es.partition(" ")
    es = _plural_word(head) + (" " + rest if rest else "")
    return Term(t.en + "s", es, t.tipo, t.notas, {"m": "mp", "f": "fp"}.get(t.genero, t.genero), t.fuente)


# Palabra con mayúscula inicial (posible parte de un nombre propio) y lo que abre
# una frase o un inciso: la primera palabra de una frase lleva mayúscula sin ser un nombre.
_CAP_WORD = re.compile(r"[^\W\d_][\w'’\-]*")
_OPENERS = "\"'“‘([¡¿"
_SENTENCE_END = (".", "!", "?", ":", ";", ">", "→", "•", "…", "-", "–", "—")


def _is_cap(word: str) -> bool:
    """¿Palabra con mayúscula que puede ser parte de un nombre? Las abreviaturas
    cortas ("Lv. 318", "HP") y el pronombre "I" ("I'll") no cuentan."""
    return (bool(word) and word[0].isupper() and sum(c.isalpha() for c in word) >= 3
            and word not in ("I'll", "I've"))


def _cap_run(text: str, start: int, end: int) -> int:
    """Cuántas palabras con mayúscula seguidas (sin puntuación entre medias) forman
    la racha que contiene text[start:end]."""
    def cap(tok: str) -> bool:
        return tok[:1].isupper() and bool(_CAP_WORD.fullmatch(tok))

    n = 1
    if text[:start][-1:].isspace():
        for tok in reversed(text[:start].split()):
            if not cap(tok):
                break
            n += 1
    if text[end:][:1].isspace():
        for tok in text[end:].split():
            w = _CAP_WORD.match(tok)
            if not (tok[:1].isupper() and w):
                break
            n += 1
            if w.end() < len(tok):     # "Services." cuenta, pero la puntuación corta la racha
                break
    return n


_TIME = re.compile(r"\d{1,2}:\d{2}")


def _placeholder(i: int) -> str:
    """ZZA, ZZB, …, ZZZ, ZYA…: palabras inventadas que el modelo copia sin tocarlas."""
    a, b = divmod(i, 26)
    return "Z" + "ZYXWVU"[a % 6] + chr(ord("A") + b)


class Glossary:
    def __init__(self, terms: list[Term], digest: str = ""):
        self.terms = terms
        self.digest = digest
        usable = [t for t in terms if t.es]
        usable.sort(key=lambda t: -len(t.en))            # los más largos primero
        self._usable = usable
        self._exact = {self._norm(t.en): t for t in usable}
        self._rx = None
        if usable:
            # Términos de varias palabras: sin distinguir mayúsculas. De una sola
            # palabra: con mayúscula inicial, como los escribe el juego ("Gold"),
            # para no tocar palabras corrientes ("gold is consumed" lo traduce bien el modelo).
            # También el plural inglés (-s / -es) si el glosario no lo trae aparte.
            parts = []
            for t in usable:
                esc = re.escape(t.en)
                if not t.en.endswith("s") and (t.en + "s").lower() not in self._exact:
                    esc += "(?:e?s)?"
                parts.append(f"(?i:{esc})" if " " in t.en or "-" in t.en else esc)
            self._rx = re.compile(r"(?<![\w'])(" + "|".join(parts) + r")(?![\w-])")

    @staticmethod
    def _norm(s: str) -> str:
        return re.sub(r"[\s.!?:;,]+$", "", s.strip()).lower()

    @classmethod
    def load(cls, path: Path = GLOSSARY_PATH) -> "Glossary":
        if not path.exists():
            return cls([])
        raw = path.read_bytes()
        lines = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
        rows = []
        for r in csv.DictReader(lines):
            if not (r.get("en") or "").strip():
                continue
            rows.append(Term(r["en"].strip(), (r.get("es") or "").strip(), (r.get("tipo") or "").strip(),
                             (r.get("notas") or "").strip(), (r.get("genero") or "").strip(),
                             (r.get("fuente") or "").strip()))
        return cls(rows, hashlib.sha1(raw).hexdigest()[:12])

    # ------------------------------------------------------------ consultas
    @property
    def keep(self) -> list[str]:
        return [t.en for t in self.terms if t.es and t.es == t.en]

    @property
    def fixed(self) -> list[Term]:
        return [t for t in self.terms if t.es and t.es != t.en]

    def relevant(self, text: str) -> "Glossary":
        """Solo los términos que aparecen en el texto (para prompts cortos)."""
        low = text.lower()
        return Glossary([t for t in self.terms if t.es and t.en.lower() in low])

    def as_prompt(self) -> str:
        """Glosario en texto para el LLM."""
        parts = []
        if self.keep:
            parts.append("Keep these names exactly as written (do not translate them):\n"
                         + "\n".join(f"- {k}" for k in sorted(self.keep)))
        if self.fixed:
            parts.append("Always use these official Spanish translations:\n"
                         + "\n".join(f"- {t.en} -> {t.es}" for t in sorted(self.fixed, key=lambda t: t.en)))
        return "\n\n".join(parts)

    def tsv(self) -> str:
        """Entradas para el glosario de DeepL (una por término, sin repetir)."""
        seen, out = set(), []
        for t in self._usable:
            if t.en.lower() not in seen:
                seen.add(t.en.lower())
                out.append(f"{t.en}\t{t.es}")
        return "\n".join(out)

    # ---------------------------------------------- aplicar a traductores sin glosario
    def exact(self, text: str) -> str | None:
        """Si el texto entero es un término (botón, título, etiqueta), su traducción."""
        t = self._exact.get(self._norm(text))
        if not t:
            return None
        tail = text.strip()[len(self._norm(text)):]     # conservar ":" o "." finales
        return t.es + tail

    def protect(self, text: str, numbers: bool = True) -> tuple[str, list[tuple[str, Term, str]]]:
        """Sustituye los términos (y, si numbers, los números largos) por marcas.
        Devuelve (texto, [(marca, término, original)])."""
        if not self._rx:
            self._rx = re.compile(r"(?!x)x")   # sin términos: solo se protegen números
        found: list[tuple[str, Term, str]] = []
        by_key: dict[str, str] = {}

        def sub(m):
            orig = m.group(1)
            key = orig.lower()
            if key not in by_key:
                term = self._exact.get(key)
                if term is None:                      # plural: "Fate Embers" -> "Ascuas del destino"
                    base = self._exact.get(re.sub(r"e?s$", "", key)) or self._exact.get(key[:-1])
                    term = _plural(base) if base else Term(orig, orig)
                ph = _placeholder(len(found))
                by_key[key] = ph
                found.append((ph, term, orig))
            return by_key[key]

        matches = list(self._rx.finditer(text))
        spans = [m.span(1) for m in matches]
        parts, pos = [], 0
        for m in matches:
            if self._inside_name(text, m.start(1), m.end(1), spans):
                continue
            parts += [text[pos:m.start(1)], sub(m)]
            pos = m.end(1)
        text = "".join(parts) + text[pos:]
        # Números: el traductor automático los estropea ("99,999,999,999" -> "99.999.999.1999").
        # Van con marca y vuelven tal cual los largos o con separadores de miles. Los
        # cortos ("25.5%") y las horas ("11:00", "07:30 PM") los traduce bien el modelo y
        # con marca a veces se la come ("comienza a las 1 p.m."): esos van tal cual.
        def num(m):
            v = m.group(0)
            if _TIME.fullmatch(v) or not ("," in v or "/" in v or len(v) >= 5):
                return v
            ph = _placeholder(len(found))
            found.append((ph, Term(v, v, "numero"), v))
            return ph
        if numbers:
            text = re.sub(r"(?<![\w])\d[\d,.:/]*\d(?![\w])", num, text)
        return text, found

    @staticmethod
    def missing_marks(translation: str, found: list[tuple[str, Term, str]]) -> list[str]:
        """Marcas que el traductor se ha comido (entonces hay que repetir sin ellas)."""
        return [ph for ph, _t, _o in found if not re.search(rf"\b{ph}\b", translation, re.IGNORECASE)]

    def _inside_name(self, text: str, start: int, end: int, spans: list[tuple[int, int]]) -> bool:
        """¿Es este término de una palabra parte de un nombre más largo que no está en
        el glosario? Sí si va pegado (solo con espacios) a otra palabra con mayúscula
        que no es de ningún término: "Mount Zagoras", "Gold Coast", "Guild Hall".
        No cuentan la primera palabra de la frase ("Earn Gold", "Use Gold to…") ni las
        palabras que son términos ("Kazeros Raid", "Archdemon Kazeros"). Los nombres
        que no se traducen (es == en) se protegen siempre: la marca los deja intactos.
        Cuatro o más palabras con mayúscula seguidas tampoco son un nombre: son una
        hilera de botones o pestañas que el OCR juntó ("Roster Character Adventure Guide")."""
        orig = text[start:end]
        if " " in orig or "-" in orig:
            return False
        term = self._exact.get(orig.lower())
        if term is not None and term.es == term.en:
            return False
        if _cap_run(text, start, end) >= 4:
            return False

        def is_term(a: int, b: int) -> bool:
            return any(s <= a and b <= e for s, e in spans)

        # Palabra siguiente.
        m = re.match(r"[ \t]+", text[end:])
        if m:
            a = end + m.end()
            w = _CAP_WORD.match(text, a)
            if w and _is_cap(w.group(0)) and not is_term(a, w.end()):
                return True
        # Palabra anterior (pegada: sin coma ni punto entre medias).
        m = re.search(r"(\S+)[ \t]+$", text[:start])
        if m:
            tok = m.group(1)
            a = m.start(1) + (len(tok) - len(tok.lstrip(_OPENERS)))
            word = text[a:m.end(1)]
            opens = a > m.start(1) or not text[:m.start(1)].strip() \
                or text[:m.start(1)].rstrip().endswith(_SENTENCE_END)
            if (_CAP_WORD.fullmatch(word) and _is_cap(word) and not opens
                    and not is_term(a, m.end(1))):
                return True
        return False

    @staticmethod
    def restore(translation: str, found: list[tuple[str, Term, str]]) -> str:
        for ph, term, orig in found:
            es = term.es
            if orig[:1].islower() and term.tipo not in ("nombre", "zona", "clase"):
                es = es[:1].lower() + es[1:]
            for wrong, right in _ARTICLES.get(term.genero, []):
                translation = re.sub(rf"\b({wrong})(\s+){ph}\b",
                                     lambda m, r=right: (r.capitalize() if m.group(1)[0].isupper() else r) + m.group(2) + ph,
                                     translation, flags=re.IGNORECASE)
            translation = re.sub(rf"\b{ph}\b", lambda _m, e=es: e, translation, flags=re.IGNORECASE)
        return translation
