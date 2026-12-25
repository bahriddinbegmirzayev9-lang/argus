"""Reads pictures."""

import io
from typing import Any

from ..errors import ErrorCode
from .reading import Unreadable

#: The longer side of a stored picture. Models scale pictures down further themselves.
EDGE = 2048
MOST_PIXELS = 250_000_000
_LARGEST_PNG = 2 * 1024 * 1024


def read_picture(data: bytes) -> tuple[dict[str, Any], bytes]:
    """The picture, turned upright, at a sensible size, and without its metadata, such as where it was taken."""
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = None  # The limit below replaces it.
    formats = ("PNG", "JPEG", "GIF", "WEBP", "BMP", "TIFF", "AVIF")
    with Image.open(io.BytesIO(data), formats=formats) as source:
        if source.width * source.height > MOST_PIXELS:
            raise Unreadable(ErrorCode.FILE_TOO_LARGE)
        photo = source.format == "JPEG"
        if photo:
            source.draft("RGB", (EDGE, EDGE))  # Decodes a huge photo at a smaller size.
        picture: Image.Image = ImageOps.exif_transpose(source)
        picture.thumbnail((EDGE, EDGE), Image.Resampling.LANCZOS)
        if picture.has_transparency_data:
            layer = picture.convert("RGBA")
            picture = Image.new("RGB", layer.size, "white")
            picture.paste(layer, mask=layer.getchannel("A"))
        elif picture.mode != "RGB":
            picture = picture.convert("RGB")
        # A colour profile is kept, because without it the colours would change.
        profile = source.info.get("icc_profile")
    result = b""
    if not photo:
        result = _encode(picture, "PNG", icc_profile=profile, optimize=True)
    if photo or len(result) > _LARGEST_PNG:
        photo = True
        result = _encode(picture, "JPEG", icc_profile=profile, quality=88, subsampling=0)
    found = {
        "kind": "image",
        "media_type": "image/jpeg" if photo else "image/png",
        "width": picture.width,
        "height": picture.height,
        "blank": _is_blank(picture),
    }
    return found, result


def _is_blank(picture: Any) -> bool:
    """An empty page, even if it is not perfectly clean."""
    from PIL import ImageFilter

    small = picture.convert("L")
    small.thumbnail((400, 400))
    low, high = small.filter(ImageFilter.MedianFilter(3)).getextrema()
    return bool(high - low < 24)


def _encode(picture: Any, kind: str, **options: Any) -> bytes:
    output = io.BytesIO()
    picture.info.clear()
    picture.save(output, kind, **options)
    return output.getvalue()
