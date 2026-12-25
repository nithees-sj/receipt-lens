"""Photos that are not one ordinary bill, for the states that handle them.

The not-a-bill photo is a handwritten to-do list; the reader should say it
is not a bill. The two-bills photo shows two receipts side by side; the
reader should ask the person to photograph them one at a time.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from tests.bills.draw import render
from tests.bills.spec import TRY_SAMPLES

_KALAM = Path(__file__).resolve().parents[2] / "node_modules/@fontsource/kalam/files"
NOTE_LINES = (
    "Saturday",
    "",
    "- call the plumber (kitchen tap)",
    "- pick up the dry cleaning",
    "- Aai's medicines, ask for the",
    "   bigger strip this time",
    "- return library books",
    "- Ravi's birthday gift?",
)
_PAPER = (247, 243, 226)
_RULE = (176, 196, 222)
_INK = (38, 52, 120)


def handwritten_note() -> Image.Image:
    """A ruled notebook page with a short handwritten list."""
    font = ImageFont.truetype(str(_KALAM / "kalam-latin-400-normal.woff2"), 46)
    line_height = 74
    width, height = 900, 1250
    page = Image.new("RGB", (width, height), _PAPER)
    pen = ImageDraw.Draw(page)
    for y in range(150, height - 40, line_height):
        pen.line([(0, y), (width, y)], fill=_RULE, width=2)
    pen.line([(110, 0), (110, height)], fill=(222, 150, 150), width=3)
    for index, text in enumerate(NOTE_LINES):
        pen.text(
            (140 + (index % 3) * 4, 150 + index * line_height - 58), text, font=font, fill=_INK
        )
    return page


def two_bills() -> tuple[Image.Image, Image.Image]:
    """Two drawn receipts side by side, and a mask of where the paper is."""
    left, right = render(TRY_SAMPLES[0]), render(TRY_SAMPLES[1])
    gap = 90
    height = max(left.height, right.height) + 120
    sheet = Image.new("RGB", (left.width + right.width + gap, height), (0, 0, 0))
    shape = Image.new("L", sheet.size, 0)
    sheet.paste(left, (0, 0))
    shape.paste(255, (0, 0, left.width, left.height))
    sheet.paste(right, (left.width + gap, 120))
    shape.paste(255, (left.width + gap, 120, sheet.width, 120 + right.height))
    return sheet, shape
