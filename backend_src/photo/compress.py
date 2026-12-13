from io import BytesIO

from PIL import Image, ImageOps

from .constants import MAX_PHOTO_PIXELS, MIN_PHOTO_SIDE, PHOTO_SIDE, WEBP_METHOD, WEBP_QUALITY


class PhotoError(Exception):
    """A photo that cannot become a catalog photo, the message is for the client."""


class UnreadablePhoto(PhotoError):
    pass


class PhotoTooSmall(PhotoError):
    pass


class PhotoTooLarge(PhotoError):
    pass


def compress_photo(data: bytes) -> bytes:
    """
    The photo as a lossy WebP of PHOTO_SIDE x PHOTO_SIDE: turned by its EXIF orientation, scaled so the longer side fits,
    centred on a transparent square; only the first frame of an animation, no EXIF, GPS or ICC is kept.
    """
    try:
        with Image.open(BytesIO(data)) as image:
            # The size comes from the header, nothing is decoded before the limits pass
            _check_size(image.width, image.height)

            # A JPEG is decoded at a reduced scale right away, still not smaller than the square
            image.draft("RGB", (PHOTO_SIDE, PHOTO_SIDE))
            image.seek(0)
            image.load()
            photo = _to_rgba(ImageOps.exif_transpose(image))
    except PhotoError:
        raise
    except Image.DecompressionBombError:
        raise PhotoTooLarge(f"Photo is larger than {MAX_PHOTO_PIXELS // 1_000_000} megapixels")
    except (OSError, SyntaxError, ValueError, EOFError):
        raise UnreadablePhoto("The photo cannot be read, the file is damaged or incomplete")

    scale = PHOTO_SIDE / max(photo.size)
    size = (max(1, round(photo.width * scale)), max(1, round(photo.height * scale)))
    photo = photo.resize(size, Image.Resampling.LANCZOS)

    square = Image.new("RGBA", (PHOTO_SIDE, PHOTO_SIDE), (0, 0, 0, 0))
    square.paste(photo, ((PHOTO_SIDE - photo.width) // 2, (PHOTO_SIDE - photo.height) // 2))

    # A new image carries no metadata, so none is written
    out = BytesIO()
    square.save(out, "WEBP", quality=WEBP_QUALITY, method=WEBP_METHOD)
    return out.getvalue()


def _to_rgba(image: Image.Image) -> Image.Image:
    # 16-bit greyscale would be clipped to white, it is brought to 8 bits first
    if image.mode.startswith("I"):
        image = image.convert("I").point(lambda value: value / 256).convert("L")

    return image.convert("RGBA")


def _check_size(width: int, height: int) -> None:
    if width * height > MAX_PHOTO_PIXELS:
        raise PhotoTooLarge(f"Photo is larger than {MAX_PHOTO_PIXELS // 1_000_000} megapixels")

    if max(width, height) < MIN_PHOTO_SIDE:
        raise PhotoTooSmall(f"Photo must be at least {MIN_PHOTO_SIDE} px on the longer side")
