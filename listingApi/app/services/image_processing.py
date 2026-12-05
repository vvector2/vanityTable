"""Validation and clean-up of a search's reference image. See docs/feature/AiSearch.Feature.md, section 5.

The format is read from the file content, never from its name or Content-Type. Dimensions are
checked from the header before the pixels are decoded, so a huge image is refused cheaply.
The result is at most MAX_SIDE px, re-encoded as JPEG without EXIF (GPS included).
"""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_DIMENSION = 6000
MAX_SIDE = 1600
JPEG_QUALITY = 85
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}

# Pillow refuses images above this many pixels outright (decompression bombs); a few more than
# the allowed 6000 x 6000, so the dimension check below gives the clear error first.
Image.MAX_IMAGE_PIXELS = MAX_DIMENSION * MAX_DIMENSION + 1


class InvalidImage(Exception):
    """The file is not an accepted image. The message is shown to the API caller."""


class ImageTooLarge(Exception):
    pass


def process_image(data: bytes) -> bytes:
    """Returns the cleaned JPEG, or raises InvalidImage / ImageTooLarge."""
    if len(data) > MAX_FILE_BYTES:
        raise ImageTooLarge(f"Image is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB")
    if not data:
        raise InvalidImage("Image is empty")
    try:
        image = Image.open(io.BytesIO(data))
        if image.format not in ALLOWED_FORMATS:
            raise InvalidImage("Image must be JPEG, PNG or WebP")
        width, height = image.size
        if width > MAX_DIMENSION or height > MAX_DIMENSION:
            raise InvalidImage(f"Image must be at most {MAX_DIMENSION} x {MAX_DIMENSION} px")
        image.load()
        # Applies the EXIF orientation to the pixels before EXIF is dropped.
        image = ImageOps.exif_transpose(image)
        if image.mode != "RGB":
            image = _flatten(image)
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        # No exif argument: the new file carries no metadata.
        image.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
        return out.getvalue()
    except InvalidImage:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError) as error:
        raise InvalidImage("File is not a valid JPEG, PNG or WebP image") from error


def _flatten(image: Image.Image) -> Image.Image:
    """RGB for JPEG; transparent areas become white instead of black."""
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")
