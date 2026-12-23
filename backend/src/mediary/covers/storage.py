"""Cover files under data/covers/, named by content hash (README §8).

- `orig/<sha256>.<ext>`: the downloaded or uploaded original, byte for byte (needed for re-crops).
- `full/`, `tile/`, `thumb/` `<key>.webp`: derivatives at the MEDIUM's sizes. The key is the hash of
  the `full` WebP's bytes, so one crop of one original always gives the same three files.

Crop boxes are in the pixels of the original after its EXIF orientation is applied.
"""

import hashlib
import io
from collections.abc import Mapping, Set
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, UnidentifiedImageError

from mediary.covers.autocrop import Box
from mediary.covers.settings import StorageSettings, load_cover_settings
from mediary.library.media import CoverSizes

type DerivativeKind = Literal["full", "tile", "thumb"]

COVERS_DIR = "covers"
ORIGINALS_DIR = "orig"
DERIVATIVE_KINDS: tuple[DerivativeKind, ...] = ("full", "tile", "thumb")
# Pillow format name -> file extension of a stored original.
_EXTENSIONS: Mapping[str, str] = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
    "GIF": "gif",
    "BMP": "bmp",
    "TIFF": "tif",
    "AVIF": "avif",
}


class CoverStoreError(Exception):
    """The bytes are not an image Mediary accepts (unreadable, another format, too large)."""


@dataclass(frozen=True)
class StoredOriginal:
    hash: str
    file_name: str
    width: int
    height: int


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def open_image(data: bytes, settings: StorageSettings) -> Image.Image:
    """Open (not decode) an image of an accepted format whose size is within the pixel cap.
    Only the header is read here, so a decompression bomb is refused before `load()`."""
    try:
        image = Image.open(io.BytesIO(data), formats=list(settings.formats))
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise CoverStoreError(
            f"not a readable image ({', '.join(settings.formats)}): {error}"
        ) from None
    if image.width * image.height > settings.max_pixels:
        image.close()
        raise CoverStoreError(f"the image has more than {settings.max_pixels} pixels")
    return image


def decode_image(data: bytes, settings: StorageSettings) -> tuple[Image.Image, str]:
    """Decode to RGB with the EXIF orientation applied and transparency flattened onto
    `alpha_background`; also returns the Pillow format name."""
    try:
        with open_image(data, settings) as raw:
            image_format = raw.format or ""
            raw.load()
            image = ImageOps.exif_transpose(raw)
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise CoverStoreError(f"not a readable image: {error}") from None
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        flat = Image.new("RGBA", rgba.size, (*settings.alpha_background, 255))
        flat.alpha_composite(rgba)
        return flat.convert("RGB"), image_format
    return image.convert("RGB"), image_format


def render(
    image: Image.Image,
    box: Box,
    size: tuple[int, int],
    *,
    blur: float = 0.04,
    brightness: float = 0.55,
) -> Image.Image:
    """Crop to `box`, then resize to exactly `size` (as resizer.resize_and_crop_to_target).
    A box reaching past the image is padded: the image sits on a blurred, darkened copy of
    itself that fills `size` (round 4, K.3), drawn straight at `size` to bound the memory."""
    left, top, right, bottom = box
    if left >= 0 and top >= 0 and right <= image.width and bottom <= image.height:
        cropped = image.crop(box)
        if cropped.size == size:
            return cropped
        return cropped.resize(size, Image.Resampling.LANCZOS)
    scale_x = size[0] / (right - left)
    scale_y = size[1] / (bottom - top)
    rgb = image.convert("RGB")
    backdrop = ImageOps.fit(rgb, size, Image.Resampling.LANCZOS)
    backdrop = backdrop.filter(ImageFilter.GaussianBlur(max(size) * blur))
    backdrop = ImageEnhance.Brightness(backdrop).enhance(brightness)
    placed = rgb.resize(
        (max(1, round(image.width * scale_x)), max(1, round(image.height * scale_y))),
        Image.Resampling.LANCZOS,
    )
    backdrop.paste(placed, (round(-left * scale_x), round(-top * scale_y)))
    return backdrop


def encode_webp(image: Image.Image, quality: int) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="WEBP", quality=quality, method=6)
    return buffer.getvalue()


class CoverStore:
    """Reads and writes the cover files of one data folder."""

    def __init__(self, root: Path, settings: StorageSettings | None = None) -> None:
        self.root = root
        self.settings = settings or load_cover_settings().storage

    @classmethod
    def for_data_dir(cls, data_dir: Path) -> Self:
        return cls(data_dir / COVERS_DIR)

    def original_path(self, file_name: str) -> Path:
        return self.root / ORIGINALS_DIR / file_name

    def derivative_path(self, kind: DerivativeKind, key: str) -> Path:
        return self.root / kind / f"{key}.webp"

    def unused_files(self, originals: Set[str], derivative_keys: Set[str]) -> list[Path]:
        """Files no COVER uses (an old crop, a deleted entry's cover; K.4): originals not in
        `originals` (file names) and derivatives whose key is not in `derivative_keys`."""
        unused = [path for path in _files(self.root / ORIGINALS_DIR) if path.name not in originals]
        for kind in DERIVATIVE_KINDS:
            unused += [
                path
                for path in _files(self.root / kind)
                if path.suffix == ".webp" and path.stem not in derivative_keys
            ]
        return unused

    def save_original(self, data: bytes) -> StoredOriginal:
        """Store the bytes unchanged under their hash; storing the same bytes again is a no-op."""
        image, image_format = decode_image(data, self.settings)
        digest = content_hash(data)
        extension = _EXTENSIONS.get(image_format, image_format.lower() or "bin")
        file_name = f"{digest}.{extension}"
        write_once(self.original_path(file_name), data)
        return StoredOriginal(digest, file_name, image.width, image.height)

    def open_original(self, file_name: str) -> Image.Image:
        image, _ = decode_image(self.original_path(file_name).read_bytes(), self.settings)
        return image

    def write_derivatives(self, image: Image.Image, box: Box, sizes: CoverSizes) -> str:
        """Write full / tile / thumb WebPs of `box` and return their shared key."""
        encoded = {
            kind: encode_webp(
                render(
                    image,
                    box,
                    getattr(sizes, kind),
                    blur=self.settings.padding_blur,
                    brightness=self.settings.padding_brightness,
                ),
                self.settings.webp_quality,
            )
            for kind in DERIVATIVE_KINDS
        }
        key = content_hash(encoded["full"])
        for kind, data in encoded.items():
            write_once(self.derivative_path(kind, key), data)
        return key


def _files(folder: Path) -> list[Path]:
    return sorted(path for path in folder.iterdir() if path.is_file()) if folder.is_dir() else []


def write_once(path: Path, data: bytes) -> None:
    """Write atomically, unless the file exists (content-hash names never change content)."""
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)
