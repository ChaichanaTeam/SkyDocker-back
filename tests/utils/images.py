from io import BytesIO
from typing import Any

from PIL import Image


RED = (220, 30, 30)
BLUE = (30, 30, 220)

# EXIF tags: orientation, and GPS info with a latitude in it
ORIENTATION = 0x0112
ROTATED_90_CW = 6
GPS_INFO = 0x8825


def encode(image: Image.Image, fmt: str, **options: Any) -> bytes:
    out = BytesIO()
    image.save(out, fmt, **options)
    return out.getvalue()


def photo(fmt: str = "JPEG", size: tuple[int, int] = (800, 400), color: tuple[int, ...] = RED, **options: Any) -> bytes:
    """A flat photo of the given size, as a file of the given format."""
    mode = "RGBA" if len(color) == 4 else "RGB"
    return encode(Image.new(mode, size, color), fmt, **options)


def exif_photo(size: tuple[int, int] = (800, 400)) -> bytes:
    """A JPEG stored wide but shown tall: EXIF turns it 90 degrees and holds a GPS position."""
    exif = Image.Exif()
    exif[ORIENTATION] = ROTATED_90_CW
    exif[GPS_INFO] = {2: (50.0, 1.0, 1.0)}
    return photo("JPEG", size, exif=exif.tobytes())


def animated_photo(fmt: str = "WEBP") -> bytes:
    """Two frames, red then blue."""
    frames = [Image.new("RGB", (400, 400), color) for color in (RED, BLUE)]
    return encode(frames[0], fmt, save_all=True, append_images=frames[1:], duration=100)


def huge_photo() -> bytes:
    """9000x5000, 45 megapixels, yet a small file: one bit per pixel, all the same."""
    return encode(Image.new("1", (9000, 5000)), "PNG")


def broken_photo() -> bytes:
    """A JPEG cut short: the signature is right, the image is not there."""
    return photo("JPEG")[:300]


def read(data: bytes) -> Image.Image:
    image = Image.open(BytesIO(data))
    image.load()
    return image
