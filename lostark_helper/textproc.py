"""Limpieza del texto que devuelve el OCR antes de traducirlo."""

from __future__ import annotations

import re
import unicodedata

_TRANS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "…": "...", " ": " "})

_FIXES = [
    (re.compile(r"(\w)'Il\b"), r"\1'll"),          # I'Il -> I'll (I mayúscula por l)
    (re.compile(r"\bI'Il\b"), "I'll"),
    (re.compile(r"\b(I|you|we|they|he|she|it)'l\b", re.I), r"\1'll"),  # I'l -> I'll (falta una l)
    (re.compile(r"(?<![\w'])l(?=('(ve|m|ll|d)\b|\.\.\.|\s|$))"), "I"),  # l've, l... , " l " -> I (l por I)
    (re.compile(r"\s+([,.!?;:])"), r"\1"),           # espacio antes de puntuación
    (re.compile(r"\.\s*\.\s*\."), "..."),            # ". . ." -> "..."
    (re.compile(r"\.{4,}"), "..."),
    (re.compile(r"\s{2,}"), " "),
]

_LOOSE_PUNCT = re.compile(r"(?<=\w)\s+([,.!?;:…]+)(?=\s|$)")

# Restos típicos de iconos y bordes que el OCR lee como símbolos sueltos.
_JUNK_TOKEN = re.compile(r"^[^\w\"'(\[.>→]{1,2}$")  # ">" se conserva: "A > B > C"


def clean(text: str, join_lines: bool = True) -> str:
    """Normaliza el texto del OCR.

    join_lines: une los renglones en un párrafo (diálogos que el juego parte en
    varias líneas). Para menús y tooltips conviene False.
    """
    lines = clean_lines(text)
    text = " ".join(lines) if join_lines else "\n".join(lines)
    for rx, rep in _FIXES:
        text = rx.sub(rep, text)
    return text.strip()


# Palabra "de verdad": solo letras (con apóstrofo o guion internos), sin cifras.
# Así se descartan las etiquetas del HUD ("Thmb2", "305800/305800", "F1").
_WORD = re.compile(r"^(?:[^\W\d_]{2,}(?:['\-][^\W\d_]+)*|I|a)$")
_EDGE = "\"'“”‘’()[]¡¿.,!?…:;-*"


def real_words(text: str) -> list[str]:
    return [w for w in (t.strip(_EDGE) for t in text.split()) if _WORD.match(w)]


def clean_lines(text: str) -> list[str]:
    """Normaliza y descarta renglones que son restos de adornos, bordes o HUD
    (el OCR lee el adorno dorado bajo el nombre del NPC como "A", y la barra de
    habilidades como "Thmb2 Thmb1")."""
    text = unicodedata.normalize("NFKC", text).translate(_TRANS)
    lines = []
    for ln in text.splitlines():
        # Un signo suelto tras una palabra es del texto ("Really ?"): se pega antes de
        # quitar restos de adornos, o se perdería la pregunta.
        ln = _LOOSE_PUNCT.sub(r"\1", ln)
        toks = [t for t in ln.split() if not _JUNK_TOKEN.match(t)]
        ln = " ".join(toks)
        if (sum(c.isalpha() for c in ln) >= 2 or ln == "I") and real_words(ln):
            lines.append(ln)
    return lines


_NAME_WORD = re.compile(r"^[A-Z][\w'\-]*$")


def split_speaker(text: str) -> tuple[str, str]:
    """Separa el nombre del NPC (primer renglón corto, sin puntuación final) del
    diálogo. Devuelve (hablante, texto limpio en un párrafo)."""
    lines = clean_lines(text)
    speaker = ""
    if len(lines) >= 2:
        words = lines[0].split()
        if 1 <= len(words) <= 3 and all(_NAME_WORD.match(w) for w in words) and lines[0][-1] not in ".!?,":
            speaker, lines = lines[0], lines[1:]
    return speaker, clean("\n".join(lines))


# Números de vida/maná de la barra de habilidades ("305800/305800").
_HUD = re.compile(r"\b\d{3,}\s*/\s*\d{3,}\b")


def hud_visible(raw: str) -> bool:
    """En una conversación con NPC o una cinemática el juego oculta la barra de
    habilidades: si el OCR ve sus números, no hay diálogo en pantalla."""
    return bool(_HUD.search(raw))


def has_content(text: str, min_letters: int = 3) -> bool:
    """¿Parece una frase? Dos palabras o más, o una sola con puntuación de frase
    ("Yes.", "What?"). Descarta restos sueltos del HUD."""
    words = real_words(text)
    if sum(c.isalpha() for c in text) < min_letters:
        # Respuestas cortas de una palabra con puntuación de frase: "No!", "Oh."
        return len(words) == 1 and len(words[0]) >= 2 and text.rstrip()[-1:] in ".!?…"
    if len(words) < 0.6 * len(text.split()):  # mayoría de restos: "7s Bs Bs 7s 19s"
        return False
    return len(words) >= 2 or (len(words) == 1 and text.rstrip()[-1:] in ".!?…")


def cache_key(text: str) -> str:
    """Clave de caché: ignora mayúsculas, espacios y puntuación final."""
    t = re.sub(r"\s+", " ", text.lower()).strip()
    return t.rstrip(".!?… ")
