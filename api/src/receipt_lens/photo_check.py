"""Check that an uploaded file really is a photo, and make the copy the model reads."""

import warnings
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from receipt_lens.models import MAX_PHOTO_BYTES

# A 4000 x 4000 photo is 16 megapixels; anything far beyond is refused before decoding fully.
MAX_PIXELS = 40_000_000
MODEL_LONG_SIDE = 2000
MODEL_TALL_RATIO = 2.5
MODEL_TALL_LONG_SIDE = 4000
MODEL_MAX_BYTES = 3_750_000

_MAGIC = ((b"\xff\xd8\xff", "jpeg"), (b"\x89PNG\r\n\x1a\n", "png"))


class NotAPhoto(Exception):
    """The file is not a JPEG, PNG or WebP image we can open."""


@dataclass(frozen=True)
class ModelPhoto:
    data: bytes
    format: str
    width: int
    height: int


def sniff(data: bytes) -> str:
    """The real file type, from its first bytes, whatever the upload claimed."""
    for magic, kind in _MAGIC:
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    raise NotAPhoto("unknown file type")


def _target(width: int, height: int) -> tuple[int, int]:
    """Never enlarge. A very long bill keeps up to 4,000 px so its short side stays readable."""
    long_side, short_side = max(width, height), min(width, height)
    cap = MODEL_TALL_LONG_SIDE if long_side / short_side > MODEL_TALL_RATIO else MODEL_LONG_SIDE
    scale = min(1.0, cap / long_side)
    return max(1, round(width * scale)), max(1, round(height * scale))


def prepare(data: bytes) -> ModelPhoto:
    """Open the file safely and return a JPEG the model can take: turned upright, at most
    2,000 px on its long side (4,000 for very long bills), under 3.75 MB."""
    if len(data) > MAX_PHOTO_BYTES:
        raise NotAPhoto("too large")
    kind = sniff(data)
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    refused = (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        ValueError,
    )
    try:
        with warnings.catch_warnings():
            # Pillow only warns between one and two times its pixel limit; that is a refusal here.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            # Only the decoder for the type the first bytes name: no other Pillow decoder
            # (TIFF, say) ever sees an upload.
            with Image.open(BytesIO(data), formats=[kind.upper()]) as opened:
                if opened.width * opened.height > MAX_PIXELS:
                    raise NotAPhoto("too many pixels")
                opened.load()
                image = ImageOps.exif_transpose(opened).convert("RGB")
    except refused as error:
        raise NotAPhoto(str(error)) from error
    size = _target(image.width, image.height)
    if size != image.size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    for quality in (85, 75, 65, 55):
        buffer = BytesIO()
        image.save(buffer, "JPEG", quality=quality, optimize=True)
        if buffer.tell() <= MODEL_MAX_BYTES:
            return ModelPhoto(buffer.getvalue(), "jpeg", image.width, image.height)
    raise NotAPhoto("cannot make it small enough")
