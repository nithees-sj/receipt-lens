"""Draw a clean thermal-printer bill from a spec.

The layout copies what an 80 mm shop printer does: a fixed grid of 42
monospace columns, centred header, item table, totals and a footer.
"""

from dataclasses import dataclass
from functools import cache
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

from tests.bills.spec import BillSpec

COLUMNS = 42
ITEM_WIDTH = 18
FONT_SIZE = 30
MARGIN_X = 44
MARGIN_Y = 56
LINE_GAP = 10
PAPER = (250, 250, 246)
PRINT = (34, 34, 38)

_FONTS = Path(__file__).resolve().parents[2] / "node_modules/@fontsource/sometype-mono/files"
_SYMBOLS = {"INR": "Rs.", "USD": "US$"}


@dataclass(frozen=True)
class Row:
    text: str
    bold: bool = False


@cache
def _font_files(weight: int) -> tuple[tuple[Path, frozenset[int]], ...]:
    """The latin and latin-ext files for one weight, with the characters each covers."""
    files = []
    for subset in ("latin", "latin-ext"):
        path = _FONTS / f"sometype-mono-{subset}-{weight}-normal.woff2"
        files.append((path, frozenset(TTFont(path).getBestCmap())))
    return tuple(files)


@cache
def _font(path: Path) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), FONT_SIZE)


def _runs(text: str, bold: bool) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    """Split text into runs drawn by whichever subset file has each character."""
    files = _font_files(700 if bold else 400)
    runs: list[tuple[str, ImageFont.FreeTypeFont]] = []
    for char in text:
        path = next((p for p, cover in files if ord(char) in cover), files[0][0])
        font = _font(path)
        if runs and runs[-1][1] is font:
            runs[-1] = (runs[-1][0] + char, font)
        else:
            runs.append((char, font))
    return runs


def money(amount_minor: int) -> str:
    """Print an amount the way Indian shop printers do: 1,23,456.00."""
    sign = "-" if amount_minor < 0 else ""
    whole, fraction = divmod(abs(amount_minor), 100)
    digits = str(whole)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join([*groups, tail])
    return f"{sign}{digits}.{fraction:02d}"


def _centre(text: str) -> str:
    return text[:COLUMNS].center(COLUMNS).rstrip()


def _both(left: str, right: str) -> str:
    space = COLUMNS - len(right) - 1
    return f"{left[:space]:<{space}} {right}"


def _rule(char: str = "-") -> Row:
    return Row(char * COLUMNS)


def layout(spec: BillSpec) -> list[Row]:
    """Turn a spec into the rows a printer would produce."""
    rows = [Row(_centre(spec.shop_name.upper()), bold=True)]
    rows += [Row(_centre(spec.address)), Row(_centre(spec.title)), _rule()]
    rows.append(Row(_both(f"Bill No: {spec.bill_number}", f"Date: {spec.bill_date:%d/%m/%Y}")))
    rows += [_rule(), Row(f"{'Item':<{ITEM_WIDTH}} {'Qty':>4} {'Rate':>8} {'Amount':>9}"), _rule()]
    for line in spec.items:
        figures = f"{line.quantity:>4} {money(line.rate_minor):>8} {money(line.amount_minor):>9}"
        if len(line.description) > ITEM_WIDTH:
            # Printers put a long name on its own line and the figures under it.
            rows += [Row(line.description[:COLUMNS]), Row(f"{'':<{ITEM_WIDTH}} {figures}")]
        else:
            rows.append(Row(f"{line.description:<{ITEM_WIDTH}} {figures}"))
    rows += [_rule(), Row(_both("Sub total", money(spec.items_minor)))]
    taxes_after_total = spec.tax_mode == "included"
    for adjustment in spec.adjustments:
        if taxes_after_total and adjustment.kind == "tax":
            continue
        amount = adjustment.amount_minor
        shown = -amount if adjustment.kind == "discount" else amount
        rows.append(Row(_both(adjustment.label, money(shown))))
    symbol = _SYMBOLS[spec.currency]
    rows += [
        _rule("="),
        Row(_both(f"TOTAL {symbol}", money(spec.printed_total_minor)), bold=True),
        _rule("="),
    ]
    if taxes_after_total:
        rows.append(Row("GST included in the prices above:"))
        rows += [
            Row(_both(f"  {a.label}", money(a.amount_minor)))
            for a in spec.adjustments
            if a.kind == "tax"
        ]
        rows.append(_rule())
    rows += [Row(_centre(note)) for note in spec.notes]
    rows.append(Row(_centre(spec.footer)))
    return rows


def render(spec: BillSpec) -> Image.Image:
    """Draw the bill on clean paper, ready to be aged into a photo."""
    rows = layout(spec)
    sample = _font(_font_files(400)[0][0])
    char_width = sample.getlength("0")
    line_height = FONT_SIZE + LINE_GAP
    width = int(char_width * COLUMNS) + MARGIN_X * 2
    height = line_height * len(rows) + MARGIN_Y * 2
    paper = Image.new("RGB", (width, height), PAPER)
    pen = ImageDraw.Draw(paper)
    for index, row in enumerate(rows):
        x = float(MARGIN_X)
        y = MARGIN_Y + index * line_height
        for text, font in _runs(row.text, row.bold):
            pen.text((x, y), text, font=font, fill=PRINT)
            x += font.getlength(text)
    return paper
