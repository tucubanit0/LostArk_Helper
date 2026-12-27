"""Genera recortes sintéticos con etiqueta para probar el banco de OCR.

NO sustituye a las capturas reales: sirve para comprobar que todo funciona
antes de tenerlas, y como referencia mínima (texto limpio, fondo con ruido).

    uv run python tools/make_synthetic.py            # -> dataset/_sintetico
    uv run python -m ocrbench run --dataset dataset/_sintetico
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dataset" / "_sintetico"

FONTS = [
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/OpenSans-Regular.ttf",
    "/usr/share/fonts/TTF/RobotoCondensed-Regular.ttf",
    "/usr/share/fonts/Adwaita/AdwaitaSans-Regular.ttf",
    "/usr/share/fonts/adobe-source-serif/SourceSerif4SmText-Regular.otf",
]

TEXTS = {
    "dialogo": [
        "You made it back from Arthetine in one piece. The council will want to hear what you found.",
        "Keep your voice down. The Phantom Legion has eyes in every tavern along the coast.",
        "If you truly wish to awaken the Ark, you must first earn the trust of the guardians.",
        "I can't leave the village unprotected. Take this sigil and find the knight at the watchtower.",
    ],
    "mision": [
        "Defeat 12 Sand Scorpions near the Dry Riverbed (4/12)",
        "Deliver the Sealed Letter to Captain Ilene in Prideholme",
        "Investigate the collapsed mine entrance. Use the Interact key on the glowing rubble.",
    ],
    "tooltip": [
        "Tier 3 Engraving Recipe\nGrudge +3\nDamage dealt to bosses +20%\nDamage received +20%",
        "Level 7 Gem of Annihilation\nIncreases Whirlwind Slash damage by 21.00%",
    ],
    "menu": ["Inventory  Character  Skills  Guild  Settings", "Accept Quest\nDecline\nTrack on Map"],
    "chat": ["[Party] Kaelith: anyone have spare Destruction Stones?", "[Area] Morvan: LF2M Valtan normal, 1415+ only"],
    "evento": ["A Field Boss has appeared in Saland Hill!", "Chaos Gate will open in 5 minutes"],
}

COLORS = [(232, 222, 200), (240, 240, 240), (255, 196, 90), (170, 220, 255)]


def background(w: int, h: int, rng: random.Random) -> Image.Image:
    base = np.array([rng.randint(10, 45), rng.randint(10, 40), rng.randint(15, 55)], float)
    grad = np.linspace(0.7, 1.3, w)[None, :, None]
    noise = np.random.default_rng(rng.randint(0, 1 << 30)).normal(0, 6, (h, w, 3))
    arr = np.clip(base * grad + noise, 0, 255).astype(np.uint8)
    return Image.fromarray(arr).filter(ImageFilter.GaussianBlur(1.2))


def wrap(text: str, font, width: int, draw: ImageDraw.ImageDraw) -> list[str]:
    out = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            cand = f"{line} {word}".strip()
            if draw.textlength(cand, font=font) <= width or not line:
                line = cand
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


def main() -> int:
    rng = random.Random(42)
    fonts = [f for f in FONTS if Path(f).exists()]
    if not fonts:
        print("No se encontró ninguna fuente de la lista; edita FONTS.")
        return 1
    n = 0
    for cat, texts in TEXTS.items():
        (OUT / cat).mkdir(parents=True, exist_ok=True)
        for i, text in enumerate(texts):
            size = rng.choice([15, 16, 18, 20])
            font = ImageFont.truetype(rng.choice(fonts), size)
            width = rng.choice([420, 520, 640])
            tmp = ImageDraw.Draw(Image.new("RGB", (1, 1)))
            lines = wrap(text, font, width - 24, tmp)
            lh = int(size * 1.45)
            img = background(width, 20 + lh * len(lines), rng)
            d = ImageDraw.Draw(img)
            color = rng.choice(COLORS)
            for k, ln in enumerate(lines):
                d.text((12, 10 + k * lh), ln, font=font, fill=color)
            stem = f"{cat}_{i:02d}"
            img.save(OUT / cat / f"{stem}.png")
            (OUT / cat / f"{stem}.gt.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            n += 1
    print(f"{n} muestras sintéticas en {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
