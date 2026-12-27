"""Métricas de acierto del OCR.

- Precisión de palabras "flexible": ignora mayúsculas y puntuación. Es la que
  importa para traducir y la que se compara con el umbral del 95 %.
- Precisión de palabras "estricta": cuenta también mayúsculas y puntuación.
- CER: tasa de error por carácter sobre el texto normalizado.

Las tres son 1 - (ediciones / longitud de referencia), calculadas con distancia
de Levenshtein. Los agregados se hacen sumando ediciones y longitudes de todas
las imágenes (micro-promedio), no promediando porcentajes.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from rapidfuzz.distance import Levenshtein

_TRANS = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", "…": "...", " ": " ",
})
_WORD = re.compile(r"\w+(?:['\-]\w+)*")


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).translate(_TRANS)
    return " ".join(s.split())


def strict_tokens(s: str) -> list[str]:
    return normalize(s).split()


def loose_tokens(s: str) -> list[str]:
    return _WORD.findall(normalize(s).lower())


@dataclass
class Score:
    loose_edits: int
    loose_len: int
    strict_edits: int
    strict_len: int
    char_edits: int
    char_len: int

    def __add__(self, o: "Score") -> "Score":
        return Score(*(a + b for a, b in zip(self.astuple(), o.astuple())))

    def astuple(self):
        return (self.loose_edits, self.loose_len, self.strict_edits,
                self.strict_len, self.char_edits, self.char_len)

    @staticmethod
    def _acc(e: int, n: int) -> float:
        return max(0.0, 1 - e / n) if n else (1.0 if e == 0 else 0.0)

    @property
    def word_acc(self) -> float:
        return self._acc(self.loose_edits, self.loose_len)

    @property
    def word_acc_strict(self) -> float:
        return self._acc(self.strict_edits, self.strict_len)

    @property
    def cer(self) -> float:
        return min(1.0, self.char_edits / self.char_len) if self.char_len else 0.0


ZERO = Score(0, 0, 0, 0, 0, 0)


def score(reference: str, hypothesis: str) -> Score:
    rl, hl = loose_tokens(reference), loose_tokens(hypothesis)
    rs, hs = strict_tokens(reference), strict_tokens(hypothesis)
    rc, hc = normalize(reference), normalize(hypothesis)
    return Score(
        Levenshtein.distance(rl, hl), len(rl),
        Levenshtein.distance(rs, hs), len(rs),
        Levenshtein.distance(rc, hc), len(rc),
    )
