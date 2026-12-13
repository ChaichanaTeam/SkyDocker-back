import pytest
from PIL import Image

from backend_src.photo import PHOTO_SIDE, PhotoTooLarge, PhotoTooSmall, UnreadablePhoto, compress_photo
from tests.utils import images


def _compressed(data: bytes):
    return images.read(compress_photo(data)).convert("RGBA")


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_every_format_becomes_webp_square(fmt: str):
    result = images.read(compress_photo(images.photo(fmt)))
    assert result.format == "WEBP", f"{fmt} must be stored as WebP"
    assert result.size == (PHOTO_SIDE, PHOTO_SIDE), f"{fmt} must become a {PHOTO_SIDE} px square: {result.size}"


def test_wide_photo_is_fitted_whole_with_transparent_margins():
    result = _compressed(images.photo("JPEG", (1000, 500)))
    middle = PHOTO_SIDE // 2

    assert result.getpixel((middle, 10))[3] == 0, "Above a wide photo the square must be transparent"
    assert result.getpixel((middle, PHOTO_SIDE - 10))[3] == 0, "Below a wide photo the square must be transparent"
    assert result.getpixel((5, middle))[3] == 255, "A wide photo must reach the left edge, nothing is cut"
    assert result.getpixel((PHOTO_SIDE - 5, middle))[3] == 255, "A wide photo must reach the right edge, nothing is cut"


def test_small_photo_is_enlarged():
    result = _compressed(images.photo("PNG", (300, 300)))
    assert result.getpixel((2, 2))[3] == 255, "A 300 px square must be scaled up to fill the whole square"


def test_transparency_is_kept():
    result = _compressed(images.photo("PNG", (600, 600), (0, 0, 255, 0)))
    assert result.getpixel((PHOTO_SIDE // 2, PHOTO_SIDE // 2))[3] == 0, "A transparent PNG must stay transparent"


def test_exif_orientation_is_applied_and_metadata_dropped():
    raw = images.read(compress_photo(images.exif_photo((800, 400))))
    result = raw.convert("RGBA")
    middle = PHOTO_SIDE // 2

    # Stored 800x400, shown 400x800: the margins are left and right
    assert result.getpixel((10, middle))[3] == 0, "The photo must be turned by its EXIF orientation"
    assert result.getpixel((middle, 5))[3] == 255, "The turned photo must reach the top edge"
    assert not raw.info.get("exif"), "EXIF, GPS position included, must not reach the public bucket"
    assert not raw.info.get("icc_profile"), "No colour profile is kept"


@pytest.mark.parametrize("fmt", ["WEBP", "PNG"])
def test_animation_keeps_first_frame(fmt: str):
    red, green, blue, _ = _compressed(images.animated_photo(fmt)).getpixel((PHOTO_SIDE // 2, PHOTO_SIDE // 2))
    assert red > 150 and blue < 100, f"The first, red frame must be kept: {(red, green, blue)}"


def test_16_bit_greyscale_keeps_its_tone():
    grey = images.encode(Image.new("I;16", (400, 400), 30_000), "PNG")
    red, green, blue, _ = _compressed(grey).getpixel((PHOTO_SIDE // 2, PHOTO_SIDE // 2))
    assert 100 < red < 140 and red == green == blue, f"30000 of 65535 must stay mid grey: {(red, green, blue)}"


@pytest.mark.parametrize("size", [(256, 100), (100, 256)])
def test_smallest_photo_passes(size: tuple[int, int]):
    assert images.read(compress_photo(images.photo("PNG", size))).size == (PHOTO_SIDE, PHOTO_SIDE)


def test_too_small_photo_is_refused():
    with pytest.raises(PhotoTooSmall):
        compress_photo(images.photo("PNG", (255, 255)))


def test_too_large_photo_is_refused():
    with pytest.raises(PhotoTooLarge):
        compress_photo(images.huge_photo())


@pytest.mark.parametrize("data", [images.broken_photo(), b"\xff\xd8\xff" + b"x" * 100, b""], ids=["cut", "garbage", "empty"])
def test_unreadable_photo_is_refused(data: bytes):
    with pytest.raises(UnreadablePhoto):
        compress_photo(data)
