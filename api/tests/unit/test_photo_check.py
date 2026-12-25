"""The real file is checked, whatever the upload claimed, and the model gets a sensible copy."""

from io import BytesIO

import pytest
from PIL import Image

from receipt_lens import photo_check
from receipt_lens.photo_check import NotAPhoto, prepare, sniff


def encoded(width: int, height: int, kind: str = "JPEG", **options: object) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), (240, 240, 235)).save(buffer, kind, **options)
    return buffer.getvalue()


def test_the_file_type_comes_from_its_first_bytes() -> None:
    assert sniff(encoded(10, 10)) == "jpeg"
    assert sniff(encoded(10, 10, "PNG")) == "png"
    assert sniff(encoded(10, 10, "WEBP")) == "webp"
    for data in (b"", b"GIF89a....", b"<html>", b"RIFF1234WAVE"):
        with pytest.raises(NotAPhoto):
            sniff(data)


def test_a_tiff_never_reaches_a_decoder() -> None:
    # A signed 32-bit TIFF is the kind of file in Pillow advisory GHSA-rr9w-vmjp-9cg9.
    tiff = BytesIO()
    Image.new("I", (4, 4)).save(tiff, "TIFF")
    with pytest.raises(NotAPhoto):
        prepare(tiff.getvalue())


@pytest.mark.parametrize(("kind", "decoder"), [("JPEG", "JPEG"), ("PNG", "PNG"), ("WEBP", "WEBP")])
def test_only_the_decoder_the_first_bytes_name_is_used(
    monkeypatch: pytest.MonkeyPatch, kind: str, decoder: str
) -> None:
    asked: list[object] = []
    real_open = Image.open

    def spy(fp: object, mode: str = "r", formats: object = None) -> Image.Image:
        asked.append(formats)
        return real_open(fp, mode, formats)  # type: ignore[arg-type]

    monkeypatch.setattr(Image, "open", spy)
    prepare(encoded(20, 20, kind))
    assert asked == [[decoder]]


def test_a_file_that_claims_to_be_a_photo_but_is_broken() -> None:
    with pytest.raises(NotAPhoto):
        prepare(b"\xff\xd8\xff" + b"\x00" * 100)


def test_a_file_over_8_mb_is_refused() -> None:
    with pytest.raises(NotAPhoto):
        prepare(b"\xff\xd8\xff" + b"\x00" * (8 * 1024 * 1024))


def test_too_many_pixels_is_refused_before_decoding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(photo_check, "MAX_PIXELS", 100 * 100)
    with pytest.raises(NotAPhoto):
        prepare(encoded(101, 100))


def test_a_normal_photo_is_shrunk_to_2000_pixels_and_never_enlarged() -> None:
    big = prepare(encoded(3000, 4000))
    assert (big.width, big.height, big.format) == (1500, 2000, "jpeg")
    small = prepare(encoded(600, 800, "PNG"))
    assert (small.width, small.height) == (600, 800)


def test_a_very_long_receipt_keeps_enough_width_to_read() -> None:
    tall = prepare(encoded(900, 6000))
    assert tall.height == 4000
    assert tall.width == 600


def test_the_phones_rotation_is_applied() -> None:
    image = Image.new("RGB", (400, 200), (255, 255, 255))
    exif = image.getexif()
    exif[0x0112] = 6  # "rotate 90°" as phones write it
    buffer = BytesIO()
    image.save(buffer, "JPEG", exif=exif)
    turned = prepare(buffer.getvalue())
    assert (turned.width, turned.height) == (200, 400)


def test_the_models_copy_steps_down_in_quality_to_fit_its_size_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    noisy = Image.effect_noise((800, 800), 120).convert("RGB")
    buffer = BytesIO()
    noisy.save(buffer, "PNG")
    first_try = prepare(buffer.getvalue())  # quality 85
    limit = len(first_try.data) - 1
    monkeypatch.setattr(photo_check, "MODEL_MAX_BYTES", limit)
    copy = prepare(buffer.getvalue())
    assert len(copy.data) <= limit


def test_a_photo_that_cannot_be_made_small_enough_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(photo_check, "MODEL_MAX_BYTES", 100)
    with pytest.raises(NotAPhoto):
        prepare(encoded(400, 400))
