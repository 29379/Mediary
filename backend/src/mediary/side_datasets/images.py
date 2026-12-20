"""Uploaded SIDE DATASET item images: stored as sent under `data/side_datasets/images/`, named by
content hash. An item's `image_path` is then `upload:<file name>`; any other value is text from the
boss sheet (a path on the sheet author's machine, with no file in Mediary)."""

import io
import re
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from mediary.covers.settings import load_cover_settings
from mediary.covers.storage import content_hash, write_once
from mediary.side_datasets.parameters import ImageSettings, load_defaults

IMAGES_DIR = Path("side_datasets") / "images"
UPLOAD_PREFIX = "upload:"
URL_PREFIX = "/api/side-datasets/images/"
_FILE_NAME = re.compile(r"^[0-9a-f]{64}\.[a-z]{3,4}$")
_EXTENSIONS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif"}
IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}
MEDIA_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}


class ImageError(ValueError):
    """The upload is not an accepted image."""


def uploaded_name(image_path: str | None) -> str | None:
    """The stored file name of an uploaded image; None for no image or a sheet path."""
    if image_path is None or not image_path.startswith(UPLOAD_PREFIX):
        return None
    name = image_path.removeprefix(UPLOAD_PREFIX)
    return name if _FILE_NAME.match(name) else None


def image_url(image_path: str | None) -> str | None:
    """Where the UI loads an uploaded image from; None when there is no file."""
    name = uploaded_name(image_path)
    return None if name is None else URL_PREFIX + name


def image_format(data: bytes, settings: ImageSettings) -> str:
    """The file extension for `data`, after checking its size and that Pillow reads it."""
    if not data or len(data) > settings.max_bytes:
        raise ImageError(f"send the image bytes as the body (at most {settings.max_bytes} bytes)")
    formats = [name for name in settings.formats if name in _EXTENSIONS]
    max_pixels = load_cover_settings().storage.max_pixels
    try:
        # `formats=`: no other Pillow plugin ever parses an upload.
        with Image.open(io.BytesIO(data), formats=formats) as image:
            if image.width * image.height > max_pixels:
                raise ImageError(f"the image has more than {max_pixels} pixels")
            image.verify()
            found = image.format or ""
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        accepted = ", ".join(settings.formats)
        raise ImageError(f"not an image Mediary can read ({accepted})") from None
    if found not in formats:
        accepted = ", ".join(settings.formats)
        raise ImageError(f"{found or 'this'} images are not accepted ({accepted})")
    return _EXTENSIONS[found]


class ItemImageStore:
    """Reads and writes the uploaded item images of one data folder."""

    def __init__(self, root: Path, settings: ImageSettings | None = None) -> None:
        self.root = root
        self.settings = settings or load_defaults().images

    @classmethod
    def for_data_dir(cls, data_dir: Path) -> "ItemImageStore":
        return cls(data_dir / IMAGES_DIR)

    def save(self, data: bytes) -> str:
        """Store the image (once per content) and return its `image_path` value."""
        name = f"{content_hash(data)}.{image_format(data, self.settings)}"
        write_once(self.root / name, data)
        return UPLOAD_PREFIX + name

    def path(self, name: str) -> Path | None:
        """The file of a stored image name, or None for a bad name or a missing file."""
        if not _FILE_NAME.match(name):
            return None
        path = self.root / name
        return path if path.is_file() else None

    def discard(self, image_path: str | None) -> None:
        """Delete an uploaded image's file (call it once no item uses the image any more)."""
        name = uploaded_name(image_path)
        if name is not None:
            (self.root / name).unlink(missing_ok=True)
