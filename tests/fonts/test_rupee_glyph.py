"""The rupee sign must come from our own fonts, not a system fallback.

Each Fontsource package splits a font into subsets, and the browser only
downloads a subset when the page uses a character inside its unicode-range.
So the check has two halves: the glyph is in a font file, and the CSS that the
app imports maps U+20B9 to that same file.
"""

import re
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

RUPEE = 0x20B9
ROOT = Path(__file__).resolve().parents[2]
PACKAGES = {
    "schibsted-grotesk": ROOT / "node_modules/@fontsource-variable/schibsted-grotesk",
    "sometype-mono": ROOT / "node_modules/@fontsource-variable/sometype-mono",
}
FACE = re.compile(r"@font-face\s*{(?P<body>[^}]*)}", re.S)
RANGE = re.compile(r"unicode-range:\s*(?P<ranges>[^;]+);")
SOURCE = re.compile(r"url\(\./files/(?P<file>[^)]+\.woff2)\)")


def _covers(ranges: str, codepoint: int) -> bool:
    for part in ranges.split(","):
        bounds = part.strip().removeprefix("U+").split("-")
        low = int(bounds[0], 16)
        high = int(bounds[-1], 16)
        if low <= codepoint <= high:
            return True
    return False


def _file_for(package: Path, codepoint: int) -> Path:
    css = (package / "index.css").read_text()
    for face in FACE.finditer(css):
        body = face.group("body")
        ranges = RANGE.search(body)
        source = SOURCE.search(body)
        if ranges and source and _covers(ranges.group("ranges"), codepoint):
            return package / "files" / source.group("file")
    pytest.fail(f"No @font-face in {package.name}/index.css covers U+{codepoint:04X}")


@pytest.mark.parametrize("name", sorted(PACKAGES))
def test_rupee_sign_is_served_by_our_font(name: str) -> None:
    font_file = _file_for(PACKAGES[name], RUPEE)
    cmap = TTFont(font_file).getBestCmap()
    assert RUPEE in cmap, f"{font_file.name} maps U+20B9 in CSS but has no glyph for it"
