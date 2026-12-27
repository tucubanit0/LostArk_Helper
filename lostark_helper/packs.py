"""Paquetes comunitarios de traducciones (packs/*.jsonl).

La idea para que la herramienta sea gratis para todos: las frases de Lost Ark son
las mismas para cada jugador, así que cada una solo hace falta traducirla UNA vez.
Los jugadores exportan su caché (`python -m lostark_helper exportar`), se juntan en un
paquete, se revisan las frases importantes y el paquete se publica con cada
versión. Quien lo tenga ve esas frases al instante, sin traductor ni tokens.

Formato: una línea JSON por frase
    {"en": "...", "es": "...", "engine": "claude", "reviewed": true}
Si una frase está en varios paquetes gana la revisada; a igualdad, el último
fichero en orden alfabético (así un "zz_correcciones.jsonl" pisa al resto).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .config import ROOT
from .textproc import cache_key

PACKS_DIR = ROOT / "packs"


@dataclass
class PackEntry:
    translation: str
    engine: str
    reviewed: bool
    source: str  # fichero de origen


class Packs:
    def __init__(self, entries: dict[tuple[str, str], PackEntry]):
        self._e = entries

    @classmethod
    def load(cls, folder: Path = PACKS_DIR, target: str = "ES") -> "Packs":
        entries: dict[tuple[str, str], PackEntry] = {}
        lang = target.lower()
        for path in sorted(folder.glob("*.jsonl")) if folder.exists() else []:
            with path.open(encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    try:
                        d = json.loads(line)
                        src, tr = d["en"], d[lang]
                    except (ValueError, KeyError):
                        continue
                    k = (cache_key(src), target)
                    new = PackEntry(tr, d.get("engine", "?"), bool(d.get("reviewed")), path.name)
                    old = entries.get(k)
                    if old is None or new.reviewed or not old.reviewed:
                        entries[k] = new
        return cls(entries)

    def __len__(self) -> int:
        return len(self._e)

    def get(self, text: str, target: str) -> PackEntry | None:
        return self._e.get((cache_key(text), target))
