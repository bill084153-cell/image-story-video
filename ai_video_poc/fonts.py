from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import ImageFont


FONT_CANDIDATES = [
    "/home/tiger/.trae-cn-server/bin/stable-f99e329020bc09b3efe68e854d369b552284ffc3-debian10/extensions/ai-completion/resource/aiserver/resources/font/HeiTi.ttf",
    "/home/tiger/.trae-cn-server/bin/stable-dcfe26f62fef7dec79b474ca6494f2485b07d9a9-debian10/extensions/ai-completion/resource/aiserver/resources/font/HeiTi.ttf",
    "/usr/local/lib/python3.12/site-packages/matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf",
]


@lru_cache(maxsize=32)
def get_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def text_width(draw, text: str, font) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0]


def wrap_text(draw, text: str, font, max_width: int) -> list[str]:
    text = " ".join(text.strip().split())
    if not text:
        return []

    lines: list[str] = []
    current = ""
    for char in text:
        candidate = current + char
        if current and text_width(draw, candidate, font) > max_width:
            lines.append(current)
            current = char
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines
