"""Turn a clean drawn bill into something that looks like a phone photo of paper.

Each effect is driven by one seeded random generator, so the same spec always
gives the same photo. Strength 0 is a flat scan; 1 is a tired, folded bill shot
under a kitchen light.
"""

from dataclasses import dataclass
from typing import cast

import numpy as np
import numpy.typing as npt
from PIL import Image, ImageFilter

Pixels = npt.NDArray[np.float32]

PHOTO_SIZE = (1200, 1600)
TABLES = ((116, 84, 62), (72, 74, 80), (188, 178, 160), (54, 60, 74))


@dataclass(frozen=True)
class Ageing:
    fade: float
    folds: int
    rotation_deg: float
    blur: float
    noise: float
    shadow: float
    tilt: float


def preset(seed: int, strength: float) -> Ageing:
    """Pick ageing settings for one photo."""
    rng = np.random.default_rng(seed)
    return Ageing(
        fade=float(rng.uniform(0.25, 0.6) * strength),
        folds=int(rng.integers(1, 3) if strength > 0.2 else 0),
        rotation_deg=float(rng.uniform(-5, 5) * strength),
        blur=float(rng.uniform(0.3, 1.0) * strength),
        noise=float(rng.uniform(2, 6) * strength),
        shadow=float(rng.uniform(0.7, 1.0) * strength),
        tilt=float(rng.uniform(0.0, 0.04) * strength),
    )


def _smooth_noise(rng: np.random.Generator, shape: tuple[int, int], cells: int) -> Pixels:
    """Low-frequency noise between 0 and 1, made by blowing up a tiny random grid."""
    small = (rng.random((cells, cells)) * 255).astype(np.uint8)
    grown = Image.fromarray(small).resize((shape[1], shape[0]), Image.Resampling.BICUBIC)
    return np.asarray(grown, dtype=np.float32) / 255.0


def _fade_print(paper: Pixels, rng: np.random.Generator, amount: float) -> Pixels:
    """Thermal print fades unevenly: pull ink towards the paper colour in patches."""
    height, width = paper.shape[:2]
    patches = _smooth_noise(rng, (height, width), 6)[..., None]
    background = np.array([250, 250, 246], dtype=np.float32)
    weight = np.clip(amount * (0.5 + patches), 0, 0.8)
    return cast(Pixels, paper * (1 - weight) + background * weight)


def _fold(paper: Pixels, rng: np.random.Generator, count: int) -> Pixels:
    """Draw soft crease lines: one side catches light, the other falls into shade."""
    height = paper.shape[0]
    rows = np.arange(height, dtype=np.float32)[:, None, None]
    for _ in range(count):
        centre = float(rng.uniform(0.2, 0.8) * height)
        offset = (rows - centre) / 6.0
        crease = np.exp(-(offset**2)) * np.sign(offset) * 30
        paper = paper - crease
    return paper


def _crumple(paper: Pixels, rng: np.random.Generator) -> Pixels:
    """Uneven shading from crumpled paper, plus a gentle curl across the width."""
    height, width = paper.shape[:2]
    shading = 0.9 + 0.12 * _smooth_noise(rng, (height, width), 10)
    across = np.linspace(0, np.pi, width, dtype=np.float32)
    curl = 0.93 + 0.07 * np.sin(across)[None, :]
    tint = np.array([0.99, 0.985, 0.96], dtype=np.float32)
    return cast(Pixels, paper * (shading * curl)[..., None] * tint)


def _table(rng: np.random.Generator) -> Pixels:
    base = np.array(TABLES[int(rng.integers(0, len(TABLES)))], dtype=np.float32)
    height, width = PHOTO_SIZE[1], PHOTO_SIZE[0]
    grain = _smooth_noise(rng, (height, width), 24)[..., None]
    fine = rng.normal(0, 4, (height, width, 1)).astype(np.float32)
    return base * (0.85 + 0.3 * grain) + fine


def _perspective(image: Image.Image, tilt: float) -> Image.Image:
    """Lean the photo slightly, as if the phone was not held flat."""
    width, height = image.size
    shift = tilt * width
    source = [(shift, 0), (width - shift, 0), (width, height), (0, height)]
    target = [(0, 0), (width, 0), (width, height), (0, height)]
    matrix = []
    for (x, y), (u, v) in zip(target, source, strict=True):
        matrix.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        matrix.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    rhs = np.array([c for point in source for c in point], dtype=np.float64)
    coeffs = np.linalg.solve(np.array(matrix, dtype=np.float64), rhs)
    return image.transform(
        image.size, Image.Transform.PERSPECTIVE, tuple(coeffs), Image.Resampling.BICUBIC
    )


def _lighting(photo: Pixels, rng: np.random.Generator) -> Pixels:
    height, width = photo.shape[:2]
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    light_x = float(rng.uniform(0.2, 0.8) * width)
    light_y = float(rng.uniform(0.1, 0.5) * height)
    distance = np.hypot(xs - light_x, ys - light_y) / np.hypot(width, height)
    return cast(Pixels, photo * (1.06 - 0.35 * distance)[..., None])


def _to_image(pixels: Pixels) -> Image.Image:
    return Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))


def age(
    paper: Image.Image, seed: int, strength: float, shape: Image.Image | None = None
) -> Image.Image:
    """Return a photo-like copy of a drawn bill on a table.

    shape is an optional greyscale mask of where the paper is, for a sheet that
    is not one plain rectangle, such as two bills lying side by side.
    """
    rng = np.random.default_rng(seed)
    look = preset(seed, strength)
    pixels = np.asarray(paper, dtype=np.float32)
    pixels = _crumple(_fold(_fade_print(pixels, rng, look.fade), rng, look.folds), rng)
    sheet = _to_image(pixels)

    # Scale the bill so it fills most of the frame, keeping its shape.
    frame_w, frame_h = PHOTO_SIZE
    scale = min(frame_w * 0.82 / sheet.width, frame_h * 0.9 / sheet.height)
    sheet = sheet.resize(
        (int(sheet.width * scale), int(sheet.height * scale)), Image.Resampling.LANCZOS
    )
    mask = (shape or Image.new("L", paper.size, 255)).resize(sheet.size, Image.Resampling.LANCZOS)
    sheet = sheet.rotate(look.rotation_deg, Image.Resampling.BICUBIC, expand=True)
    mask = mask.rotate(look.rotation_deg, Image.Resampling.BICUBIC, expand=True)

    table = _table(rng)
    left = (frame_w - sheet.width) // 2 + int(rng.integers(-30, 30))
    top = (frame_h - sheet.height) // 2 + int(rng.integers(-20, 20))

    # A soft shadow under the paper, offset towards the bottom right.
    shadow = Image.new("L", PHOTO_SIZE, 0)
    shadow.paste(mask, (left + 14, top + 18))
    blurred = np.asarray(shadow.filter(ImageFilter.GaussianBlur(18)), dtype=np.float32) / 255
    table = cast(Pixels, table * (1 - look.shadow * blurred)[..., None])

    photo = _to_image(table)
    photo.paste(sheet, (left, top), mask)
    photo = _perspective(photo, look.tilt)
    lit = _lighting(np.asarray(photo, dtype=np.float32), rng)
    lit = lit + rng.normal(0, look.noise, lit.shape).astype(np.float32)
    return _to_image(lit).filter(ImageFilter.GaussianBlur(look.blur))
