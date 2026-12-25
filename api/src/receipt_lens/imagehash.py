"""A small perceptual hash so the fake reader can recognise the sample photos.

The browser shrinks and re-encodes every photo before upload, so byte hashes
of the same picture differ. A difference hash compares neighbouring pixels of
a tiny greyscale copy, which survives resizing and JPEG re-encoding.
"""

from io import BytesIO

from PIL import Image

# 16 x 16 comparisons give 256 bits: receipts look alike, so 64 bits is too coarse.
_WIDTH = 17
_HEIGHT = 16
# Two photos are the same picture when no more than this many bits differ.
MATCH_BITS = 24


def dhash(image_bytes: bytes) -> int:
    """Return a 256-bit difference hash of an encoded image."""
    with Image.open(BytesIO(image_bytes)) as image:
        small = image.convert("L").resize((_WIDTH, _HEIGHT), Image.Resampling.LANCZOS)
        # Greyscale (mode L) pixels are single ints from 0 to 255.
        pixels = [int(p) for p in small.get_flattened_data()]  # type: ignore[arg-type]
    bits = 0
    for row in range(_HEIGHT):
        for col in range(_WIDTH - 1):
            left = pixels[row * _WIDTH + col]
            right = pixels[row * _WIDTH + col + 1]
            bits = (bits << 1) | int(left > right)
    return bits


def distance(first: int, second: int) -> int:
    """Number of bits that differ between two hashes."""
    return (first ^ second).bit_count()
